"""Validate local model proposals against the current user's own words."""

import hashlib
import json
import re
import unicodedata

from .boundary import ensure_persistable
from .restrictions import explicitly_private, literals


_UNCERTAIN = re.compile(
    r"\b(?:if|maybe|perhaps|might|could|hypothetical|(?<![@.])example|translate|pretend|suppose|imagine|"
    r"or|ou|either|not|never|isn't|isnt|isn’t|don't|dont|no longer|unless|se|talvez|poderia|suponha|exemplo|"
    r"hipotese|traduza|finja|nao|nunca|supostamente|ouvi|disseram|heard|rumor|rumour|allegedly)\b")
_CORRECTION = re.compile(r"\b(?:correct(?:ion|ed)?|change[ds]?|update[d]?|instead|actually|now|"
                         r"corrig\w*|correcao|corrija|mude\w*|mudou|atualiz\w*|agora|na verdade)\b")
_LINK = re.compile(r"(?:(?:is|are|will be|uses?|prefers?|chose|approved|selected|moved to|has changed to|"
                   r"changed to|now|set to|was set to|is in|e|sao|sera|uso|usamos|prefiro|escolhi|"
                   r"aprovamos|fica em|fica|ficou|passou a ser|mudou para|agora|atualmente|:|=)\s*)+")
# These labels also support unambiguous first-person assertions whose natural
# wording does not contain a noun for the subject.
_FORMS = (
    ({"name", "nome", "user name", "nome do usuario"}, r"(?:my (?:full )?name is|meu nome (?:completo )?e|me chamo)"),
    ({"city", "cidade", "residence", "residencia", "cidade de residencia", "home city"},
     r"(?:i live in|moro em|eu moro em|resido em)"),
    ({"employer", "empresa", "workplace"}, r"(?:i work (?:at|for)|trabalho (?:na|no|em))"),
)


# Only offer the local planner literal, sentence-initial self-introductions.
# Do not use other turns, profile/account labels, or attached documents here.
_INTRO = re.compile(
    r"(?:^|(?<=[.!?])\s+)(?P<source>(?P<lead>my (?:full )?name is|meu nome (?:completo )?[ée]|me chamo)"
    r"[ \t]+(?P<name>[^,;.?!:\n]{1,120}))(?=[,;.!]|$)", re.I)
_NAME_PART = re.compile(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*")
_PARTICLES = {"da", "das", "de", "do", "dos", "del", "van", "von", "e"}


def self_introduction(message):
    matches = list(_INTRO.finditer(message))
    if len(matches) != 1:
        return None
    match = matches[0]
    name = match["name"].strip()
    parts = name.split()
    if not 1 <= len(parts) <= 8 or not parts[0][0].isupper() or not parts[-1][0].isupper():
        return None
    if not all(_NAME_PART.fullmatch(part) and (part[0].isupper() or part in _PARTICLES) for part in parts):
        return None
    subject = "name" if match["lead"].lower().startswith("my ") else "nome"
    evidence = match["source"].strip()
    private = False
    if explicitly_private(message):
        try:
            private = any(_contains_words(_fold(name), _fold(word)) for word in literals(message))
        except ValueError:
            private = True
    return dict(kind="fact", subject=subject, value=name, evidence=evidence, private=private)


def _contains_words(text, words):
    return bool(words) and re.search(r"(?<!\w)" + re.escape(words) + r"(?!\w)", text) is not None


_NAME_LABEL = re.compile(r"\b(?:names?|nome|nomes|prenome|sobrenome|surname|firstname|lastname|"
                         r"identidade|identity|self[- ]introduction|autobiografia)\b")
# A direct instruction against retention applies before indexing any proposal
# from that turn, even if the planner quoted only its next sentence.
_SKIP_MEMORY = re.compile(
    r"\b(?:do not|don['’]t|never|nao|nunca)\s+(?:(?:please|ever|por favor)\s+)?"
    r"(?:remember|memorize|store|save|record|retain|guarde|grave|salve|registre|armazene|memorize)\b")


def introduction_proposals(message, introduction, proposals, confirmed):
    """Apply the identity decision only to claims derived from this introduction."""
    value = _fold(introduction["value"])
    source = _fold(introduction["evidence"])
    keep = []
    corrections = []
    private = introduction["private"]
    for proposal in proposals:
        if not isinstance(proposal, dict):
            keep.append(proposal)
            continue
        subject, part, evidence = (proposal.get(k) for k in ("subject", "value", "evidence"))
        if not all(isinstance(s, str) for s in (subject, part, evidence)):
            keep.append(proposal)
            continue
        part, evidence = _fold(part.strip()), _fold(evidence.strip())
        outside = evidence.replace(source, " ")
        from_clause = (evidence in source or source in evidence and not _contains_words(outside, part))
        if _contains_words(value, part) and (from_clause or _NAME_LABEL.search(_fold(subject))):
            private |= proposal.get("private") is True
            if proposal.get("kind") == "correction" and part == value:
                corrections.append(proposal)
        else:
            keep.append(proposal)
    if (confirmed and not _SKIP_MEMORY.search(_fold(message))
            and _expressly_asserted(message, introduction["evidence"], introduction["subject"], introduction["value"])):
        # Keep the full evidence and predecessor so _apply can validate a real
        # correction before the ordinary fact is considered.
        return [*(dict(p, private=private) for p in corrections),
                dict(introduction, private=private), *keep][:16]
    return keep


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


_PREFERENCE = re.compile(
    r"(?:(?:for|para) (?P<scope>[^,.:;!?\n]{1,80}),\s*)?(?:i prefer|(?:eu )?prefiro) (?P<value>[^.;!?\n]+)[.!]?"
)
_PREFERENCE_LABELS = {"preference", "preferences", "preferencia", "preferencias"}
_PREFERENCE_MODIFIERS = {"a", "as", "at", "da", "das", "de", "do", "dos", "for", "in", "my", "of", "para",
                         "personal", "pessoal", "the", "user", "usuario"}
_REPORTED = re.compile(r"\b(?:roleplay|role.play|fiction|fictional|character|translate|translation|quote|"
                       r"letter|template|pretend|suppose|imagine|example|said|says|wrote|writes|personagem|traduza|traducao|citacao|"
                       r"carta|finja|suponha|exemplo|disse|diz|escreveu)\b")


def _grounded_preference(sentence, topic, value, preceding):
    match = _PREFERENCE.fullmatch(sentence.strip())
    if (not match or match["value"].strip() != value or preceding.rstrip().endswith(":")
            or _REPORTED.search(_fold(preceding))):
        return False
    # Model labels can use snake_case. Every substantive qualifier must come
    # from the user's stated scope; a preference for tea does not prove a job title.
    labels = set(re.findall(r"[^\W_]+", topic))
    if not labels & _PREFERENCE_LABELS:
        return False
    qualifiers = labels - _PREFERENCE_LABELS - _PREFERENCE_MODIFIERS
    scope = set(re.findall(r"[^\W_]+", match["scope"] or ""))
    return {word.removesuffix("s") for word in qualifiers} == {
        word.removesuffix("s") for word in scope - _PREFERENCE_MODIFIERS}


def _expressly_asserted(question, evidence, subject, value):
    start = question.index(evidence)
    # An extractor must not hide a conditional or a negation by quoting only
    # the asserted-looking words inside a sentence.
    before = re.split(r"[.!?\n]", question[:start])[-1]
    after = "" if evidence.rstrip().endswith((".", "!", "?")) else re.split(r"[.!?\n]", question[start+len(evidence):], 1)[0]
    sentence = _fold(before + evidence + after)
    tail = question[start+len(evidence):].lstrip()
    if ("?" in sentence or tail.startswith("?") or _UNCERTAIN.search(sentence)
            or re.search(r"(?i)\b(?:example|for example|exemplo|fiction|hipotese)\s*:\s*$", question[:start])):
        return False
    quote, topic, val = map(_fold, (evidence, subject, value))
    if any(ch in sentence for ch in ('"', '“', '”', '`')):
        return False
    if _grounded_preference(sentence, topic, val, question[:start]):
        return True
    topic_match = re.search(r"(?<!\w)" + re.escape(topic) + r"(?!\w)", quote)
    for value_match in re.finditer(r"(?<!\w)" + re.escape(val) + r"(?!\w)", quote):
        prefix = quote[:value_match.start()]
        if topic_match and topic_match.end() <= value_match.start():
            between = prefix[topic_match.end():].strip()
            if len(between) <= 64 and _LINK.fullmatch(between):
                return True
        for labels, form in _FORMS:
            if topic in labels and re.search(r"\b" + form + r"\s*$", prefix):
                return True
    return False


def apply_proposals(store, project_id, chat_id, turn_id, proposals):
    """Persist only grounded assertions. Return one disposition per proposal (max 16)."""
    if not isinstance(proposals, list) or len(proposals) > 16:
        raise ValueError("Invalid memory proposal list.")
    with store._write() as db:
        turn = db.execute("SELECT question,status FROM turns WHERE id=? AND project_id=? AND chat_id=?",
                          (turn_id, project_id, chat_id)).fetchone()
        if not turn or turn["status"] not in ("pending", "completed"):
            raise ValueError("No eligible source turn in this chat.")
        if _SKIP_MEMORY.search(_fold(turn["question"])):
            return [{"status": "rejected", "id": None} for _ in proposals]
        return [_apply(store, db, project_id, chat_id, turn_id, turn["question"], proposal)
                for proposal in proposals]


def _apply(store, db, project, chat, turn, question, item):
    rejected = {"status": "rejected", "id": None}
    if not isinstance(item, dict) or set(item) - {"kind", "subject", "value", "evidence", "previous", "private"}:
        return rejected
    try:
        ensure_persistable(item)
    except ValueError:
        return rejected
    kind = item.get("kind")
    previous = item.get("previous")
    private = item.get("private", False)
    if (kind not in ("fact", "correction", "suggestion") or type(private) is not bool
            or previous is not None and (type(previous) is not int or kind != "correction")):
        return rejected
    fields = [item.get(key) for key in ("subject", "value", "evidence")]
    if not all(isinstance(v, str) and v.strip() and len(v) <= limit for v, limit in zip(fields, (140, 1000, 3000))):
        return rejected
    subject, value, evidence = (v.strip() for v in fields)
    if evidence not in question or not re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", evidence, re.I):
        return rejected
    identity = json.dumps([kind, subject, value, evidence, previous, private], ensure_ascii=False)
    key = hashlib.sha256(identity.encode()).hexdigest()
    seen = db.execute("SELECT id,status,version_id FROM proposals WHERE turn_id=? AND proposal_key=?",
                      (turn, key)).fetchone()
    if seen:
        return {"status": "duplicate", "id": seen["version_id"] or seen["id"]}
    current = db.execute("""SELECT v.id,v.subject,v.value,v.private FROM versions v WHERE v.project_id=?
        AND NOT EXISTS (SELECT 1 FROM versions n WHERE n.previous=v.id)""", (project,))
    same = [row for row in current if _fold(row["subject"]) == _fold(subject)]
    status, version = "suggested", None
    explicit = _expressly_asserted(question, evidence, subject, value)
    private = private or explicitly_private(evidence)
    correction_prefix = re.search(r"\b(?:correction|correcao|corrigindo)\s*:\s*$",
                                  _fold(question[:question.index(evidence)]))
    corrective = bool(_CORRECTION.search(_fold(evidence)) or correction_prefix)
    if (previous is None and kind in ("correction", "fact") and explicit and corrective
            and len(same) == 1 and same[0]["value"] != value):
        previous = same[0]["id"]
        kind = "correction"
    if previous is not None:
        # Reject caller-selected stale, foreign, or unrelated version IDs outright.
        selected = next((row for row in same if row["id"] == previous), None)
        if selected is None:
            return rejected
        private = private or bool(selected["private"])
    if kind == "fact" and explicit and not same:
        status = "saved"
    elif kind == "correction" and explicit and previous is not None and corrective:
        status = "saved"
    elif kind == "fact" and explicit and len(same) == 1 and same[0]["value"] == value and bool(same[0]["private"]) == private:
        status, version = "saved", same[0]["id"]
    if status == "saved" and version is None:
        version = store._remember(db, project, subject, value, f"Chat #{chat} · turn #{turn}", evidence, private, previous)
    proposal_id = db.execute("""INSERT INTO proposals
        (project_id,chat_id,turn_id,proposal_key,kind,status,subject,value,evidence,previous,version_id,private)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (project, chat, turn, key, kind, status, subject, value,
                                              evidence, previous, version, private)).lastrowid
    return {"status": status, "id": version or proposal_id}

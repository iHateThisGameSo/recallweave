"""Local classification, destination-scoped pseudonyms and request-only restoration."""
import ipaddress
import json
import re
import unicodedata


PASSWORD_MESSAGE = "A password or access credential cannot be saved. Remove it and try again."
LEVELS = {"free": 0, "contextual": 1, "protected": 2, "local_only": 3}
_SECRET_LABEL = (r"(?:password|passwd|passphrase|senha|palavra[- ]passe|api[-_ ]?key|"
                 r"chave (?:de |da )?api|access[-_ ]?token|refresh[-_ ]?token|client[-_ ]?secret|"
                 r"token(?: de acesso)?|private[-_ ]?key|chave privada|secret[-_ ]?key|otp|one[- ]time code)")
_SECRET_FIELD = re.compile(r"(?:[A-Za-z][A-Za-z0-9_-]*[_-])?" + _SECRET_LABEL, re.I)
_SECRET_SUBJECT = re.compile(r"(?<![A-Za-z0-9])" + _SECRET_LABEL + r"(?:\s+(?:do|da|de|for|of)\s+[^:;=]{1,32})?$", re.I)
_SECRET = re.compile(
    r"(?:(?<![A-Za-z0-9])" + _SECRET_LABEL + r"""\b(?:\s+(?:for|of|do|da|de)\s+[\w.-]{1,40})?["']?\s*(?:[:=]|\bis\b|\bé\b)\s*["']?[^\s"',;}]+"""
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]{8,}|-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
    r"|\b(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|"
    r"AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)"
    r"|\b[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@)", re.I)
_RULES = (
    ("email", re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[^\W\d_]{2,}(?![\w-])", re.I)),
    ("document", re.compile(r"(?<!\d)(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{3}-\d{2}-\d{4})(?!\d)")),
    ("number", re.compile(r"(?<!\w)\+?\d[\d ()-]{6,}\d(?!\w)")),
    ("ip", re.compile(r"(?<![\w.:])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)|(?<![\w:])[a-f\d:]*:[a-f\d:]+:[a-f\d:]*(?![\w:])", re.I)),
)
_CONTEXT_NAME = re.compile(r"(?i:\b(?:my name is|meu nome é|me chamo|my company is|minha empresa é))\s+"
                           r"(?P<value>[A-ZÀ-Þ][^\W\d_]*(?:[ -](?:d[aeo]s? )?[A-ZÀ-Þ][^\W\d_]*){0,4})")
_ALIAS = re.compile(r"\[RW_[A-Z][A-Z0-9_]{0,23}_[0-9a-f]{24}\]")


def _text(value):
    return unicodedata.normalize("NFKC", value)


def _credential_keys(mapping):
    secret_keys = {key for key in mapping if isinstance(key, str) and _SECRET_FIELD.fullmatch(_text(key).strip())}
    for label, content in (("subject", "value"), ("field", "value"), ("name", "value"),
                           ("key", "value"), ("label", "value"), ("source_title", "source_text")):
        name = mapping.get(label)
        if isinstance(name, str) and _SECRET_SUBJECT.search(_text(name).strip()):
            secret_keys.add(content)
    return secret_keys


def ensure_persistable(*values):
    """Reject recognized credentials in strings, mapping keys and nested structures."""
    for value in values:
        if isinstance(value, str):
            if _SECRET.search(_text(value)):
                raise ValueError(PASSWORD_MESSAGE)
            if value.lstrip().startswith(("{", "[")):
                try:
                    decoded = json.loads(value)
                except json.JSONDecodeError:
                    continue
                ensure_persistable(decoded)
        elif isinstance(value, dict):
            for key in _credential_keys(value):
                if key in value and value[key] is not None and value[key] != "":
                    raise ValueError(PASSWORD_MESSAGE)
            for key, item in value.items():
                ensure_persistable(key, item)
        elif isinstance(value, (list, tuple)):
            ensure_persistable(*value)
        elif value is not None and not isinstance(value, (int, float, bool)):
            raise ValueError("Unsupported data type in the privacy check.")


def _normalized_spans(value):
    """Map normalized match positions to untouched original text, including expanding ligatures."""
    normalized = _text(value)
    if normalized == value:
        return value, None
    spans, pieces = [], []
    start = 0
    for index in range(1, len(value) + 1):
        if index < len(value):
            next_char = value[index]
            # Compose combining marks and Hangul Jamo with their preceding starter.
            if unicodedata.category(next_char).startswith("M") or 0x1160 <= ord(next_char) <= 0x11FF:
                continue
        piece = _text(value[start:index])
        pieces.append(piece)
        spans.extend([(start, index)] * len(piece))
        start = index
    if "".join(pieces) != normalized:
        # Some compatibility characters decompose into new starters/marks. Do
        # not guess partial offsets in this rare case; cover that entire field.
        return normalized, []
    return normalized, spans


def _literal(text):
    return re.compile(r"\s+".join(re.escape(word) for word in _text(text).split()), re.I)


def project(store, project_id, chat_id, destination, payload, *, entities=(), local_only=(),
            authorized=False, protect_contextual=False, opaque=()):
    """Project structured data locally; the returned map stays with this single request."""
    if type(authorized) is not bool or type(protect_contextual) is not bool:
        raise ValueError("Invalid destination privacy policy.")
    if not isinstance(destination, str) or not destination.strip():
        raise ValueError("A destination is required.")
    ensure_persistable(destination)
    store.check_chat(project_id, chat_id)
    rules = []
    for entry in entities:
        if not isinstance(entry, dict) or not isinstance(entry.get("text"), str) or not entry["text"].strip():
            raise ValueError("Invalid privacy annotation.")
        level = entry.get("level")
        kind = entry.get("kind", "data")
        if not isinstance(level, str) or level not in LEVELS or not isinstance(kind, str):
            raise ValueError("Invalid privacy annotation.")
        rules.append((_literal(entry["text"]), LEVELS[level], kind))
    opaque_rules = [(_literal(literal), kind) for literal, kind in opaque]
    withheld = set(local_only)
    for row in store.private_memories(project_id):
        withheld.update(row[key] for key in ("subject", "value", "source_title", "source_text"))
    if any(not isinstance(item, str) or not item.strip() for item in withheld):
        raise ValueError("Invalid local-only literal.")
    rules.extend((_literal(item), 3, "private") for item in withheld)
    emitted = {}
    aliases = {}

    def string(value):
        text, offsets = _normalized_spans(value)
        try:
            ensure_persistable(value)
        except ValueError:
            return "[private]"
        spans = [(m.start(), m.end(), priority, kind) for rule, priority, kind in rules
                 for m in rule.finditer(text) if priority == 3 or (priority == 2 and not authorized)
                 or (priority == 1 and protect_contextual)]
        spans.extend((m.start(), m.end(), 2, kind) for rule, kind in opaque_rules for m in rule.finditer(text))
        if not authorized:
            for kind, rule in _RULES:
                for m in rule.finditer(text):
                    if kind == "ip":
                        try:
                            ipaddress.ip_address(m.group())
                        except ValueError:
                            continue
                    spans.append((m.start(), m.end(), 2, kind))
        if protect_contextual:
            spans.extend((*m.span("value"), 1, "name") for m in _CONTEXT_NAME.finditer(text))
        # Merge overlaps before replacing. A lower classification can never reveal
        # part of a higher-classified literal that shares its characters.
        if not spans:
            return value
        if offsets == []:
            return "[private]"
        if offsets is not None:
            spans = [(offsets[start][0], offsets[end-1][1], priority, kind)
                     for start, end, priority, kind in spans]
        groups = []
        for start, end, priority, kind in sorted(spans, key=lambda s: (s[0], -s[2], -s[1], s[3])):
            if groups and start < groups[-1][1]:
                left, right, rank, old_kind = groups[-1]
                groups[-1] = (left, max(right, end), max(priority, rank), kind if priority > rank else old_kind)
            else:
                groups.append((start, end, priority, kind))
        parts, pos = [], 0
        for start, end, priority, kind in groups:
            parts.append(value[pos:start])
            if priority >= 3:
                replacement = "[private]"
            else:
                literal = value[start:end]
                key = (kind, literal)
                if key not in aliases:
                    aliases[key] = store.alias_for(project_id, chat_id, destination, kind, literal)
                replacement = aliases[key]
                emitted[replacement] = literal
            parts.append(replacement)
            pos = end
        return "".join(parts) + value[pos:]

    def visit(node):
        if isinstance(node, dict):
            result = {}
            secret_keys = _credential_keys(node)
            for key, item in node.items():
                if not isinstance(key, str):
                    raise ValueError("Privacy projection requires string field names.")
                new_key = string(key)
                if new_key in result:
                    raise ValueError("Projected field names collide.")
                result[new_key] = "[private]" if key in secret_keys else visit(item)
            return result
        if isinstance(node, (tuple, list)):
            return [visit(item) for item in node]
        if isinstance(node, str):
            return string(node)
        if type(node) in (int, float):
            transformed = string(str(node))
            return node if transformed == str(node) else transformed
        if node is None or type(node) is bool:
            return node
        raise ValueError("Unsupported data type in the privacy boundary.")

    return visit(payload), emitted


def rehydrate(answer, emitted):
    """Substitute exact aliases once; unissued, guessed or nested aliases stay inert."""
    return _ALIAS.sub(lambda m: emitted.get(m.group(), m.group()), answer)

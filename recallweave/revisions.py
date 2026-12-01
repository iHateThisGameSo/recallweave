"""Choose prior artifacts within this chat and prepare their full text for a fresh privacy pass."""
import json
import re

from . import boundary, restrictions


_DRAFT = re.compile(r"\b(?:draft|redraft|rewrite|compose|write|prepare|create|revise|rascunh\w*|"
                    r"redig\w*|redija|escrev\w*|reescrev\w*|elabor\w*|prepar\w*|revis\w*)\b", re.I)
_REFERENCED_TURN = re.compile(r"\b(?:turn|turno|draft|rascunho)\s*#?\s*(\d+)\b", re.I)


def candidates(turns, question):
    """Recent artifacts and any explicitly numbered one, never another chat or Offline source."""
    requested = {int(i) for i in _REFERENCED_TURN.findall(question) if len(i) <= 16}
    rows = [t for t in turns if t["status"] == "completed" and t["mode"] in ("Assisted", "Authorized")
            and t["answer"] and (t["id"] in requested or _DRAFT.search(t["question"]))]
    return {t["id"]: t for t in [*(r for r in rows if r["id"] in requested), *rows[-6:]]}


def for_destination(store, project, chat, row):
    """Reconstruct only this artifact. Old destination aliases never become portable IDs."""
    if any(store.memory(project, i)["private"] or store.current_version(project, i)["private"]
           for i in row["memory_ids"]):
        raise ValueError("This draft used private project memory and cannot be transferred in full.")
    source = json.loads(row["context"])
    banned = restrictions.literals(row["question"])
    saved = store.draft_restrictions(project, chat, row["id"])
    if saved:
        banned.update(saved)
    else:
        # Older projected packets may contain an irreversible mask instead of
        # the original directive. Ambiguous legacy restrictions stop the transfer.
        for doc in source.get("attachments", []):
            banned.update(restrictions.literals(doc["text"]))
    if row["public_answer"] is None:
        from .providers import LOCAL
        if row["route"] != LOCAL:
            raise ValueError("The earlier provider's copy of this draft is unavailable.")
        return row["answer"], [], banned
    issued = store.issued_aliases(project, chat, row["route"], row["id"])
    text = row["public_answer"]
    opaque = [(literal, "reference") for alias, literal in issued.items() if alias in text]
    return boundary.rehydrate(text, issued), opaque, banned

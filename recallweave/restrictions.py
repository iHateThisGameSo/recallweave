"""Recognize explicit sharing directives without relying on a model annotation."""
import re
import unicodedata

_PREFIX = (r"(?:never share|do not share|don't share|do not send|never disclose|"
           r"(?:n[aã]o|nunca|jamais) (?:envie|compartilhe|divulgue)|"
           r"keep (?:it |this )?private|confidential|confidencial|sigiloso|restrito|"
           r"mantenha (?:isso )?privado|entre n[oó]s|"
           r"local[- ]only|somente local|apenas local|"
           r"(?:s[oó]|somente|apenas) pode ficar neste dispositivo)")
_SUFFIX = (r"(?:(?:must |should )?never leave (?:this|the) (?:device|computer)|"
           r"(?:must |should )?(?:stay|remain) (?:on (?:this|the) device|local)|"
           r"n[aã]o (?:pode|deve) sair (?:deste|do) dispositivo)")
_LITERAL = r"""(?:"([^"]+)"|“([^”]+)”|'([^']+)'|([\w@.+-]+))"""
AFTER = re.compile(r"\b" + _PREFIX + r"\b\s*[:=]?\s*" + _LITERAL + r"\s*[,!.?:]*$", re.I)
BEFORE = re.compile(r"(?:^|:\s*)" + _LITERAL + r"\s+" + _SUFFIX + r"\s*[.!]*$", re.I)
MARKER = re.compile(r"\b(?:" + _PREFIX + "|" + _SUFFIX + r")\b", re.I)
UNCLEAR = {"it","this","that","anything","everything","them","isso","isto","aquilo","nada","tudo"}


def explicitly_private(text):
    normalized = "".join(ch for ch in unicodedata.normalize("NFKD", text.casefold())
                         if not unicodedata.combining(ch))
    return bool(MARKER.search(normalized))


def literals(text):
    result = set()
    for clause in re.split(r"(?<=[.!?])\s+|[;\n]+", text):
        markers = list(MARKER.finditer(clause))
        if not markers:
            if explicitly_private(clause):
                raise ValueError("Choose Offline or quote the restricted value.")
            continue
        match = AFTER.search(clause) or BEFORE.search(clause)
        if not match or len(markers) != 1:
            raise ValueError("This sharing restriction needs local handling. Choose Offline or quote the restricted value.")
        value = next(v for v in match.groups() if v is not None).rstrip(".")
        if not value or value.casefold() in UNCLEAR:
            raise ValueError("Choose Offline or name the restricted value explicitly.")
        result.add(value)
    return result

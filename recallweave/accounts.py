"""Keep nonsecret destination selectors in this desktop profile."""
import json
import os

from . import providers

SELECTORS = {
    "openai_project": "RECALLWEAVE_OPENAI_PROJECT",
    "broker": "RECALLWEAVE_OPENAI_PROFILE",
    "google_account": "RECALLWEAVE_VERTEX_ACCOUNT",
    "google_project": "RECALLWEAVE_VERTEX_PROJECT",
}


def validate(values):
    for key, pattern in (("openai_project", providers.OPENAI_PROJECT),
                         ("google_account", providers.ACCOUNT), ("google_project", providers.PROJECT)):
        if values.get(key) and not pattern.fullmatch(values[key]):
            raise ValueError("Check the project and account names. Enter selectors only.")
    if bool(values.get("google_account")) != bool(values.get("google_project")):
        raise ValueError("Enter both the Google account and its Vertex project.")
    if values.get("broker") not in ("", "llm-openai"):
        raise ValueError("Unknown OpenAI broker profile.")


def apply(values):
    validate(values)
    for key, name in SELECTORS.items():
        if values[key]:
            os.environ[name] = values[key]
        else:
            os.environ.pop(name, None)


def load(folder):
    try:
        saved = json.loads((folder / "accounts.json").read_text())
        if not isinstance(saved, dict):
            return
        values = {k: os.getenv(n, saved.get(k, "")) for k, n in SELECTORS.items()}
        if all(isinstance(v, str) for v in values.values()):
            apply(values)
    except (FileNotFoundError, ValueError):
        pass


def save(folder, values):
    validate(values)
    path = folder / "accounts.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(values))
    temp.replace(path)
    apply(values)

"""Keep nonsecret destination selectors in this desktop profile."""
import json
import os
import tempfile

from . import providers

SELECTORS = {
    "openai_project": "RECALLWEAVE_OPENAI_PROJECT",
    "broker": "RECALLWEAVE_OPENAI_PROFILE",
    "google_account": "RECALLWEAVE_VERTEX_ACCOUNT",
    "google_project": "RECALLWEAVE_VERTEX_PROJECT",
    "gemini": "RECALLWEAVE_GEMINI_PROFILE",
    "jev": "RECALLWEAVE_JEV_PROFILE",
    "ollama": "RECALLWEAVE_OLLAMA_PROFILE",
}


REFERENCES = {
    "broker": "llm-openai", "gemini": "express-gemini-api-key",
    "jev": "llm-jev-proxy", "ollama": "local-gemma",
}


def validate(values):
    if set(values) - set(SELECTORS) or not all(isinstance(v, str) for v in values.values()):
        raise ValueError("Only named account selectors can be saved.")
    for key, pattern in (("openai_project", providers.OPENAI_PROJECT),
                         ("google_account", providers.ACCOUNT), ("google_project", providers.PROJECT)):
        if values.get(key) and not pattern.fullmatch(values[key]):
            raise ValueError("Check the project and account names. Enter selectors only.")
    if bool(values.get("google_account")) != bool(values.get("google_project")):
        raise ValueError("Enter both the Google account and its Vertex project.")
    for key, reference in REFERENCES.items():
        if values.get(key, "") not in ("", reference):
            raise ValueError("Unknown connection reference.")


def apply(values):
    validate(values)
    for key, name in SELECTORS.items():
        if values.get(key):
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
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder, delete=False) as output:
        try:
            json.dump(values, output)
            output.flush()
            os.replace(output.name, path)
        except BaseException:
            os.unlink(output.name)
            raise
    apply(values)

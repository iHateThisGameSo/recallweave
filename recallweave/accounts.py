"""Keep nonsecret destination selectors in this desktop profile."""
import json
import os
import tempfile

from . import providers

SELECTORS = {
    "openai_project": "RECALLWEAVE_OPENAI_PROJECT",
    "broker": "RECALLWEAVE_OPENAI_PROFILE",
    "jev": "RECALLWEAVE_JEV_PROFILE",
    "ollama": "RECALLWEAVE_OLLAMA_PROFILE",
}


REFERENCES = {
    "broker": "llm-openai",
    "jev": "llm-jev-proxy", "ollama": "local-gemma",
}


def validate(values):
    if set(values) - set(SELECTORS) or not all(isinstance(v, str) for v in values.values()):
        raise ValueError("Only named account selectors can be saved.")
    if values.get("openai_project") and not providers.OPENAI_PROJECT.fullmatch(values["openai_project"]):
        raise ValueError("Enter a valid OpenAI project selector.")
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

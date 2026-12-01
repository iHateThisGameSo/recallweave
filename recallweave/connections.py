"""Settings references and opt-in connection checks with synthetic input only."""
import json
import os
from pathlib import Path
import subprocess
import uuid

from . import accounts, ollama, providers

SERVICES = {
    "openai": ("OpenAI", "broker", "cofre-llm", "Text replies through OpenAI Responses."),
    "jev": ("Jev", "jev", "cofre-llm", "Arbitrates between eligible Auto destinations using anonymous task and capability classes."),
    "ollama": ("Ollama", "ollama", "llm-local", "Discover installed Gemma models on this computer."),
}


def configure_existing_profile(folder):
    """Explicit one-profile setup while the caller owns the desktop profile lock."""
    path = folder / "accounts.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved = {key: value for key, value in saved.items() if key not in ("google_account", "google_project", "gemini")}
    accounts.validate(saved)
    accounts.save(folder, {**{k: "" for k in accounts.SELECTORS}, **accounts.REFERENCES, **saved})


def status():
    """Report selectors and local executable presence without I/O to any provider."""
    rows = []
    for identity, (name, key, helper, detail) in SERVICES.items():
        reference = accounts.REFERENCES[key]
        configured = os.getenv(accounts.SELECTORS[key]) == reference
        state = "Not configured"
        if identity == "ollama":
            state = "Ready to test"
        elif configured:
            if not os.access(Path.home() / "bin" / helper, os.X_OK):
                state = "Missing local helper"
            else:
                state = "Ready to test"
        rows.append(dict(id=identity, name=name, reference=reference, state=state, detail=detail))
    codex = next((r for r in providers.routes() if r.startswith(providers.CODEX_PREFIX)), None)
    if codex:
        rows.append(dict(id="codex", name="Codex · ChatGPT", reference=codex, state="Signed in",
                         detail="Uses the local Codex login and the account’s ChatGPT usage limits."))
    agy = next((r for r in providers.routes() if r.startswith(providers.AGY_PREFIX)), None)
    rows.append(dict(id="agy", name="Gemini · AGY OAuth", reference=agy or "", state="Login detected" if agy else "Unavailable",
                     detail="Uses the personal Antigravity login with Gemini Hydrogen at low effort."))
    return rows


def _command(argv, body="", *, timeout=8):
    env = providers._env()
    env["PATH"] += ":" + str(Path.home() / ".local/bin")
    # Keep the custody client's runtime and outbound proxy policy. Endpoint,
    # executable and credential-value overrides do not enter the subprocess.
    for key in ("XDG_RUNTIME_DIR", "JEV_DESLIGADO", "JEV_DESLIGADO_ARQUIVO",
                "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY",
                "https_proxy", "http_proxy", "all_proxy", "no_proxy",
                "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        if key in os.environ:
            env[key] = os.environ[key]
    try:
        proc = subprocess.run(argv, input=body.encode(), stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, cwd="/", env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Connection check unavailable or timed out. Confirm its status before retrying.") from None
    if proc.returncode or len(proc.stdout) > 128 * 1024:
        raise ValueError("The connection check did not confirm completion.")
    return proc.stdout.decode("utf-8")


def _check_broker(operation, body):
    # Each user-initiated check has its own receipt. Never replay on timeout.
    argv = [str(Path.home() / "bin" / "cofre-llm"), operation, "--id",
            "recallweave-check-" + uuid.uuid4().hex, "--consumer", "recallweave",
            "--front", "desktop", "--task", "synthetic-connection-check"]
    response = json.loads(_command(argv, json.dumps(body), timeout=75))
    if response.get("state") != "completed" or response.get("operation") != operation:
        raise ValueError("The custody broker did not confirm this request.")
    return response["result"]


def probe(identity):
    """Run a user-triggered check using an allowlisted reference, never project text."""
    if identity == "ollama":
        ollama.verify_local_model()
        return "Local model verified: " + ollama.model_name()
    if identity == "codex":
        from . import codex_session
        account = codex_session.identity()
        if not account or account != os.getenv(providers.CODEX_ACCOUNT):
            raise ValueError("The Codex login changed. Reopen RecallWeave to select the current account.")
        return "ChatGPT login verified."
    if identity == "agy":
        from . import agy_session
        account = agy_session.identity()
        if not account or account != os.getenv(providers.AGY_ACCOUNT):
            raise ValueError("No verified AGY personal OAuth connection. Check the native Antigravity login.")
        return "AGY personal OAuth session verified for " + providers.AGY_MODEL + "."
    if identity not in SERVICES:
        raise ValueError("Unknown connection.")
    _, key, _, _ = SERVICES[identity]
    reference = accounts.REFERENCES[key]
    if os.getenv(accounts.SELECTORS[key]) != reference:
        raise ValueError("Configure this reference before testing the connection.")
    try:
        if identity == "openai":
            result = _check_broker("responses", dict(model=providers.OPENAI_MODEL, store=False, stream=False,
                input="Return the single word HARBOR.", max_output_tokens=150))
            text = " ".join(item["text"] for item in result["content"] if item.get("type") == "output_text")
            if (result.get("provider_status") != "completed" or result.get("model_observed") != providers.OPENAI_MODEL
                    or text.strip().strip(".").upper() != "HARBOR"):
                raise ValueError("OpenAI did not confirm the synthetic text check.")
            return "Text check passed with " + providers.OPENAI_MODEL + "."
        result = _check_broker("jev", {
            "model": "jev-latest", "state": {"object": "A perfectly round circle."},
            "questions": {"shape": {"type": "choice", "instructions": "Classify the fictional outline.",
                "criteria": {"ROUND": "A curved outline with no corners, such as a circle.",
                             "ANGULAR": "Straight edges joined by corners, such as a triangle."}}}})
        answers = result["answers"]
        if not isinstance(answers, list) or len(answers) != 1:
            raise ValueError("Jev returned an unexpected classification receipt.")
        answer = answers[0]
        if (answer.get("type") != "choice" or answer.get("name") != "shape"
                or answer.get("choice") != "ROUND" or answer.get("confidence", 0) < 0.8):
            raise ValueError("Jev did not confirm the expected typed classification.")
        return "Typed decision check passed: ROUND."
    except (KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("The connection returned an unrecognized receipt.") from None

"""Read the packaged Gemma rules independently of the chat, cwd and attachments."""
from hashlib import sha256
from pathlib import Path


POLICY_FILE = Path(__file__).resolve().parent / "policy" / "AGENTS.md"


def load():
    try:
        data = POLICY_FILE.read_bytes()
        if not data.strip() or len(data) > 8192:
            raise ValueError
        return data.decode("utf-8"), sha256(data).hexdigest()
    except (ValueError, OSError) as exc:
        raise ValueError("The installed Gemma policy is unavailable. No message was sent.") from exc

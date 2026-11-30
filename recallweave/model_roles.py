"""Project-specific roles for the models offered by a connected destination."""
from . import boundary, providers


OPENAI_USE = "Prefer this destination for drafting and revising memos, letters, technical writing and technical plans."
GOOGLE_USE = "Prefer this destination for comparing supplied sources, checking evidence and verifying factual claims."


def defaults(route):
    """Return a fresh role selection for a currently configured remote route."""
    models = providers.model_options(route)["models"][1:]
    if not models:
        raise ValueError("Model roles require a connected destination.")
    champion = next((name for name in ("gpt-6.2-sol", "gemini-4-argon") if name in models), models[0])
    return {"champion": champion, "contenders": [name for name in models if name != champion],
            "use_for": OPENAI_USE if route.startswith(("OpenAI · ", providers.CODEX_PREFIX)) else GOOGLE_USE}


def resolve(route, overrides):
    """Validate the selected route's entry in the project's map of overrides."""
    roles = defaults(route)
    if not isinstance(overrides, dict):
        raise ValueError("The project model settings must be a destination map.")
    if route not in overrides:
        return roles
    entry = overrides[route]
    required = {"champion", "contenders"}
    if not isinstance(entry, dict) or not required <= entry.keys() <= (required | {"use_for"}):
        raise ValueError("Choose a champion and its enabled contenders for this destination.")
    available = [roles["champion"], *roles["contenders"]]
    champion, contenders = entry["champion"], entry["contenders"]
    if champion not in available:
        raise ValueError("The selected champion is unavailable for this destination.")
    if (not isinstance(contenders, list) or any(name not in available for name in contenders)
            or champion in contenders or len(set(contenders)) != len(contenders)):
        raise ValueError("Choose distinct supported contenders, excluding the champion.")
    use_for = entry.get("use_for", roles["use_for"])
    if not isinstance(use_for, str) or len(use_for) > 300:
        raise ValueError("Describe when to use this destination in 300 characters or fewer.")
    boundary.ensure_persistable(use_for)
    return {"champion": champion, "contenders": list(contenders), "use_for": use_for}

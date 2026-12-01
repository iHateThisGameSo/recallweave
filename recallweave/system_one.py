"""Ask the custody broker for a typed choice using only closed, anonymous categories."""
import hashlib
import json
import os
from pathlib import Path

from . import accounts, connections


TASK_CLASSES = ("draft_memo", "technical_plan", "compare_sources", "verify_claims", "general")
CAPABILITIES = ("technical_writing", "source_analysis", "general")
CANDIDATE_IDS = tuple(f"c{i}" for i in range(1, 9))
DESCRIPTIONS = {
    "technical_writing": "Drafts and revises memos and technical plans.",
    "source_analysis": "Compares supplied sources and checks evidence for claims.",
    "general": "Handles general requests without a specialized preference.",
}
MODEL = "jev-latest"
OBSERVED_MODEL = "jev-1.14.0"
MIN_CONFIDENCE = 0.80
ATTRIBUTION = {"consumer": "recallweave", "front": "desktop", "task": "system-one"}


def _probability(value):
    return type(value) in (int, float) and 0 <= value <= 1


def _chosen(receipt, digest, candidates):
    invalid = "Jev returned an unrecognized decision receipt."
    if (not isinstance(receipt, dict) or receipt.get("state") != "completed"
            or receipt.get("operation") != "jev" or receipt.get("provider") != "typesafe"
            or receipt.get("id") != digest or receipt.get("request_sha256") != digest
            or receipt.get("model_requested") != MODEL or receipt.get("attribution") != ATTRIBUTION):
        raise ValueError(invalid)
    result = receipt.get("result")
    if not isinstance(result, dict) or result.get("model_observed") != OBSERVED_MODEL:
        raise ValueError("Jev did not confirm the qualified routing model.")
    answers = result.get("answers")
    if not isinstance(answers, list) or len(answers) != 1:
        raise ValueError(invalid)
    answer = answers[0]
    if not isinstance(answer, dict) or answer.get("name") != "route":
        raise ValueError(invalid)
    if answer.get("type") == "refusal":
        raise ValueError("Jev declined the routing request.")
    if answer.get("type") != "choice":
        raise ValueError(invalid)
    chosen, confidence, odds = answer.get("choice"), answer.get("confidence"), answer.get("probabilities")
    if (type(chosen) is not str or chosen not in candidates or not _probability(confidence)
            or not isinstance(odds, dict) or odds.keys() != candidates.keys()
            or not all(_probability(p) for p in odds.values()) or abs(sum(odds.values()) - 1) > 0.05):
        raise ValueError(invalid)
    # Identical capability labels give the advisor no basis for choosing a particular destination.
    if (confidence < MIN_CONFIDENCE or odds[chosen] < MIN_CONFIDENCE
            or list(candidates.values()).count(candidates[chosen]) != 1):
        return None
    return chosen


def select(task_class, candidates):
    """Return one eligible anonymous ID or abstain. Invalid inputs never reach the broker."""
    if type(task_class) is not str or task_class not in TASK_CLASSES or type(candidates) is not dict:
        raise ValueError("System One requires a supported task category and a candidate map.")
    if (len(candidates) > len(CANDIDATE_IDS) or any(type(k) is not str or k not in CANDIDATE_IDS
            or type(v) is not str or v not in CAPABILITIES for k, v in candidates.items())):
        raise ValueError("System One accepts only opaque candidate IDs and supported capabilities.")
    if len(candidates) < 2:
        return next(iter(candidates), None)
    if (len(set(candidates.values())) == 1
            or (task_class == "general" and "general" not in candidates.values())):
        return None
    if os.getenv(accounts.SELECTORS["jev"]) != accounts.REFERENCES["jev"]:
        raise ValueError("The Jev routing reference is not enabled.")
    # The broker can return a previously completed receipt before entering its
    # transport. Respect the same operator switches before consulting that cache.
    flag = Path.home() / ".local/share/modelos-locais/jev/DESLIGADO"
    override = os.getenv("JEV_DESLIGADO_ARQUIVO")
    if os.getenv("JEV_DESLIGADO", "").strip() not in ("", "0") or flag.exists() or (override and Path(override).exists()):
        raise ValueError("Jev routing is switched off.")
    body = {"model": MODEL, "state": {"task_class": task_class, "candidates": dict(candidates)},
            "questions": {"route": {"type": "choice",
                "instructions": "Select the candidate whose capability best fits the task category. "
                                "Base the choice only on the supplied categories.",
                "criteria": {key: DESCRIPTIONS[cap] for key, cap in candidates.items()}}}}
    # Match the broker's canonical request identity. Repeated or interrupted requests
    # for the same anonymous classification reuse the custody receipt.
    intent = json.dumps({"operation": "jev", "body": body}, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(intent.encode()).hexdigest()
    argv = [str(Path.home() / "bin" / "cofre-llm"), "jev", "--id", digest,
            "--consumer", ATTRIBUTION["consumer"], "--front", ATTRIBUTION["front"], "--task", ATTRIBUTION["task"]]
    try:
        receipt = json.loads(connections._command(argv, json.dumps(body), timeout=65))
    except (OSError, ValueError, RecursionError):
        raise ValueError("Jev routing did not confirm completion. No retry was made.") from None
    return _chosen(receipt, digest, candidates)

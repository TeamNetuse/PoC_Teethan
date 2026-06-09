import json
from dataclasses import asdict

from src.patterns.detectors import (
    PatternHit,
    detect_antero_posterior_asymmetry,
    detect_inhibition,
    detect_lateral_asymmetry,
    detect_overload,
    detect_torsional_behavior,
)
from src.patterns.registry import (
    DETECTORS,
    detect_all,
    register,
)


def serialize_hits_for_llm(hits: list[PatternHit]) -> str:
    """JSON payload of detected hits for the UC2 LLM prompt.

    Excludes `severity`: the marked/borderline split is a provisional
    internal heuristic (its cut-offs are ours, not customer-confirmed), so
    it must not shape the LLM narrative or confidence. The deterministic
    detector still computes severity for the API/UI — it is simply not sent
    to the model.
    """
    return json.dumps(
        [{k: v for k, v in asdict(h).items() if k != "severity"} for h in hits],
        indent=2,
    )


__all__ = [
    "PatternHit",
    "serialize_hits_for_llm",
    "detect_lateral_asymmetry",
    "detect_antero_posterior_asymmetry",
    "detect_overload",
    "detect_inhibition",
    "detect_torsional_behavior",
    "DETECTORS",
    "detect_all",
    "register",
]

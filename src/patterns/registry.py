"""Pattern detector registry — proof of extensibility for UC2.

Adding a new pattern is a two-step change:

    # 1. Write the detector in src/patterns/detectors.py
    def detect_my_pattern(indexes, quality) -> Optional[PatternHit]: ...

    # 2. Append it to DETECTORS below.
    DETECTORS.append(detect_my_pattern)

The detector list is mutable so tests can also register stub detectors at
runtime (see tests/test_patterns.py::test_registry_is_extensible).
"""

from typing import Callable, Optional

from src.patterns.detectors import (
    PatternHit,
    detect_antero_posterior_asymmetry,
    detect_inhibition,
    detect_lateral_asymmetry,
    detect_overload,
    detect_torsional_behavior,
)
from src.schemas import ExamInput, Indexes, Quality

Detector = Callable[[Indexes, Quality], Optional[PatternHit]]


DETECTORS: list[Detector] = [
    detect_lateral_asymmetry,
    detect_antero_posterior_asymmetry,
    detect_overload,
    detect_inhibition,
    detect_torsional_behavior,
]


def register(detector: Detector) -> None:
    if detector not in DETECTORS:
        DETECTORS.append(detector)


def detect_all(exam: ExamInput) -> list[PatternHit]:
    """Run every registered detector. Returns an empty list when signal
    quality is poor (Case 5 / artefact) — the LLM call is then skipped and
    the API surfaces a signal_quality_note instead."""
    if exam.quality.noise_level == "high" or exam.quality.signal_drop:
        return []
    hits: list[PatternHit] = []
    for detector in DETECTORS:
        hit = detector(exam.indexes, exam.quality)
        if hit is not None:
            hits.append(hit)
    return hits


def signal_quality_blocks_detection(exam: ExamInput) -> Optional[str]:
    """Return a non-empty reason string when detection must be skipped."""
    if exam.quality.signal_drop:
        return (
            "Signal drop detected during acquisition. Patterns cannot be "
            "reliably detected; the exam should be repeated."
        )
    if exam.quality.noise_level == "high":
        return (
            "High acquisition noise. Patterns cannot be reliably detected; "
            "the exam should be repeated."
        )
    return None

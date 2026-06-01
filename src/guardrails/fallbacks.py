"""Safe-text fallbacks used when LLM output cannot be sanitized.

These strings replace the offending field on the FINAL response after
regenerate has been attempted and still failed. They are intentionally
generic and clinician-facing — the goal is to keep the response
MDR-compliant while telling the caller that the interpretation could
not be generated for this case.
"""

SAFE_CLINICAL = (
    "Automated interpretation is unavailable for this exam. "
    "Clinician review of the indexes is recommended."
)
SAFE_PATIENT = (
    "Please discuss this exam with your clinician."
)
SAFE_CHECKS = (
    "May review the exam with the clinician."
)
SAFE_QUALITY = (
    "Signal quality could not be assessed automatically."
)
SAFE_PATTERN_NOTE = (
    "Detailed explanation unavailable for this pattern. "
    "Clinician review of the involved indexes is recommended."
)
SAFE_PATTERN_CHECKS = (
    "May review the involved indexes with the clinician."
)


_FIELD_FALLBACKS: dict[str, str] = {
    "clinical_explanation": SAFE_CLINICAL,
    "patient_explanation": SAFE_PATIENT,
    "suggested_checks": SAFE_CHECKS,
    "data_quality_feedback": SAFE_QUALITY,
    "summary": "",  # drop the optional summary entirely
}


def safe_for_field(field: str) -> str:
    """Return the fallback text for a top-level field. For UC2 per-pattern
    slots, callers use SAFE_PATTERN_* directly because the field path is
    indexed (e.g. detected_patterns[0].clinical_note)."""
    return _FIELD_FALLBACKS.get(field, SAFE_CLINICAL)

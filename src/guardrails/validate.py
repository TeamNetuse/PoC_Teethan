"""Layer 1 — deterministic regex/length post-validator.

Runs in ~5 ms on a typical response. Returns a flat list[Violation]
that the policy module then groups by severity to decide regenerate
vs sanitize vs fallback.
"""

import re
from dataclasses import dataclass
from typing import Literal, Optional

from src.guardrails.rules import (
    CRITICAL_CATEGORIES,
    FORBIDDEN_PATTERNS,
    PATIENT_JARGON,
    SENTENCE_LIMITS,
)
from src.schemas import InterpretationOutput, PatternDetectionOutput

Severity = Literal["critical", "soft"]
DetectorName = Literal["regex", "length", "judge"]


@dataclass(frozen=True)
class Violation:
    category: str           # diagnostic / prescriptive / causal / over_confident / jargon / length
    severity: Severity      # critical (block) | soft (log + sanitize)
    field: str              # e.g. "clinical_explanation", "detected_patterns[0].clinical_note"
    quote: str              # the offending substring (or sentence count for length)
    detector: DetectorName  # which layer produced this


def split_sentences(text: str) -> list[str]:
    """Same heuristic as eval/metrics.py — split on .!? followed by whitespace."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in parts if p]


def _find_matches(text: str, patterns: list[str]) -> list[str]:
    hits: list[str] = []
    for pat in patterns:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            hits.append(m.group(0))
    return hits


def _severity_for(category: str) -> Severity:
    return "critical" if category in CRITICAL_CATEGORIES else "soft"


def scan_text(
    text: str,
    field: str,
    *,
    role: Literal["clinical", "patient"] = "clinical",
    length_key: Optional[str] = None,
) -> list[Violation]:
    """Scan a single string against forbidden-phrase regex banks.

    role="patient" additionally scans PATIENT_JARGON (jargon only matters
    in patient-facing fields). length_key, if given, also enforces the
    sentence-count limit declared in SENTENCE_LIMITS.
    """
    violations: list[Violation] = []

    for category, pats in FORBIDDEN_PATTERNS.items():
        for hit in _find_matches(text, pats):
            violations.append(
                Violation(
                    category=category,
                    severity=_severity_for(category),
                    field=field,
                    quote=hit,
                    detector="regex",
                )
            )

    if role == "patient":
        for hit in _find_matches(text, PATIENT_JARGON):
            violations.append(
                Violation(
                    category="jargon",
                    severity="soft",
                    field=field,
                    quote=hit,
                    detector="regex",
                )
            )

    if length_key is not None and length_key in SENTENCE_LIMITS:
        lo, hi = SENTENCE_LIMITS[length_key]
        n = len(split_sentences(text))
        if not lo <= n <= hi:
            violations.append(
                Violation(
                    category="length",
                    severity="soft",
                    field=field,
                    quote=f"{n} sentences (allowed {lo}-{hi})",
                    detector="length",
                )
            )

    return violations


def scan_interpretation(out: InterpretationOutput) -> list[Violation]:
    """Validate UC1/UC3 /interpret output across all four text fields."""
    violations: list[Violation] = []
    violations += scan_text(
        out.clinical_explanation,
        "clinical_explanation",
        role="clinical",
        length_key="clinical_explanation",
    )
    violations += scan_text(
        out.patient_explanation,
        "patient_explanation",
        role="patient",
        length_key="patient_explanation",
    )
    violations += scan_text(
        out.suggested_checks,
        "suggested_checks",
        role="clinical",
        length_key="suggested_checks",
    )
    violations += scan_text(
        out.data_quality_feedback,
        "data_quality_feedback",
        role="clinical",
        length_key="data_quality_feedback",
    )
    return violations


def scan_pattern_detection(out: PatternDetectionOutput) -> list[Violation]:
    """Validate UC2 /detect_patterns output: each pattern's clinical_note
    and attention_points, plus the optional summary. The deterministic
    fields (name/side/severity/rationale) are NOT scanned — they come
    from Python code, not LLM, and contain index numbers and threshold
    references that would otherwise false-positive on length checks."""
    violations: list[Violation] = []

    for i, p in enumerate(out.detected_patterns):
        violations += scan_text(
            p.clinical_note,
            f"detected_patterns[{i}].clinical_note",
            role="clinical",
            length_key="pattern.clinical_note",
        )
        violations += scan_text(
            p.attention_points,
            f"detected_patterns[{i}].attention_points",
            role="clinical",
            length_key="pattern.attention_points",
        )

    if out.summary:
        violations += scan_text(
            out.summary,
            "summary",
            role="clinical",
            length_key="summary",
        )

    return violations

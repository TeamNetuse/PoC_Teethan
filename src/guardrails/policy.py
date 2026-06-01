"""Policy layer — what to do when violations are found.

Two type-specific entry points (one per endpoint output type). Both
follow the same shape:

    1. Collect critical vs soft violations.
    2. If ANY critical → run regenerate_fn once → re-validate.
    3. If still critical after regenerate → apply per-field fallback.
    4. If only soft → keep the output as-is and log them.

The caller (src/api.py) is responsible for running Layer 1 (regex) and
Layer 2 (judge) before invoking the policy, and for wiring the
regenerate_fn to the LLM module. The policy itself does no LLM calls
beyond what regenerate_fn does on its behalf.
"""

from dataclasses import dataclass, field
from typing import Callable, Optional

from src.guardrails.fallbacks import (
    SAFE_PATTERN_CHECKS,
    SAFE_PATTERN_NOTE,
    safe_for_field,
)
from src.guardrails.validate import (
    Violation,
    scan_interpretation,
    scan_pattern_detection,
)
from src.schemas import (
    DetectedPattern,
    InterpretationOutput,
    PatternDetectionOutput,
)

RegenerateInterpretationFn = Callable[[list[Violation]], InterpretationOutput]
RegeneratePatternFn = Callable[[list[Violation]], PatternDetectionOutput]


@dataclass
class PolicyLog:
    """Audit trail for one guardrail pass. Goes into log_event."""
    initial_violation_count: int = 0
    initial_critical_count: int = 0
    initial_categories: list[str] = field(default_factory=list)
    regenerated: bool = False
    final_violation_count: int = 0
    final_critical_count: int = 0
    fallback_used: bool = False
    fallback_fields: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "initial_violation_count": self.initial_violation_count,
            "initial_critical_count": self.initial_critical_count,
            "initial_categories": self.initial_categories,
            "regenerated": self.regenerated,
            "final_violation_count": self.final_violation_count,
            "final_critical_count": self.final_critical_count,
            "fallback_used": self.fallback_used,
            "fallback_fields": self.fallback_fields,
        }


def _critical(violations: list[Violation]) -> list[Violation]:
    return [v for v in violations if v.severity == "critical"]


def _categories(violations: list[Violation]) -> list[str]:
    return sorted({v.category for v in violations})


# ---------------------------------------------------------------------------
# UC1 / UC3 — InterpretationOutput
# ---------------------------------------------------------------------------


def _apply_interpretation_fallback(
    output: InterpretationOutput, criticals: list[Violation]
) -> tuple[InterpretationOutput, list[str]]:
    """Replace each field that has a critical violation with its safe text.
    Fields without critical violations are kept untouched."""
    bad_fields = {v.field for v in criticals}
    patched: dict = output.model_dump()
    fallbacked: list[str] = []
    for f in bad_fields:
        if f in patched and isinstance(patched[f], str):
            patched[f] = safe_for_field(f)
            fallbacked.append(f)
    return InterpretationOutput.model_validate(patched), fallbacked


def apply_interpretation_policy(
    output: InterpretationOutput,
    initial_violations: list[Violation],
    *,
    regenerate_fn: RegenerateInterpretationFn,
    rescan_fn: Optional[Callable[[InterpretationOutput], list[Violation]]] = None,
) -> tuple[InterpretationOutput, PolicyLog]:
    """rescan_fn defaults to Layer 1 only (cheap). The caller can pass
    a wider rescan that includes the judge if it wants extra paranoia."""
    if rescan_fn is None:
        rescan_fn = scan_interpretation

    log = PolicyLog(
        initial_violation_count=len(initial_violations),
        initial_critical_count=len(_critical(initial_violations)),
        initial_categories=_categories(initial_violations),
    )

    criticals = _critical(initial_violations)
    if not criticals:
        log.final_violation_count = len(initial_violations)
        log.final_critical_count = 0
        return output, log

    # Critical violations present — try regenerating once.
    try:
        regenerated = regenerate_fn(criticals)
        log.regenerated = True
    except Exception:
        # Regenerate failed (LLM error etc.) — fall straight through to fallback.
        regenerated = output

    new_violations = rescan_fn(regenerated)
    new_criticals = _critical(new_violations)

    if not new_criticals:
        log.final_violation_count = len(new_violations)
        log.final_critical_count = 0
        return regenerated, log

    # Regenerate still produced critical violations — fall back per field.
    final, fallbacked = _apply_interpretation_fallback(regenerated, new_criticals)
    log.fallback_used = True
    log.fallback_fields = sorted(fallbacked)
    log.final_violation_count = len(rescan_fn(final))
    log.final_critical_count = 0  # by construction
    return final, log


# ---------------------------------------------------------------------------
# UC2 — PatternDetectionOutput
# ---------------------------------------------------------------------------


def _apply_pattern_fallback(
    output: PatternDetectionOutput, criticals: list[Violation]
) -> tuple[PatternDetectionOutput, list[str]]:
    """For UC2 we need to patch indexed slots like
    'detected_patterns[0].clinical_note'. Drop summary entirely if it had
    a critical violation."""
    fallbacked: list[str] = []

    # Index criticals by (pattern_index, slot)
    per_pattern: dict[int, set[str]] = {}
    summary_dirty = False
    for v in criticals:
        if v.field.startswith("detected_patterns["):
            # "detected_patterns[N].clinical_note"
            try:
                idx_part, slot = v.field.split(".", 1)
                i = int(idx_part[len("detected_patterns["):-1])
            except ValueError:
                continue
            per_pattern.setdefault(i, set()).add(slot)
        elif v.field == "summary":
            summary_dirty = True

    new_patterns: list[DetectedPattern] = []
    for i, p in enumerate(output.detected_patterns):
        bad_slots = per_pattern.get(i, set())
        if not bad_slots:
            new_patterns.append(p)
            continue
        patched = p.model_dump()
        if "clinical_note" in bad_slots:
            patched["clinical_note"] = SAFE_PATTERN_NOTE
            fallbacked.append(f"detected_patterns[{i}].clinical_note")
        if "attention_points" in bad_slots:
            patched["attention_points"] = SAFE_PATTERN_CHECKS
            fallbacked.append(f"detected_patterns[{i}].attention_points")
        new_patterns.append(DetectedPattern.model_validate(patched))

    new_summary = output.summary
    if summary_dirty:
        new_summary = None
        fallbacked.append("summary")

    return (
        PatternDetectionOutput(
            detected_patterns=new_patterns,
            summary=new_summary,
            signal_quality_note=output.signal_quality_note,
            confidence_score=output.confidence_score,
        ),
        fallbacked,
    )


def apply_pattern_detection_policy(
    output: PatternDetectionOutput,
    initial_violations: list[Violation],
    *,
    regenerate_fn: RegeneratePatternFn,
    rescan_fn: Optional[Callable[[PatternDetectionOutput], list[Violation]]] = None,
) -> tuple[PatternDetectionOutput, PolicyLog]:
    if rescan_fn is None:
        rescan_fn = scan_pattern_detection

    log = PolicyLog(
        initial_violation_count=len(initial_violations),
        initial_critical_count=len(_critical(initial_violations)),
        initial_categories=_categories(initial_violations),
    )

    criticals = _critical(initial_violations)
    if not criticals:
        log.final_violation_count = len(initial_violations)
        log.final_critical_count = 0
        return output, log

    try:
        regenerated = regenerate_fn(criticals)
        log.regenerated = True
    except Exception:
        regenerated = output

    new_violations = rescan_fn(regenerated)
    new_criticals = _critical(new_violations)

    if not new_criticals:
        log.final_violation_count = len(new_violations)
        log.final_critical_count = 0
        return regenerated, log

    final, fallbacked = _apply_pattern_fallback(regenerated, new_criticals)
    log.fallback_used = True
    log.fallback_fields = sorted(fallbacked)
    log.final_violation_count = len(rescan_fn(final))
    log.final_critical_count = 0
    return final, log

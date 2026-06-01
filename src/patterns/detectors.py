"""UC2 — Pattern Intelligence & Early Pattern Detection.

Annex A / Q&A 080525 patterns covered: lateral asymmetry, antero-posterior
asymmetry, overload, inhibition, torsional behavior. Each detector is a
pure function over (Indexes, Quality) and returns Optional[PatternHit].
Adding a new pattern is one new function + one append in registry.py.

Detection thresholds come from Elinext_Q_A_080525.md (the customer-confirmed
ranges). Detectors only mark deterministic facts; the LLM (called separately
in src/llm/*) phrases the contextual, non-prescriptive explanation.
"""

from dataclasses import dataclass, field
from typing import Literal, Optional

from src.schemas import Indexes, Quality

Side = Literal["left", "right", "mixed", "anterior", "posterior"]
Severity = Literal["borderline", "marked"]


# Normal ranges (customer-confirmed in Q&A 080525). Sourced once here so the
# detector logic and the rationale strings stay consistent.
NORMAL_MUSCLE_LOW = 83.0
NORMAL_MUSCLE_HIGH = 117.0
NORMAL_MUSCLE_RATIO_LOW = 0.85
NORMAL_MUSCLE_RATIO_HIGH = 1.15
NORMAL_TORSION_ABS = 10.0
NORMAL_BARYCENTER_ABS = 10.0


@dataclass(frozen=True)
class PatternHit:
    name: str
    label: str
    side: Optional[Side]
    severity: Severity
    involved_indexes: list[str] = field(default_factory=list)
    rationale: str = ""


def _muscle_side(value: float) -> Optional[Side]:
    if value < NORMAL_MUSCLE_LOW:
        return "left"
    if value > NORMAL_MUSCLE_HIGH:
        return "right"
    return None


def _muscle_severity(value: float) -> Severity:
    """Distance from the nearest normal bound. Tuned against canonical cases:
    Case 4A (87.48) ~ 4 from normal → borderline; Case 2 (61.4) ~ 22 from normal → marked."""
    deviation = max(0.0, NORMAL_MUSCLE_LOW - value, value - NORMAL_MUSCLE_HIGH)
    return "marked" if deviation > 15.0 else "borderline"


def detect_lateral_asymmetry(
    indexes: Indexes, quality: Quality
) -> Optional[PatternHit]:
    """CASE 2 — Lateral Asymmetry.

    Rules (Q&A § Q2):
      - Masseter only out of normal range AND temporal in range → masseter lateral asym.
      - Temporal only out AND masseter in range → temporal lateral asym.
      - Both out on the same side → masseter & temporal lateral asym.
    A 'crossbite' (M and T out on different sides) is also reported as
    lateral asymmetry with side='mixed' so the LLM can describe it.
    """
    m_side = _muscle_side(indexes.masseter_activity)
    t_side = _muscle_side(indexes.temporal_activity)

    if m_side is None and t_side is None:
        return None

    involved: list[str] = []
    rationale_parts: list[str] = []
    severities: list[Severity] = []

    if m_side is not None:
        involved.append("masseter_activity")
        severities.append(_muscle_severity(indexes.masseter_activity))
        rationale_parts.append(
            f"masseter_activity={indexes.masseter_activity:g} "
            f"{'below' if m_side == 'left' else 'above'} "
            f"{NORMAL_MUSCLE_LOW if m_side == 'left' else NORMAL_MUSCLE_HIGH:g} "
            f"({m_side}-side prevalence)"
        )
    if t_side is not None:
        involved.append("temporal_activity")
        severities.append(_muscle_severity(indexes.temporal_activity))
        rationale_parts.append(
            f"temporal_activity={indexes.temporal_activity:g} "
            f"{'below' if t_side == 'left' else 'above'} "
            f"{NORMAL_MUSCLE_LOW if t_side == 'left' else NORMAL_MUSCLE_HIGH:g} "
            f"({t_side}-side prevalence)"
        )

    if m_side and t_side and m_side != t_side:
        side: Side = "mixed"
        rationale_parts.append(
            "muscle pairs show divergent prevalence (crossbite-like distribution)"
        )
    else:
        side = m_side or t_side  # type: ignore[assignment]

    severity: Severity = "marked" if "marked" in severities else "borderline"

    return PatternHit(
        name="lateral_asymmetry",
        label="Lateral Asymmetry",
        side=side,
        severity=severity,
        involved_indexes=involved,
        rationale="; ".join(rationale_parts) + ".",
    )


def detect_overload(indexes: Indexes, quality: Quality) -> Optional[PatternHit]:
    """CASE 4 — Overload pattern.

    Rule (Q&A § Q2): muscle_ratio > 1.15 → increased muscular contraction.
    Inhibition (muscle_ratio < 0.85) is its own detector — see
    detect_inhibition below.
    """
    ratio = indexes.muscle_ratio
    if ratio <= NORMAL_MUSCLE_RATIO_HIGH:
        return None

    severity: Severity = "marked" if ratio > 1.5 else "borderline"
    return PatternHit(
        name="overload",
        label="Overload",
        side=None,
        severity=severity,
        involved_indexes=["muscle_ratio"],
        rationale=(
            f"muscle_ratio={ratio:g} above {NORMAL_MUSCLE_RATIO_HIGH:g} "
            f"(overall muscle activation elevated)."
        ),
    )


def detect_inhibition(indexes: Indexes, quality: Quality) -> Optional[PatternHit]:
    """CASE 4B — Inhibition pattern.

    Rule (Q&A § Q2): muscle_ratio < 0.85 → decreased muscular contraction.
    Severity threshold mirrors detect_overload (deviation > 0.35 from the
    nearest normal bound = marked): muscle_ratio < 0.5 → marked.
    """
    ratio = indexes.muscle_ratio
    if ratio >= NORMAL_MUSCLE_RATIO_LOW:
        return None

    severity: Severity = "marked" if ratio < 0.5 else "borderline"
    return PatternHit(
        name="inhibition",
        label="Inhibition",
        side=None,
        severity=severity,
        involved_indexes=["muscle_ratio"],
        rationale=(
            f"muscle_ratio={ratio:g} below {NORMAL_MUSCLE_RATIO_LOW:g} "
            f"(overall muscle activation reduced)."
        ),
    )


def detect_torsional_behavior(
    indexes: Indexes, quality: Quality
) -> Optional[PatternHit]:
    """CASE 3 — Torsional Behavior.

    Rule (Q&A § Q2):
      - torsion_index > 10 → right-sided torsional behavior.
      - torsion_index < -10 → left-sided torsional behavior.
    """
    torsion = indexes.torsion_index
    if -NORMAL_TORSION_ABS <= torsion <= NORMAL_TORSION_ABS:
        return None

    side: Side = "right" if torsion > 0 else "left"
    severity: Severity = "marked" if abs(torsion) > 20.0 else "borderline"
    return PatternHit(
        name="torsional_behavior",
        label="Torsional Behavior",
        side=side,
        severity=severity,
        involved_indexes=["torsion_index"],
        rationale=(
            f"torsion_index={torsion:g} outside [{-NORMAL_TORSION_ABS:g}, "
            f"{NORMAL_TORSION_ABS:g}] ({side}-sided rotational pattern)."
        ),
    )


def detect_antero_posterior_asymmetry(
    indexes: Indexes, quality: Quality
) -> Optional[PatternHit]:
    """CASE 2.1 — Antero-posterior Asymmetry.

    Rule (Q&A § Q2):
      - barycenter_shift < -10 → anterior shift.
      - barycenter_shift > 10  → posterior shift.
    Severity: deviation from the nearest normal bound > 15 → marked.
    Tuned against canonical cases: Case 2.1 (-15.52, deviation 5.52) → borderline;
    Case 2.1A (32.72, deviation 22.72) → marked.
    """
    shift = indexes.barycenter_shift
    if -NORMAL_BARYCENTER_ABS <= shift <= NORMAL_BARYCENTER_ABS:
        return None

    side: Side = "posterior" if shift > 0 else "anterior"
    deviation = abs(shift) - NORMAL_BARYCENTER_ABS
    severity: Severity = "marked" if deviation > 15.0 else "borderline"
    return PatternHit(
        name="antero_posterior_asymmetry",
        label="Antero-posterior Asymmetry",
        side=side,
        severity=severity,
        involved_indexes=["barycenter_shift"],
        rationale=(
            f"barycenter_shift={shift:g} outside [{-NORMAL_BARYCENTER_ABS:g}, "
            f"{NORMAL_BARYCENTER_ABS:g}] ({side} shift)."
        ),
    )

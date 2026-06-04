from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

PatternName = Literal[
    "lateral_asymmetry",
    "antero_posterior_asymmetry",
    "overload",
    "inhibition",
    "torsional_behavior",
]
PatternSide = Literal["left", "right", "mixed", "anterior", "posterior"]
PatternSeverity = Literal["borderline", "marked"]


class Indexes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    masseter_activity: float
    temporal_activity: float
    muscle_ratio: float
    torsion_index: float
    symmetry_index: float
    barycenter_shift: float


class Quality(BaseModel):
    model_config = ConfigDict(extra="forbid")

    noise_level: Literal["low", "medium", "high"]
    signal_drop: bool


class Metadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exam_date: datetime
    device: Literal["TEETHAN_XT", "TEETHAN_4P"]


class ExamInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: str
    exam_id: str
    indexes: Indexes
    quality: Quality
    metadata: Metadata


class InterpretationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clinical_explanation: str = Field(
        description="Clinical interpretation, 3-4 sentences (up to 6 when several patterns co-occur and are chained). Pattern-based, non-diagnostic, evidence-aligned language."
    )
    patient_explanation: str = Field(
        description="Patient-facing summary, 2-3 sentences. Plain English, neutral and reassuring tone, no medical jargon."
    )
    suggested_checks: str = Field(
        description="Optional follow-up areas a clinician may verify, 2-3 short items. Non-prescriptive."
    )
    data_quality_feedback: str = Field(
        description="Signal quality assessment. If quality is poor, instruct that the exam should be repeated."
    )
    confidence_score: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Optional self-assessed confidence in the interpretation, 0.0 to 1.0.",
    )


# ---------------------------------------------------------------------------
# UC2 — Pattern Intelligence
# ---------------------------------------------------------------------------


class PatternLLMNote(BaseModel):
    """Structured slot the LLM fills for each pattern that the deterministic
    detector has already flagged. Joined with the detector facts to produce
    a DetectedPattern in the API response."""

    model_config = ConfigDict(extra="forbid")

    name: PatternName = Field(
        description="Echo back the canonical pattern name from the hint."
    )
    clinical_note: str = Field(
        description=(
            "1-3 sentences. Contextual, non-prescriptive interpretation of the "
            "pattern in relation to the involved indexes. Evidence-aligned "
            "language ('this suggests…', 'often seen when…'). No diagnosis, no "
            "treatment, no causal claims."
        )
    )
    attention_points: str = Field(
        description=(
            "1-2 short bullets separated by '. '. Areas a clinician MAY want "
            "to examine more closely. Non-prescriptive ('may verify…', "
            "'could compare with…')."
        )
    )


class PatternLLMResponse(BaseModel):
    """Raw shape the LLM returns for UC2; merged with detector output before
    being sent to the API consumer."""

    model_config = ConfigDict(extra="forbid")

    notes: list[PatternLLMNote]
    summary: Optional[str] = Field(
        default=None,
        description=(
            "1-2 sentences synthesising the picture when more than one pattern "
            "fires. Empty/null when only a single pattern is present."
        ),
    )
    confidence_score: Optional[float] = Field(
        default=None, ge=0.0, le=1.0
    )


class DetectedPattern(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PatternName
    label: str
    side: Optional[PatternSide] = None
    severity: PatternSeverity
    involved_indexes: list[str]
    rationale: str = Field(
        description="Deterministic, machine-generated. Cites the index "
        "values that breached the customer-confirmed normal range."
    )
    clinical_note: str = Field(
        description="LLM-generated contextual explanation."
    )
    attention_points: str = Field(
        description="LLM-generated non-prescriptive follow-up areas."
    )


class PatternDetectionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detected_patterns: list[DetectedPattern]
    summary: Optional[str] = None
    signal_quality_note: Optional[str] = Field(
        default=None,
        description=(
            "Non-empty when signal quality blocks deterministic detection "
            "(noise_level=high or signal_drop). When present, detected_patterns "
            "is empty and the LLM is not called."
        ),
    )
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)

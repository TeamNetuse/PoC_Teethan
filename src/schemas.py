from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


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
        description="Clinical interpretation, 2-4 sentences. Pattern-based, non-diagnostic, evidence-aligned language."
    )
    patient_explanation: str = Field(
        description="Patient-facing summary, 1-2 sentences. Plain English, neutral and reassuring tone, no medical jargon."
    )
    suggested_checks: str = Field(
        description="Optional follow-up areas a clinician may verify, 1-2 short items. Non-prescriptive."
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

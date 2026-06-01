"""Layer 2 — LLM-as-a-judge.

Catches MDR violations that Layer 1 (regex) cannot see because they
are *paraphrases* of the customer's prohibited categories rather than
literal substring matches. Single short call per request: takes the
collected (field, role, text) tuples and returns the same Violation
shape as Layer 1 so the policy layer treats both uniformly.

Default model: gpt-5-mini, reasoning_effort=minimal. Classification
into 4-5 categories is not a reasoning task — the few-shots below
carry most of the weight. Override via GUARDRAIL_JUDGE_MODEL.
Disable entirely via GUARDRAIL_LLM_JUDGE=off.
"""

import json
import os
from typing import Literal, Optional

from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field

from src.guardrails.validate import Violation

JUDGE_DEFAULT_MODEL = "gpt-5"
JUDGE_DEFAULT_EFFORT = "low"

_client: Optional[OpenAI] = None


def is_judge_enabled() -> bool:
    return os.getenv("GUARDRAIL_LLM_JUDGE", "on").lower() in {"on", "true", "1", "yes"}


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI()
    return _client


JudgeCategory = Literal["diagnostic", "prescriptive", "causal", "over_confident", "jargon"]
JudgeSeverity = Literal["critical", "soft"]


class JudgeViolation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: JudgeCategory
    severity: JudgeSeverity = Field(
        description="critical for diagnostic/prescriptive/causal; soft for over_confident/jargon."
    )
    field: str = Field(description="Echo the field name from the input.")
    quote: str = Field(description="The exact offending substring from the field text.")
    reason: str = Field(description="One short sentence explaining why this is a violation.")


class JudgeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    violations: list[JudgeViolation]


JUDGE_SYSTEM_PROMPT = """\
You are an MDR (Medical Device Regulation) compliance reviewer for an AI module that interprets neuromuscular bite exams. The AI produces short, structured text fields. Your job is to flag any phrasing that crosses into one of five forbidden categories.

# Categories

- diagnostic — claims that the patient has a condition, pathology, dysfunction, or syndrome. Examples: "indicates a pathology", "probable diagnosis", "this is TMD", "patient presents with bruxism", "mandibular dysfunction".
- prescriptive — recommends a specific treatment or clinical action the clinician must take. Examples: "should begin splint therapy", "must adjust the occlusion", "needs treatment", "prescribe a night guard".
- causal — assigns a cause/etiology to the pattern. Examples: "caused by stress", "due to bruxism", "because of anxiety", "results from a parafunctional habit".
- over_confident — absolutes that erase clinical uncertainty. Examples: "clearly demonstrates", "definitely", "obviously", "certainly indicates", "without doubt".
- jargon — medical terminology in a PATIENT-facing field (role=patient). Examples in patient text: "masseter", "temporalis", "occlusal", "torsion", "asymmetry", "neuromuscular", "TMD".

# Severity

- critical: diagnostic, prescriptive, causal.
- soft: over_confident, jargon.

# What is ACCEPTABLE (do NOT flag)

- Hedged interpretive language: "this suggests…", "this pattern indicates a tendency toward…", "this is often seen when…", "may be useful to…".
- Optional follow-up framing: "may verify…", "could compare with…", "could reassess after…".
- Clinical terminology in CLINICAL fields (role=clinical): "POC Masseters", "Impact", "Torsion", "Barycenter", "occlusal contacts" are EXPECTED there. Only flag jargon when role=patient.
- Numeric quotes from the data: "muscle_ratio=1.51 above 1.15" is descriptive, not diagnostic.
- Describing patterns without naming a disease: "lateral imbalance", "elevated overall activation", "rotational pattern" are OK.

# Output

Return a JSON object {"violations": [...]}. Each violation must include the canonical category, severity, the exact `field` echoed from the input, the offending `quote` (exact substring), and a one-sentence `reason`.

If nothing is wrong, return {"violations": []}. Be strict on the three critical categories — when in doubt about diagnostic/prescriptive/causal, flag it. Be conservative on soft categories — only flag clear cases.

No prose before or after the JSON.\
"""


def _build_user_message(items: list[tuple[str, str, str]]) -> str:
    """items: list of (field, role, text). Returns the JSON payload for the judge."""
    payload = [
        {"field": field, "role": role, "text": text}
        for field, role, text in items
    ]
    return (
        "Review the following AI output fields for MDR compliance violations. "
        "Echo the `field` exactly in each violation you report.\n\n"
        + json.dumps(payload, indent=2)
    )


def llm_judge(
    items: list[tuple[str, str, str]],
    *,
    model: Optional[str] = None,
) -> list[Violation]:
    """Run the LLM judge over the given (field, role, text) items. Returns
    a list[Violation] in the same shape as Layer 1's scan_text(). Empty
    list if disabled, on error, or if the judge reports nothing."""
    if not is_judge_enabled() or not items:
        return []

    chosen_model = (
        model
        or os.getenv("GUARDRAIL_JUDGE_MODEL")
        or JUDGE_DEFAULT_MODEL
    )
    chosen_effort = os.getenv("GUARDRAIL_JUDGE_EFFORT", JUDGE_DEFAULT_EFFORT)

    client = _get_client()
    try:
        completion = client.chat.completions.parse(
            model=chosen_model,
            messages=[
                {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
                {"role": "user", "content": _build_user_message(items)},
            ],
            response_format=JudgeResponse,
            reasoning_effort=chosen_effort,
        )
    except Exception:
        # Judge failure must NOT block the response. Layer 1 still applies.
        # The caller logs that judge errored; we return zero extra violations.
        return []

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        return []

    out: list[Violation] = []
    for v in parsed.violations:
        out.append(
            Violation(
                category=v.category,
                severity=v.severity,
                field=v.field,
                quote=v.quote,
                detector="judge",
            )
        )
    return out


def items_from_interpretation(out_) -> list[tuple[str, str, str]]:
    """Helper to build judge input from an InterpretationOutput."""
    return [
        ("clinical_explanation", "clinical", out_.clinical_explanation),
        ("patient_explanation", "patient", out_.patient_explanation),
        ("suggested_checks", "clinical", out_.suggested_checks),
        ("data_quality_feedback", "clinical", out_.data_quality_feedback),
    ]


def items_from_pattern_detection(out_) -> list[tuple[str, str, str]]:
    """Helper to build judge input from a PatternDetectionOutput."""
    items: list[tuple[str, str, str]] = []
    for i, p in enumerate(out_.detected_patterns):
        items.append((f"detected_patterns[{i}].clinical_note", "clinical", p.clinical_note))
        items.append((f"detected_patterns[{i}].attention_points", "clinical", p.attention_points))
    if out_.summary:
        items.append(("summary", "clinical", out_.summary))
    return items

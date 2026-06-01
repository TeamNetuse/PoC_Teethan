import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

from src.patterns import PatternHit
from src.schemas import ExamInput, InterpretationOutput, PatternLLMResponse

load_dotenv()


@dataclass
class InferenceResult:
    output: InterpretationOutput
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int


@dataclass
class PatternLLMResult:
    output: PatternLLMResponse
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int


def get_provider() -> str:
    return os.getenv("LLM_PROVIDER", "openai").lower()


def interpret(
    exam: ExamInput,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> InferenceResult:
    chosen = (provider or get_provider()).lower()

    if chosen == "openai":
        from src.llm.openai_client import interpret as _interpret
        return _interpret(exam, model=model)

    if chosen == "anthropic":
        from src.llm.anthropic_client import interpret as _interpret
        return _interpret(exam, model=model)

    raise ValueError(
        f"Unknown LLM_PROVIDER {chosen!r}. Supported: 'openai', 'anthropic'."
    )


def explain_patterns(
    exam: ExamInput,
    hits: list[PatternHit],
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> PatternLLMResult:
    """UC2 — generate the LLM-written clinical_note and attention_points for
    each detected pattern. Caller guarantees `hits` is non-empty."""
    chosen = (provider or get_provider()).lower()

    if chosen == "openai":
        from src.llm.openai_client import explain_patterns as _explain
        return _explain(exam, hits, model=model)

    if chosen == "anthropic":
        from src.llm.anthropic_client import explain_patterns as _explain
        return _explain(exam, hits, model=model)

    raise ValueError(
        f"Unknown LLM_PROVIDER {chosen!r}. Supported: 'openai', 'anthropic'."
    )


def regenerate_interpretation(
    exam: ExamInput,
    prev_output: InterpretationOutput,
    violations: list,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> InferenceResult:
    """Re-run UC1/UC3 with a stricter user-message citing the violations.
    Used by the guardrail policy when Layer 1 or Layer 2 flag critical
    issues in the primary output."""
    chosen = (provider or get_provider()).lower()

    if chosen == "openai":
        from src.llm.openai_client import regenerate_interpretation as _re
        return _re(exam, prev_output, violations, model=model)

    if chosen == "anthropic":
        from src.llm.anthropic_client import regenerate_interpretation as _re
        return _re(exam, prev_output, violations, model=model)

    raise ValueError(
        f"Unknown LLM_PROVIDER {chosen!r}. Supported: 'openai', 'anthropic'."
    )


def regenerate_pattern_explanations(
    exam: ExamInput,
    hits: list[PatternHit],
    prev_response,
    violations: list,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> PatternLLMResult:
    """Re-run UC2 LLM phrasing with a stricter user-message citing the
    violations. Detector facts (hits) are unchanged."""
    chosen = (provider or get_provider()).lower()

    if chosen == "openai":
        from src.llm.openai_client import regenerate_pattern_explanations as _re
        return _re(exam, hits, prev_response, violations, model=model)

    if chosen == "anthropic":
        from src.llm.anthropic_client import regenerate_pattern_explanations as _re
        return _re(exam, hits, prev_response, violations, model=model)

    raise ValueError(
        f"Unknown LLM_PROVIDER {chosen!r}. Supported: 'openai', 'anthropic'."
    )

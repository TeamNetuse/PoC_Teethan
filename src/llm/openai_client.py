import os
from typing import Optional

from openai import OpenAI

from src.llm import InferenceResult, PatternLLMResult
from src.patterns import PatternHit, serialize_hits_for_llm
from src.prompts import (
    SYSTEM_PROMPT,
    UC2_SYSTEM_PROMPT,
    build_uc1_regenerate_message,
    build_uc2_regenerate_message,
    build_user_message,
    build_uc2_user_message,
)
from src.schemas import ExamInput, InterpretationOutput, PatternLLMResponse


DEFAULT_MODEL = "gpt-5"
# UC1 interpret() classifies six indexes and composes a multi-pattern
# narrative. "low" is the latency/quality sweet spot: it eliminates the
# occasional multi-minute "medium" blow-ups while the LLM judge still catches
# the rare MDR slip. Override with OPENAI_REASONING_EFFORT.
DEFAULT_REASONING_EFFORT = "low"
# Regeneration reruns the primary with the violations cited; "low" keeps the
# (already rare) regenerate tail short. Override with REGENERATE_REASONING_EFFORT.
REGENERATE_DEFAULT_REASONING_EFFORT = "low"
# UC2 (explain_patterns) only phrases notes for patterns the deterministic
# detector ALREADY found — it does not classify or compose, so "minimal" is
# enough and roughly halves UC2 latency. Override with UC2_REASONING_EFFORT.
UC2_DEFAULT_REASONING_EFFORT = "minimal"

_client: Optional[OpenAI] = None


def _regenerate_effort() -> str:
    return os.getenv("REGENERATE_REASONING_EFFORT", REGENERATE_DEFAULT_REASONING_EFFORT)


def _uc2_effort() -> str:
    return (
        os.getenv("UC2_REASONING_EFFORT")
        or os.getenv("OPENAI_REASONING_EFFORT")
        or UC2_DEFAULT_REASONING_EFFORT
    )


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI()
    return _client


def interpret(exam: ExamInput, model: Optional[str] = None) -> InferenceResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_OPENAI") or os.getenv("LLM_MODEL") or DEFAULT_MODEL
    reasoning_effort = os.getenv("OPENAI_REASONING_EFFORT", DEFAULT_REASONING_EFFORT)

    completion = client.chat.completions.parse(
        model=chosen_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_user_message(exam.model_dump_json(indent=2)),
            },
        ],
        response_format=InterpretationOutput,
        reasoning_effort=reasoning_effort,
    )

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        finish = completion.choices[0].finish_reason
        refusal = completion.choices[0].message.refusal
        raise RuntimeError(
            f"OpenAI returned no parseable output. finish_reason={finish}, refusal={refusal!r}"
        )

    usage = completion.usage
    cache_read = 0
    if usage and getattr(usage, "prompt_tokens_details", None):
        cache_read = getattr(usage.prompt_tokens_details, "cached_tokens", 0) or 0

    return InferenceResult(
        output=parsed,
        provider="openai",
        model=completion.model,
        input_tokens=(usage.prompt_tokens if usage else 0),
        output_tokens=(usage.completion_tokens if usage else 0),
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=0,
    )


def explain_patterns(
    exam: ExamInput,
    hits: list[PatternHit],
    model: Optional[str] = None,
) -> PatternLLMResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_OPENAI") or os.getenv("LLM_MODEL") or DEFAULT_MODEL
    reasoning_effort = _uc2_effort()

    hits_json = serialize_hits_for_llm(hits)
    completion = client.chat.completions.parse(
        model=chosen_model,
        messages=[
            {"role": "system", "content": UC2_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_uc2_user_message(
                    exam.model_dump_json(indent=2), hits_json
                ),
            },
        ],
        response_format=PatternLLMResponse,
        reasoning_effort=reasoning_effort,
    )

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        finish = completion.choices[0].finish_reason
        refusal = completion.choices[0].message.refusal
        raise RuntimeError(
            f"OpenAI returned no parseable UC2 output. finish_reason={finish}, refusal={refusal!r}"
        )

    usage = completion.usage
    cache_read = 0
    if usage and getattr(usage, "prompt_tokens_details", None):
        cache_read = getattr(usage.prompt_tokens_details, "cached_tokens", 0) or 0

    return PatternLLMResult(
        output=parsed,
        provider="openai",
        model=completion.model,
        input_tokens=(usage.prompt_tokens if usage else 0),
        output_tokens=(usage.completion_tokens if usage else 0),
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=0,
    )


def regenerate_interpretation(
    exam: ExamInput,
    prev_output: InterpretationOutput,
    violations: list,
    model: Optional[str] = None,
) -> InferenceResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_OPENAI") or os.getenv("LLM_MODEL") or DEFAULT_MODEL

    user_message = build_uc1_regenerate_message(
        exam.model_dump_json(indent=2),
        prev_output.model_dump_json(indent=2),
        violations,
    )
    completion = client.chat.completions.parse(
        model=chosen_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        response_format=InterpretationOutput,
        reasoning_effort=_regenerate_effort(),
    )

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        finish = completion.choices[0].finish_reason
        raise RuntimeError(f"OpenAI regenerate returned no parseable output. finish_reason={finish}")

    usage = completion.usage
    cache_read = 0
    if usage and getattr(usage, "prompt_tokens_details", None):
        cache_read = getattr(usage.prompt_tokens_details, "cached_tokens", 0) or 0

    return InferenceResult(
        output=parsed,
        provider="openai",
        model=completion.model,
        input_tokens=(usage.prompt_tokens if usage else 0),
        output_tokens=(usage.completion_tokens if usage else 0),
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=0,
    )


def regenerate_pattern_explanations(
    exam: ExamInput,
    hits: list[PatternHit],
    prev_response: PatternLLMResponse,
    violations: list,
    model: Optional[str] = None,
) -> PatternLLMResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_OPENAI") or os.getenv("LLM_MODEL") or DEFAULT_MODEL

    hits_json = serialize_hits_for_llm(hits)
    user_message = build_uc2_regenerate_message(
        exam.model_dump_json(indent=2),
        hits_json,
        prev_response.model_dump_json(indent=2),
        violations,
    )
    completion = client.chat.completions.parse(
        model=chosen_model,
        messages=[
            {"role": "system", "content": UC2_SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        response_format=PatternLLMResponse,
        reasoning_effort=_regenerate_effort(),
    )

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        finish = completion.choices[0].finish_reason
        raise RuntimeError(f"OpenAI UC2 regenerate returned no parseable output. finish_reason={finish}")

    usage = completion.usage
    cache_read = 0
    if usage and getattr(usage, "prompt_tokens_details", None):
        cache_read = getattr(usage.prompt_tokens_details, "cached_tokens", 0) or 0

    return PatternLLMResult(
        output=parsed,
        provider="openai",
        model=completion.model,
        input_tokens=(usage.prompt_tokens if usage else 0),
        output_tokens=(usage.completion_tokens if usage else 0),
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=0,
    )

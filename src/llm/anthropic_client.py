import json
import os
from dataclasses import asdict
from typing import Optional

from anthropic import Anthropic

from src.llm import InferenceResult, PatternLLMResult
from src.patterns import PatternHit
from src.prompts import (
    SYSTEM_PROMPT,
    UC2_SYSTEM_PROMPT,
    build_uc1_regenerate_message,
    build_uc2_regenerate_message,
    build_user_message,
    build_uc2_user_message,
)
from src.schemas import ExamInput, InterpretationOutput, PatternLLMResponse

DEFAULT_MODEL = "claude-opus-4-7"
MAX_TOKENS = 16000

_client: Optional[Anthropic] = None


def _get_client() -> Anthropic:
    global _client
    if _client is None:
        _client = Anthropic()
    return _client


def interpret(exam: ExamInput, model: Optional[str] = None) -> InferenceResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_ANTHROPIC") or DEFAULT_MODEL

    response = client.messages.parse(
        model=chosen_model,
        max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[
            {
                "role": "user",
                "content": build_user_message(exam.model_dump_json(indent=2)),
            }
        ],
        output_format=InterpretationOutput,
    )

    if response.parsed_output is None:
        raise RuntimeError(
            f"Anthropic returned no parseable output. stop_reason={response.stop_reason}"
        )

    return InferenceResult(
        output=response.parsed_output,
        provider="anthropic",
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        cache_creation_input_tokens=getattr(
            response.usage, "cache_creation_input_tokens", 0
        )
        or 0,
        cache_read_input_tokens=getattr(response.usage, "cache_read_input_tokens", 0)
        or 0,
    )


def explain_patterns(
    exam: ExamInput,
    hits: list[PatternHit],
    model: Optional[str] = None,
) -> PatternLLMResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_ANTHROPIC") or DEFAULT_MODEL

    hits_json = json.dumps([asdict(h) for h in hits], indent=2)
    response = client.messages.parse(
        model=chosen_model,
        max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        system=[
            {
                "type": "text",
                "text": UC2_SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[
            {
                "role": "user",
                "content": build_uc2_user_message(
                    exam.model_dump_json(indent=2), hits_json
                ),
            }
        ],
        output_format=PatternLLMResponse,
    )

    if response.parsed_output is None:
        raise RuntimeError(
            f"Anthropic returned no parseable UC2 output. stop_reason={response.stop_reason}"
        )

    return PatternLLMResult(
        output=response.parsed_output,
        provider="anthropic",
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        cache_creation_input_tokens=getattr(
            response.usage, "cache_creation_input_tokens", 0
        )
        or 0,
        cache_read_input_tokens=getattr(response.usage, "cache_read_input_tokens", 0)
        or 0,
    )


def regenerate_interpretation(
    exam: ExamInput,
    prev_output: InterpretationOutput,
    violations: list,
    model: Optional[str] = None,
) -> InferenceResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_ANTHROPIC") or DEFAULT_MODEL

    user_message = build_uc1_regenerate_message(
        exam.model_dump_json(indent=2),
        prev_output.model_dump_json(indent=2),
        violations,
    )
    response = client.messages.parse(
        model=chosen_model,
        max_tokens=MAX_TOKENS,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": user_message}],
        output_format=InterpretationOutput,
    )

    if response.parsed_output is None:
        raise RuntimeError(
            f"Anthropic regenerate returned no parseable output. stop_reason={response.stop_reason}"
        )

    return InferenceResult(
        output=response.parsed_output,
        provider="anthropic",
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        cache_creation_input_tokens=getattr(
            response.usage, "cache_creation_input_tokens", 0
        )
        or 0,
        cache_read_input_tokens=getattr(response.usage, "cache_read_input_tokens", 0)
        or 0,
    )


def regenerate_pattern_explanations(
    exam: ExamInput,
    hits: list[PatternHit],
    prev_response: PatternLLMResponse,
    violations: list,
    model: Optional[str] = None,
) -> PatternLLMResult:
    client = _get_client()
    chosen_model = model or os.getenv("LLM_MODEL_ANTHROPIC") or DEFAULT_MODEL

    hits_json = json.dumps([asdict(h) for h in hits], indent=2)
    user_message = build_uc2_regenerate_message(
        exam.model_dump_json(indent=2),
        hits_json,
        prev_response.model_dump_json(indent=2),
        violations,
    )
    response = client.messages.parse(
        model=chosen_model,
        max_tokens=MAX_TOKENS,
        system=[
            {
                "type": "text",
                "text": UC2_SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": user_message}],
        output_format=PatternLLMResponse,
    )

    if response.parsed_output is None:
        raise RuntimeError(
            f"Anthropic UC2 regenerate returned no parseable output. stop_reason={response.stop_reason}"
        )

    return PatternLLMResult(
        output=response.parsed_output,
        provider="anthropic",
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        cache_creation_input_tokens=getattr(
            response.usage, "cache_creation_input_tokens", 0
        )
        or 0,
        cache_read_input_tokens=getattr(response.usage, "cache_read_input_tokens", 0)
        or 0,
    )

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

from src.schemas import ExamInput, InterpretationOutput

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

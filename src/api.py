import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import anthropic
import openai
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.guardrails.judge import (
    is_judge_enabled,
    items_from_interpretation,
    items_from_pattern_detection,
    llm_judge,
)
from src.guardrails.policy import (
    apply_interpretation_policy,
    apply_pattern_detection_policy,
)
from src.guardrails.validate import (
    Violation,
    scan_interpretation,
    scan_pattern_detection,
)
from src.llm import (
    explain_patterns,
    get_provider,
    interpret,
    regenerate_interpretation,
    regenerate_pattern_explanations,
)
from src.patterns import PatternHit, detect_all
from src.patterns.registry import signal_quality_blocks_detection
from src.schemas import (
    DetectedPattern,
    ExamInput,
    InterpretationOutput,
    PatternDetectionOutput,
    PatternLLMResponse,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(message)s",
)
logger = logging.getLogger("teethan")


def log_event(**fields):
    logger.info(json.dumps(fields, default=str))


@asynccontextmanager
async def lifespan(_: FastAPI):
    log_event(event="startup", provider=get_provider())
    yield


app = FastAPI(title="Teethan PoC - UC1", lifespan=lifespan)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")


@app.post("/interpret", response_model=InterpretationOutput)
async def interpret_endpoint(exam: ExamInput, request: Request) -> InterpretationOutput:
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    started = time.monotonic()

    try:
        result = interpret(exam)
    except (anthropic.APIError, openai.APIError) as e:
        log_event(
            event="llm_error",
            request_id=request_id,
            exam_id=exam.exam_id,
            error_type=type(e).__name__,
            status=getattr(e, "status_code", None),
            message=str(e),
        )
        raise HTTPException(status_code=502, detail="LLM upstream error") from e

    # ---- Guardrails ------------------------------------------------------
    initial_output = result.output
    layer1 = scan_interpretation(initial_output)
    layer2 = llm_judge(items_from_interpretation(initial_output)) if is_judge_enabled() else []
    initial_violations = layer1 + layer2

    def _regenerate(critical_violations: list[Violation]) -> InterpretationOutput:
        regen = regenerate_interpretation(exam, initial_output, critical_violations)
        return regen.output

    final_output, policy_log = apply_interpretation_policy(
        initial_output,
        initial_violations,
        regenerate_fn=_regenerate,
    )

    latency_ms = int((time.monotonic() - started) * 1000)
    log_event(
        event="interpretation",
        request_id=request_id,
        exam_id=exam.exam_id,
        provider=result.provider,
        model=result.model,
        latency_ms=latency_ms,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cache_creation_input_tokens=result.cache_creation_input_tokens,
        cache_read_input_tokens=result.cache_read_input_tokens,
        judge_enabled=is_judge_enabled(),
        layer1_violations=len(layer1),
        layer2_violations=len(layer2),
        **policy_log.as_dict(),
    )

    return final_output


@app.post("/detect_patterns", response_model=PatternDetectionOutput)
async def detect_patterns_endpoint(
    exam: ExamInput, request: Request
) -> PatternDetectionOutput:
    """UC2 — Pattern Intelligence & Early Pattern Detection.

    Deterministic Python detector flags Annex A patterns (lateral asymmetry,
    overload, torsional behavior); the LLM phrases a non-prescriptive
    clinical note + 1-2 attention points per detected pattern.
    """
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    started = time.monotonic()

    blocker = signal_quality_blocks_detection(exam)
    if blocker is not None:
        latency_ms = int((time.monotonic() - started) * 1000)
        log_event(
            event="pattern_detection",
            request_id=request_id,
            exam_id=exam.exam_id,
            latency_ms=latency_ms,
            detected_count=0,
            blocked=True,
            blocker=blocker,
        )
        return PatternDetectionOutput(
            detected_patterns=[],
            summary=None,
            signal_quality_note=blocker,
            confidence_score=None,
        )

    hits = detect_all(exam)

    if not hits:
        latency_ms = int((time.monotonic() - started) * 1000)
        log_event(
            event="pattern_detection",
            request_id=request_id,
            exam_id=exam.exam_id,
            latency_ms=latency_ms,
            detected_count=0,
            blocked=False,
        )
        return PatternDetectionOutput(
            detected_patterns=[],
            summary="No patterns of clinical attention were detected.",
            signal_quality_note=None,
            confidence_score=None,
        )

    try:
        llm_result = explain_patterns(exam, hits)
    except (anthropic.APIError, openai.APIError) as e:
        log_event(
            event="llm_error",
            request_id=request_id,
            exam_id=exam.exam_id,
            uc="UC2",
            error_type=type(e).__name__,
            status=getattr(e, "status_code", None),
            message=str(e),
        )
        raise HTTPException(status_code=502, detail="LLM upstream error") from e

    initial_output = _merge_uc2(hits, llm_result.output)

    # ---- Guardrails ------------------------------------------------------
    layer1 = scan_pattern_detection(initial_output)
    layer2 = llm_judge(items_from_pattern_detection(initial_output)) if is_judge_enabled() else []
    initial_violations = layer1 + layer2

    def _regenerate(critical_violations: list[Violation]) -> PatternDetectionOutput:
        regen = regenerate_pattern_explanations(
            exam, hits, llm_result.output, critical_violations
        )
        return _merge_uc2(hits, regen.output)

    final_output, policy_log = apply_pattern_detection_policy(
        initial_output,
        initial_violations,
        regenerate_fn=_regenerate,
    )

    latency_ms = int((time.monotonic() - started) * 1000)
    log_event(
        event="pattern_detection",
        request_id=request_id,
        exam_id=exam.exam_id,
        provider=llm_result.provider,
        model=llm_result.model,
        latency_ms=latency_ms,
        detected_count=len(final_output.detected_patterns),
        detected_names=[d.name for d in final_output.detected_patterns],
        input_tokens=llm_result.input_tokens,
        output_tokens=llm_result.output_tokens,
        cache_creation_input_tokens=llm_result.cache_creation_input_tokens,
        cache_read_input_tokens=llm_result.cache_read_input_tokens,
        judge_enabled=is_judge_enabled(),
        layer1_violations=len(layer1),
        layer2_violations=len(layer2),
        **policy_log.as_dict(),
    )

    return final_output


def _merge_uc2(
    hits: list[PatternHit], llm_resp: PatternLLMResponse
) -> PatternDetectionOutput:
    """Merge deterministic detector hits with LLM-written notes into the
    final UC2 response. Raises HTTPException 502 if LLM dropped a hit
    name. Used both for the primary call and after regenerate."""
    notes_by_name = {n.name: n for n in llm_resp.notes}
    detected: list[DetectedPattern] = []
    for hit in hits:
        note = notes_by_name.get(hit.name)
        if note is None:
            raise HTTPException(
                status_code=502,
                detail=f"LLM omitted note for detected pattern {hit.name!r}",
            )
        detected.append(
            DetectedPattern(
                name=hit.name,  # type: ignore[arg-type]
                label=hit.label,
                side=hit.side,
                severity=hit.severity,
                involved_indexes=hit.involved_indexes,
                rationale=hit.rationale,
                clinical_note=note.clinical_note,
                attention_points=note.attention_points,
            )
        )
    return PatternDetectionOutput(
        detected_patterns=detected,
        summary=llm_resp.summary if len(detected) > 1 else None,
        signal_quality_note=None,
        confidence_score=llm_resp.confidence_score,
    )

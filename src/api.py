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

from src.llm import explain_patterns, get_provider, interpret
from src.patterns import detect_all
from src.patterns.registry import signal_quality_blocks_detection
from src.schemas import (
    DetectedPattern,
    ExamInput,
    InterpretationOutput,
    PatternDetectionOutput,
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
    )

    return result.output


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
            summary="No patterns of clinical attention were detected within the PoC scope (lateral asymmetry, overload, torsional behavior).",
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

    notes_by_name = {n.name: n for n in llm_result.output.notes}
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

    latency_ms = int((time.monotonic() - started) * 1000)
    log_event(
        event="pattern_detection",
        request_id=request_id,
        exam_id=exam.exam_id,
        provider=llm_result.provider,
        model=llm_result.model,
        latency_ms=latency_ms,
        detected_count=len(detected),
        detected_names=[d.name for d in detected],
        input_tokens=llm_result.input_tokens,
        output_tokens=llm_result.output_tokens,
        cache_creation_input_tokens=llm_result.cache_creation_input_tokens,
        cache_read_input_tokens=llm_result.cache_read_input_tokens,
    )

    return PatternDetectionOutput(
        detected_patterns=detected,
        summary=llm_result.output.summary if len(detected) > 1 else None,
        signal_quality_note=None,
        confidence_score=llm_result.output.confidence_score,
    )

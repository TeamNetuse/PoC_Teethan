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
from fastapi.responses import FileResponse, StreamingResponse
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


# ---------------------------------------------------------------------------
# Staged pipelines
#
# The work is split into discrete stages (primary LLM call → guardrail scan →
# LLM judge → regenerate). Each stage generator yields ("stage", {...}) events
# around the work so the SSE endpoints can report live progress + per-stage
# timing, and finally yields ("result", <output model>). The plain JSON
# endpoints drain the same generator and return only the result, so both paths
# share one source of truth.
# ---------------------------------------------------------------------------


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _interpret_stages(exam: ExamInput, guardrails: bool, request_id: str):
    started = time.monotonic()

    # ---- Stage: primary interpretation ----------------------------------
    yield "stage", {"stage": "primary", "status": "start"}
    t0 = time.monotonic()
    result = interpret(exam)
    primary_ms = int((time.monotonic() - t0) * 1000)
    yield "stage", {
        "stage": "primary",
        "status": "done",
        "ms": primary_ms,
        "provider": result.provider,
        "model": result.model,
        "output_tokens": result.output_tokens,
    }
    initial_output = result.output
    timings = {"primary_ms": primary_ms}

    if not guardrails:
        total_ms = int((time.monotonic() - started) * 1000)
        log_event(
            event="interpretation",
            request_id=request_id,
            exam_id=exam.exam_id,
            provider=result.provider,
            model=result.model,
            latency_ms=total_ms,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cache_creation_input_tokens=result.cache_creation_input_tokens,
            cache_read_input_tokens=result.cache_read_input_tokens,
            guardrails_enabled=False,
            **timings,
        )
        yield "result", initial_output
        return

    # ---- Stage: guardrail scan (Layer 1, regex) -------------------------
    yield "stage", {"stage": "validate", "status": "start"}
    t0 = time.monotonic()
    layer1 = scan_interpretation(initial_output)
    validate_ms = int((time.monotonic() - t0) * 1000)
    timings["validate_ms"] = validate_ms
    yield "stage", {
        "stage": "validate",
        "status": "done",
        "ms": validate_ms,
        "violations": len(layer1),
    }

    # ---- Stage: LLM judge (Layer 2) -------------------------------------
    layer2: list[Violation] = []
    if is_judge_enabled():
        yield "stage", {"stage": "judge", "status": "start"}
        t0 = time.monotonic()
        layer2 = llm_judge(items_from_interpretation(initial_output))
        judge_ms = int((time.monotonic() - t0) * 1000)
        timings["judge_ms"] = judge_ms
        yield "stage", {
            "stage": "judge",
            "status": "done",
            "ms": judge_ms,
            "violations": len(layer2),
        }

    initial_violations = layer1 + layer2
    criticals = [v for v in initial_violations if v.severity == "critical"]

    def _regenerate(critical_violations: list[Violation]) -> InterpretationOutput:
        regen = regenerate_interpretation(exam, initial_output, critical_violations)
        return regen.output

    # ---- Stage: policy / regenerate -------------------------------------
    # apply_*_policy only invokes the LLM regenerator when criticals exist, so
    # we can announce the (slow) regenerate stage iff we know it will run.
    if criticals:
        yield "stage", {
            "stage": "regenerate",
            "status": "start",
            "critical": len(criticals),
        }
    t0 = time.monotonic()
    final_output, policy_log = apply_interpretation_policy(
        initial_output,
        initial_violations,
        regenerate_fn=_regenerate,
    )
    if criticals:
        regen_ms = int((time.monotonic() - t0) * 1000)
        timings["regenerate_ms"] = regen_ms
        yield "stage", {
            "stage": "regenerate",
            "status": "done",
            "ms": regen_ms,
            "regenerated": policy_log.regenerated,
            "fallback_used": policy_log.fallback_used,
            "fallback_fields": policy_log.fallback_fields,
        }

    total_ms = int((time.monotonic() - started) * 1000)
    log_event(
        event="interpretation",
        request_id=request_id,
        exam_id=exam.exam_id,
        provider=result.provider,
        model=result.model,
        latency_ms=total_ms,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cache_creation_input_tokens=result.cache_creation_input_tokens,
        cache_read_input_tokens=result.cache_read_input_tokens,
        guardrails_enabled=True,
        judge_enabled=is_judge_enabled(),
        layer1_violations=len(layer1),
        layer2_violations=len(layer2),
        **policy_log.as_dict(),
        **timings,
    )
    yield "result", final_output


def _detect_stages(exam: ExamInput, guardrails: bool, request_id: str):
    started = time.monotonic()

    # ---- Stage: deterministic detector ----------------------------------
    yield "stage", {"stage": "detect", "status": "start"}
    t0 = time.monotonic()
    blocker = signal_quality_blocks_detection(exam)
    if blocker is not None:
        detect_ms = int((time.monotonic() - t0) * 1000)
        yield "stage", {
            "stage": "detect",
            "status": "done",
            "ms": detect_ms,
            "blocked": True,
        }
        log_event(
            event="pattern_detection",
            request_id=request_id,
            exam_id=exam.exam_id,
            latency_ms=int((time.monotonic() - started) * 1000),
            detected_count=0,
            blocked=True,
            blocker=blocker,
        )
        yield "result", PatternDetectionOutput(
            detected_patterns=[],
            summary=None,
            signal_quality_note=blocker,
            confidence_score=None,
        )
        return

    hits = detect_all(exam)
    detect_ms = int((time.monotonic() - t0) * 1000)
    yield "stage", {
        "stage": "detect",
        "status": "done",
        "ms": detect_ms,
        "detected": len(hits),
    }

    if not hits:
        log_event(
            event="pattern_detection",
            request_id=request_id,
            exam_id=exam.exam_id,
            latency_ms=int((time.monotonic() - started) * 1000),
            detected_count=0,
            blocked=False,
        )
        yield "result", PatternDetectionOutput(
            detected_patterns=[],
            summary="No patterns of clinical attention were detected.",
            signal_quality_note=None,
            confidence_score=None,
        )
        return

    # ---- Stage: primary explanation -------------------------------------
    yield "stage", {"stage": "primary", "status": "start"}
    t0 = time.monotonic()
    llm_result = explain_patterns(exam, hits)
    primary_ms = int((time.monotonic() - t0) * 1000)
    yield "stage", {
        "stage": "primary",
        "status": "done",
        "ms": primary_ms,
        "provider": llm_result.provider,
        "model": llm_result.model,
        "output_tokens": llm_result.output_tokens,
    }
    initial_output = _merge_uc2(hits, llm_result.output)
    timings = {"detect_ms": detect_ms, "primary_ms": primary_ms}

    if not guardrails:
        log_event(
            event="pattern_detection",
            request_id=request_id,
            exam_id=exam.exam_id,
            provider=llm_result.provider,
            model=llm_result.model,
            latency_ms=int((time.monotonic() - started) * 1000),
            detected_count=len(initial_output.detected_patterns),
            detected_names=[d.name for d in initial_output.detected_patterns],
            input_tokens=llm_result.input_tokens,
            output_tokens=llm_result.output_tokens,
            cache_creation_input_tokens=llm_result.cache_creation_input_tokens,
            cache_read_input_tokens=llm_result.cache_read_input_tokens,
            guardrails_enabled=False,
            **timings,
        )
        yield "result", initial_output
        return

    # ---- Stage: guardrail scan (Layer 1, regex) -------------------------
    yield "stage", {"stage": "validate", "status": "start"}
    t0 = time.monotonic()
    layer1 = scan_pattern_detection(initial_output)
    validate_ms = int((time.monotonic() - t0) * 1000)
    timings["validate_ms"] = validate_ms
    yield "stage", {
        "stage": "validate",
        "status": "done",
        "ms": validate_ms,
        "violations": len(layer1),
    }

    # ---- Stage: LLM judge (Layer 2) -------------------------------------
    layer2: list[Violation] = []
    if is_judge_enabled():
        yield "stage", {"stage": "judge", "status": "start"}
        t0 = time.monotonic()
        layer2 = llm_judge(items_from_pattern_detection(initial_output))
        judge_ms = int((time.monotonic() - t0) * 1000)
        timings["judge_ms"] = judge_ms
        yield "stage", {
            "stage": "judge",
            "status": "done",
            "ms": judge_ms,
            "violations": len(layer2),
        }

    initial_violations = layer1 + layer2
    criticals = [v for v in initial_violations if v.severity == "critical"]

    def _regenerate(critical_violations: list[Violation]) -> PatternDetectionOutput:
        regen = regenerate_pattern_explanations(
            exam, hits, llm_result.output, critical_violations
        )
        return _merge_uc2(hits, regen.output)

    # ---- Stage: policy / regenerate -------------------------------------
    if criticals:
        yield "stage", {
            "stage": "regenerate",
            "status": "start",
            "critical": len(criticals),
        }
    t0 = time.monotonic()
    final_output, policy_log = apply_pattern_detection_policy(
        initial_output,
        initial_violations,
        regenerate_fn=_regenerate,
    )
    if criticals:
        regen_ms = int((time.monotonic() - t0) * 1000)
        timings["regenerate_ms"] = regen_ms
        yield "stage", {
            "stage": "regenerate",
            "status": "done",
            "ms": regen_ms,
            "regenerated": policy_log.regenerated,
            "fallback_used": policy_log.fallback_used,
            "fallback_fields": policy_log.fallback_fields,
        }

    log_event(
        event="pattern_detection",
        request_id=request_id,
        exam_id=exam.exam_id,
        provider=llm_result.provider,
        model=llm_result.model,
        latency_ms=int((time.monotonic() - started) * 1000),
        detected_count=len(final_output.detected_patterns),
        detected_names=[d.name for d in final_output.detected_patterns],
        input_tokens=llm_result.input_tokens,
        output_tokens=llm_result.output_tokens,
        cache_creation_input_tokens=llm_result.cache_creation_input_tokens,
        cache_read_input_tokens=llm_result.cache_read_input_tokens,
        guardrails_enabled=True,
        judge_enabled=is_judge_enabled(),
        layer1_violations=len(layer1),
        layer2_violations=len(layer2),
        **policy_log.as_dict(),
        **timings,
    )
    yield "result", final_output


def _drain(stages, request_id: str, exam_id: str, uc: str):
    """Run a stage generator to completion and return the result model.
    Re-raises LLM errors as HTTP 502 for the plain JSON endpoints."""
    try:
        result = None
        for kind, payload in stages:
            if kind == "result":
                result = payload
        return result
    except (anthropic.APIError, openai.APIError) as e:
        log_event(
            event="llm_error",
            request_id=request_id,
            exam_id=exam_id,
            uc=uc,
            error_type=type(e).__name__,
            status=getattr(e, "status_code", None),
            message=str(e),
        )
        raise HTTPException(status_code=502, detail="LLM upstream error") from e


def _stream(stages, request_id: str, exam_id: str, uc: str):
    """Wrap a stage generator as Server-Sent Events. Errors become an
    `error` event instead of an HTTP status (headers are already sent)."""
    try:
        for kind, payload in stages:
            if kind == "result":
                yield _sse("result", payload.model_dump())
            else:
                yield _sse("stage", payload)
        yield _sse("end", {})
    except (anthropic.APIError, openai.APIError) as e:
        log_event(
            event="llm_error",
            request_id=request_id,
            exam_id=exam_id,
            uc=uc,
            error_type=type(e).__name__,
            status=getattr(e, "status_code", None),
            message=str(e),
        )
        yield _sse("error", {"detail": "LLM upstream error", "status": 502})
    except HTTPException as e:
        yield _sse("error", {"detail": e.detail, "status": e.status_code})


_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",  # disable proxy buffering (nginx) for live events
}


@app.post("/interpret", response_model=InterpretationOutput)
async def interpret_endpoint(
    exam: ExamInput, request: Request, guardrails: bool = True
) -> InterpretationOutput:
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    return _drain(
        _interpret_stages(exam, guardrails, request_id),
        request_id,
        exam.exam_id,
        "UC1",
    )


@app.post("/interpret/stream")
async def interpret_stream_endpoint(
    exam: ExamInput, request: Request, guardrails: bool = True
) -> StreamingResponse:
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    return StreamingResponse(
        _stream(
            _interpret_stages(exam, guardrails, request_id),
            request_id,
            exam.exam_id,
            "UC1",
        ),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


@app.post("/detect_patterns", response_model=PatternDetectionOutput)
async def detect_patterns_endpoint(
    exam: ExamInput, request: Request, guardrails: bool = True
) -> PatternDetectionOutput:
    """UC2 — Pattern Intelligence & Early Pattern Detection.

    Deterministic Python detector flags Annex A patterns (lateral asymmetry,
    overload, torsional behavior); the LLM phrases a non-prescriptive
    clinical note + 1-2 attention points per detected pattern.
    """
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    return _drain(
        _detect_stages(exam, guardrails, request_id),
        request_id,
        exam.exam_id,
        "UC2",
    )


@app.post("/detect_patterns/stream")
async def detect_patterns_stream_endpoint(
    exam: ExamInput, request: Request, guardrails: bool = True
) -> StreamingResponse:
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    return StreamingResponse(
        _stream(
            _detect_stages(exam, guardrails, request_id),
            request_id,
            exam.exam_id,
            "UC2",
        ),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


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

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

from src.llm import get_provider, interpret
from src.schemas import ExamInput, InterpretationOutput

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

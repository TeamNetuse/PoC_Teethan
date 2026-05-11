import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(message)s",
)
logger = logging.getLogger("teethan")


def log_event(**fields):
    logger.info(json.dumps(fields, default=str))


@asynccontextmanager
async def lifespan(_: FastAPI):
    log_event(event="startup", provider=os.getenv("LLM_PROVIDER", "openai"))
    yield


app = FastAPI(title="Teethan PoC - UC1", lifespan=lifespan)

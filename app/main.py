"""Fishy? API and static app."""

import asyncio
import logging
import time
from pathlib import Path

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from app.combine import check_message
from app.llm import MAX_INPUT_CHARS
from app.ocr import MAX_BYTES, OcrError, extract_text
from app.schema import FailSafeResponse, Language, VerdictResult

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# Without this the app's own log lines are dropped, and the only record of an
# OCR run is uvicorn's status code. Nothing here ever logs a message or a photo.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")

logger = logging.getLogger(__name__)

app = FastAPI(title="Fishy?", version="0.1.0")

# One photo at a time. On a small instance, two tesseract runs at once is how
# you run out of memory, so the second caller is told to come back rather than
# queued behind a slow one.
_ocr_slot = asyncio.Semaphore(1)


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=MAX_INPUT_CHARS)
    language: Language = Language.EN


def _ocr_error(code: str, status: int) -> JSONResponse:
    """An error body carries a code and nothing else.

    No message, no file name, no fragment of the image: the client owns every
    human sentence, so nothing from the upload can ever be echoed back.
    """
    return JSONResponse({"error": code}, status_code=status)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by the container and deploy host."""
    return {"status": "ok"}


@app.post("/check", response_model=VerdictResult | FailSafeResponse)
def check(request: CheckRequest) -> VerdictResult | FailSafeResponse:
    """Check one message. The message is never logged or stored."""
    started = time.perf_counter()
    result = check_message(request.text, request.language)
    elapsed_ms = (time.perf_counter() - started) * 1000

    # A record of how the answer was reached, never what the message said.
    outcome = result.verdict.value if isinstance(result, VerdictResult) else "could_not_check"
    logger.info(
        "check done: verdict=%s language=%s ms=%.0f",
        outcome,
        request.language.value,
        elapsed_ms,
    )
    return result


@app.post("/ocr")
async def ocr(file: UploadFile | None = File(default=None)) -> JSONResponse:
    """Read the text in one photo. The image is never stored or logged."""
    if file is None:
        return _ocr_error("no_file", 400)

    if _ocr_slot.locked():
        return _ocr_error("busy", 503)

    await _ocr_slot.acquire()
    try:
        # One byte over the limit is enough to know it is too big.
        data = await file.read(MAX_BYTES + 1)
        if not data:
            return _ocr_error("no_file", 400)
        if len(data) > MAX_BYTES:
            return _ocr_error("too_large", 413)

        text = await extract_text(data)
    except OcrError as error:
        return _ocr_error(error.code, error.status)
    finally:
        _ocr_slot.release()

    return JSONResponse({"text": text})


# Mounted last so /health, /check and /ocr win. html=True serves index.html at "/".
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

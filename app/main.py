"""Fishy? API and static app."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from app.combine import check_message
from app.llm import MAX_INPUT_CHARS
from app.schema import FailSafeResponse, Language, VerdictResult

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Fishy?", version="0.1.0")


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=MAX_INPUT_CHARS)
    language: Language = Language.EN


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by the container and deploy host."""
    return {"status": "ok"}


@app.post("/check", response_model=VerdictResult | FailSafeResponse)
def check(request: CheckRequest) -> VerdictResult | FailSafeResponse:
    """Check one message. The message is never logged or stored."""
    return check_message(request.text, request.language)


# Mounted last so /health and /check win. html=True serves index.html at "/".
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

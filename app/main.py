"""Fishy? API."""

from fastapi import FastAPI

app = FastAPI(title="Fishy?", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by the container and deploy host."""
    return {"status": "ok"}

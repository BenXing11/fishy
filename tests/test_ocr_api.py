"""API tests for POST /ocr. Tesseract is mocked except in the last test."""

from __future__ import annotations

import asyncio
import shutil
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app import ocr
from app.main import app

client = TestClient(app)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "ocr-sample.png"


def png_bytes(width: int = 100, height: int = 100) -> bytes:
    return (
        ocr.PNG_MAGIC
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x02\x00\x00\x00"
    )


def post(data: bytes, name: str = "photo.jpg", content_type: str = "image/jpeg"):
    return client.post("/ocr", files={"file": (name, data, content_type)})


@pytest.fixture
def reads_text(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_extract(data: bytes) -> str:
        return "Hello from the photo"

    monkeypatch.setattr(main_module, "extract_text", fake_extract)


@pytest.fixture
def raises(monkeypatch: pytest.MonkeyPatch):
    def install(error: Exception) -> None:
        async def fake_extract(data: bytes) -> str:
            raise error

        monkeypatch.setattr(main_module, "extract_text", fake_extract)

    return install


# ------------------------------------------------------------------ happy path


def test_reads_a_photo(reads_text: None) -> None:
    response = post(png_bytes())

    assert response.status_code == 200
    assert response.json() == {"text": "Hello from the photo"}


def test_magic_bytes_win_over_the_content_type(reads_text: None) -> None:
    response = post(png_bytes(), name="photo.txt", content_type="text/plain")

    assert response.status_code == 200


# ------------------------------------------------------------------ validation


def test_no_file_is_rejected() -> None:
    response = client.post("/ocr")

    assert response.status_code == 400
    assert response.json() == {"error": "no_file"}


def test_empty_file_is_rejected() -> None:
    response = post(b"")

    assert response.status_code == 400
    assert response.json() == {"error": "no_file"}


def test_wrong_magic_bytes_are_rejected() -> None:
    response = post(b"this is not an image")

    assert response.status_code == 415
    assert response.json() == {"error": "not_an_image"}


def test_over_three_megabytes_is_rejected() -> None:
    response = post(png_bytes() + b"0" * (ocr.MAX_BYTES + 1))

    assert response.status_code == 413
    assert response.json() == {"error": "too_large"}


def test_over_4000_pixels_is_rejected() -> None:
    response = post(png_bytes(width=5000, height=10))

    assert response.status_code == 413
    assert response.json() == {"error": "too_large"}


# ------------------------------------------------------------------ failures


def test_busy_is_a_friendly_503(monkeypatch: pytest.MonkeyPatch) -> None:
    class BusySlot:
        def locked(self) -> bool:
            return True

    monkeypatch.setattr(main_module, "_ocr_slot", BusySlot())

    response = post(png_bytes())

    assert response.status_code == 503
    assert response.json() == {"error": "busy"}


def test_missing_tesseract_is_reported(raises) -> None:
    raises(ocr.OcrUnavailable())

    response = post(png_bytes())

    assert response.status_code == 503
    assert response.json() == {"error": "unavailable"}


def test_timeout_is_reported(raises) -> None:
    raises(ocr.OcrTimeout())

    response = post(png_bytes())

    assert response.status_code == 504
    assert response.json() == {"error": "timeout"}


def test_failure_is_reported(raises) -> None:
    raises(ocr.OcrFailed())

    response = post(png_bytes())

    assert response.status_code == 502
    assert response.json() == {"error": "unreadable"}


# ------------------------------------------------------------------ no leaks


def test_error_body_carries_no_file_name() -> None:
    response = post(b"not an image", name="my-secret-name.jpg")

    assert response.status_code == 415
    assert "my-secret-name" not in response.text
    assert set(response.json()) == {"error"}


def test_error_body_carries_no_message() -> None:
    response = post(b"not an image")

    assert set(response.json()) == {"error"}


# -------------------------------------------------------------- real tesseract


@pytest.mark.skipif(
    shutil.which("tesseract") is None,
    reason="tesseract is not installed on this machine",
)
def test_real_tesseract_reads_the_fixture() -> None:
    assert FIXTURE.exists(), "the OCR fixture image is missing"

    text = asyncio.run(ocr.extract_text(FIXTURE.read_bytes()))

    assert "OTP" in text.upper()

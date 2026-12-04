"""Unit tests for the OCR module. Tesseract itself is mocked here."""

from __future__ import annotations

import asyncio
import logging
import struct

import pytest

from app import ocr


def png_bytes(width: int = 100, height: int = 100) -> bytes:
    """A real PNG header with the given size, and nothing else."""
    return (
        ocr.PNG_MAGIC
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x02\x00\x00\x00"
    )


def jpeg_bytes(width: int = 100, height: int = 100) -> bytes:
    """A JPEG header up to and including the SOF0 frame."""
    return (
        b"\xff\xd8"
        + b"\xff\xc0"
        + struct.pack(">H", 17)
        + b"\x08"
        + struct.pack(">HH", height, width)
        + b"\x00" * 8
    )


class FakeProcess:
    def __init__(self, stdout: bytes = b"", returncode: int = 0, hang: bool = False):
        self._stdout = stdout
        self.returncode = returncode
        self._hang = hang
        self.killed = False

    async def communicate(self) -> tuple[bytes, bytes]:
        if self._hang:
            await asyncio.sleep(5)
        return self._stdout, b""

    def kill(self) -> None:
        self.killed = True

    async def wait(self) -> int:
        return self.returncode


def install(monkeypatch: pytest.MonkeyPatch, process: FakeProcess) -> dict:
    """Pretend tesseract is installed and returns `process`."""
    calls: dict = {}

    async def fake_exec(*args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs
        return process

    monkeypatch.setattr(ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    return calls


# ------------------------------------------------------------------ success


def test_success_returns_normalised_text(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeProcess(stdout=b"  Hello world  \n\n\n\nSecond line  "))

    text = asyncio.run(ocr.extract_text(png_bytes()))

    assert text == "Hello world\n\nSecond line"


def test_success_strips_control_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeProcess(stdout=b"OTP\x00 123456\x07\n\n\n\n\nDone\x1f"))

    text = asyncio.run(ocr.extract_text(png_bytes()))

    assert text == "OTP 123456\n\nDone"


def test_output_is_capped_at_2000_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeProcess(stdout=b"x" * 5000))

    text = asyncio.run(ocr.extract_text(png_bytes()))

    assert len(text) == ocr.MAX_TEXT_CHARS == 2000


def test_tesseract_is_called_without_a_shell_and_with_one_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = install(monkeypatch, FakeProcess(stdout=b"text"))

    asyncio.run(ocr.extract_text(png_bytes()))

    args = calls["args"]
    assert args[0] == "/usr/bin/tesseract"
    assert ocr.LANGUAGES in args
    assert "eng+tam+hin" in args
    assert calls["kwargs"]["env"]["OMP_THREAD_LIMIT"] == "1"
    assert "shell" not in calls["kwargs"]


# ------------------------------------------------------------------ failures


def test_timeout_kills_the_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr, "TIMEOUT_SECONDS", 0.05)
    process = FakeProcess(hang=True)
    install(monkeypatch, process)

    with pytest.raises(ocr.OcrTimeout):
        asyncio.run(ocr.extract_text(png_bytes()))

    assert process.killed is True


def test_non_zero_exit_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeProcess(stdout=b"", returncode=1))

    with pytest.raises(ocr.OcrFailed):
        asyncio.run(ocr.extract_text(png_bytes()))


def test_missing_tesseract_is_reported_not_crashed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr.shutil, "which", lambda name: None)

    with pytest.raises(ocr.OcrUnavailable):
        asyncio.run(ocr.extract_text(png_bytes()))


def test_unstartable_tesseract_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_exec(*args, **kwargs):
        raise OSError("no such file")

    monkeypatch.setattr(ocr.shutil, "which", lambda name: "/usr/bin/tesseract")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    with pytest.raises(ocr.OcrUnavailable):
        asyncio.run(ocr.extract_text(png_bytes()))


# ------------------------------------------------------------------ validation


def test_text_is_not_an_image() -> None:
    with pytest.raises(ocr.NotAnImage):
        asyncio.run(ocr.extract_text(b"just some words"))


def test_empty_bytes_are_not_an_image() -> None:
    with pytest.raises(ocr.NotAnImage):
        asyncio.run(ocr.extract_text(b""))


def test_more_than_three_megabytes_is_too_large() -> None:
    with pytest.raises(ocr.TooLarge):
        asyncio.run(ocr.extract_text(png_bytes() + b"0" * (ocr.MAX_BYTES + 1)))


def test_png_over_4000_pixels_is_too_large() -> None:
    with pytest.raises(ocr.TooLarge):
        asyncio.run(ocr.extract_text(png_bytes(width=4001, height=10)))


def test_jpeg_over_4000_pixels_is_too_large() -> None:
    with pytest.raises(ocr.TooLarge):
        asyncio.run(ocr.extract_text(jpeg_bytes(width=10, height=5000)))


def test_png_and_jpeg_sizes_are_read_from_the_header() -> None:
    assert ocr.png_size(png_bytes(1600, 900)) == (1600, 900)
    assert ocr.jpeg_size(jpeg_bytes(1600, 900)) == (1600, 900)


def test_a_1600_pixel_image_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeProcess(stdout=b"fine"))

    assert asyncio.run(ocr.extract_text(png_bytes(1600, 900))) == "fine"
    assert asyncio.run(ocr.extract_text(jpeg_bytes(1600, 900))) == "fine"


# --------------------------------------------------------------- temp files


def test_work_directory_is_gone_after_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(ocr, "_make_workdir", lambda: str(work))
    install(monkeypatch, FakeProcess(stdout=b"text"))

    asyncio.run(ocr.extract_text(png_bytes()))

    assert not work.exists() or not any(work.iterdir())


def test_work_directory_is_gone_after_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(ocr, "_make_workdir", lambda: str(work))
    install(monkeypatch, FakeProcess(returncode=2))

    with pytest.raises(ocr.OcrFailed):
        asyncio.run(ocr.extract_text(png_bytes()))

    assert not work.exists() or not any(work.iterdir())


# ------------------------------------------------------------------ no leaks


def test_logs_carry_counts_not_content(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    install(monkeypatch, FakeProcess(stdout=b"SECRET OTP 123456"))

    asyncio.run(ocr.extract_text(png_bytes()))

    messages = [record.getMessage() for record in caplog.records]
    assert any("chars=" in message for message in messages)
    assert all("SECRET" not in message for message in messages)
    assert all("123456" not in message for message in messages)


def test_failure_logs_carry_no_content(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    install(monkeypatch, FakeProcess(returncode=1))

    with pytest.raises(ocr.OcrFailed):
        asyncio.run(ocr.extract_text(png_bytes()))

    messages = [record.getMessage() for record in caplog.records]
    assert messages
    assert all("SECRET" not in message for message in messages)

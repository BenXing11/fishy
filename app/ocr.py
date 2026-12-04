"""Photo path: one image in, plain text out, using the Tesseract CLI.

There is no image library here on purpose. The browser downscales and
re-encodes the photo before upload, so what arrives is a small JPEG or PNG.
This module only checks the bytes, writes them to a private temp directory,
runs tesseract without a shell, and returns normalised text.

Images and text are never logged and never stored. The only things that reach
the log are a duration, a character count and an error type.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import struct
import tempfile
import time
from pathlib import Path

logger = logging.getLogger(__name__)

# Limits. The client already downscales to 1600 px and a small JPEG, so these
# only stop a direct API caller from sending something enormous.
MAX_BYTES = 3 * 1024 * 1024
MAX_SIDE_PIXELS = 4000
MAX_TEXT_CHARS = 2000
TIMEOUT_SECONDS = 20.0

# Tesseract runs in a single thread: the deploy target is a small instance and
# OCR is one request at a time anyway.
LANGUAGES = "eng+tam+hin"
OMP_THREAD_LIMIT = "1"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BLANK_RUN = re.compile(r"\n{3,}")


class OcrError(Exception):
    """Every failure this module reports, with the code the API returns."""

    code = "unreadable"
    status = 502


class NotAnImage(OcrError):
    code = "not_an_image"
    status = 415


class TooLarge(OcrError):
    code = "too_large"
    status = 413


class OcrUnavailable(OcrError):
    code = "unavailable"
    status = 503


class OcrTimeout(OcrError):
    code = "timeout"
    status = 504


class OcrFailed(OcrError):
    code = "unreadable"
    status = 502


def image_kind(data: bytes) -> str | None:
    """Return "png" or "jpeg" from the magic bytes, or None.

    The content type header is never trusted: it is supplied by the caller.
    """
    if data.startswith(PNG_MAGIC):
        return "png"
    if data.startswith(JPEG_MAGIC):
        return "jpeg"
    return None


def png_size(data: bytes) -> tuple[int, int] | None:
    """Width and height from the PNG IHDR chunk."""
    if len(data) < 24:
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """Width and height from the first JPEG start-of-frame marker."""
    index = 2
    end = len(data)

    while index + 4 <= end:
        if data[index] != 0xFF:
            index += 1
            continue

        marker = data[index + 1]
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7 or marker == 0x01:
            index += 2
            continue

        length = struct.unpack(">H", data[index + 2 : index + 4])[0]
        if length < 2:
            return None

        is_frame = 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC)
        if is_frame:
            if index + 9 > end:
                return None
            height, width = struct.unpack(">HH", data[index + 5 : index + 9])
            return width, height

        index += 2 + length

    return None


def normalise(raw: str) -> str:
    """Tidy tesseract's output and cap it at MAX_TEXT_CHARS.

    Control characters go, trailing spaces go, runs of blank lines collapse to
    one blank line, and the result is trimmed.
    """
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = _BLANK_RUN.sub("\n\n", text)
    return text.strip()[:MAX_TEXT_CHARS].strip()


def _make_workdir() -> str:
    """A private directory for the image. Replaced in tests."""
    return tempfile.mkdtemp(prefix="fishy-ocr-")


def _check(data: bytes) -> str:
    """Validate the bytes and return the image kind."""
    if len(data) > MAX_BYTES:
        raise TooLarge()
    if not data:
        raise NotAnImage()

    kind = image_kind(data)
    if kind is None:
        raise NotAnImage()

    size = png_size(data) if kind == "png" else jpeg_size(data)
    if size is not None and max(size) > MAX_SIDE_PIXELS:
        raise TooLarge()

    return kind


async def extract_text(data: bytes) -> str:
    """Run tesseract on one image and return the text it read.

    Raises OcrError subclasses for every failure; never returns a guess.
    """
    started = time.monotonic()
    _check(data)

    tesseract = shutil.which("tesseract")
    if tesseract is None:
        logger.warning("ocr unavailable: tesseract not on PATH")
        raise OcrUnavailable()

    workdir = _make_workdir()
    try:
        # A fixed name: nothing from the upload ever becomes a path.
        image_path = Path(workdir) / "photo"
        image_path.write_bytes(data)

        env = os.environ.copy()
        env["OMP_THREAD_LIMIT"] = OMP_THREAD_LIMIT

        try:
            process = await asyncio.create_subprocess_exec(
                tesseract,
                str(image_path),
                "stdout",
                "-l",
                LANGUAGES,
                "--psm",
                "6",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        except OSError:
            logger.warning("ocr failed: could not start tesseract")
            raise OcrUnavailable() from None

        try:
            stdout, _ = await asyncio.wait_for(
                process.communicate(), timeout=TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            logger.warning("ocr timeout after %.1fs", time.monotonic() - started)
            raise OcrTimeout() from None

        if process.returncode != 0:
            logger.warning("ocr failed: exit %s", process.returncode)
            raise OcrFailed()

        text = normalise(stdout.decode("utf-8", errors="replace"))
    finally:
        # The image goes as soon as tesseract is done, or as soon as it fails.
        shutil.rmtree(workdir, ignore_errors=True)

    logger.info(
        "ocr ok chars=%d seconds=%.2f",
        len(text),
        time.monotonic() - started,
    )
    return text

r"""One-off script: make the OCR fixture images.

Not part of the app and not a dependency. It writes HTML pages, renders them
with headless Edge, and saves the screenshots as PNGs next to this file.

    .\.venv\Scripts\python.exe tests\fixtures\make_fixtures.py

Edge is only needed to re-create the images. The PNGs themselves are committed,
so the test suite never calls a browser.

ocr-sample.png        1000x420   English, the one the test asserts on
ocr-sample-tamil.png  1000x420   Tamil, for the manual and container checks
ocr-big.png           1600x1200  screenshot-style, the largest the client sends
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FONT = ROOT / "static" / "fonts" / "noto-sans-tamil.woff2"

EDGE_CANDIDATES = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]

BIG_LINES = [
    "Dear customer, your bank KYC has expired.",
    "Your account will be blocked today.",
    "Update now: http://bank-kyc-update.xyz/login",
    "Rs 1,200.00 debited from your account ending 4321.",
    "If this was not you, call the number on your card.",
    "Never share your OTP with anyone.",
    "123456 is your OTP for the payment of Rs 850.",
    "This is CBI. You are under digital arrest.",
    "Stay on this video call and do not tell anyone.",
    "Transfer Rs 50,000 to verify your account.",
]

PAGES = {
    "ocr-sample.png": (
        "en",
        [
            "OTP 123456 is your code.",
            "Do not share it with anyone.",
            "Your account will be blocked today.",
        ],
        (1000, 420),
    ),
    "ocr-sample-tamil.png": (
        "ta",
        [
            "உங்கள் வங்கி KYC காலாவதியானது.",
            "இன்று கணக்கு முடக்கப்படும்.",
            "இப்போது புதுப்பிக்கவும்.",
        ],
        (1000, 420),
    ),
    "ocr-big.png": ("en", BIG_LINES, (1600, 1200)),
}


def html_for(lang: str, lines: list[str]) -> str:
    body = "\n".join(f"<p>{line}</p>" for line in lines)
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<style>
  @font-face {{
    font-family: "Fixture";
    src: url("file:///{FONT.as_posix()}") format("woff2");
  }}
  body {{
    margin: 0;
    padding: 28px 32px;
    background: #ffffff;
    color: #111111;
    font-family: "Fixture", "Nimbus Sans", Arial, sans-serif;
    font-size: 30px;
    line-height: 1.6;
  }}
  p {{ margin: 0 0 10px; }}
</style>
</head>
<body>{body}</body>
</html>
"""


def find_edge() -> Path:
    for candidate in EDGE_CANDIDATES:
        if candidate.exists():
            return candidate
    sys.exit("Edge was not found; pass the path in EDGE_CANDIDATES.")


def render(
    edge: Path, name: str, lang: str, lines: list[str], size: tuple[int, int]
) -> None:
    with tempfile.TemporaryDirectory() as work:
        page = Path(work) / "page.html"
        page.write_text(html_for(lang, lines), encoding="utf-8")

        target = HERE / name
        subprocess.run(
            [
                str(edge),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                f"--screenshot={target}",
                f"--window-size={size[0]},{size[1]}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=90,
        )

    data = target.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        sys.exit(f"{name} is not a PNG")
    print(f"{name}: {len(data)} bytes, {size[0]}x{size[1]}")


def main() -> None:
    edge = find_edge()
    for name, (lang, lines, size) in PAGES.items():
        render(edge, name, lang, lines, size)


if __name__ == "__main__":
    main()

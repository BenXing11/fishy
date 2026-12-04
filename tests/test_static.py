import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schema import FailSafeResponse, Language, Source, Verdict, VerdictResult

client = TestClient(app)

STATIC = Path(__file__).resolve().parent.parent / "static"


def contrast_ratio(foreground: str, background: str) -> float:
    def channel(value: float) -> float:
        value = value / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    def luminance(hex_colour: str) -> float:
        raw = hex_colour.lstrip("#")
        red, green, blue = (int(raw[i : i + 2], 16) for i in (0, 2, 4))
        return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)

    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def colour_tokens() -> dict[str, str]:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(.*?)\}", css, re.S)
    assert root is not None, "styles.css has no :root block"
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})", root.group(1)))


# Every text/background pair the stylesheet actually paints.
TEXT_PAIRS = [
    ("text", "bg"),
    ("text", "surface"),
    ("text", "dont-trust-bg"),
    ("text", "be-careful-bg"),
    ("text", "looks-fine-bg"),
    ("text", "not-sure-bg"),
    ("muted", "bg"),
    ("muted", "surface"),
    ("muted", "dont-trust-bg"),
    ("muted", "be-careful-bg"),
    ("muted", "looks-fine-bg"),
    ("muted", "not-sure-bg"),
    ("primary-text", "primary"),
    ("primary", "bg"),
    ("primary", "surface"),
    ("dont-trust", "dont-trust-bg"),
    ("be-careful", "be-careful-bg"),
    ("looks-fine", "looks-fine-bg"),
    ("not-sure", "not-sure-bg"),
    ("focus", "bg"),
    ("focus", "surface"),
    ("focus", "dont-trust-bg"),
    ("focus", "be-careful-bg"),
    ("focus", "looks-fine-bg"),
    ("focus", "not-sure-bg"),
]


def test_colour_tokens_are_present() -> None:
    tokens = colour_tokens()

    for name in (
        "bg",
        "surface",
        "text",
        "muted",
        "primary",
        "primary-text",
        "focus",
        "dont-trust",
        "be-careful",
        "looks-fine",
        "not-sure",
    ):
        assert name in tokens, f"missing colour token --{name}"


@pytest.mark.parametrize(("foreground", "background"), TEXT_PAIRS)
def test_text_pairs_meet_7_to_1(foreground: str, background: str) -> None:
    tokens = colour_tokens()
    ratio = contrast_ratio(tokens[foreground], tokens[background])

    assert ratio >= 7.0, (
        f"--{foreground} on --{background} is {ratio:.2f}:1, below 7:1"
    )


def test_body_text_is_at_least_20px_and_scales() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    assert "font-size: 20px" in css
    assert 'html[data-size="large"]' in css
    assert 'html[data-size="xlarge"]' in css


def test_home_page_is_served() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Fishy?" in response.text
    assert "Wait, Check First" in response.text


def test_static_shell_files_are_served() -> None:
    for path in (
        "/styles.css",
        "/app.js",
        "/check.js",
        "/nav.js",
        "/voice.js",
        "/verdict.js",
        "/i18n.js",
        "/sw.js",
        "/offline.html",
        "/tests.html",
        "/icons/icon.svg",
        "/icons/icon-192.png",
        "/icons/icon-512.png",
        "/fonts/noto-sans-tamil.woff2",
    ):
        assert client.get(path).status_code == 200, f"{path} is not served"


def test_manifest_has_the_required_fields() -> None:
    response = client.get("/manifest.json")

    assert response.status_code == 200
    manifest = response.json()
    assert manifest["name"] == "Fishy?"
    assert manifest["short_name"] == "Fishy"
    assert manifest["start_url"] == "/"
    assert manifest["display"] == "standalone"
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", manifest["theme_color"])
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", manifest["background_color"])

    sizes = {icon["sizes"] for icon in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])


def test_service_worker_never_touches_check() -> None:
    source = (STATIC / "sw.js").read_text(encoding="utf-8")

    assert 'request.method !== "GET"' in source
    assert 'url.pathname === "/check"' in source
    assert "offline.html" in source


def test_service_worker_passes_health_through_and_caches_the_retry_module() -> None:
    source = (STATIC / "sw.js").read_text(encoding="utf-8")

    # A cached /health would answer the warm-up request from disk and never
    # wake the host, which is the only thing that request is for.
    assert 'url.pathname === "/health"' in source
    # app.js imports check.js and nav.js, so a missing copy breaks the app
    # offline.
    assert '"/check.js"' in source
    assert '"/nav.js"' in source


def test_every_screen_but_home_has_a_way_back() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")

    # A screen with no exit forces a reload, which loses the message.
    exits = {
        "paste": 'id="paste-back"',
        "checking": 'id="checking-stop"',
        "reading": 'id="reading-stop"',
        "speaking": 'id="speaking-back"',
        "confirm": 'id="confirm-back"',
        "problem": 'id="problem-back"',
        "verdict": 'id="check-another"',
    }

    for screen, control in exits.items():
        assert f'id="screen-{screen}"' in html, f"{screen} screen missing"
        assert control in html, f"{screen} has no way back"


def test_the_verdict_screen_always_offers_another_check() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    # "Tell my family" is the main action on dont_trust, but it must never be
    # the only one: a person with nobody to message would be stuck.
    assert 'checkAnother.hidden = key === "dont_trust"' not in source
    assert "checkAnother.hidden = false" in source


def test_navigation_uses_real_history_entries() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    nav = (STATIC / "nav.js").read_text(encoding="utf-8")

    # The phone's own Back gesture must move between screens, not leave the app.
    assert 'window.addEventListener("popstate", onPopState)' in source
    assert "window.history.pushState" in source
    assert "window.history.replaceState" in source
    assert "window.history.back()" in source
    assert "export function stackAt" in nav
    assert "export function canGoBack" in nav


def test_a_stopped_check_cannot_show_a_verdict() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    # A late answer must not drag the person to a screen they backed out of.
    assert "run.cancelled" in source
    assert "checkRun.abort.abort()" in source
    assert "photoRun.abort.abort()" in source


def test_voice_path_is_wired_up() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    worker = (STATIC / "sw.js").read_text(encoding="utf-8")

    assert 'id="screen-speaking"' in html
    assert 'id="speaking-action"' in html
    assert 'id="speech-live"' in html
    assert "speak: true" in source
    assert '$("#go-speak").addEventListener("click", startVoice)' in source
    assert "voiceLanguage(state.language)" in source
    assert "voiceModeForError(event.error)" in source
    assert "recognition.abort()" in source
    assert '"/voice.js"' in worker


def test_the_confirm_screen_says_how_the_text_arrived() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    # The photo and voice paths share one confirm screen; the heading must
    # never claim a photo when the words were spoken.
    assert 'state.confirmOrigin = "photo"' in source
    assert 'state.confirmOrigin = "voice"' in source
    assert "strings().photo.confirmHeading" in source
    assert "copy.speak.confirmHeading" in source


def test_voice_never_checks_without_confirmation() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    # A transcript is shown on the confirm screen first. Recognition ends by
    # accepting the words, never by calling the check directly.
    accept = source.split("function acceptSpeech", 1)[1].split("function cancelVoice", 1)[0]
    assert 'show("confirm"' in accept
    assert "runCheck(" not in accept


def test_app_warms_up_and_retries_once() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    check_source = (STATIC / "check.js").read_text(encoding="utf-8")

    assert 'fetch("/health"' in source
    assert "warmUp()" in source
    assert "checkMessage({" in source
    assert "45000" in check_source
    assert "3000" in check_source
    assert "8000" in check_source


def test_offline_page_is_bilingual() -> None:
    html = (STATIC / "offline.html").read_text(encoding="utf-8")

    assert "offline" in html.lower()
    assert 'lang="ta"' in html


def test_verdict_icons_cover_every_state() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")

    for icon in ("dont_trust", "be_careful", "looks_fine", "not_sure", "failsafe"):
        assert f'data-icon="{icon}"' in html


def test_app_sends_the_text_field_the_api_expects() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert "JSON.stringify({ text, language: state.language })" in source


def test_photo_path_is_wired_up() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'accept="image/*"' in html
    assert 'id="screen-reading"' in html
    assert 'id="screen-confirm"' in html
    assert 'id="screen-problem"' in html
    assert 'maxlength="2000"' in html
    assert "photo: true" in source
    assert 'fetch("/ocr"' in source


def test_every_ocr_error_code_has_a_sentence_in_both_languages() -> None:
    from app import ocr

    source = (STATIC / "i18n.js").read_text(encoding="utf-8")
    english = source.split("ta: {")[0]
    block = re.search(r"errors:\s*\{(.*?)\n      \}", english, re.S)
    assert block is not None, "i18n.js has no photo error block"

    keys = set(re.findall(r"(\w+):", block.group(1)))
    server_codes = {
        "busy",
        *(cls.code for cls in (ocr.NotAnImage, ocr.TooLarge, ocr.OcrUnavailable, ocr.OcrTimeout, ocr.OcrFailed)),
    }

    assert server_codes <= keys, f"no sentence for {sorted(server_codes - keys)}"


def test_check_still_works_behind_the_static_mount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: VerdictResult(
            verdict=Verdict.LOOKS_FINE,
            reason="No warning signs found.",
            next_step="This is not a guarantee.",
            language=Language.EN,
            source=Source.LLM,
        ),
    )

    response = client.post(
        "/check",
        json={"text": "Please share the OTP you received.", "language": "en"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "dont_trust"
    assert set(body) == {
        "verdict",
        "reason",
        "next_step",
        "language",
        "source",
        "immediate_action",
        "red_flags",
    }


def test_check_fail_safe_still_works_behind_the_static_mount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: FailSafeResponse(language=language),
    )

    response = client.post("/check", json={"text": "hello", "language": "ta"})

    assert response.status_code == 200
    assert response.json()["error"] == "could_not_check"


def test_manifest_is_valid_json_on_disk() -> None:
    manifest = json.loads((STATIC / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["icons"]


def test_home_actions_carry_an_icon_and_a_hint() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")

    assert 'data-i18n="home.intro"' in html
    for button, hint in (
        ("go-paste", "home.pasteHint"),
        ("go-photo", "home.photoHint"),
        ("go-speak", "home.speakHint"),
    ):
        block = html.split(f'id="{button}"', 1)[1].split("</button>", 1)[0]
        # The icon is decoration; the accessible name is the label plus hint.
        assert 'aria-hidden="true"' in block, button
        assert f'data-i18n="{hint}"' in block, button


def test_examples_are_above_the_form_and_the_way_back() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")

    assert html.index('id="example-list"') < html.index('id="paste-form"')
    assert html.index('id="paste-form"') < html.index('id="paste-back"')
    assert 'id="examples-toggle"' in html


def test_clipboard_has_a_visible_fallback() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'id="paste-clipboard"' in html
    assert 'id="clipboard-note"' in html
    assert 'role="status"' in html
    assert "navigator.clipboard.readText()" in source
    assert "copy.paste.clipboardFailed" in source
    assert "copy.paste.clipboardEmpty" in source
    assert "messageInput.focus()" in source


def test_danger_only_help_block_is_wired() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'href="tel:1930"' in html
    assert "https://cybercrime.gov.in" in html
    assert 'target="_blank"' in html
    assert 'rel="noopener"' in html
    assert "helpBlock.hidden = !isDontTrust" in source
    assert "verdictImmediate.hidden = !action" in source


def test_the_why_block_falls_back_to_one_sentence() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert "verdictReason.hidden = flags.length > 0" in source
    assert "verdictFlags.hidden = flags.length === 0" in source


def test_family_share_has_a_fallback() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert "https://wa.me/?text=" in source
    assert "navigator.share" in source
    assert "navigator.clipboard.writeText" in source
    assert 'id="family-note"' in html
    assert "copy.verdict.familyCopied" in source
    assert "copy.verdict.familyFailed" in source


def test_the_topbar_group_labels_are_translated() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'data-i18n-aria="languageLabel"' in html
    assert 'data-i18n-aria="textSizeLabel"' in html
    assert 'document.querySelectorAll("[data-i18n-aria]")' in source
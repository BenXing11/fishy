import json
import re
import shutil
import subprocess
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


def test_body_text_is_at_least_20px() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    assert "font-size: 20px" in css
    assert "data-size" not in css


def test_the_text_size_control_is_gone() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")

    assert "data-size" not in html
    assert "textSize" not in i18n
    assert "STORAGE_SIZE" not in source


def test_each_home_button_has_an_icon_and_a_label() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")

    for button, key in (
        ("go-paste", "home.paste"),
        ("go-photo", "home.photo"),
        ("go-speak", "home.speak"),
    ):
        block = re.search(rf'<button[^>]*id="{button}".*?</button>', html, re.S)
        assert block is not None, f"{button} is missing"
        markup = block.group(0)
        assert "<svg" in markup and 'aria-hidden="true"' in markup, (
            f"{button} has no decorative icon"
        )
        # The label lives in its own span. Putting data-i18n on the button
        # would make translation overwrite the icon with textContent.
        assert re.search(rf'<span[^>]*data-i18n="{re.escape(key)}"', markup), (
            f"{button} has no translatable label span"
        )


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
        "/fonts/inter-latin.woff2",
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


def test_returning_home_clears_the_message_fields() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    paint = source.split("function paint(", 1)[1].split("function show(", 1)[0]
    home = paint.split('if (name === "home") {', 1)[1].split("}", 1)[0]

    # The phone's Back key repaints home, so no text may survive there.
    assert 'messageInput.value = ""' in home
    assert 'confirmText.value = ""' in home
    assert "clearError()" in home


def test_a_programmatic_heading_focus_draws_no_ring() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    # paint() focuses a heading for screen readers. The control ring belongs on
    # controls, not on the heading it lands on after a phone Back.
    assert 'h1[tabindex="-1"]:focus-visible' in css
    assert "outline: none" in css


def test_the_verdict_card_is_flat() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    card = css.split(".verdict-card {", 1)[1].split("}", 1)[0]

    # Only the header band is tinted; the answer sits on the page itself.
    assert "background: none;" in card
    assert "border: 0;" in card


def test_every_verdict_state_paints_its_band() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    # "failsafe" is the error state: no verdict word, so it takes the slate tint.
    states = (
        ("dont_trust", "dont-trust"),
        ("be_careful", "be-careful"),
        ("looks_fine", "looks-fine"),
        ("not_sure", "not-sure"),
        ("failsafe", "not-sure"),
    )

    for state, token in states:
        selector = f'[data-verdict="{state}"] .verdict-head'
        assert selector in css, f"{state} has no header band"
        rule = css.split(selector, 1)[1].split("}", 1)[0]
        assert f"background: var(--{token}-bg);" in rule, f"{state} band tint"
        assert f"color: var(--{token});" in rule, f"{state} ink"


def test_the_verdict_text_breathes() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    head = css.split(".block-head {", 1)[1].split("}", 1)[0]
    heading = css.split(".block h2 {", 1)[1].split("}", 1)[0]
    body = css.split(".block p {", 1)[1].split("}", 1)[0]

    # The spacing sits on the row that holds the heading and its listen controls,
    # so both share the one 24px gap above and the 8px below.
    assert "margin: 24px 0 8px;" in head
    assert "color: var(--primary);" in heading
    assert "font-size: 22px;" in heading
    assert "font-weight: 700;" in heading

    assert "font-size: 20px;" in body
    assert "font-weight: 400;" in body
    assert "line-height: 1.5;" in body
    assert "color: var(--text);" in body


def test_looks_fine_leaves_out_the_explanation() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    # On this verdict the reason can only say the heading again, so the block is
    # left out and the caution under the answer carries the warning instead.
    assert 'reasonBlock.hidden = key === "looks_fine";' in source
    assert 'guarantee.hidden = key !== "looks_fine";' in source


def test_the_spoken_answer_follows_the_screen() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    # A line hidden on screen must not be read out either, and the caution that
    # is on screen must be, so the reader hears "this is not a guarantee".
    assert "if (!reasonBlock.hidden)" in source
    assert "if (!guarantee.hidden)" in source


def test_the_explanation_heading_is_plain_words() -> None:
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")

    assert 'why: "Explanation"' in i18n
    assert 'why: "விளக்கம்"' in i18n
    assert 'why: "Why"' not in i18n


def test_the_answer_offers_a_way_home_except_on_dont_trust() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    actions = html.split('<div class="verdict-actions">', 1)[1].split("</div>", 1)[0]
    assert actions.index('id="check-another"') < actions.index('id="verdict-back"')
    assert 'data-i18n="verdict.back"' in actions

    # The screen where "Tell my family" is the main offer keeps two buttons.
    assert "verdictBack.hidden = familyIsMain;" in source
    assert 'verdictBack.addEventListener("click", goHome)' in source


def test_back_from_the_answer_returns_to_the_start() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    home = source.split("function goHome()", 1)[1].split("\nfunction ", 1)[0]

    # One jump to the first history entry, so Back from home still leaves the
    # app rather than landing on the screen that fed the message.
    assert "window.history.go(-(navStack.length - 1))" in home
    assert "paint(ROOT, true)" in home


def test_the_answer_back_label_is_in_both_languages() -> None:
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    english = i18n.split("en: {", 1)[1].split("ta: {", 1)[0]
    tamil = i18n.split("ta: {", 1)[1]

    en_verdict = english.split("verdict: {", 1)[1].split("familyMessage", 1)[0]
    ta_verdict = tamil.split("verdict: {", 1)[1].split("familyMessage", 1)[0]
    assert 'back: "Back"' in en_verdict
    assert 'back: "பின்செல்"' in ta_verdict


def test_the_speaking_buttons_cannot_touch() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    # They are the only stacked buttons in the app without a gap, which made the
    # rounded corners overlap and read as one button on top of another.
    for rule in ("#speaking-action", "#speaking-back"):
        body = css.split(f"{rule} {{", 1)[1].split("}", 1)[0]
        assert "margin-top:" in body, f"{rule} sits flush against the button above it"


def test_the_family_action_comes_before_another_check() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    actions = html.split('<div class="verdict-actions">', 1)[1].split("</div>", 1)[0]

    # Tell my family is the main offer on dont_trust; the way out sits below it.
    assert actions.index('id="family-link"') < actions.index('id="check-another"')


def test_both_read_controls_live_on_the_answer() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    bar = html.split("<header", 1)[1].split("</header>", 1)[0]
    assert 'id="replay"' not in bar
    assert 'id="reload"' not in bar

    card = html.split('id="verdict-card"', 1)[1].split("</section>", 1)[0]
    assert 'id="reason-head"' in card
    assert 'id="listen-group"' in card
    # Stop and replay are separate controls: one slash, one arrow.
    speaker = card.split('id="replay"', 1)[1].split("</button>", 1)[0]
    reload = card.split('id="reload"', 1)[1].split("</button>", 1)[0]
    assert 'data-i18n="photo.stopReading"' in speaker
    assert 'data-i18n="verdict.replay"' in reload
    assert 'aria-hidden="true"' in speaker
    assert 'aria-hidden="true"' in reload

    # Every verdict shows the pair: the reason, else the next step, else band.
    assert "listenHost.append(listenGroup);" in source
    assert 'key === "looks_fine"' in source
    assert 'listenGroup.hidden = name !== "verdict"' in source


def test_each_read_control_is_a_compact_target() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    group = css.split(".listen-group {", 1)[1].split("}", 1)[0]
    button = css.split(".listen {", 1)[1].split("}", 1)[0]

    assert "display: flex;" in group
    # No gap: the icons themselves are pushed to the shared edge, so the pair
    # reads as one cluster instead of two islands.
    assert "gap: 0;" in group
    assert "width: 40px;" in button
    assert "height: 56px;" in button
    assert "justify-content: flex-end;" in button


def test_the_speaker_is_the_last_control() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    group = html.split('id="listen-group"', 1)[1].split("</div>", 1)[0]

    # Left to right: replay, then stop at the right end of the line.
    assert group.index('id="reload"') < group.index('id="replay"')


def test_the_reload_icon_is_drawn_at_the_speaker_weight() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    reload = css.split(".listen-reload svg {", 1)[1].split("}", 1)[0]
    speaker = css.split(".listen svg {", 1)[1].split("}", 1)[0]

    # 2 units of a 24 viewBox at 22px is the same 1.88px as 5 units of the
    # speaker's 64 viewBox at 24px.
    assert "stroke-width: 2;" in reload
    assert "width: 22px;" in reload
    assert "stroke-width: 5;" in speaker
    assert "width: 24px;" in speaker


def test_the_secondary_button_is_light() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    button = css.split(".btn {", 1)[1].split("}", 1)[0]
    secondary = css.split(".btn-secondary {", 1)[1].split("}", 1)[0]

    assert "min-height: var(--target);" in button
    assert "--target: 56px;" in css
    assert "border: 1px solid var(--control-border);" in secondary
    assert "--control-border: #cccccc;" in css
    # Both button weights share one corner, and it is the smaller control radius.
    assert "border-radius: var(--radius-control);" in button
    assert "--radius-control: 8px;" in css
    assert "font-weight: 700;" in button


def test_every_verdict_icon_is_the_same_octagon() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    icons = html.split('id="verdict-icon"', 1)[1].split("</span>", 1)[0]

    octagon = "M56 41.9 42 56H22L8 41.9V22.1L22 8h20l14 14.1z"
    for name in ("dont_trust", "be_careful", "looks_fine", "not_sure", "failsafe"):
        block = icons.split(f'data-icon="{name}"', 1)[1].split("</svg>", 1)[0]
        assert octagon in block, f"{name} is not framed by the octagon"
        # The ring is the only frame; no leftover circle or triangle.
        assert "<circle" not in block, f"{name} still draws a circle"
        assert "<path d=\"M32 6l26 48H6z\"" not in block, f"{name} still draws a triangle"

    # 2px of stroke at the 28px size, so the ring stays thin like the design.
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    icon = css.split(".verdict-icon {", 1)[1].split("}", 1)[0]
    svg = css.split(".verdict-icon svg {", 1)[1].split("}", 1)[0]
    assert "width: 28px;" in icon
    assert "height: 28px;" in icon
    assert "stroke-width: 4.5;" in svg


def test_the_english_font_is_bundled_and_leaves_tamil_alone() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")

    face = css.split('font-family: "Inter";', 1)[1].split("}", 1)[0]
    assert 'src: url("/fonts/inter-latin.woff2")' in face
    # Latin only: a Tamil message opened from the English screen still falls
    # through to Noto Sans Tamil instead of rendering in a font without it.
    assert "unicode-range: U+0000-00FF" in face
    assert 'href="/fonts/inter-latin.woff2"' in html

    assert '--font-en: "Inter", "Noto Sans Tamil"' in css
    # Tamil screens keep the Tamil font first.
    tamil = css.split("--font-ta:", 1)[1].split(";", 1)[0].strip()
    assert tamil.startswith('"Noto Sans Tamil"')


def test_the_active_language_is_navy() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    active = css.split('.segment[aria-pressed="true"] {', 1)[1].split("}", 1)[0]

    assert "background: var(--primary);" in active
    assert "color: var(--primary-text);" in active


def test_the_speaker_stops_and_the_reload_restarts() -> None:
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'replayButton.addEventListener("click", () => {' in source
    assert 'replayButton.getAttribute("aria-disabled")' in source
    assert 'reloadButton.addEventListener("click", speakResult);' in source
    # A start that is still waiting for the voice list is dropped if the person
    # stops first, so the answer cannot begin talking after the fact.
    assert "const run = ++speechRun;" in source
    assert "if (run !== speechRun)" in source
    assert "utterance.onend" in source
    assert "speechRun += 1;" in source


def test_the_stopped_speaker_is_slashed() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    speaker = html.split('id="replay"', 1)[1].split("</button>", 1)[0]
    assert '<path class="slash"' in speaker

    # Hidden while reading, drawn once it stops.
    assert ".listen .slash {" in css
    assert "display: none;" in css.split(".listen .slash {", 1)[1].split("}", 1)[0]
    assert "display: inline;" in css.split(
        ".listen.is-stopped .slash {", 1
    )[1].split("}", 1)[0]

    assert 'replayButton.classList.toggle("is-stopped", !reading);' in source
    assert 'replayButton.setAttribute("aria-disabled", String(!reading));' in source


def test_both_verdict_actions_stay_on_screen() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    body = css.split("body {", 1)[1].split("}", 1)[0]
    main = css.split(".container {", 1)[1].split("}", 1)[0]
    screen = css.split("#screen-verdict {", 1)[1].split("}", 1)[0]
    card = css.split(".verdict-card {", 1)[1].split("}", 1)[0]
    actions = css.split(".verdict-actions {", 1)[1].split("}", 1)[0]

    # The page is one screen tall and the answer is the only part that moves.
    assert "display: flex;" in body
    assert "flex-direction: column;" in body
    assert "height: 100dvh;" in body
    assert "flex: 1 1 auto;" in main
    assert "flex: 1 1 auto;" in screen
    assert "min-height: 0;" in screen
    assert "overflow-y: auto;" in card
    assert "min-height: 0;" in card

    # The actions are laid out after that height, so they cannot fall below it.
    assert "flex: 0 0 auto;" in actions
    assert "position: sticky;" not in actions
    assert "background: var(--bg);" in actions
    assert "border-top: 1px solid var(--hairline);" in actions


def test_the_language_label_is_shown_above_the_names() -> None:
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    setting = css.split(".setting {", 1)[1].split("}", 1)[0]
    label = css.split(".setting-label {", 1)[1].split("}", 1)[0]

    # The word is read on the screen now, as on the design: no clip-path hiding
    # it on a phone.
    assert "flex-direction: column;" in setting
    assert "align-items: flex-start;" in setting
    assert "color: var(--text);" in label
    assert "font-size: 0.9rem;" in label
    # The word is not in the list of things the phone hides to save a row.
    hidden = css.split("@media (max-width: 39.9rem) {", 1)[1]
    assert ".setting-label {" not in hidden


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


NODE = shutil.which("node")


def test_a_missing_tamil_string_falls_back_to_english() -> None:
    # Run the real module, not a copy of its rules: this is the path the
    # browser takes when a Tamil key is absent.
    if NODE is None:
        pytest.skip("node is not installed; the string fallback needs it")

    script = """
import fs from "node:fs";
const source = fs.readFileSync(__I18N_PATH__, "utf8");
const module_ = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);
const { STRINGS, stringsFor } = module_;

const missing = [];
const walk = (english, tamil, prefix) => {
  for (const key of Object.keys(english)) {
    if (!(key in tamil)) missing.push(prefix + key);
    const a = english[key];
    const b = tamil[key];
    if (
      a && typeof a === "object" && !Array.isArray(a) &&
      b && typeof b === "object" && !Array.isArray(b)
    ) {
      walk(a, b, prefix + key + ".");
    }
  }
};
walk(STRINGS.en, STRINGS.ta, "");

const merged = stringsFor("ta");
const undefinedKeys = [];
const scan = (node, prefix) => {
  for (const [key, value] of Object.entries(node)) {
    if (value === undefined) undefinedKeys.push(prefix + key);
    else if (value && typeof value === "object" && !Array.isArray(value)) {
      scan(value, prefix + key + ".");
    }
  }
};
scan(merged, "");

delete STRINGS.ta.paste.empty;
const afterDelete = stringsFor("ta").paste.empty;
STRINGS.ta.paste.empty = "   ";
const afterBlank = stringsFor("ta").paste.empty;

console.log(JSON.stringify({
  missing,
  undefinedKeys,
  afterDelete,
  afterBlank,
  unknownLanguageIsEnglish: stringsFor("hi") === STRINGS.en,
  englishIsShared: stringsFor("en") === STRINGS.en,
  tamilIsCopied: merged !== STRINGS.ta,
}));
"""

    script = script.replace("__I18N_PATH__", json.dumps((STATIC / "i18n.js").as_posix()))
    result = subprocess.run(
        [NODE, "--input-type=module", "-"],
        input=script,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout.strip().splitlines()[-1])

    assert report["missing"] == [], f"Tamil has no string for {report['missing']}"
    assert report["undefinedKeys"] == []
    assert report["afterDelete"] == "Please paste the message first."
    assert report["afterBlank"] == "Please paste the message first."
    assert report["unknownLanguageIsEnglish"] is True
    assert report["englishIsShared"] is True
    assert report["tamilIsCopied"] is True


def test_string_fallback_is_selected_in_one_place() -> None:
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    source = (STATIC / "app.js").read_text(encoding="utf-8")

    assert "export function stringsFor" in i18n
    assert "function withFallback" in i18n
    assert "stringsFor(" in source
    # Every screen goes through the fallback; no raw table lookup is left.
    assert "STRINGS[" not in source


def test_the_tamil_looks_fine_label_uses_the_safe_reason_wording() -> None:
    from app.rules import SAFE_REASON
    from app.schema import Language

    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    tamil = i18n.split("ta: {", 1)[1]
    match = re.search(r'looks_fine:\s*"([^"]+)"', tamil)

    assert match is not None, "i18n.js has no Tamil looks_fine label"
    # "No warning signs found", not the stronger "there are none".
    assert match.group(1) == SAFE_REASON[Language.TA].rstrip(".")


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
    assert set(body) == {"verdict", "reason", "next_step", "language", "source"}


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

import json
from pathlib import Path

import pytest

from app import rules
from app.rules import PATTERNS, check_rules
from app.schema import MAX_TEXT_LENGTH, Language, Source, Verdict


def test_knowledge_base_has_15_to_20_patterns() -> None:
    assert 15 <= len(PATTERNS) <= 20


def test_knowledge_base_rejects_text_over_the_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = {
        "id": "too_long",
        "severity": "be_careful",
        "match": {"any": ["test"]},
        "en": {"reason": "x" * (MAX_TEXT_LENGTH + 1), "next_step": "ok"},
        "ta": {"reason": "ok", "next_step": "ok"},
    }
    path = tmp_path / "kb.json"
    path.write_text(json.dumps([entry]), encoding="utf-8")
    monkeypatch.setattr(rules, "_KB_PATH", path)

    with pytest.raises(ValueError, match="too_long.en.reason"):
        rules._load_patterns()


def test_pattern_ids_are_unique_and_bilingual_copy_is_complete() -> None:
    ids = [pattern.id for pattern in PATTERNS]

    assert len(ids) == len(set(ids))
    for pattern in PATTERNS:
        for copy in (pattern.en, pattern.ta):
            assert copy.reason
            assert copy.next_step
            assert "!" not in copy.reason
            assert "!" not in copy.next_step


@pytest.mark.parametrize(
    "text",
    [
        "Please share the OTP you received to verify your account.",
        "Send me the OTP now.",
        "Your OTP is required. Share it with our agent.",
    ],
)
def test_otp_request_is_dont_trust(text: str) -> None:
    result = check_rules(text, Language.EN)

    assert result.verdict is Verdict.DONT_TRUST
    assert result.source is Source.RULES
    assert result.language is Language.EN


@pytest.mark.parametrize(
    "text",
    [
        "Never share your OTP with anyone. Your bank will never ask for it.",
        "Do not share your OTP. Our staff will never ask for it.",
        "Your OTP is confidential. Do not tell it to anyone.",
    ],
)
def test_legitimate_otp_warning_is_not_flagged(text: str) -> None:
    result = check_rules(text, Language.EN)

    assert result.verdict is Verdict.LOOKS_FINE


def test_tamil_otp_scam_is_dont_trust() -> None:
    result = check_rules("உங்கள் OTP-ஐ பகிரவும்", Language.TA)

    assert result.verdict is Verdict.DONT_TRUST
    assert result.language is Language.TA
    assert "OTP" in result.reason


def test_tamil_otp_warning_is_not_flagged() -> None:
    result = check_rules("உங்கள் OTP-ஐ யாருக்கும் பகிர வேண்டாம்", Language.TA)

    assert result.verdict is Verdict.LOOKS_FINE


def test_urgency_plus_secrecy_is_be_careful() -> None:
    result = check_rules("Do not tell anyone. Send the money immediately.", Language.EN)

    assert result.verdict is Verdict.BE_CAREFUL


def test_suspicious_link_is_be_careful() -> None:
    result = check_rules("Check your account here: http://bit.ly/abc123", Language.EN)

    assert result.verdict is Verdict.BE_CAREFUL


def test_strictest_match_wins() -> None:
    result = check_rules(
        "Share your OTP now or your account will be blocked. http://bit.ly/x",
        Language.EN,
    )

    assert result.verdict is Verdict.DONT_TRUST


def test_digital_arrest_is_dont_trust() -> None:
    result = check_rules(
        "This is CBI. A case has been filed against you. Join the video call and do not tell anyone.",
        Language.EN,
    )

    assert result.verdict is Verdict.DONT_TRUST


def test_lottery_prize_is_dont_trust() -> None:
    result = check_rules(
        "Congratulations. You have won a lottery prize of 25 lakh. Pay the processing fee to claim.",
        Language.EN,
    )

    assert result.verdict is Verdict.DONT_TRUST


def test_empty_text_is_not_sure() -> None:
    result = check_rules("   ", Language.EN)

    assert result.verdict is Verdict.NOT_SURE
    assert result.source is Source.RULES


def test_looks_fine_uses_required_english_wording() -> None:
    result = check_rules("See you at lunch tomorrow.", Language.EN)

    assert result.verdict is Verdict.LOOKS_FINE
    assert "No warning signs found" in result.reason
    assert "not a guarantee" in result.next_step


def test_looks_fine_uses_required_tamil_wording() -> None:
    result = check_rules("நாளை மதிய உணவுக்கு வருகிறேன்.", Language.TA)

    assert result.verdict is Verdict.LOOKS_FINE
    assert "எச்சரிக்கை அறிகுறிகள்" in result.reason
    assert result.language is Language.TA

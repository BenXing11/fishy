import pytest
from pydantic import ValidationError

from app.schema import (
    FAIL_SAFE_TEXT,
    FailSafeResponse,
    Language,
    Source,
    Verdict,
    VerdictPayload,
    VerdictResult,
)


def valid_result(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "verdict": "dont_trust",
        "reason": "It asks you to share the OTP sent to your phone.",
        "next_step": "Do not reply. Call your bank using the number on your card.",
        "language": "en",
        "source": "combined",
        "immediate_action": None,
        "red_flags": [],
    }
    data.update(overrides)
    return data


def test_valid_result_round_trips_to_exactly_seven_keys() -> None:
    result = VerdictResult.model_validate(valid_result())

    dumped = result.model_dump(mode="json")

    assert dumped == valid_result()
    assert list(dumped) == [
        "verdict",
        "reason",
        "next_step",
        "language",
        "source",
        "immediate_action",
        "red_flags",
    ]
    assert result.verdict is Verdict.DONT_TRUST
    assert result.language is Language.EN
    assert result.source is Source.COMBINED


@pytest.mark.parametrize("value", ["dont_trust", "be_careful", "looks_fine", "not_sure"])
def test_every_verdict_value_is_accepted(value: str) -> None:
    result = VerdictResult.model_validate(valid_result(verdict=value))

    assert result.verdict.value == value


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("verdict", "safe"),
        ("language", "fr"),
        ("source", "human"),
    ],
)
def test_unknown_enum_values_are_rejected(field: str, bad_value: str) -> None:
    with pytest.raises(ValidationError):
        VerdictResult.model_validate(valid_result(**{field: bad_value}))


def test_extra_key_is_rejected() -> None:
    with pytest.raises(ValidationError):
        VerdictResult.model_validate({**valid_result(), "confidence": 0.9})


@pytest.mark.parametrize("field", ["reason", "next_step"])
@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_text_is_rejected(field: str, blank: str) -> None:
    with pytest.raises(ValidationError):
        VerdictResult.model_validate(valid_result(**{field: blank}))


def test_llm_payload_has_only_five_keys() -> None:
    payload = {
        "verdict": "be_careful",
        "reason": "The link does not match the bank's address.",
        "next_step": "Open the bank app yourself instead of using the link.",
        "immediate_action": None,
        "red_flags": [],
    }

    parsed = VerdictPayload.model_validate(payload)

    assert parsed.model_dump(mode="json") == payload


def test_presentation_fields_default_to_empty() -> None:
    parsed = VerdictPayload.model_validate(
        {
            "verdict": "dont_trust",
            "reason": "It asks for your OTP.",
            "next_step": "Do not share it.",
        }
    )

    assert parsed.immediate_action is None
    assert parsed.red_flags == []


def test_flags_are_capped_at_three() -> None:
    parsed = VerdictPayload.model_validate(
        {
            "verdict": "dont_trust",
            "reason": "It asks for your OTP.",
            "next_step": "Do not share it.",
            "red_flags": ["one", "two", "three", "four"],
        }
    )

    assert parsed.red_flags == ["one", "two", "three"]


def test_one_flag_falls_back_to_no_list() -> None:
    parsed = VerdictPayload.model_validate(
        {
            "verdict": "dont_trust",
            "reason": "It asks for your OTP.",
            "next_step": "Do not share it.",
            "red_flags": ["only one"],
        }
    )

    assert parsed.red_flags == []


def test_unusable_flag_entries_are_dropped() -> None:
    parsed = VerdictPayload.model_validate(
        {
            "verdict": "dont_trust",
            "reason": "It asks for your OTP.",
            "next_step": "Do not share it.",
            "red_flags": ["a real flag", "", 7, "x" * 401, "another flag"],
        }
    )

    assert parsed.red_flags == ["a real flag", "another flag"]


def test_oversized_action_is_dropped() -> None:
    parsed = VerdictPayload.model_validate(
        {
            "verdict": "dont_trust",
            "reason": "It asks for your OTP.",
            "next_step": "Do not share it.",
            "immediate_action": "x" * 201,
        }
    )

    assert parsed.immediate_action is None


@pytest.mark.parametrize("trusted_field", [{"language": "ta"}, {"source": "combined"}])
def test_llm_payload_cannot_set_trusted_fields(trusted_field: dict[str, str]) -> None:
    payload = {
        "verdict": "be_careful",
        "reason": "The link does not match the bank's address.",
        "next_step": "Open the bank app yourself instead of using the link.",
        **trusted_field,
    }

    with pytest.raises(ValidationError):
        VerdictPayload.model_validate(payload)


def test_fail_safe_text_and_shape_are_exact() -> None:
    assert FAIL_SAFE_TEXT == "I couldn't check this. Don't act on it yet."

    response = FailSafeResponse(language="ta")

    assert response.model_dump(mode="json") == {
        "error": "could_not_check",
        "message": FAIL_SAFE_TEXT,
        "language": "ta",
    }

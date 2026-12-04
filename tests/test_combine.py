import pytest

from app.combine import check_message, combine
from app.rules import SAFE_NEXT_STEP, SAFE_REASON
from app.schema import (
    FAIL_SAFE_TEXT,
    FailSafeResponse,
    Language,
    Source,
    Verdict,
    VerdictResult,
)


def result(
    verdict: Verdict,
    language: Language = Language.EN,
    reason: str = "reason text",
    next_step: str = "next step text",
) -> VerdictResult:
    return VerdictResult(
        verdict=verdict,
        reason=reason,
        next_step=next_step,
        language=language,
        source=Source.RULES,
    )


def test_llm_cannot_downgrade_the_rules_layer() -> None:
    rules = result(Verdict.DONT_TRUST, reason="It asks for your OTP.")
    llm = result(Verdict.LOOKS_FINE, reason="Seems fine to me.")

    combined = combine(rules, llm)

    assert combined.verdict is Verdict.DONT_TRUST
    assert combined.reason == "It asks for your OTP."
    assert combined.source is Source.COMBINED


def test_llm_can_raise_the_verdict() -> None:
    rules = result(Verdict.LOOKS_FINE, reason="No warning signs found.")
    llm = result(Verdict.BE_CAREFUL, reason="The link looks shortened.")

    combined = combine(rules, llm)

    assert combined.verdict is Verdict.BE_CAREFUL
    assert combined.reason == "The link looks shortened."


@pytest.mark.parametrize(
    "rules_verdict",
    [Verdict.BE_CAREFUL, Verdict.NOT_SURE, Verdict.DONT_TRUST],
)
def test_looks_fine_needs_both_layers(rules_verdict: Verdict) -> None:
    combined = combine(result(rules_verdict), result(Verdict.LOOKS_FINE))

    assert combined.verdict is rules_verdict


@pytest.mark.parametrize(
    "llm_verdict",
    [Verdict.BE_CAREFUL, Verdict.NOT_SURE, Verdict.DONT_TRUST],
)
def test_looks_fine_needs_the_llm_to_agree(llm_verdict: Verdict) -> None:
    combined = combine(result(Verdict.LOOKS_FINE), result(llm_verdict))

    assert combined.verdict is llm_verdict


def test_both_layers_agreeing_on_looks_fine_uses_the_required_wording() -> None:
    combined = combine(result(Verdict.LOOKS_FINE), result(Verdict.LOOKS_FINE))

    assert combined.verdict is Verdict.LOOKS_FINE
    assert combined.reason == SAFE_REASON[Language.EN]
    assert combined.next_step == SAFE_NEXT_STEP[Language.EN]
    assert "No warning signs found" in combined.reason
    assert "not a guarantee" in combined.next_step


def test_tie_prefers_the_rules_wording() -> None:
    rules = result(Verdict.BE_CAREFUL, reason="Rules text.")
    llm = result(Verdict.BE_CAREFUL, reason="LLM text.")

    combined = combine(rules, llm)

    assert combined.reason == "Rules text."


def test_not_sure_is_stricter_than_looks_fine() -> None:
    combined = combine(result(Verdict.NOT_SURE), result(Verdict.LOOKS_FINE))

    assert combined.verdict is Verdict.NOT_SURE


def test_language_survives_the_combine_step() -> None:
    combined = combine(
        result(Verdict.LOOKS_FINE, language=Language.TA),
        result(Verdict.LOOKS_FINE, language=Language.TA),
    )

    assert combined.language is Language.TA
    assert combined.reason == SAFE_REASON[Language.TA]


def test_check_message_returns_fail_safe_when_the_llm_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: FailSafeResponse(language=language),
    )

    outcome = check_message("Share the OTP you received.", Language.TA)

    assert isinstance(outcome, FailSafeResponse)
    assert outcome.message == FAIL_SAFE_TEXT
    assert outcome.language is Language.TA


def test_check_message_combines_both_real_layers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: result(Verdict.LOOKS_FINE, language=language),
    )

    outcome = check_message("Please share the OTP you received.", Language.EN)

    assert isinstance(outcome, VerdictResult)
    assert outcome.verdict is Verdict.DONT_TRUST
    assert outcome.source is Source.COMBINED

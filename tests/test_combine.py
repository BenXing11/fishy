import pytest

from app.combine import check_message, combine, combine_with, evaluate
from app.rules import SAFE_NEXT_STEP, SAFE_REASON, check_rules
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
    # Said once, under the answer, not twice in a row.
    assert "not a guarantee" not in combined.next_step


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

    outcome = check_message("Your parcel will be delivered tomorrow.", Language.TA)

    assert isinstance(outcome, FailSafeResponse)
    assert outcome.message == FAIL_SAFE_TEXT
    assert outcome.language is Language.TA


def test_check_message_combines_both_layers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_rules",
        lambda text, language: result(Verdict.BE_CAREFUL, language=language),
    )
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: result(Verdict.LOOKS_FINE, language=language),
    )

    outcome = check_message("Any message.", Language.EN)

    assert isinstance(outcome, VerdictResult)
    assert outcome.verdict is Verdict.BE_CAREFUL
    assert outcome.source is Source.COMBINED


def test_rules_dont_trust_skips_the_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    def must_not_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("the LLM must not be called for a clear scam")

    monkeypatch.setattr("app.combine.check_llm", must_not_run)

    outcome = check_message("Please share the OTP you received.", Language.EN)

    assert isinstance(outcome, VerdictResult)
    assert outcome.verdict is Verdict.DONT_TRUST
    assert outcome.source is Source.COMBINED


@pytest.mark.parametrize("llm_verdict", list(Verdict))
def test_fast_path_matches_the_full_combine(
    monkeypatch: pytest.MonkeyPatch, llm_verdict: Verdict
) -> None:
    text = "Please share the OTP you received."
    rules = check_rules(text, Language.EN)
    assert rules.verdict is Verdict.DONT_TRUST

    expected = combine(rules, result(llm_verdict))
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda _text, language: result(llm_verdict, language=language),
    )

    assert check_message(text, Language.EN) == expected


def test_rules_dont_trust_survives_a_failed_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: FailSafeResponse(language=language),
    )

    outcome = check_message("Please share the OTP you received.", Language.TA)

    assert isinstance(outcome, VerdictResult)
    assert outcome.verdict is Verdict.DONT_TRUST
    assert outcome.language is Language.TA


def test_evaluate_keeps_a_rules_dont_trust_when_the_llm_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.combine.check_llm",
        lambda text, language: FailSafeResponse(language=language),
    )

    results = evaluate("Please share the OTP you received.", Language.EN)

    assert isinstance(results["llm"], FailSafeResponse)
    assert isinstance(results["combined"], VerdictResult)
    assert results["combined"].verdict is Verdict.DONT_TRUST


def test_combine_with_honours_the_fail_safe_for_other_verdicts() -> None:
    rules = result(Verdict.LOOKS_FINE)
    failed = FailSafeResponse(language=Language.EN)

    assert combine_with(rules, failed) == failed

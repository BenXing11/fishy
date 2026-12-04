"""Combine the two layers. The stricter verdict wins, always.

Hard rules from AGENTS.md:
- `looks_fine` only when both layers agree.
- No LLM output may make the final verdict less strict than the rules layer.
- If the LLM layer fails, the answer is the fail-safe, never a guess.
"""

from __future__ import annotations

from app.llm import check_llm
from app.rules import SAFE_NEXT_STEP, SAFE_REASON, check_rules
from app.schema import (
    VERDICT_RANK,
    FailSafeResponse,
    Language,
    Source,
    Verdict,
    VerdictResult,
)


def _presentation(
    winner: VerdictResult, llm: VerdictResult
) -> tuple[str | None, list[str]]:
    """Choose the immediate action and the red flags for the winning verdict.

    On a tie the rules wording wins, but the model's presentation is used: the
    verdicts agree, so its list describes the same danger and is more specific
    than anything a single KB entry can hold. When the rules are stricter than
    the model, only the rules text is trusted.
    """
    if winner.verdict in (Verdict.LOOKS_FINE, Verdict.NOT_SURE):
        return None, []

    source = llm if llm.verdict is winner.verdict else winner
    action = (
        source.immediate_action if winner.verdict is Verdict.DONT_TRUST else None
    )
    return action, list(source.red_flags)


def combine(
    rules: VerdictResult, llm: VerdictResult
) -> VerdictResult:
    """Return the stricter of the two verdicts, with that layer's wording.

    On a tie the rules text wins: it is curated, bounded, and cannot be talked
    into changing its mind by the message it is reading.
    """
    winner = llm if VERDICT_RANK[llm.verdict] > VERDICT_RANK[rules.verdict] else rules

    if winner.verdict is Verdict.LOOKS_FINE:
        return VerdictResult(
            verdict=Verdict.LOOKS_FINE,
            reason=SAFE_REASON[rules.language],
            next_step=SAFE_NEXT_STEP[rules.language],
            language=rules.language,
            source=Source.COMBINED,
        )

    action, flags = _presentation(winner, llm)
    return VerdictResult(
        verdict=winner.verdict,
        reason=winner.reason,
        next_step=winner.next_step,
        language=rules.language,
        source=Source.COMBINED,
        immediate_action=action,
        red_flags=flags,
    )


def combine_with(
    rules_result: VerdictResult, llm_result: VerdictResult | FailSafeResponse
) -> VerdictResult | FailSafeResponse:
    """Combine one rules result with one LLM result, honouring the fail-safe."""
    if isinstance(llm_result, FailSafeResponse):
        return llm_result
    return combine(rules_result, llm_result)


def evaluate(
    text: str, language: Language
) -> dict[str, VerdictResult | FailSafeResponse]:
    """One pass, all three answers: rules alone, LLM alone, and combined.

    The evaluation harness needs all three side by side, and must not pay for a
    second LLM call to get them. This is the only place that knows how the three
    relate, so the harness cannot drift from the app.
    """
    rules_result = check_rules(text, language)
    llm_result = check_llm(text, language)

    return {
        "rules": rules_result,
        "llm": llm_result,
        "combined": combine_with(rules_result, llm_result),
    }


def check_message(text: str, language: Language) -> VerdictResult | FailSafeResponse:
    """Run both layers and combine them. Never raises."""
    return evaluate(text, language)["combined"]

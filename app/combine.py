"""Combine the two layers. The stricter verdict wins, always.

Hard rules from AGENTS.md:
- `looks_fine` only when both layers agree.
- No LLM output may make the final verdict less strict than the rules layer.
- If the LLM layer fails, the answer is the fail-safe, never a guess.
"""

from __future__ import annotations

import logging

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

logger = logging.getLogger(__name__)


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

    return VerdictResult(
        verdict=winner.verdict,
        reason=winner.reason,
        next_step=winner.next_step,
        language=rules.language,
        source=Source.COMBINED,
    )


def combine_with(
    rules_result: VerdictResult, llm_result: VerdictResult | FailSafeResponse
) -> VerdictResult | FailSafeResponse:
    """Combine one rules result with one LLM result, honouring the fail-safe.

    A rules `dont_trust` is already the strictest verdict, so it stands even
    when the LLM layer failed. The fail-safe asks the person to wait; the rules
    layer has already found the scam in the message, so returning that is both
    stricter and more useful.
    """
    if rules_result.verdict is Verdict.DONT_TRUST:
        return combine(rules_result, rules_result)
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
    """Run both layers and combine them. Never raises.

    The model is skipped when the rules layer already returns `dont_trust`:
    that is the strictest verdict, no model output can raise it, and waiting
    for one would only delay an answer that is already decided.
    """
    language = Language(language)
    rules_result = check_rules(text, language)

    if rules_result.verdict is Verdict.DONT_TRUST:
        logger.info("check fast path: rules verdict=dont_trust")
        return combine(rules_result, rules_result)

    return combine_with(rules_result, check_llm(text, language))

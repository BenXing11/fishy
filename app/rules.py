"""Cheap, deterministic pattern checks for common India-specific scams.

The rules layer never sees an LLM. It returns the strictest matching rule, or
`looks_fine` when nothing matches. Combine later decides whether `looks_fine`
survives.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schema import (
    MAX_TEXT_LENGTH,
    VERDICT_RANK,
    Language,
    Source,
    Verdict,
    VerdictResult,
)

_KB_PATH = Path(__file__).parent / "kb" / "scam_patterns.json"


class LocalizedText(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=1)
    next_step: str = Field(min_length=1)


class MatchSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    all: list[str] = Field(default_factory=list)
    any: list[str] = Field(default_factory=list)
    all_groups: list[list[str]] = Field(default_factory=list)
    none: list[str] = Field(default_factory=list)
    regex_any: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_conditions(self) -> MatchSpec:
        if not (self.all or self.any or self.all_groups or self.regex_any):
            raise ValueError("a pattern needs at least one positive condition")
        if any(not group for group in self.all_groups):
            raise ValueError("all_groups cannot contain an empty group")
        for regex in self.regex_any:
            try:
                re.compile(regex)
            except re.error as exc:
                raise ValueError(f"invalid regex {regex!r}: {exc}") from exc
        return self


class Pattern(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    severity: Verdict
    match: MatchSpec
    en: LocalizedText
    ta: LocalizedText


def _load_patterns() -> tuple[Pattern, ...]:
    raw = json.loads(_KB_PATH.read_text(encoding="utf-8"))
    patterns = tuple(Pattern.model_validate(item) for item in raw)
    ids = [pattern.id for pattern in patterns]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate pattern id in scam_patterns.json")
    for pattern in patterns:
        for name, localized in (("en", pattern.en), ("ta", pattern.ta)):
            for field in ("reason", "next_step"):
                value = getattr(localized, field)
                if len(value) > MAX_TEXT_LENGTH:
                    raise ValueError(
                        f"{pattern.id}.{name}.{field} is {len(value)} characters, "
                        f"over the {MAX_TEXT_LENGTH} limit"
                    )
    return patterns


PATTERNS = _load_patterns()

SAFE_REASON = {
    Language.EN: "No warning signs found.",
    Language.TA: "எச்சரிக்கை அறிகுறிகள் எதுவும் கிடைக்கவில்லை.",
}
SAFE_NEXT_STEP = {
    Language.EN: "This is not a guarantee. If you are unsure, ask someone you trust.",
    Language.TA: "இது உத்தரவாதம் அல்ல. சந்தேகம் இருந்தால், நம்பிக்கையான ஒருவரிடம் கேளுங்கள்.",
}
_EMPTY_REASON = {
    Language.EN: "There is no message to check.",
    Language.TA: "சரிபார்க்க எந்தச் செய்தியும் இல்லை.",
}
_EMPTY_NEXT_STEP = {
    Language.EN: "Paste the message or take a photo first.",
    Language.TA: "முதலில் செய்தியை ஒட்டவும் அல்லது புகைப்படம் எடுக்கவும்.",
}

_WHITESPACE = re.compile(r"\s+")
_ASCII_TERM = re.compile(r"^[a-z0-9][a-z0-9 .'/-]*$")


def _normalize(text: str) -> str:
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFKC", text).casefold()).strip()


@lru_cache(maxsize=None)
def _ascii_term(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])")


def _has(text: str, term: str) -> bool:
    normalized = _normalize(term)
    if not normalized:
        return False
    if _ASCII_TERM.match(normalized):
        return _ascii_term(normalized).search(text) is not None
    return normalized in text


def _matches(pattern: Pattern, text: str) -> bool:
    spec = pattern.match
    if spec.all and not all(_has(text, term) for term in spec.all):
        return False
    if spec.any and not any(_has(text, term) for term in spec.any):
        return False
    if spec.all_groups and not all(
        any(_has(text, term) for term in group) for group in spec.all_groups
    ):
        return False
    if spec.none and any(_has(text, term) for term in spec.none):
        return False
    if spec.regex_any and not any(re.search(regex, text) for regex in spec.regex_any):
        return False
    return True


def check_rules(text: str, language: Language) -> VerdictResult:
    """Return the strictest rule match, or a cautious no-match result."""
    language = Language(language)
    normalized = _normalize(text)

    if not normalized:
        return VerdictResult(
            verdict=Verdict.NOT_SURE,
            reason=_EMPTY_REASON[language],
            next_step=_EMPTY_NEXT_STEP[language],
            language=language,
            source=Source.RULES,
        )

    best: Pattern | None = None
    for pattern in PATTERNS:
        if not _matches(pattern, normalized):
            continue
        if best is None or VERDICT_RANK[pattern.severity] > VERDICT_RANK[best.severity]:
            best = pattern

    if best is None:
        return VerdictResult(
            verdict=Verdict.LOOKS_FINE,
            reason=SAFE_REASON[language],
            next_step=SAFE_NEXT_STEP[language],
            language=language,
            source=Source.RULES,
        )

    localized = best.en if language is Language.EN else best.ta
    return VerdictResult(
        verdict=best.severity,
        reason=localized.reason,
        next_step=localized.next_step,
        language=language,
        source=Source.RULES,
    )

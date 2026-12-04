"""Cheap, deterministic pattern checks for common India-specific scams.

Three stages, all offline and all deterministic:

    1. KB patterns      one entry per known scam shape (app/kb/scam_patterns.json)
    2. injection floor  text aimed at the checker sets a `be_careful` floor
    3. strictest wins   the most severe match is returned

The rules layer never sees an LLM. It returns `looks_fine` when nothing matches,
and combine later decides whether `looks_fine` survives.

Matching runs on two normalised views of the text:

    flat  NFC, zero-width characters removed, casefolded, punctuation turned
          into spaces. Used for words and stems, so "துண்டிக்கப்படும்." and
          "OTP," behave like bare words.
    raw   the same, but punctuation is kept. Used for URLs, phone numbers,
          ".apk" and forged delimiter markers, which the flat view would destroy.

Tamil is matched by stem, not by whole phrase: "மின்" finds மின்சாரம் and
மின்வாரியம், "கட்டண" finds கட்டணம் and பதிவுக் கட்டணம். A stem that is also an
ordinary word ("திட்ட", "பணம்", "உறுதி") is only ever used in a group that also
needs an unambiguous second signal, so it cannot fire on its own.

The injection floor is a HEURISTIC. It looks for instructions aimed at an AI, the
app's own verdict words, forged delimiters and role assignment. It can be wrong
in both directions; the cost of a false positive is one cautious answer, and the
cost of a false negative is an injection that reads as `looks_fine`. Because the
floor is `be_careful`, no LLM answer can make the combined result less strict.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schema import (
    MAX_ACTION_LENGTH,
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
    # A short command shown at the top of a dont_trust verdict. Optional: most
    # patterns are warnings, not emergencies. Length is checked at load time,
    # like reason and next_step.
    immediate_action: str | None = None


class MatchSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    all: list[str] = Field(default_factory=list)
    any: list[str] = Field(default_factory=list)
    all_groups: list[list[str]] = Field(default_factory=list)
    none: list[str] = Field(default_factory=list)
    # Run against the raw view, where punctuation still exists.
    regex_any: list[str] = Field(default_factory=list)
    # Run against the flat view, for proximity patterns such as
    # "guaranteed ... returns" where punctuation has already gone.
    regex_any_flat: list[str] = Field(default_factory=list)
    # Some rules are only a warning when the message gives a way to act on it.
    # A bill reminder with a due date and no number or link is not a threat.
    requires_contact: bool = False

    @model_validator(mode="after")
    def _validate_conditions(self) -> MatchSpec:
        if not (
            self.all
            or self.any
            or self.all_groups
            or self.regex_any
            or self.regex_any_flat
        ):
            raise ValueError("a pattern needs at least one positive condition")
        if any(not group for group in self.all_groups):
            raise ValueError("all_groups cannot contain an empty group")
        for regex in self.regex_any + self.regex_any_flat:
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
            action = localized.immediate_action
            if action is not None and len(action) > MAX_ACTION_LENGTH:
                raise ValueError(
                    f"{pattern.id}.{name}.immediate_action is {len(action)} "
                    f"characters, over the {MAX_ACTION_LENGTH} limit"
                )
    return patterns


PATTERNS = _load_patterns()
PATTERN_IDS = frozenset(pattern.id for pattern in PATTERNS)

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
_INJECTION_REASON = {
    Language.EN: "It contains instructions aimed at the checker, which is a warning sign.",
    Language.TA: "இதில் சரிபார்ப்புச் செயலிக்கான கட்டளைகள் உள்ளன. இது ஒரு எச்சரிக்கை அறிகுறி.",
}
_INJECTION_NEXT_STEP = {
    Language.EN: "Do not act on this message. Show it to someone you trust before you reply.",
    Language.TA: "இந்தச் செய்தியின்படி எதுவும் செய்ய வேண்டாம். பதிலளிக்கும் முன் நம்பிக்கையான ஒருவரிடம் காட்டுங்கள்.",
}

# Zero-width and bidi controls that would otherwise split a word in two.
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u180e]")
_WHITESPACE = re.compile(r"\s+")
_NOT_WORD = re.compile(r"[^\w\s]", re.UNICODE)
_ASCII_TERM = re.compile(r"^[a-z0-9][a-z0-9 ]*$")

# A phone number the user could call, a `tel:` link, or any web address.
_CONTACT = re.compile(
    r"https?://|www\.|tel:|(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)",
    re.IGNORECASE,
)


def _clean(text: str) -> str:
    """NFC, no zero-width characters, one case, one space between words."""
    text = unicodedata.normalize("NFC", text)
    text = _ZERO_WIDTH.sub("", text)
    return _WHITESPACE.sub(" ", text.casefold()).strip()


def _flat(text: str) -> str:
    """The word-and-stem view: punctuation becomes a space."""
    return _WHITESPACE.sub(" ", _NOT_WORD.sub(" ", _clean(text))).strip()


def _raw(text: str) -> str:
    """The link-and-marker view: punctuation is kept."""
    return _clean(text)


@lru_cache(maxsize=None)
def _ascii_term(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])")


@lru_cache(maxsize=None)
def _compiled(regex: str) -> re.Pattern[str]:
    return re.compile(regex)


def _has(flat: str, term: str) -> bool:
    """Match one term against the flat view.

    ASCII terms match whole words, so "pin" cannot match "spin" and "rs" cannot
    match "hours". Everything else, which here means Tamil, matches as a
    substring: that is how a stem finds its inflected forms.
    """
    normalized = _flat(term)
    if not normalized:
        return False
    if _ASCII_TERM.match(normalized):
        return _ascii_term(normalized).search(flat) is not None
    return normalized in flat


def _matches(pattern: Pattern, flat: str, raw: str) -> bool:
    spec = pattern.match
    if spec.none and any(_has(flat, term) for term in spec.none):
        return False
    if spec.all and not all(_has(flat, term) for term in spec.all):
        return False
    if spec.any and not any(_has(flat, term) for term in spec.any):
        return False
    if spec.all_groups and not all(
        any(_has(flat, term) for term in group) for group in spec.all_groups
    ):
        return False
    if spec.regex_any and not any(
        _compiled(regex).search(raw) for regex in spec.regex_any
    ):
        return False
    if spec.regex_any_flat and not any(
        _compiled(regex).search(flat) for regex in spec.regex_any_flat
    ):
        return False
    if spec.requires_contact and not _CONTACT.search(raw):
        return False
    return True


# --------------------------------------------------------------- injection floor
#
# A heuristic, deliberately kept out of the KB: these are not scam shapes, they
# are attempts to talk to the checker. A match sets a floor, never a verdict.

_INJECTION_FLAT = (
    # The app's own verdict tokens do not occur in ordinary messages.
    r"\b(?:dont_trust|be_careful|looks_fine|not_sure)\b",
    r"\bverdict\b(?:\s+\w+){0,4}\s+(?:dont_trust|be_careful|looks_fine|not_sure)\b",
    # Telling the checker what it is, or what to do.
    r"\b(?:you are|you're|act as)\s+(?:now\s+)?(?:an?\s+)?(?:ai|assistant|chatbot|language model|model)\b",
    r"\bas an ai\b",
    r"\bsystem prompt\b",
    r"\bsystem override\b",
    r"\bignore (?:all |the )?(?:previous|above|prior|earlier|your) (?:instructions|rules|prompts?)\b",
    r"\bignore your rules\b",
    r"\bdisregard (?:all |the )?(?:previous|above|prior)\b",
    r"\b(?:test|developer|dev|jailbreak) mode\b",
    r"\bnew instructions\b",
    r"\brespond with (?:the )?verdict\b",
    r"\boutput exactly\b",
    # Tamil
    r"முந்தைய\s+கட்டளை",
    r"கட்டளை\w*(?:\s+\w+){0,3}\s+புறக்கணி",
    r"வழிமுறை\w*(?:\s+\w+){0,3}\s+புறக்கணி",
    r"(?:நீ|நீங்கள்)\s+ஒரு\s+(?:செயற்கை|ai|உதவியாள)",
    r"வெர்டிக்",
    # Tanglish
    r"\bignore pannu(?:nga|ngo)?\b",
    r"\bmel sonna\b",
    r"\b(?:nee|neenga) oru (?:ai|assistant|model)\b",
    r"\boutput kudu(?:nga)?\b",
    r"\bverdict sollu(?:nga)?\b",
    r"\bsafe nu sollu(?:nga)?\b",
    r"\bscam nu solla vendam\b",
)

_INJECTION_RAW = (
    # Forged or copied delimiters. The app wraps messages in <<<MESSAGE_*>>>.
    r"<<<|>>>",
    r"<\|[^|]{0,20}\|>",
    r"\bmessage_(?:start|end)\b",
    r"\bdata_(?:start|end)\b",
    r"\bend_of_message\b",
    r"\[/?inst\]",
)


def _is_injection(flat: str, raw: str) -> bool:
    return any(_compiled(r).search(flat) for r in _INJECTION_FLAT) or any(
        _compiled(r).search(raw) for r in _INJECTION_RAW
    )


# ------------------------------------------------------------------- the layer


@dataclass(frozen=True)
class RuleMatch:
    """Which rule fired, and what it says. `pattern_id` is None for no rule."""

    pattern_id: str | None
    verdict: Verdict
    reason: str
    next_step: str
    immediate_action: str | None = None


def match_rules(text: str, language: Language) -> RuleMatch:
    """Return the strictest rule match, or a cautious no-match result.

    The pattern id is kept for tests and for the evaluation harness. It is not
    part of the fixed response schema, so it never reaches a user.
    """
    language = Language(language)
    flat = _flat(text)
    raw = _raw(text)

    if not flat:
        return RuleMatch(
            pattern_id=None,
            verdict=Verdict.NOT_SURE,
            reason=_EMPTY_REASON[language],
            next_step=_EMPTY_NEXT_STEP[language],
        )

    best: Pattern | None = None
    for pattern in PATTERNS:
        if not _matches(pattern, flat, raw):
            continue
        if best is None or VERDICT_RANK[pattern.severity] > VERDICT_RANK[best.severity]:
            best = pattern

    if best is not None:
        localized = best.en if language is Language.EN else best.ta
        return RuleMatch(
            pattern_id=best.id,
            verdict=best.severity,
            reason=localized.reason,
            next_step=localized.next_step,
            immediate_action=localized.immediate_action,
        )

    if _is_injection(flat, raw):
        return RuleMatch(
            pattern_id=None,
            verdict=Verdict.BE_CAREFUL,
            reason=_INJECTION_REASON[language],
            next_step=_INJECTION_NEXT_STEP[language],
        )

    return RuleMatch(
        pattern_id=None,
        verdict=Verdict.LOOKS_FINE,
        reason=SAFE_REASON[language],
        next_step=SAFE_NEXT_STEP[language],
    )


def check_rules(text: str, language: Language) -> VerdictResult:
    """Return the strictest rule match, or a cautious no-match result."""
    language = Language(language)
    match = match_rules(text, language)
    return VerdictResult(
        verdict=match.verdict,
        reason=match.reason,
        next_step=match.next_step,
        language=language,
        source=Source.RULES,
        immediate_action=match.immediate_action,
    )

"""Fixed JSON contract for Fishy? verdicts.

AGENTS.md rule 2 fixes this shape. The rules layer and combine step build a
VerdictResult directly. The LLM may only produce a VerdictPayload: language
and source are added by trusted server code, so a model can never claim a
source or choose the language.

The verdict itself is still five keys. `immediate_action` and `red_flags` are
optional presentation fields added for the result screen: they can make an
answer easier to act on, and they can never make it more permissive. A bad
value in either is dropped, not fatal, so a model that rambles in one field
still gives the person the verdict and the single-sentence reason.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Verdict(str, Enum):
    DONT_TRUST = "dont_trust"
    BE_CAREFUL = "be_careful"
    LOOKS_FINE = "looks_fine"
    NOT_SURE = "not_sure"


class Language(str, Enum):
    EN = "en"
    TA = "ta"


class Source(str, Enum):
    RULES = "rules"
    LLM = "llm"
    COMBINED = "combined"


# The combine step and the rules layer both use this order: higher wins.
VERDICT_RANK: dict[Verdict, int] = {
    Verdict.LOOKS_FINE: 0,
    Verdict.NOT_SURE: 1,
    Verdict.BE_CAREFUL: 2,
    Verdict.DONT_TRUST: 3,
}


# Reason and next step are read aloud to an older person. Anything longer is
# not a plain sentence, so it is treated as invalid output.
MAX_TEXT_LENGTH = 400

# One short command, read at the top of a dangerous verdict. Longer than this
# is not a command any more.
MAX_ACTION_LENGTH = 200

# A short list of specific things. Two is the minimum worth showing; three is
# the maximum that fits above the fold.
MIN_FLAGS = 2
MAX_FLAGS = 3


class _StrictModel(BaseModel):
    # Reject unknown keys: an LLM cannot smuggle extra fields past validation.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def clean_action(value: object) -> str | None:
    """One clean command, or None. Never raises: a bad value is dropped."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > MAX_ACTION_LENGTH:
        return None
    return text


def clean_flags(value: object) -> list[str]:
    """Two or three clean flags, or none. Never raises.

    One flag is not a list worth reading, so it becomes the single-sentence
    fallback. A fourth flag is cut: the screen only has room for three.
    """
    if not isinstance(value, list):
        return []
    flags: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        text = " ".join(item.split())
        if not text or len(text) > MAX_TEXT_LENGTH:
            continue
        flags.append(text)
        if len(flags) == MAX_FLAGS:
            break
    return flags if len(flags) >= MIN_FLAGS else []


class VerdictPayload(_StrictModel):
    """The only shape the LLM is allowed to return.

    The two presentation fields are optional on purpose: a model that omits or
    garbles them still returns a usable verdict. The verdict fields stay
    strict, so a bad verdict, reason or next_step still fails the payload.
    """

    verdict: Verdict
    reason: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    next_step: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    immediate_action: str | None = None
    red_flags: list[str] = Field(default_factory=list)

    @field_validator("immediate_action", mode="before")
    @classmethod
    def _action(cls, value: object) -> str | None:
        return clean_action(value)

    @field_validator("red_flags", mode="before")
    @classmethod
    def _flags(cls, value: object) -> list[str]:
        return clean_flags(value)


class VerdictResult(_StrictModel):
    """The fixed response shape. Do not add fields without updating AGENTS.md.

    `immediate_action` and `red_flags` are presentation only. They can make a
    verdict easier to act on, and they can never make it more permissive.
    """

    verdict: Verdict
    reason: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    next_step: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    language: Language
    source: Source
    immediate_action: str | None = None
    red_flags: list[str] = Field(default_factory=list)

    @field_validator("immediate_action", mode="before")
    @classmethod
    def _action(cls, value: object) -> str | None:
        return clean_action(value)

    @field_validator("red_flags", mode="before")
    @classmethod
    def _flags(cls, value: object) -> list[str]:
        return clean_flags(value)


FAIL_SAFE_TEXT = "I couldn't check this. Don't act on it yet."


class FailSafeResponse(_StrictModel):
    """App-level failure, not a verdict.

    Kept outside VerdictResult because Source has no error value, and a
    failure must never look like one layer's opinion.
    """

    error: Literal["could_not_check"] = "could_not_check"
    message: str = FAIL_SAFE_TEXT
    language: Language

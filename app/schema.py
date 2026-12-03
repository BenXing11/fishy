"""Fixed JSON contract for Fishy? verdicts.

AGENTS.md rule 2 fixes this shape. The rules layer and combine step build a
VerdictResult directly. The LLM may only produce a VerdictPayload: language
and source are added by trusted server code, so a model can never claim a
source or choose the language.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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


class _StrictModel(BaseModel):
    # Reject unknown keys: an LLM cannot smuggle extra fields past validation.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class VerdictPayload(_StrictModel):
    """The only shape the LLM is allowed to return."""

    verdict: Verdict
    reason: str = Field(min_length=1)
    next_step: str = Field(min_length=1)


class VerdictResult(_StrictModel):
    """The fixed response shape. Do not add fields without updating AGENTS.md."""

    verdict: Verdict
    reason: str = Field(min_length=1)
    next_step: str = Field(min_length=1)
    language: Language
    source: Source


FAIL_SAFE_TEXT = "I couldn't check this. Don't act on it yet."


class FailSafeResponse(_StrictModel):
    """App-level failure, not a verdict.

    Kept outside VerdictResult because Source has no error value, and a
    failure must never look like one layer's opinion.
    """

    error: Literal["could_not_check"] = "could_not_check"
    message: str = FAIL_SAFE_TEXT
    language: Language

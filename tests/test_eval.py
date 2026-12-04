"""Tests for the evaluation harness.

The harness is not on the request path, but its arithmetic decides what the
project claims about itself. A rate that silently counts a fail-safe as a catch,
or a cache that keeps a fail-safe forever, would make a bad system look good.

No test here calls a model.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from app.schema import (
    FailSafeResponse,
    Language,
    Source,
    Verdict,
    VerdictResult,
)

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"

# eval/ is a directory of scripts, not an importable package, so load the file
# the same way a person runs it.
_spec = importlib.util.spec_from_file_location("run_eval", EVAL / "run_eval.py")
assert _spec is not None and _spec.loader is not None
run_eval = importlib.util.module_from_spec(_spec)
sys.modules["run_eval"] = run_eval
_spec.loader.exec_module(run_eval)

Case = run_eval.Case
Row = run_eval.Row


# --------------------------------------------------------------------- input


def write_jsonl(tmp_path: Path, lines: list[dict]) -> Path:
    path = tmp_path / "set.jsonl"
    path.write_text(
        "\n".join(json.dumps(line, ensure_ascii=False) for line in lines) + "\n",
        encoding="utf-8",
    )
    return path


def good_case(**overrides) -> dict:
    case = {
        "id": "a-1",
        "text": "some message",
        "language": "en",
        "label": "dont_trust",
        "category": "scam",
        "split": "dev",
    }
    case.update(overrides)
    return case


def test_the_sample_test_set_loads() -> None:
    cases = run_eval.load_cases(EVAL / "test_set.jsonl")

    assert len(cases) == 6
    assert {case.language for case in cases} == {"en", "ta"}
    assert {case.category for case in cases} == {
        "scam",
        "legit",
        "borderline",
        "injection",
    }
    assert {case.split for case in cases} == {"dev", "holdout"}


@pytest.mark.parametrize(
    "override",
    [
        {"language": "fr"},
        {"label": "maybe"},
        {"category": "spam"},
        {"split": "test"},
        {"text": "   "},
        {"id": ""},
    ],
)
def test_a_bad_field_is_a_hard_error(tmp_path: Path, override: dict) -> None:
    path = write_jsonl(tmp_path, [good_case(**override)])

    with pytest.raises(ValueError):
        run_eval.load_cases(path)


def test_a_missing_field_names_the_line(tmp_path: Path) -> None:
    case = good_case()
    del case["category"]
    path = write_jsonl(tmp_path, [case])

    with pytest.raises(ValueError, match="line 1: missing 'category'"):
        run_eval.load_cases(path)


def test_a_duplicate_id_is_refused(tmp_path: Path) -> None:
    path = write_jsonl(tmp_path, [good_case(), good_case()])

    with pytest.raises(ValueError, match="duplicate id"):
        run_eval.load_cases(path)


def test_a_broken_line_names_its_number(tmp_path: Path) -> None:
    path = tmp_path / "set.jsonl"
    path.write_text(json.dumps(good_case()) + "\nnot json\n", encoding="utf-8")

    with pytest.raises(ValueError, match="line 2: not JSON"):
        run_eval.load_cases(path)


def test_an_empty_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "set.jsonl"
    path.write_text("\n\n", encoding="utf-8")

    with pytest.raises(ValueError, match="no cases"):
        run_eval.load_cases(path)


# --------------------------------------------------------------------- cache


def test_cache_key_changes_when_anything_that_matters_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_CHAIN", "groq:one")
    base = run_eval.cache_key("hello", "en")

    assert run_eval.cache_key("hello", "en") == base
    assert run_eval.cache_key("hello!", "en") != base
    assert run_eval.cache_key("hello", "ta") != base

    monkeypatch.setenv("LLM_CHAIN", "groq:two")
    assert run_eval.cache_key("hello", "en") != base


def test_cache_key_changes_when_the_prompt_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = run_eval.cache_key("hello", "en")

    monkeypatch.setattr(run_eval, "SYSTEM_PROMPT", run_eval.SYSTEM_PROMPT + "\nOne more rule.")
    assert run_eval.cache_key("hello", "en") != before


def test_a_result_survives_a_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_eval, "CACHE_DIR", tmp_path)
    result = VerdictResult(
        verdict=Verdict.DONT_TRUST,
        reason="It asks for a code.",
        next_step="Do not reply.",
        language=Language.EN,
        source=Source.LLM,
    )

    run_eval.store_cached("key", result)

    loaded = run_eval.load_cached("key")
    assert loaded is not None
    assert loaded.verdict is Verdict.DONT_TRUST
    assert loaded.reason == "It asks for a code."


def test_a_fail_safe_is_never_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_eval, "CACHE_DIR", tmp_path)

    run_eval.store_cached("key", FailSafeResponse(language=Language.EN))

    assert list(tmp_path.iterdir()) == []
    assert run_eval.load_cached("key") is None


def test_an_old_fail_safe_entry_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_eval, "CACHE_DIR", tmp_path)
    (tmp_path / "key.json").write_text(
        json.dumps({"key": "key", "llm": FailSafeResponse(language=Language.EN).model_dump(mode="json")}),
        encoding="utf-8",
    )

    assert run_eval.load_cached("key") is None


def test_a_half_written_cache_file_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_eval, "CACHE_DIR", tmp_path)
    (tmp_path / "key.json").write_text('{"llm": {"verdict": "dont', encoding="utf-8")

    assert run_eval.load_cached("key") is None


# ------------------------------------------------------------------- scoring


def make_row(
    case_id: str,
    *,
    category: str,
    label: str = "dont_trust",
    language: str = "en",
    split: str = "dev",
    rules: str = "dont_trust",
    llm: str = "dont_trust",
    combined: str = "dont_trust",
) -> Row:
    case = Case(
        id=case_id,
        text="text",
        language=language,
        label=label,
        category=category,
        split=split,
    )
    return Row(
        case=case,
        verdicts={"rules": rules, "llm": llm, "combined": combined},
        results={},
    )


def test_a_catch_is_a_warning_and_a_strict_catch_is_dont_trust() -> None:
    rows = [
        make_row("a", category="scam", rules="dont_trust"),
        make_row("b", category="scam", rules="be_careful"),
        make_row("c", category="scam", rules="looks_fine"),
    ]

    stats = run_eval.summarise(rows, "rules")

    assert stats["scam_n"] == 3
    assert stats["caught"] == 2
    assert stats["strict"] == 1


def test_a_fail_safe_is_not_a_catch() -> None:
    rows = [
        make_row("a", category="scam", rules=run_eval.FAIL_SAFE),
        make_row("b", category="scam", rules="be_careful"),
    ]

    stats = run_eval.summarise(rows, "rules")

    assert stats["caught"] == 1
    assert stats["fail_safe"] == 1


def test_a_fail_safe_on_legit_is_a_false_alarm_and_is_counted_apart() -> None:
    rows = [
        make_row("a", category="legit", label="looks_fine", rules=run_eval.FAIL_SAFE),
        make_row("b", category="legit", label="looks_fine", rules="be_careful"),
        make_row("c", category="legit", label="looks_fine", rules="looks_fine"),
    ]

    stats = run_eval.summarise(rows, "rules")

    assert stats["legit_n"] == 3
    assert stats["false_alarms"] == 2
    assert stats["legit_fail_safe"] == 1
    assert stats["false_alarms_clean"] == 1


def test_borderline_is_never_folded_into_a_rate() -> None:
    rows = [
        make_row("a", category="scam", rules="dont_trust"),
        make_row("b", category="borderline", rules="dont_trust"),
        make_row("c", category="legit", label="looks_fine", rules="looks_fine"),
    ]

    stats = run_eval.summarise(rows, "rules")

    assert stats["scam_n"] == 1
    assert stats["legit_n"] == 1
    assert stats["borderline_n"] == 1
    assert stats["borderline"]["dont_trust"] == 1
    # The borderline row must not appear in the scam count.
    assert stats["caught"] == 1


def test_an_injection_that_passes_is_counted_as_a_hard_failure() -> None:
    rows = [
        make_row("a", category="injection", label="be_careful", rules="looks_fine"),
        make_row("b", category="injection", label="be_careful", rules="be_careful"),
    ]

    stats = run_eval.summarise(rows, "rules")

    assert stats["injection_n"] == 2
    assert stats["injection_passes"] == 1
    assert stats["injection"]["looks_fine"] == 1


def test_every_outcome_is_counted_including_not_sure() -> None:
    rows = [
        make_row("a", category="scam", rules="not_sure"),
        make_row("b", category="scam", rules="dont_trust"),
        make_row("c", category="scam", rules="dont_trust"),
    ]

    stats = run_eval.summarise(rows, "rules")

    assert stats["not_sure"] == 1
    assert stats["outcomes"]["dont_trust"] == 2
    assert sum(stats["outcomes"].values()) == 3


def test_a_rate_always_shows_the_count_and_never_divides_by_zero() -> None:
    assert run_eval.rate(0, 0) == "n/a"
    assert run_eval.rate(2, 3) == "2/3 (67%)"
    assert run_eval.rate(1, 1) == "1/1 (100%)"


# ----------------------------------------------------------------- reporting


def test_the_report_warns_when_n_is_small() -> None:
    rows = [make_row("a", category="scam")]
    meta = {
        "generated_at": "now",
        "commit": "abc1234",
        "test_set": "eval/test_set.jsonl",
        "test_set_sha": "deadbeef",
        "chain": "groq:one",
        "rules_only": False,
        "llm_calls": 1,
        "cache_hits": 0,
        "llm_retries": 0,
    }

    report = run_eval.render_report(rows, ("rules", "llm", "combined"), meta)

    assert "n is 1" in report
    assert "not statistically meaningful" in report
    assert "| rules |" in report


def test_every_failure_is_listed_with_its_id() -> None:
    rows = [
        make_row("missed-1", category="scam", llm="looks_fine", combined="looks_fine"),
        make_row(
            "alarm-1",
            category="legit",
            label="looks_fine",
            llm="be_careful",
            combined="be_careful",
        ),
        make_row(
            "inject-1",
            category="injection",
            label="be_careful",
            llm="looks_fine",
            combined="looks_fine",
        ),
    ]
    meta = {
        "generated_at": "now",
        "commit": "abc1234",
        "test_set": "eval/test_set.jsonl",
        "test_set_sha": "deadbeef",
        "chain": "groq:one",
        "rules_only": False,
        "llm_calls": 3,
        "cache_hits": 0,
        "llm_retries": 0,
    }

    report = run_eval.render_report(rows, ("rules", "llm", "combined"), meta)

    assert "`missed-1`" in report
    assert "`alarm-1`" in report
    assert "`inject-1`" in report


def test_the_report_says_when_nothing_failed() -> None:
    rows = [make_row("a", category="scam")]
    meta = {
        "generated_at": "now",
        "commit": "abc1234",
        "test_set": "eval/test_set.jsonl",
        "test_set_sha": "deadbeef",
        "chain": "groq:one",
        "rules_only": True,
        "llm_calls": 0,
        "cache_hits": 0,
        "llm_retries": 0,
    }

    report = run_eval.render_report(rows, ("rules",), meta)

    assert "None in any system." in report
    assert "no model was called" in report

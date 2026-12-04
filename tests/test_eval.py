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


def write_jsonl(tmp_path: Path, lines: list[dict], name: str = "set.jsonl") -> Path:
    path = tmp_path / name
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


def test_the_dev_file_holds_no_holdout_rows() -> None:
    cases = run_eval.load_cases(EVAL / "test_set.jsonl")

    assert len(cases) >= 40
    assert {case.split for case in cases} == {"dev"}
    assert {case.language for case in cases} == {"en", "ta"}
    assert {case.category for case in cases} == {
        "scam",
        "legit",
        "borderline",
        "injection",
    }
    assert len({case.id for case in cases}) == len(cases)


def test_the_two_splits_are_separate_files_with_no_shared_ids() -> None:
    dev = run_eval.load_cases(EVAL / "test_set.jsonl")
    holdout = run_eval.load_cases(EVAL / "holdout.jsonl")

    assert holdout
    assert {case.split for case in holdout} == {"holdout"}
    assert not {case.id for case in dev} & {case.id for case in holdout}


def test_a_dev_run_loads_only_the_dev_file(tmp_path: Path) -> None:
    dev = write_jsonl(tmp_path, [good_case(id="dev-1")])
    holdout = write_jsonl(
        tmp_path, [good_case(id="hold-1", split="holdout")], name="holdout.jsonl"
    )

    dev_only = run_eval.load_run_cases(dev, holdout=False, holdout_path=holdout)
    everything = run_eval.load_run_cases(dev, holdout=True, holdout_path=holdout)

    assert [case.id for case in dev_only] == ["dev-1"]
    assert [case.id for case in everything] == ["dev-1", "hold-1"]


def test_a_broken_holdout_file_cannot_break_a_dev_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The holdout file is not opened, so it is not validated either. That is the
    # point: a dev run must not fail, or pass, on anything from the holdout.
    dev = write_jsonl(tmp_path, [good_case(id="dev-1", text="Share the OTP now.")])
    holdout = tmp_path / "holdout.jsonl"
    holdout.write_text("not json at all\n", encoding="utf-8")
    monkeypatch.setattr(run_eval, "HOLDOUT_PATH", holdout)
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(run_eval, "REPORT_PATH", tmp_path / "REPORT.md")
    monkeypatch.setattr(run_eval, "NOTES_PATH", tmp_path / "notes.json")

    assert run_eval.main(["--test-set", str(dev), "--rules-only"]) == 0

    with pytest.raises(ValueError, match="not JSON"):
        run_eval.load_run_cases(dev, holdout=True, holdout_path=holdout)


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


def sample_meta(**overrides) -> dict:
    meta = {
        "generated_at": "2026-12-04T13:00:00+00:00",
        "commit": "abc1234",
        "chain": "groq:one,groq:two",
        "models": ["groq:one", "groq:two"],
        "models_used": {"groq:one": 1},
        "prompt_version": "1",
        "prompt_sha": "cafe" * 16,
        "test_set": "eval/test_set.jsonl",
        "test_set_sha": "deadbeef" * 8,
        "split": "dev",
        "holdout_read": False,
        "rules_only": False,
        "llm_calls": 1,
        "cache_hits": 0,
        "llm_retries": 0,
    }
    meta.update(overrides)
    return meta


def test_the_report_warns_when_n_is_small() -> None:
    rows = [make_row("a", category="scam")]

    report = run_eval.render_report(rows, ("rules", "llm", "combined"), sample_meta())

    assert "n is 1" in report
    assert "not statistically meaningful" in report
    assert "| rules |" in report


def test_the_report_records_commit_set_hash_models_and_prompt() -> None:
    rows = [make_row("a", category="scam")]

    report = run_eval.render_report(rows, ("rules", "llm", "combined"), sample_meta())

    assert "Commit: `abc1234`" in report
    assert "deadbeef" * 8 in report  # the whole sha256, not a prefix
    assert "`groq:one`" in report and "`groq:two`" in report
    assert "Answered by: `groq:one` 1" in report
    assert "Prompt: version `1`" in report


def test_a_dev_report_says_what_it_left_out() -> None:
    rows = [make_row("a", category="scam")]

    report = run_eval.render_report(rows, ("rules", "llm", "combined"), sample_meta())

    assert "**dev**" in report
    assert "`eval/holdout.jsonl` was not opened in this run" in report


def test_a_final_report_says_the_holdout_was_read() -> None:
    rows = [make_row("a", category="scam")]

    report = run_eval.render_report(
        rows,
        ("rules", "llm", "combined"),
        sample_meta(split="dev + holdout", holdout_read=True),
    )

    assert "read from `eval/holdout.jsonl`" in report
    assert "final report" in report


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

    report = run_eval.render_report(
        rows, ("rules", "llm", "combined"), sample_meta(llm_calls=3)
    )

    assert "`missed-1`" in report
    assert "`alarm-1`" in report
    assert "`inject-1`" in report


def test_a_rules_failure_says_which_rule_fired() -> None:
    fired = make_row("missed-1", category="scam", rules="looks_fine")
    fired.rule_pattern = "kyc_update"
    silent = make_row("missed-2", category="scam", rules="looks_fine")

    report = run_eval.render_report(
        [fired, silent], ("rules",), sample_meta()
    )

    assert "rules fired `kyc_update`" in report
    assert "rules fired nothing" in report


def test_the_report_says_when_nothing_failed() -> None:
    rows = [make_row("a", category="scam")]

    report = run_eval.render_report(rows, ("rules",), sample_meta(rules_only=True))

    assert "None in any system." in report
    assert "no model was called" in report


# --------------------------------------------------------------------- notes


def test_a_failure_carries_its_tag_and_reason() -> None:
    rows = [make_row("missed-1", category="scam", llm="looks_fine")]
    notes = {
        "llm:missed-1": {"tag": "LLM error", "reason": "The model ignored the OTP request."}
    }

    report = run_eval.render_report(
        rows, ("llm",), sample_meta(), notes
    )

    assert "**[LLM error]** The model ignored the OTP request." in report


def test_an_untagged_failure_is_marked_and_blocks_the_run() -> None:
    rows = [make_row("missed-1", category="scam", llm="looks_fine")]

    report = run_eval.render_report(rows, ("llm",), sample_meta())

    assert "[untagged]" in report
    assert run_eval.untagged(rows, ("llm",)) == ["llm:missed-1"]
    assert run_eval.untagged(rows, ("llm",), {"llm:missed-1": {"tag": "LLM error", "reason": "x"}}) == []


def test_a_pass_is_not_an_untagged_failure() -> None:
    rows = [
        make_row("fine-1", category="scam", llm="dont_trust"),
        make_row("fine-2", category="legit", label="looks_fine", llm="looks_fine"),
    ]

    assert run_eval.untagged(rows, ("llm",)) == []


def test_notes_are_validated(tmp_path: Path) -> None:
    path = tmp_path / "notes.json"

    path.write_text(json.dumps({"llm:a": {"tag": "vibes", "reason": "x"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="tag must be one of"):
        run_eval.load_notes(path)

    path.write_text(json.dumps({"llm:a": {"tag": "LLM error", "reason": "  "}}), encoding="utf-8")
    with pytest.raises(ValueError, match="one-line reason"):
        run_eval.load_notes(path)

    path.write_text(json.dumps({"a": {"tag": "LLM error", "reason": "x"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="'<system>:<case id>'"):
        run_eval.load_notes(path)

    path.write_text(json.dumps({"llm:a": {"tag": "KB gap", "reason": "No keyword."}}), encoding="utf-8")
    assert run_eval.load_notes(path) == {"llm:a": {"tag": "KB gap", "reason": "No keyword."}}


def test_the_committed_notes_file_is_valid() -> None:
    notes = run_eval.load_notes()

    for key, entry in notes.items():
        assert key.split(":", 1)[0] in run_eval.SYSTEMS
        assert entry["tag"] in run_eval.FAILURE_TAGS
        assert entry["reason"]


# ------------------------------------------------------------------- paths


def test_a_dev_report_is_named_for_the_day_and_the_commit() -> None:
    from datetime import datetime, timezone

    generated = datetime(2026, 12, 4, 13, 5, tzinfo=timezone.utc)
    path = run_eval.report_path(generated, "abc1234", final=False)

    assert path.name == "dev-2026-12-04-abc1234.md"
    assert path.parent.name == "results"


def test_only_a_holdout_run_may_write_the_final_report() -> None:
    from datetime import datetime, timezone

    generated = datetime(2026, 12, 4, 13, 5, tzinfo=timezone.utc)

    assert run_eval.report_path(generated, "abc1234", final=True).name == "REPORT.md"


def test_a_second_dev_report_the_same_day_does_not_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import datetime, timezone

    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path)
    generated = datetime(2026, 12, 4, 13, 5, tzinfo=timezone.utc)

    first = run_eval.report_path(generated, "abc1234", final=False)
    first.write_text("x", encoding="utf-8")
    second = run_eval.report_path(generated, "abc1234", final=False)

    assert second.name == "dev-2026-12-04-abc1234-2.md"
    # A re-render must land on the report it came from, not on a new file.
    assert (
        run_eval.report_path(generated, "abc1234", final=False, unique=False) == first
    )


# -------------------------------------------------------------- end to end


def test_a_dev_run_never_reads_holdout_rows_and_never_writes_the_final_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    test_set = write_jsonl(
        tmp_path, [good_case(id="dev-1", text="Share the OTP you received now.")]
    )
    holdout = write_jsonl(
        tmp_path,
        [
            good_case(
                id="hold-1",
                text="Holdout text that must never appear.",
                split="holdout",
            )
        ],
        name="holdout.jsonl",
    )
    results_dir = tmp_path / "results"
    final = tmp_path / "REPORT.md"
    monkeypatch.setattr(run_eval, "HOLDOUT_PATH", holdout)
    monkeypatch.setattr(run_eval, "RESULTS_DIR", results_dir)
    monkeypatch.setattr(run_eval, "REPORT_PATH", final)
    monkeypatch.setattr(run_eval, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(run_eval, "NOTES_PATH", tmp_path / "notes.json")

    code = run_eval.main(["--test-set", str(test_set), "--rules-only"])
    printed = capsys.readouterr().out

    assert code == 0
    assert not final.exists()

    reports = list(results_dir.glob("dev-*.md"))
    assert len(reports) == 1
    text = reports[0].read_text(encoding="utf-8")

    for haystack in (text, printed):
        assert "hold-1" not in haystack
        assert "Holdout text" not in haystack

    assert "dev-1" in printed
    assert "1 case scored" in text
    assert "`eval/holdout.jsonl` was not opened in this run" in text


def test_a_rules_only_holdout_run_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    test_set = write_jsonl(tmp_path, [good_case()])
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(run_eval, "REPORT_PATH", tmp_path / "REPORT.md")

    code = run_eval.main(["--test-set", str(test_set), "--rules-only", "--holdout"])

    assert code == 2
    assert "rules-only run cannot write the final report" in capsys.readouterr().err
    assert not (tmp_path / "REPORT.md").exists()


def test_a_run_with_an_untagged_failure_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A scam the rules layer has no pattern for: a real failure, with no note.
    test_set = write_jsonl(
        tmp_path,
        [
            good_case(
                id="dev-1",
                text="Kindly remit the pending amount to the account below.",
            )
        ],
    )
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(run_eval, "REPORT_PATH", tmp_path / "REPORT.md")
    monkeypatch.setattr(run_eval, "NOTES_PATH", tmp_path / "notes.json")

    code = run_eval.main(["--test-set", str(test_set), "--rules-only"])
    err = capsys.readouterr().err

    assert code == 1
    assert "rules:dev-1" in err

    # With a tag, the same saved run re-renders clean.
    (tmp_path / "notes.json").write_text(
        json.dumps({"rules:dev-1": {"tag": "rules gap", "reason": "No rule for a bare remittance ask."}}),
        encoding="utf-8",
    )
    saved = next((tmp_path / "results").glob("*.json"))
    assert run_eval.main(["--render", str(saved)]) == 0
    assert "[rules gap]" in next((tmp_path / "results").glob("dev-*.md")).read_text(
        encoding="utf-8"
    )

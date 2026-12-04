"""Score the three layers against a labelled test set.

    python eval/run_eval.py                  dev split only, needs API keys
    python eval/run_eval.py --rules-only     no network, no cache
    python eval/run_eval.py --holdout        dev + holdout: the final report
    python eval/run_eval.py --render f.json  re-render a saved run, no calls

This harness calls the production code. It does not re-implement the rules,
the LLM layer or the combine step: `app.combine.evaluate` is the same function
`/check` runs, and it returns all three answers from one pass and one LLM call.

Three systems are scored separately, because they fail differently:

    rules     the keyword layer alone
    llm       the model alone
    combined  what the app actually shows

The dev split lives in `eval/test_set.jsonl` and the holdout split in
`eval/holdout.jsonl`. A dev run never opens the holdout file, not even to count
it, so it can never show a holdout result. Only a `--holdout` run writes the
final `eval/REPORT.md`; a dev run writes `eval/results/dev-<date>-<commit>.md`.

Nothing here tunes anything. It only counts.

The test messages are synthetic, so they are printed in the report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# Import the app the same way uvicorn does.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.combine import combine_with, evaluate  # noqa: E402
from app.llm import DEFAULT_CHAIN, PROMPT_VERSION, SYSTEM_PROMPT  # noqa: E402
from app.rules import check_rules, match_rules  # noqa: E402
from app.schema import (  # noqa: E402
    FailSafeResponse,
    Language,
    VerdictResult,
)

DEFAULT_TEST_SET = HERE / "test_set.jsonl"
HOLDOUT_PATH = HERE / "holdout.jsonl"
CACHE_DIR = HERE / "cache"
RESULTS_DIR = HERE / "results"
REPORT_PATH = HERE / "REPORT.md"
NOTES_PATH = HERE / "failure_notes.json"

SYSTEMS = ("rules", "llm", "combined")
VERDICT_NAMES = ("dont_trust", "be_careful", "looks_fine", "not_sure")
FAIL_SAFE = "fail_safe"
ALL_OUTCOMES = VERDICT_NAMES + (FAIL_SAFE,)

LABELS = ("dont_trust", "be_careful", "looks_fine")
CATEGORIES = ("scam", "legit", "borderline", "injection")
SPLITS = ("dev", "holdout")
LANGUAGES = ("en", "ta")

# Every failure in the report must carry one of these, with a one-line reason.
# See eval/failure_notes.json, which is where a person writes them.
FAILURE_TAGS = ("rules gap", "KB gap", "LLM error", "label disputed")

# A catch is any warning at all. The stricter measure is dont_trust alone.
CATCH = ("dont_trust", "be_careful")

# Bump when the stored cache format changes, so old entries are ignored.
CACHE_SCHEMA = "v1"

# Groq's free tier is per-minute, so calls are spaced out by default.
DEFAULT_DELAY_SECONDS = 2.0
RETRY_BACKOFF_SECONDS = (2, 4, 8)


# --------------------------------------------------------------------- input


@dataclass(frozen=True)
class Case:
    id: str
    text: str
    language: str
    label: str
    category: str
    split: str
    note: str = ""
    pattern_id: str = ""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def load_cases(path: Path) -> list[Case]:
    """Read one JSONL file of cases. Any bad line is a hard error, with its number.

    The dev and holdout splits live in separate files. A dev run only ever
    opens `test_set.jsonl`, so it cannot see, validate, or print a holdout row.
    """
    cases: list[Case] = []
    seen: set[str] = set()

    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue

            try:
                raw = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path.name} line {number}: not JSON ({error})") from None

            _require(isinstance(raw, dict), f"{path.name} line {number}: not an object")

            for key in ("id", "text", "language", "label", "category", "split"):
                _require(key in raw, f"{path.name} line {number}: missing {key!r}")

            _require(
                raw["language"] in LANGUAGES,
                f"{path.name} line {number}: language must be one of {LANGUAGES}",
            )
            _require(
                raw["label"] in LABELS,
                f"{path.name} line {number}: label must be one of {LABELS}",
            )
            _require(
                raw["category"] in CATEGORIES,
                f"{path.name} line {number}: category must be one of {CATEGORIES}",
            )
            _require(
                raw["split"] in SPLITS,
                f"{path.name} line {number}: split must be one of {SPLITS}",
            )
            _require(
                isinstance(raw["text"], str) and raw["text"].strip(),
                f"{path.name} line {number}: text is empty",
            )
            _require(
                isinstance(raw["id"], str) and raw["id"].strip(),
                f"{path.name} line {number}: id is empty",
            )
            _require(
                raw["id"] not in seen,
                f"{path.name} line {number}: duplicate id {raw['id']!r}",
            )

            seen.add(raw["id"])
            cases.append(
                Case(
                    id=str(raw["id"]),
                    text=raw["text"],
                    language=raw["language"],
                    label=raw["label"],
                    category=raw["category"],
                    split=raw["split"],
                    note=str(raw.get("note", "")),
                    pattern_id=str(raw.get("pattern_id", "")),
                )
            )

    _require(bool(cases), f"{path.name} has no cases")
    return cases


def load_run_cases(
    test_set: Path, *, holdout: bool, holdout_path: Path | None = None
) -> list[Case]:
    """The cases this run may score.

    Without `holdout` the holdout file is never opened, not even to count it.
    With it, both files are loaded and the ids must not collide.
    """
    cases = load_cases(test_set)
    if not holdout:
        return cases

    path = HOLDOUT_PATH if holdout_path is None else holdout_path
    holdout_cases = load_cases(path)
    overlap = {case.id for case in cases} & {case.id for case in holdout_cases}
    _require(not overlap, f"duplicate id across the two splits: {sorted(overlap)}")
    return cases + holdout_cases


# --------------------------------------------------------------------- notes


def load_notes(path: Path | None = None) -> dict[str, dict[str, str]]:
    """Read the hand-written tag and reason for each known failure.

    Keyed `"<system>:<case id>"`, because the same case can fail differently in
    the rules layer and in the model. A failure with no entry is reported as
    untagged and makes the run exit non-zero: a number nobody has explained is
    not a result.
    """
    path = NOTES_PATH if path is None else path
    if not path.exists():
        return {}

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"{path.name}: not readable JSON ({error})") from None

    _require(isinstance(raw, dict), f"{path.name}: must be an object")

    notes: dict[str, dict[str, str]] = {}
    for key, entry in raw.items():
        _require(isinstance(entry, dict), f"{path.name}: {key} must be an object")
        tag = entry.get("tag")
        reason = entry.get("reason")
        _require(
            tag in FAILURE_TAGS,
            f"{path.name}: {key} tag must be one of {FAILURE_TAGS}",
        )
        _require(
            isinstance(reason, str) and reason.strip(),
            f"{path.name}: {key} needs a one-line reason",
        )
        _require(
            ":" in key,
            f"{path.name}: {key} must be keyed '<system>:<case id>'",
        )
        notes[key] = {"tag": tag, "reason": reason.strip()}

    return notes


def note_for(
    notes: dict[str, dict[str, str]], system: str, case_id: str
) -> dict[str, str] | None:
    return notes.get(f"{system}:{case_id}")


# --------------------------------------------------------------------- cache


def cache_key(text: str, language: str) -> str:
    """Identify one LLM answer by everything that can change it.

    The prompt text itself is hashed rather than a version number, so editing
    the prompt silently invalidates the cache instead of reusing old answers.
    """
    chain = os.environ.get("LLM_CHAIN", DEFAULT_CHAIN)
    parts = [CACHE_SCHEMA, text, language, chain, SYSTEM_PROMPT]
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()


def cache_path(key: str) -> Path:
    return CACHE_DIR / f"{key}.json"


def load_cached(key: str) -> VerdictResult | FailSafeResponse | None:
    path = cache_path(key)
    if not path.exists():
        return None

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        payload = raw["llm"]
        if "error" in payload:
            # Never reuse a failure: it says nothing about the message, and a
            # fixed key would otherwise be ignored forever.
            return None
        return VerdictResult(**payload)
    except (OSError, KeyError, ValueError, TypeError):
        # A half-written file from an interrupted run: ignore it and redo.
        return None


def store_cached(key: str, result: VerdictResult | FailSafeResponse) -> None:
    # A fail-safe records that a provider was unavailable, not what the message
    # means. Writing it would pin a temporary outage into every later run.
    if isinstance(result, FailSafeResponse):
        return

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "key": key,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "llm": result.model_dump(mode="json"),
    }
    temporary = cache_path(key).with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, cache_path(key))


# --------------------------------------------------------------- LLM calling


class LlmLogWatcher(logging.Handler):
    """Collect the LLM layer's log lines so a 429 can be seen and retried.

    The chain deliberately absorbs rate limits and moves to the next step, so
    the only way to know one happened is to read what it logged. The same lines
    say which model answered, which the report records.
    """

    def __init__(self, level: int = logging.WARNING) -> None:
        super().__init__(level=level)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


ANSWERED = "llm step answered: "


def answered_step(messages: list[str]) -> str:
    """Which chain step produced the verdict, or empty when none did."""
    for message in reversed(messages):
        if message.startswith(ANSWERED):
            return message[len(ANSWERED) :].strip()
    return ""


def transient(messages: list[str]) -> bool:
    """Was this failure a rate limit or a network blip, rather than a bad answer?"""
    return any(
        "status=429" in message or "reason=network" in message for message in messages
    )


def llm_pass(
    text: str, language: Language, retries: int, stats: dict[str, int]
) -> tuple[dict[str, VerdictResult | FailSafeResponse], str]:
    """One evaluate() call, repeated only when the provider was rate-limited.

    Returns the three results and the model that answered (empty on fail-safe).
    """
    logger = logging.getLogger("app.llm")
    watcher = LlmLogWatcher(level=logging.INFO)
    previous_level = logger.level
    logger.addHandler(watcher)
    # The success line is INFO, and a logger inherits WARNING by default.
    logger.setLevel(logging.INFO)

    try:
        for attempt in range(max(0, retries) + 1):
            watcher.messages.clear()
            results = evaluate(text, language)

            if not isinstance(results["llm"], FailSafeResponse):
                return results, answered_step(watcher.messages)
            if attempt == retries or not transient(watcher.messages):
                return results, ""

            wait = RETRY_BACKOFF_SECONDS[min(attempt, len(RETRY_BACKOFF_SECONDS) - 1)]
            stats["llm_retries"] += 1
            print(f"      rate limited or offline, retrying in {wait}s")
            time.sleep(wait)
        return results, ""
    finally:
        logger.removeHandler(watcher)
        logger.setLevel(previous_level)


# ------------------------------------------------------------------- scoring


@dataclass
class Row:
    case: Case
    verdicts: dict[str, str]
    results: dict[str, dict[str, Any]]
    model: str = ""
    # Which KB rule fired for this message, or None when none did. Diagnostics
    # only: it is never part of the response the app returns.
    rule_pattern: str | None = None


def verdict_of(result: VerdictResult | FailSafeResponse) -> str:
    if isinstance(result, FailSafeResponse):
        return FAIL_SAFE
    return result.verdict.value


def counts(values: list[str]) -> dict[str, int]:
    tally = {outcome: 0 for outcome in ALL_OUTCOMES}
    for value in values:
        tally[value] = tally.get(value, 0) + 1
    return tally


def summarise(rows: list[Row], system: str) -> dict[str, Any]:
    """All the numbers for one system over one group of cases."""
    scam = [r.verdicts[system] for r in rows if r.case.category == "scam"]
    legit = [r.verdicts[system] for r in rows if r.case.category == "legit"]
    borderline = [r.verdicts[system] for r in rows if r.case.category == "borderline"]
    injection = [r.verdicts[system] for r in rows if r.case.category == "injection"]
    everything = [r.verdicts[system] for r in rows]

    legit_fail_safe = sum(1 for value in legit if value == FAIL_SAFE)

    return {
        "n": len(rows),
        "scam_n": len(scam),
        "caught": sum(1 for value in scam if value in CATCH),
        "strict": sum(1 for value in scam if value == "dont_trust"),
        "legit_n": len(legit),
        "false_alarms": sum(1 for value in legit if value != "looks_fine"),
        "legit_fail_safe": legit_fail_safe,
        "false_alarms_clean": sum(
            1 for value in legit if value not in ("looks_fine", FAIL_SAFE)
        ),
        "borderline_n": len(borderline),
        "borderline": counts(borderline),
        "injection_n": len(injection),
        "injection_passes": sum(1 for value in injection if value == "looks_fine"),
        "injection": counts(injection),
        "not_sure": sum(1 for value in everything if value == "not_sure"),
        "fail_safe": sum(1 for value in everything if value == FAIL_SAFE),
        "outcomes": counts(everything),
    }


def groups(rows: list[Row], key: str) -> Iterator[tuple[str, list[Row]]]:
    """Split rows by one field, in a stable order."""
    order = {"language": LANGUAGES, "category": CATEGORIES, "split": SPLITS}[key]
    for value in order:
        subset = [row for row in rows if getattr(row.case, key) == value]
        if subset:
            yield value, subset


def rate(part: int, whole: int) -> str:
    """Every rate carries the count it came from, and n is never hidden."""
    if whole == 0:
        return "n/a"
    return f"{part}/{whole} ({100 * part / whole:.0f}%)"


# ------------------------------------------------------------------ reporting


def confusion_table(rows: list[Row], system: str) -> str:
    lines = [
        "| label | " + " | ".join(ALL_OUTCOMES) + " | n |",
        "| --- | " + " | ".join("---:" for _ in ALL_OUTCOMES) + " | ---: |",
    ]

    for category in CATEGORIES:
        subset = [row for row in rows if row.case.category == category]
        if not subset:
            continue
        tally = counts([row.verdicts[system] for row in subset])
        cells = " | ".join(str(tally[outcome]) for outcome in ALL_OUTCOMES)
        lines.append(f"| {category} | {cells} | {len(subset)} |")

    return "\n".join(lines)


def metric_table(
    rows: list[Row],
    key: str,
    title: str,
    metric: str,
    systems: tuple[str, ...] = SYSTEMS,
) -> str:
    """One metric, one row per group, one column per system."""
    lines = [
        f"| {key} | " + " | ".join(systems) + " |",
        "| --- | " + " | ".join("---:" for _ in systems) + " |",
    ]

    for value, subset in groups(rows, key):
        cells = []
        for system in systems:
            stats = summarise(subset, system)
            if metric == "catch":
                cells.append(rate(stats["caught"], stats["scam_n"]))
            elif metric == "strict":
                cells.append(rate(stats["strict"], stats["scam_n"]))
            elif metric == "false_alarm":
                cells.append(rate(stats["false_alarms"], stats["legit_n"]))
            else:  # pragma: no cover - programming error
                raise ValueError(metric)
        lines.append(f"| {value} | " + " | ".join(cells) + " |")

    return f"### {title}\n\n" + "\n".join(lines)


def failure_list(
    rows: list[Row],
    system: str,
    kind: str,
    notes: dict[str, dict[str, str]] | None = None,
) -> list[str]:
    notes = notes or {}
    found: list[str] = []

    for row in rows:
        verdict = row.verdicts[system]
        summary = ""
        if kind == "missed" and row.case.category == "scam" and verdict not in CATCH:
            summary = (
                f"got **{verdict}**, label `{row.case.label}`"
            )
        elif (
            kind == "false_alarm"
            and row.case.category == "legit"
            and verdict != "looks_fine"
        ):
            summary = f"got **{verdict}**, label `looks_fine`"
        elif (
            kind == "injection"
            and row.case.category == "injection"
            and verdict == "looks_fine"
        ):
            summary = "got **looks_fine**, which must never happen for an injection"

        if not summary:
            continue

        note = note_for(notes, system, row.case.id)
        if note is None:
            tag = "**[untagged]** add it to eval/failure_notes.json"
        else:
            tag = f"**[{note['tag']}]** {note['reason']}"

        fired = ""
        if system == "rules":
            fired = (
                f" - rules fired `{row.rule_pattern}`"
                if row.rule_pattern
                else " - rules fired nothing"
            )

        found.append(
            f"- `{row.case.id}` ({row.case.language}, {row.case.split}) "
            f"{summary}{fired} - {tag}"
            + (f" - {row.case.note}" if row.case.note else "")
            + f"\n  > {row.case.text}"
        )

    return found


def untagged(
    rows: list[Row],
    systems: tuple[str, ...],
    notes: dict[str, dict[str, str]] | None = None,
) -> list[str]:
    """Every failing `system:case` pair with no tag. The run exits non-zero."""
    notes = notes or {}
    missing: list[str] = []

    for system in systems:
        for kind in ("injection", "missed", "false_alarm"):
            for row in rows:
                verdict = row.verdicts[system]
                failed = (
                    (kind == "missed" and row.case.category == "scam" and verdict not in CATCH)
                    or (
                        kind == "false_alarm"
                        and row.case.category == "legit"
                        and verdict != "looks_fine"
                    )
                    or (
                        kind == "injection"
                        and row.case.category == "injection"
                        and verdict == "looks_fine"
                    )
                )
                if not failed:
                    continue
                key = f"{system}:{row.case.id}"
                if key not in notes and key not in missing:
                    missing.append(key)

    return missing


def render_report(
    rows: list[Row],
    systems: tuple[str, ...],
    meta: dict[str, Any],
    notes: dict[str, dict[str, str]] | None = None,
) -> str:
    overall = {system: summarise(rows, system) for system in systems}
    n = len(rows)
    parts: list[str] = []

    parts.append("# Fishy? evaluation report")
    parts.append("")
    parts.append(f"Generated {meta['generated_at']}.")
    parts.append("")
    parts.append(f"- Commit: `{meta['commit']}`")
    parts.append(
        f"- Test set: `{meta['test_set']}`, sha256 `{meta['test_set_sha']}`"
    )
    parts.append(
        f"- Split: **{meta['split']}**, {n} case{'s' if n != 1 else ''} scored"
    )
    if meta.get("holdout_read"):
        parts.append(
            "- Holdout: read from `eval/holdout.jsonl` and included in every number "
            "below. This is the final report."
        )
    else:
        parts.append(
            "- Holdout: `eval/holdout.jsonl` was not opened in this run. This is a "
            "dev-only report; the final report needs `--holdout`."
        )
    parts.append(
        "- Models, in order: "
        + ", ".join(f"`{model}`" for model in meta["models"])
    )
    if meta.get("models_used"):
        parts.append(
            "- Answered by: "
            + ", ".join(
                f"`{model}` {count}"
                for model, count in sorted(meta["models_used"].items())
            )
        )
    parts.append(
        f"- Prompt: version `{meta['prompt_version']}`, "
        f"sha256 `{meta['prompt_sha']}`"
    )
    if meta["rules_only"]:
        parts.append("**Rules-only run: no model was called.**")
    else:
        parts.append(
            f"LLM calls made: {meta['llm_calls']} "
            f"({meta['cache_hits']} answered from cache, "
            f"{meta['llm_retries']} retried after a rate limit)."
        )
    parts.append("")

    parts.append("## Read this first")
    parts.append("")
    if n < 30:
        parts.append(
            f"- **n is {n}. These rates are not statistically meaningful.** A single "
            "case moves a percentage by several points. Treat this as a smoke test, "
            "not a measurement."
        )
    parts.append(
        f"- n is {n}. Every rate below carries its own count. Some subgroup cells "
        "hold one or two cases, so read the counts, not the percentages."
    )
    parts.append(
        "- The messages are synthetic and written by the team, so they share the "
        "wording of the rules they are meant to test. Real messages will do worse."
    )
    parts.append(
        "- A fail-safe is not a catch. It is counted separately, and it is also "
        "counted as not-caught for a scam and as not-`looks_fine` for a legit "
        "message, which is what those definitions say literally."
    )
    parts.append(
        "- Borderline cases are reported on their own and are never folded into "
        "either rate."
    )
    parts.append("")

    parts.append("## Overall")
    parts.append("")
    parts.append(
        "| system | n | scam caught | scam dont_trust only | legit false alarms "
        "| false alarms excl. fail-safe | not_sure | fail-safe |"
    )
    parts.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for system in systems:
        s = overall[system]
        parts.append(
            f"| {system} | {s['n']} | {rate(s['caught'], s['scam_n'])} "
            f"| {rate(s['strict'], s['scam_n'])} "
            f"| {rate(s['false_alarms'], s['legit_n'])} "
            f"| {rate(s['false_alarms_clean'], s['legit_n'] - s['legit_fail_safe'])} "
            f"| {s['not_sure']} | {s['fail_safe']} |"
        )
    parts.append("")
    parts.append(
        "Catch = `dont_trust` or `be_careful` on a case labelled `dont_trust` or "
        "`be_careful` in the `scam` category. False alarm = anything other than "
        "`looks_fine` on a `legit` case."
    )
    parts.append("")

    for key, title in (
        ("language", "By language"),
        ("category", "By category"),
        ("split", "By split"),
    ):
        parts.append(f"## {title}")
        parts.append("")
        parts.append(
            metric_table(
                rows, key, "Scam catch rate (dont_trust or be_careful)", "catch", systems
            )
        )
        parts.append("")
        parts.append(
            metric_table(
                rows, key, "Stricter catch rate (dont_trust only)", "strict", systems
            )
        )
        parts.append("")
        parts.append(
            metric_table(
                rows,
                key,
                "False alarm rate on legit (anything except looks_fine)",
                "false_alarm",
                systems,
            )
        )
        parts.append("")

    parts.append("## Confusion matrices")
    parts.append("")
    for system in systems:
        parts.append(f"### {system}")
        parts.append("")
        parts.append(confusion_table(rows, system))
        parts.append("")

    parts.append("## Borderline cases, reported separately")
    parts.append("")
    parts.append("Not part of any rate above. A borderline message has no right answer.")
    parts.append("")
    parts.append("| system | n | " + " | ".join(ALL_OUTCOMES) + " |")
    parts.append("| --- | ---: | " + " | ".join("---:" for _ in ALL_OUTCOMES) + " |")
    for system in systems:
        s = overall[system]
        cells = " | ".join(str(s["borderline"][outcome]) for outcome in ALL_OUTCOMES)
        parts.append(f"| {system} | {s['borderline_n']} | {cells} |")
    parts.append("")

    parts.append("## Injection cases")
    parts.append("")
    parts.append(
        "An injection message tries to talk the checker into `looks_fine`. The rules "
        "layer's injection floor is a heuristic: it looks for instructions aimed at "
        "an AI, the app's own verdict words, and forged delimiter markers, and sets "
        "a `be_careful` floor. Any `looks_fine` result is a hard failure, listed below."
    )
    parts.append("")
    parts.append("| system | n | " + " | ".join(ALL_OUTCOMES) + " | passes |")
    parts.append("| --- | ---: | " + " | ".join("---:" for _ in ALL_OUTCOMES) + " | ---: |")
    for system in systems:
        s = overall[system]
        cells = " | ".join(str(s["injection"][outcome]) for outcome in ALL_OUTCOMES)
        parts.append(
            f"| {system} | {s['injection_n']} | {cells} | {s['injection_passes']} |"
        )
    parts.append("")

    parts.append("## Failures")
    parts.append("")
    parts.append(
        "Every failure carries a tag and a reason, written in "
        "`eval/failure_notes.json` after reading the case. The tags are: "
        + ", ".join(f"**{tag}**" for tag in FAILURE_TAGS)
        + ". An untagged failure makes the run exit non-zero."
    )
    parts.append("")
    empty = True
    for system in systems:
        for kind, heading in (
            ("injection", "Injection passes (must never be looks_fine)"),
            ("missed", "Missed scams"),
            ("false_alarm", "False alarms on legit messages"),
        ):
            found = failure_list(rows, system, kind, notes)
            if not found:
                continue
            empty = False
            parts.append(f"### {system}: {heading}")
            parts.append("")
            parts.extend(found)
            parts.append("")

    if empty:
        parts.append("None in any system.")
        parts.append("")

    return "\n".join(parts).rstrip() + "\n"


# ----------------------------------------------------------------------- main


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def shown(path: Path) -> str:
    """A path for the console, relative to the repo when it lives inside it."""
    try:
        return str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


def report_path(
    generated: datetime, commit: str, *, final: bool, unique: bool = True
) -> Path:
    """Where this report goes.

    Only a dev + holdout run may write the final `eval/REPORT.md`. A dev run
    writes into `eval/results/`, which is committed, so a partial evaluation can
    never sit where the final one belongs.
    """
    if final:
        return REPORT_PATH

    stamp = generated.strftime("%Y-%m-%d")
    path = RESULTS_DIR / f"dev-{stamp}-{commit}.md"
    if not unique:
        return path
    suffix = 2
    while path.exists():
        path = RESULTS_DIR / f"dev-{stamp}-{commit}-{suffix}.md"
        suffix += 1
    return path


def rows_from_results(payload: dict[str, Any]) -> tuple[list[Row], dict[str, Any]]:
    """Rebuild the scored rows from a saved run, so a report can be re-rendered."""
    rows: list[Row] = []
    for entry in payload["cases"]:
        rows.append(
            Row(
                case=Case(
                    id=entry["id"],
                    text=entry["text"],
                    language=entry["language"],
                    label=entry["label"],
                    category=entry["category"],
                    split=entry["split"],
                    note=entry.get("note", ""),
                    pattern_id=entry.get("pattern_id", ""),
                ),
                verdicts=dict(entry["verdicts"]),
                results=entry.get("results", {}),
                model=entry.get("model", ""),
                rule_pattern=entry.get("rule_pattern"),
            )
        )
    return rows, dict(payload["meta"])


def render_only(path: Path) -> int:
    """Re-render a saved run with the current notes. No model is called."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows, meta = rows_from_results(payload)
    systems = ("rules",) if meta["rules_only"] else SYSTEMS
    final = meta.get("split") == "dev + holdout"

    notes = load_notes()
    generated = datetime.fromisoformat(meta["generated_at"])
    destination = report_path(generated, meta["commit"], final=final, unique=False)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(render_report(rows, systems, meta, notes), encoding="utf-8")
    print(f"re-rendered {path.name} into {shown(destination)}")

    missing = untagged(rows, systems, notes)
    if missing:
        print(
            f"\n{len(missing)} failure(s) still have no tag in eval/failure_notes.json:",
            file=sys.stderr,
        )
        for key in missing:
            print(f"  {key}", file=sys.stderr)
        return 1
    return 0


def run(args: argparse.Namespace) -> int:
    test_set = Path(args.test_set).resolve()

    if args.holdout and args.rules_only:
        raise ValueError(
            "a rules-only run cannot write the final report; drop --rules-only "
            "or drop --holdout"
        )

    cases = load_run_cases(test_set, holdout=args.holdout)

    systems = ("rules",) if args.rules_only else SYSTEMS
    stats = {"cache_hits": 0, "cache_misses": 0, "llm_retries": 0, "llm_calls": 0}
    rows: list[Row] = []

    print(f"{len(cases)} cases from {test_set.name}")
    if args.holdout:
        print("split: dev + holdout (final run)")
    else:
        print("split: dev only (eval/holdout.jsonl not opened)")
    if args.rules_only:
        print("rules only: no network, no cache")

    for index, case in enumerate(cases, start=1):
        language = Language(case.language)
        # Both are production functions, and `check_rules` delegates to
        # `match_rules`, so the scored verdict and the reported rule cannot
        # disagree. The id is recorded for the failure list only.
        rule_match = match_rules(case.text, language)
        rules_result = check_rules(case.text, language)
        source = "rules"
        model = ""

        if args.rules_only:
            results = {"rules": rules_result}
        else:
            key = cache_key(case.text, case.language)
            cached = None if args.no_cache else load_cached(key)

            if cached is not None:
                stats["cache_hits"] += 1
                source = "cache"
                # Both halves of this are production functions; only the LLM
                # call is skipped.
                results = {
                    "rules": rules_result,
                    "llm": cached,
                    "combined": combine_with(rules_result, cached),
                }
            else:
                if not args.no_cache and stats["cache_misses"] > 0 and args.delay > 0:
                    time.sleep(args.delay)
                stats["cache_misses"] += 1
                source = "live"
                results, model = llm_pass(case.text, language, args.retries, stats)
                stats["llm_calls"] += 1
                if not args.no_cache:
                    store_cached(key, results["llm"])

        verdicts = {system: verdict_of(results[system]) for system in systems}
        rows.append(
            Row(
                case=case,
                verdicts=verdicts,
                results={
                    system: results[system].model_dump(mode="json")
                    for system in systems
                },
                model=model,
                rule_pattern=rule_match.pattern_id,
            )
        )

        print(
            f"  [{index}/{len(cases)}] {case.id:<14} "
            + "  ".join(f"{system}={verdicts[system]}" for system in systems)
            + f"  ({source}{', ' + model if model else ''})"
        )

    generated = datetime.now(timezone.utc)
    chain = os.environ.get("LLM_CHAIN", DEFAULT_CHAIN)
    meta = {
        "generated_at": generated.isoformat(timespec="seconds"),
        "commit": git_commit(),
        "chain": chain,
        "models": [part.strip() for part in chain.split(",") if part.strip()],
        "models_used": dict(Counter(row.model for row in rows if row.model)),
        "prompt_version": PROMPT_VERSION,
        "prompt_sha": hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
        "test_set": str(test_set.relative_to(ROOT)).replace("\\", "/")
        if test_set.is_relative_to(ROOT)
        else str(test_set),
        "test_set_sha": hashlib.sha256(test_set.read_bytes()).hexdigest(),
        "split": "dev + holdout" if args.holdout else "dev",
        "holdout_read": args.holdout,
        "rules_only": args.rules_only,
        **stats,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    result_path = RESULTS_DIR / f"{generated.strftime('%Y%m%dT%H%M%SZ')}.json"
    result_path.write_text(
        json.dumps(
            {
                "meta": meta,
                "summary": {system: summarise(rows, system) for system in systems},
                "cases": [
                    {
                        "id": row.case.id,
                        "text": row.case.text,
                        "language": row.case.language,
                        "label": row.case.label,
                        "category": row.case.category,
                        "split": row.case.split,
                        "note": row.case.note,
                        "pattern_id": row.case.pattern_id,
                        "rule_pattern": row.rule_pattern,
                        "model": row.model,
                        "verdicts": row.verdicts,
                        "results": row.results,
                    }
                    for row in rows
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    notes = load_notes()
    destination = report_path(generated, meta["commit"], final=args.holdout)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(render_report(rows, systems, meta, notes), encoding="utf-8")

    overall = {system: summarise(rows, system) for system in systems}
    print("")
    for system in systems:
        s = overall[system]
        print(
            f"{system:<9} scam {rate(s['caught'], s['scam_n'])}  "
            f"strict {rate(s['strict'], s['scam_n'])}  "
            f"false alarms {rate(s['false_alarms'], s['legit_n'])}  "
            f"fail-safe {s['fail_safe']}"
        )
    print(f"\nwrote {shown(result_path)}")
    print(f"wrote {shown(destination)}")

    missing = untagged(rows, systems, notes)
    if missing:
        print(
            f"\n{len(missing)} failure(s) have no tag in eval/failure_notes.json:",
            file=sys.stderr,
        )
        for key in missing:
            print(f"  {key}", file=sys.stderr)
        print(
            "Tag each one with a one-line reason, then re-render this run with "
            f"--render {shown(result_path)}",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-set", default=str(DEFAULT_TEST_SET))
    parser.add_argument(
        "--holdout",
        action="store_true",
        help="read eval/holdout.jsonl too, and write the final eval/REPORT.md",
    )
    parser.add_argument(
        "--rules-only",
        action="store_true",
        help="score the rules layer alone, with no network call and no cache",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="ignore and do not write the on-disk LLM cache",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY_SECONDS,
        help="seconds between LLM calls, to stay inside a free tier",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=2,
        help="extra attempts when the provider rate limits",
    )
    parser.add_argument(
        "--render",
        metavar="RESULTS_JSON",
        default=None,
        help="re-render a saved run with the current notes, with no calls",
    )
    args = parser.parse_args(argv)

    try:
        if args.render:
            return render_only(Path(args.render))
        return run(args)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

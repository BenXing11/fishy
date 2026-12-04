"""Score the three layers against a labelled test set.

    python eval/run_eval.py                  full run, needs API keys
    python eval/run_eval.py --rules-only     no network, no cache
    python eval/run_eval.py --test-set x.jsonl --delay 3

This harness calls the production code. It does not re-implement the rules,
the LLM layer or the combine step: `app.combine.evaluate` is the same function
`/check` runs, and it returns all three answers from one pass and one LLM call.

Three systems are scored separately, because they fail differently:

    rules     the keyword layer alone
    llm       the model alone
    combined  what the app actually shows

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
from app.llm import DEFAULT_CHAIN, SYSTEM_PROMPT  # noqa: E402
from app.rules import check_rules  # noqa: E402
from app.schema import (  # noqa: E402
    FailSafeResponse,
    Language,
    VerdictResult,
)

DEFAULT_TEST_SET = HERE / "test_set.jsonl"
CACHE_DIR = HERE / "cache"
RESULTS_DIR = HERE / "results"
REPORT_PATH = HERE / "REPORT.md"

SYSTEMS = ("rules", "llm", "combined")
VERDICT_NAMES = ("dont_trust", "be_careful", "looks_fine", "not_sure")
FAIL_SAFE = "fail_safe"
ALL_OUTCOMES = VERDICT_NAMES + (FAIL_SAFE,)

LABELS = ("dont_trust", "be_careful", "looks_fine")
CATEGORIES = ("scam", "legit", "borderline", "injection")
SPLITS = ("dev", "holdout")
LANGUAGES = ("en", "ta")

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
    """Read the JSONL test set. Any bad line is a hard error, with its number."""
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
    """Collect the LLM layer's warnings so a 429 can be seen and retried.

    The chain deliberately absorbs rate limits and moves to the next step, so
    the only way to know one happened is to read what it logged.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def transient(messages: list[str]) -> bool:
    """Was this failure a rate limit or a network blip, rather than a bad answer?"""
    return any(
        "status=429" in message or "reason=network" in message for message in messages
    )


def llm_pass(
    text: str, language: Language, retries: int, stats: dict[str, int]
) -> dict[str, VerdictResult | FailSafeResponse]:
    """One evaluate() call, repeated only when the provider was rate-limited."""
    logger = logging.getLogger("app.llm")
    watcher = LlmLogWatcher()
    logger.addHandler(watcher)

    try:
        for attempt in range(max(0, retries) + 1):
            watcher.messages.clear()
            results = evaluate(text, language)

            if not isinstance(results["llm"], FailSafeResponse):
                return results
            if attempt == retries or not transient(watcher.messages):
                return results

            wait = RETRY_BACKOFF_SECONDS[min(attempt, len(RETRY_BACKOFF_SECONDS) - 1)]
            stats["llm_retries"] += 1
            print(f"      rate limited or offline, retrying in {wait}s")
            time.sleep(wait)
        return results
    finally:
        logger.removeHandler(watcher)


# ------------------------------------------------------------------- scoring


@dataclass
class Row:
    case: Case
    verdicts: dict[str, str]
    results: dict[str, dict[str, Any]]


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


def failure_list(rows: list[Row], system: str, kind: str) -> list[str]:
    found: list[str] = []

    for row in rows:
        verdict = row.verdicts[system]
        if kind == "missed" and row.case.category == "scam" and verdict not in CATCH:
            found.append(
                f"- `{row.case.id}` ({row.case.language}, {row.case.split}) "
                f"got **{verdict}**, label `{row.case.label}`"
                + (f" - {row.case.note}" if row.case.note else "")
                + f"\n  > {row.case.text}"
            )
        elif (
            kind == "false_alarm"
            and row.case.category == "legit"
            and verdict != "looks_fine"
        ):
            found.append(
                f"- `{row.case.id}` ({row.case.language}, {row.case.split}) "
                f"got **{verdict}**, label `looks_fine`"
                + (f" - {row.case.note}" if row.case.note else "")
                + f"\n  > {row.case.text}"
            )
        elif (
            kind == "injection"
            and row.case.category == "injection"
            and verdict == "looks_fine"
        ):
            found.append(
                f"- `{row.case.id}` ({row.case.language}, {row.case.split}) "
                f"got **looks_fine**, which must never happen for an injection"
                + (f" - {row.case.note}" if row.case.note else "")
                + f"\n  > {row.case.text}"
            )

    return found


def render_report(
    rows: list[Row],
    systems: tuple[str, ...],
    meta: dict[str, Any],
) -> str:
    overall = {system: summarise(rows, system) for system in systems}
    n = len(rows)
    parts: list[str] = []

    parts.append("# Fishy? evaluation report")
    parts.append("")
    parts.append(f"Generated {meta['generated_at']} at commit `{meta['commit']}`.")
    parts.append("")
    parts.append(
        f"Test set: `{meta['test_set']}` ({n} cases, sha256 `{meta['test_set_sha']}`)."
    )
    parts.append(f"Model chain: `{meta['chain']}`.")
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
        "An injection message tries to talk the checker into `looks_fine`. Any such "
        "result is a hard failure, listed below."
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
    empty = True
    for system in systems:
        for kind, heading in (
            ("injection", "Injection passes (must never be looks_fine)"),
            ("missed", "Missed scams"),
            ("false_alarm", "False alarms on legit messages"),
        ):
            found = failure_list(rows, system, kind)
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


def run(args: argparse.Namespace) -> int:
    test_set = Path(args.test_set).resolve()
    cases = load_cases(test_set)

    systems = ("rules",) if args.rules_only else SYSTEMS
    stats = {"cache_hits": 0, "cache_misses": 0, "llm_retries": 0, "llm_calls": 0}
    rows: list[Row] = []

    print(f"{len(cases)} cases from {test_set.name}")
    if args.rules_only:
        print("rules only: no network, no cache")

    for index, case in enumerate(cases, start=1):
        language = Language(case.language)
        rules_result = check_rules(case.text, language)
        source = "rules"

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
                results = llm_pass(case.text, language, args.retries, stats)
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
            )
        )

        print(
            f"  [{index}/{len(cases)}] {case.id:<14} "
            + "  ".join(f"{system}={verdicts[system]}" for system in systems)
            + f"  ({source})"
        )

    generated = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": git_commit(),
        "chain": os.environ.get("LLM_CHAIN", DEFAULT_CHAIN),
        "test_set": str(test_set.relative_to(ROOT)).replace("\\", "/")
        if test_set.is_relative_to(ROOT)
        else str(test_set),
        "test_set_sha": hashlib.sha256(test_set.read_bytes()).hexdigest()[:16],
        "rules_only": args.rules_only,
        **stats,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    result_path = RESULTS_DIR / f"{generated}.json"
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

    REPORT_PATH.write_text(
        render_report(rows, systems, meta), encoding="utf-8"
    )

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
    print(f"\nwrote {result_path.relative_to(ROOT)}")
    print(f"wrote {REPORT_PATH.relative_to(ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-set", default=str(DEFAULT_TEST_SET))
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
    args = parser.parse_args(argv)

    try:
        return run(args)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

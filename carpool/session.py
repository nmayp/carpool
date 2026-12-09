"""Measure logged coding sessions without exporting their content."""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

from .ledger import Ledger
from .types import Completion


FORMAT = "carpool-session/1"
CLIENTS = ("codex", "claude-code")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}")
TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens")


def label(value: str) -> str:
    if not isinstance(value, str) or not LABEL.fullmatch(value):
        raise ValueError("use short IDs with letters, digits, dots, underscores, colons, or hyphens")
    return value


def _count(record: dict, key: str, default=None) -> int:
    value = record.get(key, default)
    if type(value) is not int or value < 0:
        raise ValueError(f"missing or invalid {key} in usage data")
    return value


def _completion(usage: dict, *, anthropic: bool = False) -> Completion:
    if not isinstance(usage, dict):
        raise ValueError("expected a usage object")
    inputs = _count(usage, "input_tokens")
    outputs = _count(usage, "output_tokens")
    if anthropic:
        cached = _count(usage, "cache_read_input_tokens", 0)
        written = _count(usage, "cache_creation_input_tokens", 0)
        inputs += cached + written
    else:
        cached = _count(usage, "cached_input_tokens", 0)
        written = _count(usage, "cache_write_input_tokens", usage.get("cache_write_tokens", 0))
    if cached + written > inputs:
        raise ValueError("cache reads and writes exceed total input tokens")
    return Completion("", input_tokens=inputs, cached_input_tokens=cached, output_tokens=outputs,
                      cache_write_tokens=written)


def _totals(ledger: Ledger) -> dict:
    return {"input_tokens": ledger.input_tokens, "cached_input_tokens": ledger.cached_input_tokens,
            "cache_write_tokens": sum(call.cache_write_tokens for call in ledger.calls),
            "output_tokens": ledger.output_tokens, "total_tokens": ledger.total_tokens,
            "uncached_plus_output_tokens": ledger.uncached_tokens}


def _events(path: Path, *, live: bool = False) -> Iterator[dict]:
    try:
        with path.open(encoding="utf-8-sig") as stream:
            if path.suffix.lower() == ".json":
                yield _object(json.load(stream))
            else:
                yield from _jsonl_events(stream, live=live)
    except json.JSONDecodeError:
        raise ValueError("invalid session log; use .json for a single result and .jsonl for event streams") from None


def _jsonl_events(stream: TextIO, *, live: bool = False) -> Iterator[dict]:
    for line in stream:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            if live and not line.endswith("\n"):
                break  # The writer may still be appending the last event.
            raise ValueError("invalid session event JSONL") from None
        yield _object(event)


def _models(values) -> set[str]:
    return {value for value in values if isinstance(value, str) and LABEL.fullmatch(value)}


def _object(value) -> dict:
    if not isinstance(value, dict):
        raise ValueError("unexpected object shape in session log")
    return value


def _codex(events: Iterator[dict]) -> tuple[str, set[str], Ledger]:
    completed = []
    total = None
    app_server = False
    models = set()
    thread_ids = set()
    for event in events:
        kind = event.get("type")
        payload = _object(event.get("payload")) if kind in ("session_meta", "turn_context", "event_msg") else {}
        usage = None
        if event.get("method") == "thread/tokenUsage/updated":
            params = _object(event.get("params"))
            thread_id = params.get("threadId")
            if not isinstance(thread_id, str) or not thread_id:
                raise ValueError("app-server usage is missing a thread ID")
            thread_ids.add(thread_id)
            counts = _object(_object(params.get("tokenUsage")).get("total"))
            usage = {
                "input_tokens": counts.get("inputTokens"),
                "output_tokens": counts.get("outputTokens"),
                "cached_input_tokens": counts.get("cachedInputTokens"),
                "cache_write_tokens": counts.get("cacheWriteInputTokens", 0),
            }
            if total is not None and not app_server:
                raise ValueError("provide one Codex usage source per measurement")
            app_server = True
        if kind == "session_meta" and payload.get("id"):
            thread_ids.add(str(payload["id"]))
        elif kind == "thread.started" and event.get("thread_id"):
            thread_ids.add(str(event["thread_id"]))
        elif kind == "turn_context":
            models.update(_models([payload.get("model")]))
        elif kind == "event_msg" and payload.get("type") == "token_count":
            usage = _object(payload.get("info") or {}).get("total_token_usage")
            if app_server and usage is not None:
                raise ValueError("provide one Codex usage source per measurement")
        elif kind == "turn.completed":
            completed.append(_completion(event.get("usage")))
        if usage is not None:
            current = _completion(usage)
            if total and any(getattr(current, key) < getattr(total, key) for key in TOKEN_FIELDS):
                raise ValueError("cumulative usage went backwards; use one complete thread log")
            total = current
    if app_server and completed:
        raise ValueError("provide one Codex usage source per measurement")
    if len(thread_ids) > 1:
        raise ValueError("provide one Codex thread per measurement")
    if total is not None:
        return ("codex-app-server" if app_server else "codex-thread"), models, Ledger([total])
    # Exec can emit the thread total on completion, including earlier activity after resume.
    if len(completed) > 1:
        raise ValueError("provide one Codex exec capture, or use the native thread log for multiple turns")
    return "codex-exec", models, Ledger(completed)


def _claude_message(event: dict, messages: dict[str, Completion], models: set[str]):
    message = _object(event.get("message"))
    if message.get("usage") is None or message.get("model") == "<synthetic>":
        return
    message_id = message.get("id") or event.get("requestId")
    if not isinstance(message_id, str) or not message_id:
        raise ValueError("assistant usage is missing a message or request ID for deduplication")
    usage = _completion(message["usage"], anthropic=True)
    models.update(_models([message.get("model")]))
    previous = messages.get(message_id)
    if previous is not None:
        # One response may appear on several content blocks, with counters updated as it streams.
        uncached = max(call.input_tokens - call.cached_input_tokens - call.cache_write_tokens
                       for call in (previous, usage))
        cached = max(previous.cached_input_tokens, usage.cached_input_tokens)
        written = max(previous.cache_write_tokens, usage.cache_write_tokens)
        usage = Completion("", input_tokens=uncached + cached + written, cached_input_tokens=cached,
                           output_tokens=max(previous.output_tokens, usage.output_tokens), cache_write_tokens=written)
    messages[message_id] = usage


def _claude(path: Path, *, live: bool = False) -> tuple[str, set[str], Ledger]:
    messages = {}
    models = set()
    results = []
    for event in _events(path, live=live):
        if event.get("type") == "result":
            results.append(_completion(event.get("usage"), anthropic=True))
            models.update(_models(_object(event.get("modelUsage") or {})))
        elif event.get("type") == "assistant":
            _claude_message(event, messages, models)
    if results:
        if len(results) != 1:
            raise ValueError("provide one Claude Code result or a native session transcript")
        return "claude-code-result", models, Ledger(results)

    # Claude Code keeps subagent transcripts next to the parent transcript.
    nested = path.with_suffix("") / "subagents"
    if not nested.is_symlink() and not nested.parent.is_symlink():
        for log in sorted(nested.glob("agent-*.jsonl")):
            if log.is_symlink() or not log.is_file():
                continue
            for event in _events(log, live=live):
                if event.get("type") == "assistant":
                    _claude_message(event, messages, models)
    return "claude-code-transcript", models, Ledger(list(messages.values()))


def measure(path: Path | TextIO, client: str, task: str, checks: dict[str, bool], model: str | None = None,
            *, revision: str | None = None, effort: str | None = None, cache: str | None = None,
            live: bool = False) -> dict:
    if client not in CLIENTS:
        raise ValueError("choose codex or claude-code")
    if isinstance(path, Path):
        if not path.is_file():
            raise OSError("session log is unavailable")
        source, models, ledger = (_codex(_events(path, live=live)) if client == "codex"
                                  else _claude(path, live=live))
    else:
        if client != "codex":
            raise ValueError("stdin supports Codex JSONL; use a local path for Claude Code")
        source, models, ledger = _codex(_jsonl_events(path))
    if not ledger.total_tokens:
        raise ValueError("this log has no nonzero token usage; check that it captures a completed model request")
    if model is not None:
        model = label(model)
        if models and model not in models:
            raise ValueError("the supplied model disagrees with the session log")
        models.add(model)
    report = {"format": FORMAT, "task": label(task), "client": client, "source": source,
              "models": sorted(models), "usage": _totals(ledger), "checks": _checks(checks)}
    conditions = _conditions(revision, effort, cache)
    if conditions:
        report["conditions"] = conditions
    return report


def _conditions(revision: str | None, effort: str | None, cache: str | None) -> dict:
    if revision is not None and (not isinstance(revision, str)
                                 or not re.fullmatch(r"[a-fA-F0-9]{7,64}", revision)):
        raise ValueError("use a Git commit hash for the starting revision")
    return {key: label(value) for key, value in {
        "revision": revision.lower() if revision is not None else None,
        "effort": effort,
        "cache": cache,
    }.items() if value is not None}



def _checks(checks: dict) -> dict[str, bool]:
    if not isinstance(checks, dict) or any(type(passed) is not bool for passed in checks.values()):
        raise ValueError("checks must map IDs to true or false")
    return {label(name): passed for name, passed in checks.items()}


def _reports(reports: list[dict]) -> dict[str, dict]:
    by_task = {}
    for report in reports:
        if not isinstance(report, dict) or report.get("format") != FORMAT:
            raise ValueError("compare reports produced by carpool session measure")
        task = label(report.get("task"))
        if task in by_task:
            raise ValueError("each arm must contain one measurement per task ID")
        if report.get("client") not in CLIENTS:
            raise ValueError("report is missing a supported client")
        models = report.get("models")
        if not isinstance(models, list):
            raise ValueError("report models must be a list")
        conditions = report.get("conditions", {})
        if not isinstance(conditions, dict):
            raise ValueError("expected a comparison conditions object")
        by_task[task] = {"client": report["client"], "source": report.get("source"),
                         "conditions": _conditions(*(conditions.get(key) for key in ("revision", "effort", "cache"))),
                         "models": {label(model) for model in models},
                         "usage": _completion(report.get("usage")), "checks": _checks(report.get("checks"))}
    return by_task


def _saving(before: float, after: float) -> float | None:
    return round((before - after) / before * 100, 2) if before else None


def _require_comparable(left: dict, right: dict) -> None:
    if any(not (run["usage"].input_tokens + run["usage"].output_tokens) for run in (left, right)):
        raise ValueError("nonzero token usage required")
    if not left["models"] or not right["models"] or left["models"] != right["models"]:
        raise ValueError("models differ or are unknown")
    fields = {"revision": "starting revision", "effort": "effort", "cache": "cache condition label"}
    for key, description in fields.items():
        before = left["conditions"].get(key)
        after = right["conditions"].get(key)
        if before is None or after is None:
            raise ValueError(f"{description} missing from a report")
        if before != after:
            raise ValueError(f"{description} differs between runs")


def compare(baseline: list[dict], candidate: list[dict], *, require_conditions: bool = False) -> dict:
    before, after = _reports(baseline), _reports(candidate)
    if not before or before.keys() != after.keys():
        raise ValueError("baseline and candidate must provide the same task IDs")
    regressions, improvements = [], []
    checked = passed_before = passed_after = accepted_before = accepted_after = check_count = 0
    different_models = unknown_models = 0
    for task, left in before.items():
        right = after[task]
        if (left["client"], left["source"]) != (right["client"], right["source"]):
            raise ValueError("each pair must use the same client and usage source")
        if not left["models"] or not right["models"]:
            unknown_models += 1
        elif left["models"] != right["models"]:
            different_models += 1
        baseline_checks, candidate_checks = left["checks"], right["checks"]
        if require_conditions:
            _require_comparable(left, right)
        if baseline_checks.keys() != candidate_checks.keys():
            raise ValueError("each pair must use the same check IDs")
        if not baseline_checks:
            continue
        checked += 1
        check_count += len(baseline_checks)
        passed_before += sum(baseline_checks.values())
        passed_after += sum(candidate_checks.values())
        accepted_before += all(baseline_checks.values())
        accepted_after += all(candidate_checks.values())
        for name, passed in baseline_checks.items():
            # Report individual check regressions even when other checks on the task improve.
            if passed != candidate_checks[name]:
                (regressions if passed else improvements).append({"task": task, "check": name})
    a = _totals(Ledger([report["usage"] for report in before.values()]))
    b = _totals(Ledger([report["usage"] for report in after.values()]))
    per_before = a["total_tokens"] / accepted_before if checked == len(before) and accepted_before else None
    per_after = b["total_tokens"] / accepted_after if checked == len(after) and accepted_after else None
    return {
        "format": "carpool-session-comparison/1", "paired_tasks": len(before),
        "pairs_with_different_models": different_models, "pairs_with_unknown_models": unknown_models,
        "baseline": {"usage": a, "passed_checks": passed_before, "accepted_tasks": accepted_before,
                     "tokens_per_accepted_task": per_before},
        "candidate": {"usage": b, "passed_checks": passed_after, "accepted_tasks": accepted_after,
                      "tokens_per_accepted_task": per_after},
        "total_token_savings_pct": _saving(a["total_tokens"], b["total_tokens"]),
        "uncached_plus_output_savings_pct": _saving(a["uncached_plus_output_tokens"], b["uncached_plus_output_tokens"]),
        "tokens_per_accepted_task_savings_pct": _saving(per_before, per_after) if per_before is not None and per_after is not None else None,
        "quality": {"checked_tasks": checked, "checks": check_count, "regressions": regressions,
                    "improvements": improvements},
    }


def share_comparison(baseline: list[dict], candidate: list[dict]) -> str:
    """Render a paired comparison using aggregate counts and fixed labels."""
    report = compare(baseline, candidate, require_conditions=True)
    tasks, quality = report["paired_tasks"], report["quality"]
    if quality["checked_tasks"] != tasks:
        raise ValueError("a shareable comparison requires quality checks for every pair")
    before, after = report["baseline"], report["candidate"]
    counts = [
        ("Total tokens", "total_tokens"),
        ("Uncached input + output", "uncached_plus_output_tokens"),
        ("Cache-read tokens", "cached_input_tokens"),
        ("Cache-write tokens", "cache_write_tokens"),
    ]
    checks = quality["checks"]
    cold = sum(run["conditions"]["cache"] == "cold" for run in baseline)
    warm = sum(run["conditions"]["cache"] == "warm" for run in baseline)
    return "\n".join([
        "# Carpool session comparison",
        "",
        f"Paired tasks: {tasks:,} · Checks that regressed: {len(quality['regressions']):,}",
        "",
        "| Metric | Baseline | Carpool |",
        "| --- | ---: | ---: |",
        *(f"| {name} | {before['usage'][key]:,} | {after['usage'][key]:,} |" for name, key in counts),
        f"| Checks passed | {before['passed_checks']:,}/{checks:,} | {after['passed_checks']:,}/{checks:,} |",
        f"| Tasks accepted | {before['accepted_tasks']:,}/{tasks:,} | {after['accepted_tasks']:,}/{tasks:,} |",
        "",
        "Each pair used the same client and usage source, with matching recorded model, starting revision, and effort.",
        f"Starting cache labels matched: {cold:,} cold, {warm:,} warm, {tasks - cold - warm:,} other.",
        "Counts reflect logged usage and recorded checks. Subscription billing and quotas depend on the provider.",
    ])

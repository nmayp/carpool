"""Qualification of proxy policies from paired, completed coding tasks."""
from __future__ import annotations

import hashlib
import json
import math
import random
from pathlib import Path

from . import anthropic_cache, read_context
from .replay import wilson

REPORT_KIND = "paired-developer-workflows-v1"
MIN_TASKS = 12
MIN_CHANGED = 6
MIN_SAVING = 0.05


def fingerprint(workflow: str, model: str, plan: str, path: str, upstream: str) -> str:
    module = anthropic_cache if plan == anthropic_cache.CACHE_CONVERSATION else read_context
    code = hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
    payload = (REPORT_KIND, workflow, model, plan, path, upstream.rstrip("/"), code)
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def _cost_per_success(cases, arm):
    successes = sum(r[arm]["passed"] for r in cases)
    return sum(r[arm]["cost_usd"] for r in cases) / successes if successes else None


def _saving(cases):
    baseline = _cost_per_success(cases, "baseline")
    candidate = _cost_per_success(cases, "candidate")
    return 1 - candidate / baseline if baseline and candidate is not None else None


def summarize(cases):
    """Use actual paired task costs, including failed attempts and original requests."""
    n = len(cases)
    seen = set()
    changed = []
    for row in cases:
        task = row["task"]
        if not isinstance(task, str) or not task or task in seen:
            raise ValueError("each paired task needs a unique identifier")
        seen.add(task)
        if not all(isinstance(row[k], str) and row[k] for k in ("repository", "category")):
            raise ValueError("tasks need repository and category labels")
        for arm in ("baseline", "candidate"):
            result = row[arm]
            cost, calls = result["cost_usd"], result["calls"]
            if (type(result["passed"]) is not bool or type(cost) not in (int, float)
                    or not math.isfinite(cost) or cost < 0 or type(calls) is not int or calls < 1):
                raise ValueError("each arm needs a checked outcome, a priced cost and at least one call")
        if type(row["candidate"]["changed"]) is not bool:
            raise ValueError("each candidate needs a proxy change flag")
        if row["candidate"]["changed"]:
            changed.append(row)
    regs = [row["task"] for row in cases if row["baseline"]["passed"] and not row["candidate"]["passed"]]
    baseline_ok = sum(r["baseline"]["passed"] for r in cases)
    candidate_ok = sum(r["candidate"]["passed"] for r in cases)
    changed_with_baseline = [row for row in changed if row["baseline"]["passed"]]
    changed_regs = sum(not r["candidate"]["passed"] for r in changed_with_baseline)
    point = _saving(cases)
    lower = None
    if point is not None and n >= MIN_TASKS:
        rng = random.Random(3701)
        samples = [_saving(rng.choices(cases, k=n)) for _ in range(2000)]
        # A resample with no completed tasks cannot establish a saving.
        values = sorted(v if v is not None else -1.0 for v in samples)
        lower = values[49]
    return {"tasks": n, "changed_tasks": len(changed), "baseline_passed": baseline_ok, "candidate_passed": candidate_ok,
            "repositories": len({r["repository"] for r in cases}), "categories": len({r["category"] for r in cases}),
            "changed_checked": len(changed_with_baseline),
            "changed_repositories": len({r["repository"] for r in changed_with_baseline}),
            "changed_categories": len({r["category"] for r in changed_with_baseline}),
            "baseline_usd_per_success": _cost_per_success(cases, "baseline"),
            "candidate_usd_per_success": _cost_per_success(cases, "candidate"),
            "savings_fraction": point, "savings_lower_95": lower, "regressed_tasks": regs,
            "changed_regression_rate_upper_95": wilson(changed_regs, len(changed_with_baseline))[1]}


def assessment(report):
    if report.get("kind") != REPORT_KIND or report.get("mode") != "live" or report.get("complete") is not True:
        return False, ["requires a complete paired live developer-workflow report"], None
    info = summarize(report["tasks"])
    reasons = []
    if info["tasks"] < MIN_TASKS or info["changed_checked"] < MIN_CHANGED or info["repositories"] < 2 or info["categories"] < 3:
        reasons.append(f"needs {MIN_TASKS} tasks, {MIN_CHANGED} changed tasks, two repositories and three categories")
    if info["changed_repositories"] < 2 or info["changed_categories"] < 2:
        reasons.append("needs checked changes on both repositories and at least two categories")
    if info["regressed_tasks"] or info["candidate_passed"] < info["baseline_passed"]:
        reasons.append("quality regressed on a paired task")
    if min(info["baseline_passed"], info["candidate_passed"]) < 0.9 * info["tasks"]:
        reasons.append("both arms must complete at least 90% of tasks")
    if info["savings_lower_95"] is None or info["savings_lower_95"] < MIN_SAVING:
        reasons.append("lower savings bound is below 5% per completed task")
    return not reasons, reasons, info

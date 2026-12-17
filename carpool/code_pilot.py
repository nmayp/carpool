"""A small paired, paid smoke test. Fixed local fixtures, never run during ordinary work.

Each arm sees the same files from scratch, identical prompts and identical permission limits.
Grade artifacts as data. Never import or execute the model's changes. These related examples
are a screening test, not independent samples for the population quality bound.
"""
from __future__ import annotations

import ast
import json
import math
import os
import subprocess
import tempfile
import time
from pathlib import Path

from . import code

CASES = (("quota", 20), ("retention", 30), ("capacity", 120), ("retries", 5))
FAMILIES = ("repair", "refactor", "tests", "docs")
ARMS = ("plain", "carpool")


def fixture(name, limit, family):
    """Return UTF-8 start files, prompt, output path and expected content."""
    config = {f"{name}_{i:02}": limit + i for i in range(32)}
    key = f"{name}_17"
    before = json.dumps(config, indent=2) + "\n"
    files = {"limits.json": before}
    if family == "repair":
        src = ('import json\nfrom pathlib import Path\n\n'
               'LIMITS = json.loads(Path("limits.json").read_text())\n\n'
               'def allowed(rule, count):\n    return count < LIMITS[rule]\n')
        files["policy.py"] = src
        return (files, "Change only the comparison operator in policy.py. A count equal to its limit "
                "must be allowed. Do not edit any other file.", "policy.py", src.replace(" < ", " <= "))
    if family == "refactor":
        return (files, "Refactor limits.json into a JSON array, in original key order, with exactly "
                "two fields per item, rule (the old key) and limit (its original integer). "
                "Keep every entry. Only edit limits.json.", "limits.json",
                [{"rule": k, "limit": v} for k, v in config.items()])
    if family == "tests":
        cases = [{"count": config[key] + i, "allowed": i <= 0} for i in (-1, 0, 1)]
        return (files, f"Use limits.json. Write cases.json, a JSON array for {key} with exactly three cases "
                "in ascending order, one below its limit, equal and one above. Each object has count (int) "
                "and allowed (boolean, true at or below limit). Leave limits.json unchanged.", "cases.json", cases)
    return (files, f"Write only USAGE.md. Document {key} from limits.json in exactly two lines. "
            f"Line one is '# {key}'. Line two is 'Counts up to N are allowed. The first rejected count is M.' "
            "Replace N and M with the correct integers. Leave limits.json unchanged.", "USAGE.md",
            f"# {key}\nCounts up to {config[key]} are allowed. The first rejected count is {config[key]+1}.")


def grade(root, spec):
    files, _, output, expected = spec
    try:
        # Fail on changes outside the requested artifact, including deleted inputs and symlinks.
        if {p.name for p in root.iterdir()} != set(files) | {output}:
            return False
        for p in root.iterdir():
            if p.is_symlink() or not p.is_file() or p.stat().st_size > 65536:
                return False
            if p.name != output and p.read_text(encoding="utf-8") != files[p.name]:
                return False
        text = (root / output).read_text(encoding="utf-8")
        if output.endswith(".py"):
            return ast.dump(ast.parse(text)) == ast.dump(ast.parse(expected))
        if output.endswith(".json"):
            return json.dumps(json.loads(text), sort_keys=True) == json.dumps(expected, sort_keys=True)
        return text.strip() == expected
    except (OSError, ValueError, SyntaxError, RecursionError):
        return False


def attempt(claude, arm, spec, cap, work):
    project = work / "project"
    project.mkdir()
    for name, text in spec[0].items():
        (project / name).write_text(text, encoding="utf-8")
    # Restrict the pilot to file operations. No project hooks, shell, agents or MCP integrations.
    opts = ["--permission-mode", "acceptEdits", "--tools", "Read,Grep,Glob,Edit,Write",
            "--strict-mcp-config", "--setting-sources", "", "--effort", "medium",
            "--max-budget-usd", f"{cap:.4f}", "--max-turns", "8"]
    env = dict(os.environ, CARPOOL_CODE="1")
    if arm == "carpool":
        meter = work / "counts"
        meter.touch(mode=0o600)
        opts = code.trim_args(opts, compact=True, meter=meter)
        env[code.CACHE_5M] = "1"
    start = time.monotonic()
    proc = subprocess.run([*claude, "-p", "--output-format", "json", *opts], input=spec[1], cwd=project,
                          env=env, text=True, capture_output=True, timeout=300)
    elapsed = time.monotonic() - start
    response = code._result(proc.stdout)
    price = response.get("total_cost_usd")
    if type(price) not in (float, int) or not math.isfinite(price) or price <= 0:
        raise ValueError("unpriced or missing Claude Code response. Stopped to avoid untracked charges")
    usage = response.get("usage") or {}
    writes = usage.get("cache_creation") or {}
    return {"usd": price, "seconds": round(elapsed, 2), "models": sorted(response.get("modelUsage") or {}),
            "pass": proc.returncode == 0 and not response.get("is_error") and grade(project, spec),
            "calls": response.get("num_turns"), "cache_read": usage.get("cache_read_input_tokens"),
            "write_5m": writes.get("ephemeral_5m_input_tokens"), "write_1h": writes.get("ephemeral_1h_input_tokens")}


def _change(base, candidate):
    return round(100 * (1 - candidate / base), 2) if base and candidate is not None else None


def comparison(rows):
    costs, passes, per = {}, {}, {}
    for arm in ARMS:
        costs[arm] = sum(r[arm]["usd"] for r in rows)
        passes[arm] = sum(r[arm]["pass"] for r in rows)
        per[arm] = costs[arm] / passes[arm] if passes[arm] else None
    return {"paired": len(rows), "spend_usd": costs, "passed": passes,
            "spend_savings_pct": _change(costs["plain"], costs["carpool"]),
            "per_pass_savings_pct": _change(per["plain"], per["carpool"]),
            "lost_passes": [r["task"] for r in rows if r["plain"]["pass"] and not r["carpool"]["pass"]],
            "models_matched": all(r["plain"]["models"] and r["plain"]["models"] == r["carpool"]["models"]
                                  for r in rows)}


def run(claude, budget):
    if not math.isfinite(budget) or not 1 <= budget <= 100:
        raise ValueError("--verify-usd needs a target between 1 and 100 list-price dollars")
    if any(k in os.environ for k in (code.CACHE_5M, "CLAUDE_CODE_PROMPT_CACHE_TTL", "DISABLE_PROMPT_CACHING")):
        raise ValueError("a cache override prevents a matched default comparison")
    version = subprocess.run([*claude, "--version"], capture_output=True, text=True, timeout=15, check=False)
    if version.returncode or "Claude Code" not in version.stdout:
        raise ValueError("Claude Code is required for verification")
    count = len(CASES) * len(FAMILIES) * 2
    cap = math.floor(budget * 10000 / count) / 10000
    print(f"Paid screening pilot · {count} fresh Claude Code sessions · target ${budget:.2f} at list price. "
          "A model call may overshoot. No quality guarantee.", flush=True)
    total, rows = 0.0, []
    try:
        for i, (name, limit) in enumerate(CASES):
            for j, family in enumerate(FAMILIES):
                row = {"family": family, "task": f"{name}-{family}"}
                spec = fixture(name, limit, family)
                # Balance order by family and project. Never silently rerun or omit a failed check.
                for arm in (ARMS if (i + j) % 2 == 0 else ARMS[::-1]):
                    if total + cap > budget + 1e-8:
                        raise ValueError("insufficient remaining budget for the next arm")
                    with tempfile.TemporaryDirectory(prefix="carpool-pair-") as work:
                        result = attempt(claude, arm, spec, cap, Path(work))
                    total += result["usd"]
                    row[arm] = result
                    print(json.dumps({"task": row["task"], "arm": arm, **result}), flush=True)
                rows.append(row)
    except (subprocess.TimeoutExpired, ValueError, OSError, KeyboardInterrupt) as exc:
        print(f"Incomplete pilot · {len(rows)} pairs · ${total:.4f} known. No savings conclusion.")
        if isinstance(exc, KeyboardInterrupt):
            return 130
        if isinstance(exc, subprocess.TimeoutExpired):
            raise ValueError("Claude Code timed out. Charges for the final session are unknown") from exc
        raise
    overall = comparison(rows)
    print(json.dumps({"client": version.stdout.strip(), "overall": overall,
                      "families": {f: comparison([r for r in rows if r["family"] == f]) for f in FAMILIES}},
                     indent=2))
    print("Exploratory only · four related fixtures with file tools. Cache warmth is uncontrolled. "
          "A lost pass or unmatched models blocks promotion. Broad savings and quality remain unproven.")
    return 1 if overall["lost_passes"] or not overall["models_matched"] or not overall["passed"]["plain"] else 0

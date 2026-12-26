"""Community results: share a replay without sharing your data, and build the public board from all of them.

    junyir submit replay.json --task "support-ticket triage" --kind classification --data "real, internal" \\
        --by "@you" --out results/community/2026-11-ticket-triage.json
    junyir board results/community --out docs/BOARD.md        # --check: validate only (CI)

A submission keeps what others need to judge the result: plans, quality, cost per correct record and its
interval, regression counts and bounds, model and backend specs, cache state and isolation, thresholds, the
recommendation. It drops what could identify your data: record IDs (regressions become counts), local file
paths, instruction and schema hashes are kept only as hashes, and the dataset block is reduced to what you
choose to say about it. Read the file before you publish it.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

FORMAT = "junyir-replay-submission/1"
ROW_KEYS = ("plan", "cache_state", "n", "labeled_n", "correct", "quality", "quality_basis", "unresolved", "requests",
            "retry_requests", "input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens",
            "cost_usd", "cost_basis", "cost_per_correct", "elapsed_seconds", "tokens_estimated", "models",
            "quality_ci", "regression_rate_upper", "saving_ci")
KINDS = ("extraction", "classification", "long-context", "agent-fanout", "summarisation", "other")


def make_submission(rep: dict, *, task: str, kind: str, data: str, by: str, notes: str = "") -> dict:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if not rep.get("rows") or "recommendation" not in rep:
        raise ValueError("not a junyir replay report (no rows or recommendation)")
    prov = rep.get("provenance", {})
    rows = []
    for r in rep["rows"]:
        x = {k: r.get(k) for k in ROW_KEYS}
        x["regressions"] = len(r.get("regressions") or [])
        x["improvements"] = len(r.get("improvements") or [])
        scored = r.get("labeled_n") if r.get("quality_basis") == "expected answers" else None
        scored = r.get("n") if scored is None else scored
        if x.get("quality_ci") is None and r.get("correct") is not None and scored:  # reports made before intervals
            from .replay import wilson

            x["quality_ci"] = [round(v, 4) for v in wilson(r["correct"], scored)]
            x["regression_rate_upper"] = round(wilson(x["regressions"], scored)[1], 4)
        rows.append(x)
    rec = rep["recommendation"]
    return {
        "format": FORMAT, "submitted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "task": task, "kind": kind, "data": data, "by": by, "notes": notes,
        "records": {k: rep.get("records", {}).get(k) for k in ("held_out", "tuning", "holdout_fraction", "seed")},
        "setup": {"junyir": prov.get("junyir"), "backends": _scrub(prov.get("backends")),
                  "prices": prov.get("prices"), "cache_isolation": prov.get("cache_isolation"),
                  "thresholds": prov.get("thresholds"), "run_at": prov.get("run_at"),
                  "records_sha256": prov.get("records_sha256")},
        "rows": rows,
        "recommendation": {"plan": rec.get("plan"), "cache_state": rec.get("cache_state"),
                           "fallback": rec.get("fallback"), "saving_per_correct": rec.get("saving_per_correct"),
                           "reason": rec.get("reason")},
    }


def _scrub(v):
    """Backend descriptions without anything that looks like a path, URL credentials or a key."""
    from .audit import redact

    if isinstance(v, dict):
        return {k: _scrub(x) for k, x in v.items() if k not in ("url", "api_key", "api_base")}
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    if isinstance(v, str):
        return redact(v)
    return v


def validate(sub: dict) -> list[str]:
    errs = []
    if sub.get("format") != FORMAT:
        errs.append(f"format must be {FORMAT}")
    for k in ("task", "kind", "data", "by", "rows", "recommendation"):
        if not sub.get(k):
            errs.append(f"missing {k}")
    if sub.get("kind") not in KINDS:
        errs.append(f"kind must be one of {', '.join(KINDS)}")
    rows = sub.get("rows") or []
    if not any(r.get("plan") == "direct" and r.get("cache_state") == "none" for r in rows):
        errs.append("no direct baseline row")
    for r in rows:
        for k in ("regressions", "improvements"):
            if not isinstance(r.get(k), int):
                errs.append(f"row {r.get('plan')}: {k} must be a count (no record IDs)")
    blob = json.dumps(sub)
    if '"record_ids"' in blob or '"wrong_ids"' in blob:
        errs.append("contains record IDs")
    return errs


def _load(dir_: str) -> list[tuple[str, dict]]:
    out = []
    for p in sorted(Path(dir_).glob("*.json")):
        out.append((p.name, json.loads(p.read_text())))
    return out


def board(dir_: str) -> tuple[str, list[str]]:
    subs = _load(dir_)
    errors = []
    lines = ["# Results board", "",
             "## Claude Code", "",
             "[Measure your own settings](guides/session-measurement.md#local-experiment) · "
             "[Replication form](../.github/ISSUE_TEMPLATE/claude-code-comparison.yml)", "",
             "## Replay workloads", "",
             "Replays submitted with `junyir submit` (see docs/guides/EVALUATE.md). Each row is one workload: what the "
             "planner recommended against direct calls on held-out records. Synthetic and real data are marked. "
             "Failures are as useful as wins.", "",
             "| task | kind | data | model / backend | held out | recommendation | cost per correct vs direct [95%] | "
             "quality direct → rec. | regressions (≤95%) | by | file |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, s in subs:
        e = validate(s)
        if e:
            errors += [f"{name}: {x}" for x in e]
            continue
        rows = s["rows"]
        d = next(r for r in rows if r["plan"] == "direct" and r["cache_state"] == "none")
        rec = s["recommendation"]
        best = next((r for r in rows if r["plan"] == rec["plan"] and r["cache_state"] == rec["cache_state"]), d)
        if rec.get("fallback"):
            saving = "— (kept direct)"
        else:
            sv = rec.get("saving_per_correct")
            ci = best.get("saving_ci")
            saving = (f"−{sv:.0%}" if sv is not None else "?") + (f" [−{ci[0]:.0%}, −{ci[1]:.0%}]" if ci else "")
        b = s["setup"].get("backends") or {}
        model = b.get("primary") if isinstance(b.get("primary"), str) else (b.get("kind") or "?")
        q = lambda r: "?" if r.get("quality") is None else f"{r['quality']:.0%}"  # noqa: E731
        ru = best.get("regression_rate_upper")
        held_out = str(s["records"].get("held_out"))
        if d.get("quality_basis") == "expected answers" and d.get("labeled_n") not in (None, d.get("n")):
            held_out += f" ({d['labeled_n']} labeled)"
        lines.append(f"| {s['task']} | {s['kind']} | {s['data']} | {model} | {held_out} | "
                     f"{rec['plan']}{'' if rec.get('cache_state') in (None, 'none') else ' (' + rec['cache_state'] + ')'} | "
                     f"{saving} | {q(d)} → {q(best)} | {best.get('regressions', 0)}"
                     f"{'' if ru is None else f' (≤{ru:.0%})'} | {s['by']} | [{name}](../results/community/{name}) |")
    if not subs:
        lines.append("| (no submissions yet) | | | | | | | | | | |")
    return "\n".join(lines) + "\n", errors


def submission_from_file(path: str, **kw) -> dict:
    return make_submission(json.loads(Path(path).read_text()), **kw)


def write(sub: dict, out: Optional[str]) -> str:
    target = Path(out or f"results/community/{datetime.now(timezone.utc):%Y-%m-%d}-{sub['task'][:40].replace(' ', '-')}.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(sub, indent=2, ensure_ascii=False) + "\n")
    return str(target)

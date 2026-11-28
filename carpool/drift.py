"""Drift checks: notice when a rolled-out change starts costing quality, and switch it off if asked.

    carpool drift check --log realized.jsonl --store policies.json                 # free: realized numbers only
    carpool drift replay fresh.json --workflow invoices --store policies.json \\
        --source replay.json --backend <spec> --sample 60 --yes [--disable-on-drift]  # re-measures on fresh traffic

Both exit with status 3 when they find drift, so a scheduled job (examples/drift-weekly.yml) can alert.

`check` compares, per workflow with an active policy, the policy arm's last `--window-days` of realized runs
with (a) its own previous `--baseline-days` and (b) the control arm over the same window: unresolved rate,
check pass rate, feedback accuracy and cost per resolved record. Small samples are reported, not flagged.

`replay` runs the policy's plan and direct calls again on a fresh sample of records (or conversations, with
`--convo`) and compares the result with the replay that justified the policy: the policy's quality against
direct then and now. Fresh traffic is where drift shows: inputs change, providers change models.
"""
from __future__ import annotations

from .jsonl import lines as _jsonl_lines

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional


def _ts(s: str) -> Optional[datetime]:
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _agg(runs: list[dict], fb: dict) -> dict:
    n = sum(r["records"] for r in runs)
    ok = sum(r["ok"] for r in runs)
    ids = [i for r in runs for i in r.get("record_ids", [])]
    judged = [fb[(r["workflow"], i)] for r in runs for i in r.get("record_ids", []) if (r["workflow"], i) in fb]
    cost = sum(r.get("cost_usd") or 0 for r in runs)
    return {"runs": len(runs), "records": n,
            "unresolved_rate": (sum(r["unresolved"] for r in runs) / n) if n else None,
            "check_pass_rate": (sum(r.get("checks_passed", 0) for r in runs) / n) if n else None,
            "accuracy": (sum(judged) / len(judged)) if judged else None, "feedback": len(judged),
            "cost_per_resolved": (cost / ok) if ok else None, "_ids": len(ids)}


def check(log_path: str, store=None, *, window_days: float = 7, baseline_days: float = 28, tolerance: float = 0.03,
          min_records: int = 50, now: Optional[datetime] = None) -> dict:
    rows = [json.loads(l) for l in _jsonl_lines(Path(log_path).read_text())] if Path(log_path).exists() else []
    fb = {(r["workflow"], r["record_id"]): r["correct"] for r in rows if r.get("type") == "feedback"}
    runs = [r for r in rows if r.get("type") == "run" and _ts(r.get("ts"))]
    now = now or datetime.now(timezone.utc)
    w0, b0 = now - timedelta(days=window_days), now - timedelta(days=window_days + baseline_days)
    active = None if store is None else {k for k, p in store.all().items() if p.enabled}
    out, flagged = {}, []
    for wf in sorted({r["workflow"] for r in runs}):
        if active is not None and wf not in active:
            continue
        mine = [r for r in runs if r["workflow"] == wf]
        recent_p = [r for r in mine if r["arm"] == "policy" and _ts(r["ts"]) >= w0]
        before_p = [r for r in mine if r["arm"] == "policy" and b0 <= _ts(r["ts"]) < w0]
        recent_c = [r for r in mine if r["arm"] == "control" and _ts(r["ts"]) >= w0]
        cur, prev, ctl = _agg(recent_p, fb), _agg(before_p, fb), _agg(recent_c, fb)
        findings = []

        def worse(metric: str, higher_is_better: bool, ref: dict, label: str) -> None:
            a, b = cur.get(metric), ref.get(metric)
            if a is None or b is None or cur["records"] < min_records or ref["records"] < min_records:
                return
            d = (b - a) if higher_is_better else (a - b)
            if d > tolerance:
                findings.append(f"{metric.replace('_', ' ')} {a:.1%} vs {b:.1%} {label}")

        for ref, label in ((prev, "in the previous period"), (ctl, "in the control arm this period")):
            worse("unresolved_rate", False, ref, label)
            worse("check_pass_rate", True, ref, label)
            worse("accuracy", True, ref, label)
        if cur["cost_per_resolved"] and prev["cost_per_resolved"] and cur["records"] >= min_records \
                and cur["cost_per_resolved"] > prev["cost_per_resolved"] * 1.25:
            findings.append(f"cost per resolved record up {cur['cost_per_resolved'] / prev['cost_per_resolved'] - 1:.0%} "
                            "on the previous period")
        status = "drift" if findings else ("too few records" if cur["records"] < min_records else "ok")
        if findings:
            flagged.append(wf)
        out[wf] = {"status": status, "findings": findings,
                   "policy_recent": {k: v for k, v in cur.items() if not k.startswith("_")},
                   "policy_previous": {k: v for k, v in prev.items() if not k.startswith("_")},
                   "control_recent": {k: v for k, v in ctl.items() if not k.startswith("_")}}
    return {"kind": "realized", "checked_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "window_days": window_days,
            "baseline_days": baseline_days, "tolerance": tolerance, "workflows": out, "drift": flagged}


def compare_replays(source: dict, fresh: dict, plan: str, tolerance: float = 0.03) -> dict:
    """The policy's quality relative to direct (or the baseline), in the approving replay and in a fresh one."""
    def rel(rep: dict) -> Optional[dict]:
        rows = rep["rows"]
        if rep.get("kind") == "conversations":
            r = next((x for x in rows if x["plan"] == plan and x["cache_state"] in ("none", "cold")), None)
            return None if r is None else {"metric": "as good as baseline", "value": r["noninferior"],
                                           "ci": r["noninferior_ci"], "saving": r["saving"], "n": r["n"]}
        d = next(x for x in rows if x["plan"] == "direct" and x["cache_state"] == "none")
        r = next((x for x in rows if x["plan"] == plan and x["cache_state"] in ("none", "cold")), None)
        if r is None or r["quality"] is None or d["quality"] is None:
            return None
        sav = (1 - r["cost_per_correct"] / d["cost_per_correct"]) if r["cost_per_correct"] and d["cost_per_correct"] else None
        return {"metric": "quality minus direct", "value": round(r["quality"] - d["quality"], 4),
                "regressions": len(r["regressions"]), "regression_rate_upper": r.get("regression_rate_upper"),
                "saving": None if sav is None else round(sav, 4), "n": r["n"]}

    then, now = rel(source), rel(fresh)
    findings = []
    if then is None or now is None:
        findings.append(f"plan {plan!r} not found in both replays")
    else:
        if now["value"] is not None and then["value"] is not None and then["value"] - now["value"] > tolerance:
            findings.append(f"{now['metric']}: {now['value']:+.1%} now vs {then['value']:+.1%} when approved")
        if now.get("saving") is not None and then.get("saving") is not None and then["saving"] - now["saving"] > 0.15:
            findings.append(f"saving {now['saving']:.0%} now vs {then['saving']:.0%} when approved")
        rec = fresh.get("recommendation", {})
        if rec.get("plan") != plan and rec.get("fallback"):
            findings.append(f"a fresh replay no longer recommends {plan} ({rec.get('reason')})")
    return {"kind": "replay", "plan": plan, "then": then, "now": now, "findings": findings,
            "drift": bool(findings), "tolerance": tolerance}


def render(rep: dict) -> str:
    L = []
    if rep["kind"] == "realized":
        L.append(f"drift check {rep['checked_at']} · last {rep['window_days']:g} days vs the {rep['baseline_days']:g} before, "
                 f"tolerance {rep['tolerance']:.0%}")
        for wf, x in rep["workflows"].items():
            L.append(f"  {wf}: {x['status'].upper()}" + ("" if not x["findings"] else " — " + "; ".join(x["findings"])))
        if not rep["workflows"]:
            L.append("  no runs in the log")
    else:
        L.append(f"drift replay · plan {rep['plan']}: {'DRIFT' if rep['drift'] else 'ok'}")
        L.append(f"  when approved: {rep['then']}")
        L.append(f"  now:           {rep['now']}")
        for f in rep["findings"]:
            L.append(f"  - {f}")
    return "\n".join(L)

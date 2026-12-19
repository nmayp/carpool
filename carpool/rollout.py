"""Roll out a replayed plan gradually, measure what it really saves, and switch it off in one step.

    carpool policy set invoice-extract --plan grouped+cache --rollout 10 --store policies.json
    carpool rollout run workload.json --workflow invoice-extract --store policies.json --log realized.jsonl
    carpool rollout report realized.jsonl
    carpool policy disable invoice-extract --reason "quality dip" --store policies.json

A policy says, per workflow, which plan to use, for what share of records, and when to stop on its own.
Records are split into the policy's arm and a direct-call control arm by a hash of (workflow, record id), so
a record always lands in the same arm and the split does not depend on order. Both arms use the same
validation and retries. Every run appends realized numbers per arm to a JSONL log; `report` turns them into
cost per resolved record, unresolved rate, latency and (if you send feedback on correctness) accuracy, per
arm. A guard disables the policy when the treatment's unresolved rate or check pass rate gets worse than the
policy allows. With the policy disabled, or CARPOOL_KILL_SWITCH=1 in the environment, everything goes direct.
"""
from __future__ import annotations

from .jsonl import lines as _jsonl_lines

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .extract import ExtractionResult, as_records, extract
from .replay import Backends, Plan, parse_plan, run_plan
from .workload import Workload

KILL_SWITCH = "CARPOOL_KILL_SWITCH"


@dataclass
class Policy:
    workflow: str
    plan: str  # a replay plan, e.g. "grouped:k=8+cache"
    rollout_pct: float = 10.0  # share of records in the policy arm, 0-100
    enabled: bool = True
    max_unresolved_rate: float = 0.05  # guard: disable if the policy arm's unresolved rate goes above this
    max_check_pass_drop: float = 0.02  # guard: disable if its pass rate falls this far below the control arm's
    min_records_for_guard: int = 50  # the guard waits for this many policy-arm records
    source: str = ""  # e.g. the replay report that justified it
    disabled_reason: str = ""
    updated_at: str = ""
    version: str = ""  # new on every change; the guard and `report(..., version=)` count only runs under it
    trial: str = ""  # session plans: levers still on trial ("+"-joined), kept only once certified (carpool plan)

    def plan_obj(self) -> Plan:
        return parse_plan(self.plan)


def _check_plan(plan: str) -> None:
    """A replay plan (`grouped:k=8+cache`) or a Claude Code session plan (`session:cache-5m+trim`, carpool plan)."""
    if plan.startswith("session:"):
        from .levers import REGISTRY, builtins

        builtins()
        unknown = [n for n in plan[len("session:"):].split("+") if n and ("session", n) not in REGISTRY]
        if unknown:
            raise ValueError(f"unknown session levers {unknown}")
        return
    parse_plan(plan)


class PolicyStore:
    """Policies in one JSON file. Writes are atomic (write then rename)."""

    def __init__(self, path: str):
        self.path = Path(path)

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text() or "{}").get("policies", {})

    def _save(self, pol: dict) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps({"policies": pol}, indent=2, sort_keys=True) + "\n")
        tmp.replace(self.path)

    def all(self) -> dict[str, Policy]:
        return {k: Policy(**v) for k, v in self._load().items()}

    def get(self, workflow: str) -> Optional[Policy]:
        return self.all().get(workflow)

    def set(self, policy: Policy) -> Policy:
        _check_plan(policy.plan)  # fail early on a bad plan
        if not 0 <= policy.rollout_pct <= 100:
            raise ValueError("rollout_pct must be between 0 and 100")
        pol = self._load()
        policy.updated_at = _now()
        policy.version = hashlib.sha256(f"{policy.workflow}{time.time_ns()}".encode()).hexdigest()[:12]
        pol[policy.workflow] = asdict(policy)
        self._save(pol)
        return policy

    def remove(self, workflow: str) -> bool:
        pol = self._load()
        if workflow not in pol:
            return False
        del pol[workflow]
        self._save(pol)
        return True

    def disable(self, workflow: str, reason: str) -> Policy:
        p = self.get(workflow)
        if p is None:
            raise KeyError(f"no policy for {workflow!r}")
        p.enabled, p.disabled_reason = False, reason
        return self.set(p)

    def enable(self, workflow: str) -> Policy:
        p = self.get(workflow)
        if p is None:
            raise KeyError(f"no policy for {workflow!r}")
        p.enabled, p.disabled_reason = True, ""
        return self.set(p)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def bucket(workflow: str, record_id: str) -> float:
    """A stable number in [0, 100) for (workflow, record): the record's place in the rollout."""
    h = hashlib.sha256(f"{workflow}\x00{record_id}".encode()).hexdigest()
    return int(h[:12], 16) / 16 ** 12 * 100


@dataclass
class RolloutResult:
    results: dict  # record id -> ExtractedRecord, both arms merged
    arms: dict = field(default_factory=dict)  # arm -> summary
    events: list = field(default_factory=list)


def _arm_cost(res: ExtractionResult, prices) -> tuple:
    """(USD, complete?) for one arm: the backend's reported cost, else the price table's, per call."""
    if not res.ledger.calls:
        return 0.0, True
    total, complete = 0.0, True
    for c in res.ledger.calls:
        usd, _basis = prices.cost(c) if prices is not None else ((c.cost_usd, "reported") if c.cost_usd else (None, "unknown"))
        if usd is None:
            complete = False
        else:
            total += usd
    return total, complete


def _arm_line(workflow: str, arm: str, plan: str, res: ExtractionResult, run_id: str, version: str = "",
              prices=None) -> dict:
    s = res.summary()
    cost, cost_complete = _arm_cost(res, prices)
    passed = sum(1 for r in res if r.ok and r.checks_passed is not False and r.schema_valid is not False)
    return {"type": "run", "ts": _now(), "run_id": run_id, "policy_version": version, "workflow": workflow,
            "arm": arm, "plan": plan,
            "records": s["records"], "ok": s["ok"], "unresolved": s["unresolved"], "checks_passed": passed,
            "requests": s["requests"], "retry_requests": s["retry_requests"], "input_tokens": s["input_tokens"],
            "cached_input_tokens": s["cached_input_tokens"], "cache_write_tokens": s["cache_write_tokens"],
            "output_tokens": s["output_tokens"], "cost_usd": cost, "cost_reported": cost_complete,
            "elapsed_seconds": s["elapsed_seconds"], "record_ids": [r.id for r in res]}


def run_workflow(workflow: str, w: Workload, backends: Backends, store: PolicyStore, log_path: str, *,
                 records=None, workers: int = 8, compiled: Optional[Callable] = None,
                 compressor: Optional[Callable] = None, prices=None, threshold: Optional[int] = None) -> RolloutResult:
    """Process `records` (default: all of the workload's) for `workflow` under its policy."""
    recs = as_records(records) if records is not None else w.records
    pol = store.get(workflow)
    killed = os.environ.get(KILL_SWITCH, "") not in ("", "0")
    active = pol is not None and pol.enabled and not killed and pol.rollout_pct > 0
    treat = [r for r in recs if active and bucket(workflow, r.id) < pol.rollout_pct]
    plan = pol.plan_obj() if treat else None
    if plan is not None and plan.routed == "threshold" and (threshold is None or threshold <= 0):
        raise ValueError("routed:threshold needs the measured length threshold")
    treat_ids = {r.id for r in treat}
    control = [r for r in recs if r.id not in treat_ids]
    run_id = hashlib.sha256(f"{workflow}{time.time_ns()}".encode()).hexdigest()[:12]
    out = RolloutResult({})
    lines = []
    reason = ("kill switch" if killed else "no policy" if pol is None else "policy disabled" if not pol.enabled
              else "")
    if control:
        res = extract(control, w.instructions, w.schema, backends.primary(), checks=w.checks, group_key=w.group_key,
                      max_batch=1, retries=2, workers=workers)
        out.results.update(res.records)
        arm = "control" if active else f"direct ({reason or 'rollout 0%'})"
        lines.append(_arm_line(workflow, arm, "direct", res, run_id, pol.version if active else "", prices))
    if treat:
        res, _ = run_plan(plan, w, treat, backends, compiled=compiled, compressor=compressor,
                          threshold=threshold, workers=workers)
        out.results.update(res.records)
        lines.append(_arm_line(workflow, "policy", pol.plan, res, run_id, pol.version, prices))
    with open(log_path, "a") as f:
        for ln in lines:
            f.write(json.dumps(ln) + "\n")
    out.arms = {ln["arm"]: {k: v for k, v in ln.items() if k != "record_ids"} for ln in lines}
    if active:
        ev = guard(workflow, store, log_path)
        if ev:
            out.events.append(ev)
    # keep input order
    out.results = {r.id: out.results[r.id] for r in recs}
    return out


def record_feedback(log_path: str, workflow: str, record_id: str, correct: bool, note: str = "") -> None:
    """Report whether a delivered result was right (from a reviewer, a downstream system, a later audit).
    `report` uses it to give realized accuracy per arm."""
    with open(log_path, "a") as f:
        f.write(json.dumps({"type": "feedback", "ts": _now(), "workflow": workflow, "record_id": record_id,
                            "correct": bool(correct), "note": note}) + "\n")


def _read(log_path: str) -> list[dict]:
    p = Path(log_path)
    if not p.exists():
        return []
    return [json.loads(l) for l in _jsonl_lines(p.read_text())]


def report(log_path: str, versions: Optional[dict] = None) -> dict:
    """Realized numbers per workflow and arm, and the saving of the policy arm against control."""
    rows = _read(log_path)
    fb: dict[tuple, bool] = {(r["workflow"], r["record_id"]): r["correct"] for r in rows if r.get("type") == "feedback"}
    agg: dict[tuple, dict] = {}
    for r in rows:
        if r.get("type") != "run":
            continue
        if versions and r["workflow"] in versions and r.get("policy_version") != versions[r["workflow"]]:
            continue  # runs under an earlier version of this workflow's policy
        k = (r["workflow"], r["arm"])
        a = agg.setdefault(k, {"runs": 0, "records": 0, "ok": 0, "unresolved": 0, "checks_passed": 0, "requests": 0,
                               "retry_requests": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0,
                               "cost_usd": 0.0, "elapsed_seconds": 0.0, "plans": set(), "ids": [],
                               "cost_complete": True})
        a["runs"] += 1
        for f in ("records", "ok", "unresolved", "checks_passed", "requests", "retry_requests", "input_tokens",
                  "cached_input_tokens", "output_tokens", "cost_usd", "elapsed_seconds"):
            a[f] += r.get(f) or 0
        a["plans"].add(r["plan"])
        a["ids"] += r.get("record_ids", [])
        a["cost_complete"] &= bool(r.get("cost_reported", True))
    out: dict[str, dict] = {}
    for (wf, arm), a in sorted(agg.items()):
        judged = [fb[(wf, i)] for i in a["ids"] if (wf, i) in fb]
        out.setdefault(wf, {})[arm] = {
            "plans": sorted(a["plans"]), "runs": a["runs"], "records": a["records"], "ok": a["ok"],
            "unresolved_rate": round(a["unresolved"] / a["records"], 4) if a["records"] else None,
            "check_pass_rate": round(a["checks_passed"] / a["records"], 4) if a["records"] else None,
            "requests": a["requests"], "retry_requests": a["retry_requests"],
            "tokens": a["input_tokens"] + a["output_tokens"], "cached_input_tokens": a["cached_input_tokens"],
            "cost_usd": round(a["cost_usd"], 6), "cost_complete": a["cost_complete"],
            "cost_per_record": round(a["cost_usd"] / a["records"], 8) if a["records"] else None,
            "cost_per_resolved": round(a["cost_usd"] / a["ok"], 8) if a["ok"] else None,
            "elapsed_per_record_s": round(a["elapsed_seconds"] / a["records"], 4) if a["records"] else None,
            "feedback": len(judged), "accuracy": round(sum(judged) / len(judged), 4) if judged else None,
        }
    for wf, arms in out.items():
        if "policy" in arms and "control" in arms and arms["control"]["cost_per_resolved"]:
            c, p = arms["control"], arms["policy"]
            arms["comparison"] = {
                "saving_per_resolved": round(1 - p["cost_per_resolved"] / c["cost_per_resolved"], 4)
                if p["cost_per_resolved"] is not None else None,
                "unresolved_delta": round((p["unresolved_rate"] or 0) - (c["unresolved_rate"] or 0), 4),
                "check_pass_delta": round((p["check_pass_rate"] or 0) - (c["check_pass_rate"] or 0), 4),
                "accuracy_delta": round(p["accuracy"] - c["accuracy"], 4)
                if p["accuracy"] is not None and c["accuracy"] is not None else None,
                "note": "realized in production traffic; arms are hash-split, so records differ between arms",
            }
    events = [r for r in rows if r.get("type") == "event"]
    return {"workflows": out, "events": events}


def guard(workflow: str, store: PolicyStore, log_path: str) -> Optional[dict]:
    """Disable the workflow's policy if the policy arm has done worse than the policy allows."""
    pol = store.get(workflow)
    if pol is None or not pol.enabled:
        return None
    # only runs under the current policy version: a changed or re-enabled policy starts with a clean record
    arms = report(log_path, {workflow: pol.version})["workflows"].get(workflow, {})
    p, c = arms.get("policy"), arms.get("control")
    if not p or p["records"] < pol.min_records_for_guard:
        return None
    why = None
    if p["unresolved_rate"] is not None and p["unresolved_rate"] > pol.max_unresolved_rate:
        why = f"unresolved rate {p['unresolved_rate']:.1%} above {pol.max_unresolved_rate:.1%}"
    elif c and c["check_pass_rate"] is not None and p["check_pass_rate"] is not None and \
            p["check_pass_rate"] < c["check_pass_rate"] - pol.max_check_pass_drop:
        why = (f"check pass rate {p['check_pass_rate']:.1%} vs control {c['check_pass_rate']:.1%} "
               f"(allowed drop {pol.max_check_pass_drop:.1%})")
    elif p["accuracy"] is not None and c and c["accuracy"] is not None and p["feedback"] >= 20 and \
            p["accuracy"] < c["accuracy"] - pol.max_check_pass_drop:
        why = f"feedback accuracy {p['accuracy']:.1%} vs control {c['accuracy']:.1%}"
    if not why:
        return None
    store.disable(workflow, f"guard: {why}")
    ev = {"type": "event", "ts": _now(), "workflow": workflow, "event": "policy disabled by guard", "reason": why}
    with open(log_path, "a") as f:
        f.write(json.dumps(ev) + "\n")
    return ev


def render_report(rep: dict) -> str:
    L = []
    for wf, arms in rep["workflows"].items():
        L.append(f"{wf}")
        for arm, a in arms.items():
            if arm == "comparison":
                continue
            acc = "-" if a["accuracy"] is None else f"{a['accuracy']:.1%} of {a['feedback']}"
            cost = f"${a['cost_per_resolved']:.6f}" if a["cost_per_resolved"] is not None else "unknown"
            L.append(f"  {arm:28s} {a['records']:6d} records  unresolved {a['unresolved_rate'] or 0:.1%}  "
                     f"checks {a['check_pass_rate'] or 0:.1%}  cost/resolved {cost}"
                     f"{'' if a['cost_complete'] else ' (some costs unreported)'}  "
                     f"{a['elapsed_per_record_s'] or 0:.3f}s/record  feedback accuracy {acc}  plans {','.join(a['plans'])}")
        cmp_ = arms.get("comparison")
        if cmp_:
            sv = cmp_["saving_per_resolved"]
            sv = "n/a" if sv is None else (f"{sv:.1%} lower" if sv >= 0 else f"{-sv:.1%} higher")
            L.append(f"  policy vs control: cost per resolved record {sv}, unresolved {cmp_['unresolved_delta']:+.1%}, "
                     f"check pass {cmp_['check_pass_delta']:+.1%}"
                     + ("" if cmp_["accuracy_delta"] is None else f", accuracy {cmp_['accuracy_delta']:+.1%}"))
    for e in rep["events"]:
        L.append(f"EVENT {e['ts']} {e['workflow']}: {e['event']} ({e.get('reason', '')})")
    return "\n".join(L) or "no runs logged"

"""Replay a workload under several execution plans and recommend the cheapest one that holds up.

    junyir replay workload.json --backend mock --plans direct,grouped,grouped+cache,routed
    junyir replay workload.json --backend anthropic:claude-sonnet-5-5 --cheap-backend anthropic:claude-haiku-5-5 \\
        --plans direct,grouped,grouped+cache,routed --yes

Every plan runs on the same held-out records (a deterministic split by record ID; the rest is the tuning
split, used only by plans that calibrate something). Direct and grouped plans share one validation and retry
policy, so the comparison is between execution plans, not between checked and unchecked output. Cost includes
retries, cache writes and reads, every model a routed plan touched, and (optionally) local processing time.
Cache-using plans run twice: a cold run on a fresh backend and a warm run right after, reported apart.

Plans (base[:k=N][+modifier...]):

  direct            one request per record, validated, failures retried
  direct-unchecked  one request per record, whatever parses is accepted (the usual loop)
  plain             positional batch prompting, no IDs, no validation (Cheng et al. 2023)
  grouped           k records per request (default 10; k=auto picks it on the tuning split), validated
  +dedup            identical records extracted once
  +cache            shared prefix marked for provider prompt caching (cold and warm rows)
  +batch            sent through the batch backend (asynchronous batch API)
  +routed           cheap model first, failures escalate to the primary model;
                    +routed:threshold learns on the tuning split which records go straight to the primary
  +compress         extractive compression of record text on the first attempt
  +compiled         compiled code (`--compiled file.py`) answers first; its answers are validated

`routed`, `cached`, `compressed`, `compiled` alone mean grouped with that modifier.
"""
from __future__ import annotations

import hashlib
import json
import math
import platform
import time
import dataclasses
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from .backends import estimate_tokens
from .cache_minimums import cache_note
from .extract import ExtractionResult, Record, build_prefix, build_prompt, extract, same_value, score
from .ledger import Ledger
from .pricing import PriceTable
from .schema import Schema
from .workload import Workload

Factory = Callable[[], Callable]


# ------------------------------------------------------------------- plans
@dataclass
class Plan:
    name: str
    base: str = "grouped"  # direct | direct-unchecked | plain | grouped
    k: Any = 10  # records per request, or "auto"
    dedup: bool = False
    cache: bool = False
    batch: bool = False
    routed: Optional[str] = None  # None | "cascade" | "threshold" | "agree"
    compress: bool = False
    compiled: bool = False
    retries: int = 2
    levers: list = field(default_factory=list)  # [(name, arg)] in plan order; applied by junyir.levers

    @property
    def size(self) -> int:
        return 1 if self.base.startswith("direct") else (self.k if isinstance(self.k, int) else 10)


_ALIASES = {"routed": "grouped+routed", "cached": "grouped+cache", "compressed": "grouped+compress",
            "compiled": "grouped+compiled", "dedup": "grouped+dedup", "batched": "grouped+batch"}


def parse_plan(spec: str, default_k: int = 10) -> Plan:
    name = spec.strip()
    parts = _ALIASES.get(name, name).split("+")
    base, _, opt = parts[0].partition(":")
    if base not in ("direct", "direct-unchecked", "plain", "grouped"):
        raise ValueError(f"unknown plan base {base!r} in {spec!r}")
    p = Plan(name=name, base=base, k=default_k)
    for kv in filter(None, opt.split(",")):
        key, _, val = kv.partition("=")
        if key == "k":
            p.k = "auto" if val == "auto" else int(val)
        elif key == "retries":
            p.retries = int(val)
        else:
            raise ValueError(f"unknown option {kv!r} in {spec!r}")
    for m in parts[1:]:
        mod, _, arg = m.partition(":")
        p.levers.append((mod, arg))
        if mod == "dedup":
            p.dedup = True
        elif mod == "cache":
            p.cache = True
        elif mod == "batch":
            p.batch = True
        elif mod == "routed":
            p.routed = arg or "cascade"
            if p.routed not in ("cascade", "threshold", "agree"):
                raise ValueError(f"routed:{arg}: use routed, routed:threshold or routed:agree")
        elif mod == "compress":
            p.compress = True
        elif mod == "compiled":
            p.compiled = True
        else:
            from .levers import get

            lv = get(mod, "records")
            if lv is None:
                raise ValueError(f"unknown modifier {mod!r} in {spec!r} (see `junyir levers`)")
            p.cache = p.cache or lv.warm_rows
    if p.routed == "agree" and p.base != "grouped":
        raise ValueError("routed:agree needs a grouped base: its two cheap passes are one grouped and one single")
    if p.base == "plain" and (p.routed or p.compiled):
        raise ValueError("plain batching has no validation, so it cannot route or check compiled answers")
    return p


# ------------------------------------------------------------------- setup
@dataclass
class Backends:
    """Factories, so every plan starts from a fresh backend (and a cold provider-side cache, as far as the
    provider allows: a real provider may still hold a prefix from an earlier run within its TTL)."""

    primary: Factory
    cheap: Optional[Factory] = None
    batch: Optional[Factory] = None
    describe: dict = field(default_factory=dict)  # model names and settings, for the report
    extra: dict = field(default_factory=dict)  # name -> factory, for the backend:<name> lever and plugins


@dataclass
class Thresholds:
    min_quality: Optional[float] = None       # absolute floor (share of held-out records correct)
    max_quality_drop: float = 0.0             # allowed drop below direct, in absolute share (0.02 = 2 points)
    max_regressions: Optional[int] = None     # records direct got right and the plan got wrong
    max_unresolved_rate: float = 0.05
    max_elapsed_s: Optional[float] = None
    max_elapsed_ratio: Optional[float] = None  # versus direct
    min_records: int = 30
    min_saving: float = 0.05                  # cost per correct record must be this much lower than direct
    allow_warm: bool = False                  # let warm-cache rows win (only if your traffic keeps caches warm)
    use_bounds: bool = False                  # judge on the 95% bounds: saving's lower bound, regressions' upper bound
    max_regression_rate: Optional[float] = None  # with use_bounds: the regression rate's upper bound must be below this
    noninferiority_margin: Optional[float] = None  # opt-in: certify "at most this far below direct" (0.02 = 2 points) with a paired test
    noninferiority_alpha: float = 0.05        # one-sided error rate of that test; replaces min_records and max_quality_drop when set


@dataclass
class Row:
    plan: str
    cache_state: str  # "cold" | "warm" | "none"
    n: int
    correct: Optional[int]
    quality: Optional[float]
    quality_basis: str
    schema_valid: int
    unresolved: int
    requests: int
    retry_requests: int
    input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    output_tokens: int
    cost_usd: Optional[float]
    cost_basis: str
    local_seconds: float
    local_cost_usd: float
    cost_per_correct: Optional[float]
    wall_seconds: float
    elapsed_seconds: float  # wall clock, or simulated provider latency when larger
    tokens_estimated: bool
    models: dict
    regressions: list = field(default_factory=list)
    quality_ci: Optional[list] = None          # 95% Wilson interval for quality
    regression_rate_upper: Optional[float] = None  # 95% upper bound on the share of records that regress
    saving_ci: Optional[list] = None           # 95% bootstrap interval for the saving per correct record vs direct
    improvements: list = field(default_factory=list)
    calibration: dict = field(default_factory=dict)
    note: str = ""
    labeled_n: Optional[int] = None  # held-out records with nonempty expected answers


def split(records: list[Record], holdout: float, seed: int) -> tuple[list[Record], list[Record]]:
    """(tuning, held-out), by a hash of the record ID: stable across runs and machines."""
    if holdout >= 1:
        return [], list(records)

    def u(r):
        return int(hashlib.sha256(f"{seed}:{r.id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF

    held = [r for r in records if u(r) < holdout]
    tune = [r for r in records if u(r) >= holdout]
    return tune, held


# ------------------------------------------------------------------- running one plan
def _price(res: ExtractionResult, prices: Optional[PriceTable]) -> tuple[Optional[float], str]:
    total, bases = 0.0, set()
    for c in res.ledger.calls:
        if prices is not None:
            usd, basis = prices.cost(c)
        else:
            usd, basis = (c.cost_usd, "reported") if c.cost_usd else (None, "unknown")
        if usd is None:
            return None, "unknown"
        total += usd
        bases.add(basis)
    return total, "+".join(sorted(bases)) or "no calls"


def _models(res: ExtractionResult) -> dict:
    out: dict[str, int] = {}
    for c in res.ledger.calls:
        out[c.model or "?"] = out.get(c.model or "?", 0) + 1
    return out


def _calib_cost(res: ExtractionResult, prices: Optional[PriceTable]) -> Optional[float]:
    usd, _ = _price(res, prices)
    return None if usd is None else round(usd, 6)


def calibrate_threshold(tune: list[Record], w: Workload, cheap: Callable, plan: Plan,
                        max_fail: float = 0.3, prices: Optional[PriceTable] = None) -> tuple[Optional[int], dict]:
    """Learn a text length above which the cheap model fails too often, on the tuning split. Records at or
    above it go straight to the primary model. Returns (threshold or None, calibration facts incl. cost)."""
    if len(tune) < 10:
        return None, {"note": "tuning split too small to calibrate routing (< 10 records)"}
    res = extract(tune, w.instructions, w.schema, cheap, checks=w.checks, group_key=w.group_key,
                  max_batch=plan.size, retries=0)
    exp = {i: e for i, e in w.expected.items() if i in res.records}
    wrong = set(score(res, exp)["wrong_ids"]) if exp else set()
    rows = sorted((len(r.text), (not res[r.id].ok) or r.id in wrong) for r in tune)
    threshold = None
    for i in range(len(rows)):
        tail = rows[i:]
        if len(tail) >= 3 and sum(f for _, f in tail) / len(tail) > max_fail:
            threshold = rows[i][0]
            break
    return threshold, {"tune_records": len(tune), "cheap_fail_rate": round(sum(f for _, f in rows) / len(rows), 3),
                       "threshold_chars": threshold, "calibration_requests": len(res.requests),
                       "calibration_cost_usd": _calib_cost(res, prices)}


def choose_group_size(tune: list[Record], w: Workload, backend: Callable, start: int = 8,
                      hi: int = 48, prices: Optional[PriceTable] = None) -> tuple[int, dict]:
    """k=auto: one grouped pass over the tuning split, then b* = sqrt(H / (phi (H + E))) (junyir.sizing),
    with H the fixed part of a request, E one record's part, phi learned from how many records failed."""
    from .sizing import CrowdingEstimate, best_group_size

    if len(tune) < 2 * start:
        return start, {"note": f"tuning split too small, using k={start}"}
    res = extract(tune, w.instructions, w.schema, backend, checks=w.checks, group_key=w.group_key,
                  max_batch=start, retries=0)
    E = sum(estimate_tokens(f"### RECORD {r.id}\n{r.text}\n\n") for r in tune) / len(tune)
    est = CrowdingEstimate()
    for c, q in zip(res.ledger.calls, [q for q in res.requests if q["ok"]]):
        est.observe(q["size"], 0, H=max(0.0, c.input_tokens - E * q["size"]), E=E)
    est.redos = len(res.unresolved)
    k = best_group_size(est.H, est.E, est.phi, 1, hi)
    return k, {"tune_records": len(tune), "H": round(est.H), "E": round(est.E), "phi": round(est.phi, 5),
               "chosen_k": k, "calibration_cost_usd": _calib_cost(res, prices)}


_LEVER_ORDER = {"batch": 0, "backend": 0, "routed": 1}  # choose the primary before routing wraps it


def run_plan(plan: Plan, w: Workload, records: list[Record], backends: Backends, *,
             compiled: Optional[Callable] = None, compressor: Optional[Callable] = None,
             k: Optional[int] = None, threshold: Optional[int] = None, instances: Optional[dict] = None,
             workers: int = 8) -> tuple[ExtractionResult, dict]:
    """Run one plan: the base decides grouping and validation, then every lever (built-in or plugin, see
    junyir.levers) adjusts the extract call in turn."""
    from .levers import RecordContext, get

    inst = instances if instances is not None else {}
    if "primary" not in inst:
        inst["primary"] = backends.primary()
    size = 1 if plan.base.startswith("direct") else (k or plan.size)
    held_ids = {h.id for h in records}
    ctx = RecordContext(plan, w, backends, inst, inst["primary"], compiled=compiled, compressor=compressor,
                        threshold=threshold,
                        tuning=[r for r in w.records if r.id not in held_ids],
                        kwargs=dict(checks=w.checks, group_key=w.group_key, max_batch=size, retries=plan.retries,
                                    validate=plan.base not in ("direct-unchecked", "plain"),
                                    plain=plan.base == "plain", workers=workers))
    for name, arg in sorted(plan.levers, key=lambda x: _LEVER_ORDER.get(x[0], 2)):
        lv = get(name, "records")
        if lv is None:
            raise ValueError(f"plan {plan.name}: unknown lever {name!r}")
        lv.fn(ctx, arg)
    if plan.routed == "agree":
        return _run_agree(ctx, records, w), inst
    res = extract(records, w.instructions, w.schema, ctx.backend, **ctx.kwargs)
    return res, inst


def _run_agree(ctx, records: list[Record], w: Workload) -> ExtractionResult:
    """Cheap model twice, in two contexts (grouped, then one record per request); a record is accepted only if
    both answers agree on every field. The strong model re-answers the rest, one record per request.

    A cheap model's wrong answer rarely fails a schema or a check, so cascading on failures alone cannot catch it.
    Disagreement between two differently-framed cheap answers is the cheapest signal that is not self-reported.
    It misses errors both passes share. The strong tier is `ctx.kwargs["retry_backend"]`, set by the routed lever."""
    from dataclasses import replace

    strong = ctx.kwargs.get("retry_backend")
    kw = {k: v for k, v in ctx.kwargs.items() if k not in ("retry_backend", "strong_first")}
    a = extract(records, w.instructions, w.schema, ctx.backend, **kw)
    b = extract(records, w.instructions, w.schema, ctx.backend, **{**kw, "max_batch": 1})
    fields = list(Schema(w.schema).json.get("properties", {}))

    def agree(i: str) -> bool:
        x, y = a.records[i], b.records[i]
        return bool(x.ok and y.ok and x.data is not None and y.data is not None
                    and all(same_value(x.data.get(f), y.data.get(f)) for f in (fields or list(x.data))))

    keep = [r.id for r in records if agree(r.id)]
    redo = [r for r in records if r.id not in set(keep)]
    c = extract(redo, w.instructions, w.schema, strong, **{**kw, "max_batch": 1}) if redo else None
    recs = {i: replace(a.records[i], route="agree", attempts=a.records[i].attempts + b.records[i].attempts)
            for i in keep}
    if c is not None:
        for i, r in c.records.items():
            recs[i] = replace(r, tier="strong", route="escalated",
                              attempts=r.attempts + a.records[i].attempts + b.records[i].attempts)
    parts = [("a", a), ("b", b)] + ([("c", c)] if c is not None else [])
    ledger = Ledger(calls=[x for _, p in parts for x in p.ledger.calls],
                    local_seconds=sum(p.ledger.local_seconds for _, p in parts))
    return ExtractionResult(
        {r.id: recs[r.id] for r in records}, ledger, wall_seconds=sum(p.wall_seconds for _, p in parts),
        requests=[{**q, "pass": name} for name, p in parts for q in p.requests],
        model_seconds=sum(p.model_seconds for _, p in parts))


def _row(plan: Plan, state: str, res: ExtractionResult, w: Workload, prices, local_rate: float,
         calibration: dict, note: str = "") -> Row:
    exp = {r: e for r, e in w.expected.items() if r in res.records and e}
    s = res.summary()
    if w.expected:
        sc = score(res, exp)
        correct, basis = sc["correct"], "expected answers"
    else:
        correct = sum(1 for r in res if r.ok and r.checks_passed is not False and r.schema_valid)
        basis = "passed schema and checks (no expected answers: not accuracy)"
    usd, cbasis = _price(res, prices)
    local_usd = res.ledger.local_seconds / 3600 * local_rate
    if usd is not None:
        usd += local_usd  # calibration spend (tuning split) is reported apart, in `calibration`
    n = len(res)
    scored = len(exp) if w.expected else n
    return Row(
        plan=plan.name, cache_state=state, n=n, correct=correct, quality=correct / scored if scored else None,
        quality_basis=basis, schema_valid=s["schema_valid"], unresolved=s["unresolved"], requests=s["requests"],
        retry_requests=s["retry_requests"], input_tokens=s["input_tokens"],
        cached_input_tokens=s["cached_input_tokens"], cache_write_tokens=s["cache_write_tokens"],
        output_tokens=s["output_tokens"], cost_usd=None if usd is None else round(usd, 6), cost_basis=cbasis,
        local_seconds=round(res.ledger.local_seconds, 4), local_cost_usd=round(local_usd, 6),
        cost_per_correct=(round(usd / correct, 6) if usd is not None and correct else None),
        wall_seconds=round(res.wall_seconds, 3), elapsed_seconds=round(res.elapsed_seconds, 3), tokens_estimated=s["tokens_estimated"], models=_models(res),
        calibration=calibration, note=note, labeled_n=sum(bool(answer) for answer in exp.values()))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    a = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - a) / d), min(1.0, (c + a) / d)


def add_intervals(r: Row, direct: Row, ok: set, base_ok: set, ids: list, seed: int, B: int = 2000) -> None:
    """Uncertainty from which records happened to come out right. Costs are held fixed, so run a replay more
    than once to see cost variance. Saving interval: paired bootstrap over held-out records."""
    import random

    n = len(ids)
    if not n or r.correct is None:
        return
    lo, hi = wilson(r.correct, n)
    r.quality_ci = [round(lo, 4), round(hi, 4)]
    r.regression_rate_upper = round(wilson(len(r.regressions), n)[1], 4)
    if r.cost_usd is None or direct.cost_usd is None or not direct.cost_usd:
        return
    a = [i in ok for i in ids]
    b = [i in base_ok for i in ids]
    rng = random.Random(seed * 7919 + n)
    vals = []
    for _ in range(B):
        idx = [rng.randrange(n) for _ in range(n)]
        ca, cb = sum(a[i] for i in idx), sum(b[i] for i in idx)
        if ca and cb:
            vals.append(1 - (r.cost_usd / ca) / (direct.cost_usd / cb))
    if vals:
        vals.sort()
        r.saving_ci = [round(vals[int(0.025 * len(vals))], 4), round(vals[int(0.975 * len(vals)) - 1], 4)]


def _correct_ids(res: ExtractionResult, w: Workload) -> set:
    exp = w.expected
    if not exp:
        return {r.id for r in res if r.ok and r.checks_passed is not False and r.schema_valid}
    labeled = {i: e for i, e in exp.items() if i in res.records and e}
    return set(labeled) - set(score(res, labeled)["wrong_ids"])


# ------------------------------------------------------------------- the harness
def replay(w: Workload, plans: list[Plan], backends: Backends, *, holdout: float = 0.7, seed: int = 0,
           prices: Optional[PriceTable] = None, thresholds: Optional[Thresholds] = None,
           compiled: Optional[Callable] = None, compressor: Optional[Callable] = None,
           local_usd_per_hour: float = 0.0, workers: int = 8, warm: bool = True,
           isolate_cache: Optional[bool] = None) -> dict:
    """`isolate_cache`: start every plan's prompts with its own run tag, so a provider that caches prompts
    on its own (Claude Code caches whole prompts for an hour) cannot serve one plan from another plan's or an
    earlier run's cache. Within a plan, and between its cold and warm runs, prompts are shared as usual.
    Default: on, except for simulated backends (they cache nothing across plans, and their draws are seeded
    on the prompt text, so a tag would make fixture results differ between runs)."""
    if isolate_cache is None:
        isolate_cache = not str(backends.describe.get("kind", "")).startswith("simulated")
    thresholds = thresholds or Thresholds()
    run_id = hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:10]

    def tagged(tag: str) -> Workload:
        if not isolate_cache:
            return w
        return dataclasses.replace(w, instructions=f"[replay run {run_id}-{tag}]\n{w.instructions}")

    if not any(p.name == "direct" for p in plans):
        plans = [parse_plan("direct")] + plans  # the baseline and fallback is always plain `direct`
    tune, held = split(w.records, holdout, seed)
    if not held:
        raise ValueError("no held-out records: lower --holdout or add records")
    if thresholds.noninferiority_margin is not None:
        expected = w.expected
        if any(not expected.get(record.id) for record in held):
            raise ValueError("certification requires expected answers for every held-out record")
    rows: list[Row] = []
    results: dict[tuple, ExtractionResult] = {}
    for plan in plans:
        calib: dict = {}
        k = threshold = None
        wp = tagged(hashlib.sha256(plan.name.encode()).hexdigest()[:6])
        if plan.k == "auto" and plan.base in ("grouped", "plain"):
            k, calib = choose_group_size(tune, tagged("calib-k"), backends.primary(), prices=prices)
        if plan.routed == "threshold":
            if backends.cheap is None:
                raise ValueError(f"plan {plan.name}: routing needs a cheap backend")
            threshold, c2 = calibrate_threshold(tune, tagged("calib-route"), backends.cheap(), plan, prices=prices)
            calib.update(c2)
        res, inst = run_plan(plan, wp, held, backends, compiled=compiled, compressor=compressor, k=k,
                             threshold=threshold, workers=workers)
        state = "cold" if plan.cache else "none"
        rows.append(_row(plan, state, res, w, prices, local_usd_per_hour, calib))
        results[(plan.name, state)] = res
        if plan.cache and warm:
            res2, _ = run_plan(plan, wp, held, backends, compiled=compiled, compressor=compressor, k=k,
                               threshold=threshold, instances=inst, workers=workers)
            rows.append(_row(plan, "warm", res2, w, prices, local_usd_per_hour, calib,
                             note="same backend right after the cold run: the cache was already filled"))
            results[(plan.name, "warm")] = res2
    if any(p.cache for p in plans):
        model = str(backends.describe.get("primary") or "")
        note = cache_note(model, estimate_tokens(build_prefix(w.instructions, Schema(w.schema))))
        if note:
            for r in rows:
                if r.cache_state in ("cold", "warm"):
                    r.note = (r.note + "; " if r.note else "") + note
    base = results[("direct", "none")]
    base_ok = _correct_ids(base, w)
    expected = w.expected
    ids = sorted(i for i in base.records if not expected or expected.get(i))
    direct_row = next(r for r in rows if r.plan == "direct" and r.cache_state == "none")
    for r in rows:
        ok = _correct_ids(results[(r.plan, r.cache_state)], w)
        r.regressions = sorted(base_ok - ok)
        r.improvements = sorted(ok - base_ok)
        add_intervals(r, direct_row, ok, base_ok, ids, seed)
    rec = recommend(rows, thresholds)
    return {
        "workload": w.name,
        "records": {"total": len(w.records), "held_out": len(held), "tuning": len(tune), "holdout_fraction": holdout,
                    "seed": seed, "split": "sha256(seed:id) < holdout"},
        "provenance": {**provenance(w, backends, prices, thresholds),
                       "cache_isolation": "per-plan run tag in every prompt" if isolate_cache else "off",
                       "run_id": run_id},
        "rows": [asdict(r) for r in rows],
        "recommendation": rec,
    }


def display_path(path) -> Optional[str]:
    """A path for reports: relative to the working directory when it is inside it, so a report does not depend
    on where the checkout lives (and does not record local directory names)."""
    if path is None:
        return None
    try:
        return Path(path).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return Path(path).name


def provenance(w: Workload, backends: Backends, prices: Optional[PriceTable], thresholds: Thresholds) -> dict:
    from . import __version__

    rec_hash = hashlib.sha256("\n".join(json.dumps({"id": r.id, "text": r.text, "expected": r.expected},
                                                   sort_keys=True) for r in w.records).encode()).hexdigest()
    return {
        "junyir": __version__, "python": platform.python_version(),
        "run_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "workload_file": display_path(w.path), "records_sha256": rec_hash, "dataset": w.provenance,
        "instructions_sha256": hashlib.sha256(w.instructions.encode()).hexdigest(),
        "schema_sha256": hashlib.sha256(Schema(w.schema).text().encode()).hexdigest(),
        "checks": w.check_specs, "group_key": w.group_key, "backends": backends.describe,
        "prices": prices.source if prices else "costs reported by the backend",
        "thresholds": asdict(thresholds),
    }


def recommend(rows: list[Row], t: Thresholds) -> dict:
    """The cheapest measured plan per correct record that meets every threshold, else direct."""
    direct = next(r for r in rows if r.plan == "direct" and r.cache_state == "none")
    verdicts = []
    fallback = {"plan": "direct", "cache_state": "none"}
    margin = t.noninferiority_margin
    certify_on = margin is not None
    candidates = sum(r is not direct and (t.allow_warm or r.cache_state != "warm") for r in rows)
    test_alpha = t.noninferiority_alpha / max(candidates, 1)

    def certification_reason(r: Row) -> Optional[str]:
        from .certify import checked_paired_counts, noninferiority

        if (r.n != direct.n or any(x.labeled_n != x.n or x.quality_basis != "expected answers"
                                    for x in (r, direct))):
            return "certification requires expected answers for every held-out record"
        try:
            counts = checked_paired_counts(r.n, direct.correct, r.correct, r.regressions, r.improvements)
            v = noninferiority(*counts, margin, test_alpha, "conservative")
        except ValueError as exc:
            return str(exc)
        if v.non_inferior:
            return None
        return (f"not certified as good as direct within {margin:.1%}: it lost {v.b} "
                f"and gained {v.c} of {v.n} records, so its accuracy is at least {v.lower:+.1%} against "
                f"direct (one-sided {1 - test_alpha:.1%}; needs more than -{margin:.1%}); {v.call}")

    def evidence_count(r: Row) -> int:
        return r.labeled_n if r.quality_basis == "expected answers" and r.labeled_n is not None else r.n

    def reasons_for(r: Row) -> list[str]:
        why = []
        if evidence_count(r) < t.min_records and not certify_on:
            why.append(f"only {evidence_count(r)} scored held-out records (need {t.min_records})")
        if r.cost_per_correct is None:
            why.append("cost unknown or no correct records")
        if r.quality is None:
            why.append("quality unknown")
        else:
            if t.min_quality is not None and r.quality < t.min_quality:
                why.append(f"quality {r.quality:.1%} below {t.min_quality:.1%}")
            if (direct.quality is not None and not certify_on
                    and r.quality < direct.quality - t.max_quality_drop - 1e-12):
                why.append(f"quality {r.quality:.1%} vs direct {direct.quality:.1%} (allowed drop {t.max_quality_drop:.1%})")
            if certify_on and (t.allow_warm or r.cache_state != "warm"):
                reason = certification_reason(r)
                if reason:
                    why.append(reason)
        if t.max_regressions is not None and len(r.regressions) > t.max_regressions:
            why.append(f"{len(r.regressions)} regressions (allowed {t.max_regressions})")
        if r.n and r.unresolved / r.n > t.max_unresolved_rate:
            why.append(f"unresolved {r.unresolved / r.n:.1%} above {t.max_unresolved_rate:.1%}")
        if t.max_elapsed_s is not None and r.elapsed_seconds > t.max_elapsed_s:
            why.append(f"elapsed {r.elapsed_seconds:.1f}s above {t.max_elapsed_s}s")
        if (t.max_elapsed_ratio is not None and direct.elapsed_seconds
                and r.elapsed_seconds > t.max_elapsed_ratio * direct.elapsed_seconds):
            why.append(f"elapsed {r.elapsed_seconds / direct.elapsed_seconds:.1f}x direct (allowed {t.max_elapsed_ratio}x)")
        if r.cache_state == "warm" and not t.allow_warm:
            why.append("warm-cache row (pass --allow-warm only if production keeps this cache warm)")
        if t.use_bounds and r is not direct:
            if r.saving_ci is not None and r.saving_ci[0] < t.min_saving:
                why.append(f"saving's 95% lower bound {r.saving_ci[0]:.1%} is below {t.min_saving:.0%}")
            if (t.max_regression_rate is not None and r.regression_rate_upper is not None
                    and r.regression_rate_upper > t.max_regression_rate):
                why.append(f"regression rate could be as high as {r.regression_rate_upper:.1%} "
                           f"(allowed {t.max_regression_rate:.1%})")
        if r is not direct and r.cost_per_correct is not None and direct.cost_per_correct is not None:
            if r.cost_per_correct > direct.cost_per_correct * (1 - t.min_saving):
                why.append(f"saves {1 - r.cost_per_correct / direct.cost_per_correct:.1%} per correct record "
                           f"(need {t.min_saving:.0%})")
        return why

    for r in rows:
        why = reasons_for(r) if r is not direct else []
        verdicts.append({"plan": r.plan, "cache_state": r.cache_state, "qualifies": not why and r is not direct,
                         "reasons": why})
    ok = [r for r, v in zip(rows, verdicts) if v["qualifies"]]
    unlabelled = direct.quality_basis != "expected answers"
    if evidence_count(direct) < t.min_records and t.noninferiority_margin is None:
        return {"plan": "direct", "cache_state": "none", "fallback": True,
                "reason": f"insufficient evidence: {evidence_count(direct)} scored held-out records (need {t.min_records})",
                "verdicts": verdicts}
    if not ok:
        return {**fallback, "fallback": True,
                "reason": "no cheaper plan met every threshold; keep direct calls", "verdicts": verdicts}
    order = {id(r): i for i, r in enumerate(rows)}  # ties: faster, then the plan listed first
    best = min(ok, key=lambda r: (round(r.cost_per_correct, 9), round(r.elapsed_seconds, 1), order[id(r)]))
    saving = 1 - best.cost_per_correct / direct.cost_per_correct
    return {"plan": best.plan, "cache_state": best.cache_state, "fallback": False,
            "saving_per_correct": round(saving, 4),
            "reason": (f"lowest cost per correct record among plans that met every threshold "
                       f"({saving:.1%} below direct)"
                       + ("; quality is the check pass rate, not accuracy: add expected answers" if unlabelled else "")),
            "verdicts": verdicts}


# ------------------------------------------------------------------- estimates and rendering
def estimate(w: Workload, plans: list[Plan], prices: PriceTable, model: str, cheap_model: Optional[str] = None,
             overhead: int = 0, retry_rate: float = 0.05, output_tokens_per_record: int = 60,
             holdout: float = 0.7, seed: int = 0) -> dict:
    """What a replay would cost, before running it: builds every first-attempt prompt (nothing is sent),
    adds `retry_rate` of records as single-record retries, prices with the price file. Cache plans count
    their cold and warm runs. An estimate, not a quote: real token counts differ from chars/4."""
    _, held = split(w.records, holdout, seed)
    sch = Schema(w.schema)
    pre = build_prefix(w.instructions, sch)
    texts = {r.id: r.text for r in held}
    out, total = [], 0.0
    for p in plans if any(p.name == "direct" for p in plans) else [parse_plan("direct")] + plans:
        size = 1 if p.base.startswith("direct") else p.size
        groups = [held[i: i + size] for i in range(0, len(held), size)]
        inp = sum(estimate_tokens(build_prompt(pre, g, texts)) + overhead for g in groups)
        n_retry = math.ceil(retry_rate * len(held)) if p.base not in ("plain", "direct-unchecked") else 0
        one = estimate_tokens(build_prompt(pre, held[:1], texts)) + overhead if held else 0
        inp += n_retry * one
        outp = (len(held) + n_retry) * output_tokens_per_record
        m = cheap_model if p.routed and cheap_model else model
        price = prices.get(m)
        if price is None:
            raise ValueError(f"no price for {m!r} in the price file")
        usd = (inp * price.input + outp * price.output) / 1e6
        if p.routed == "agree" and cheap_model:
            strong = prices.get(model)
            single = (len(held) * one * price.input + len(held) * output_tokens_per_record * price.output) / 1e6
            n_esc = math.ceil(0.2 * len(held))  # assumed: a fifth of the records disagree
            usd += single + (n_esc * one * strong.input + n_esc * output_tokens_per_record * strong.output) / 1e6
        elif p.routed and cheap_model:
            strong = prices.get(model)
            usd += (n_retry * one * strong.input + n_retry * output_tokens_per_record * strong.output) / 1e6
        if p.batch:
            usd *= 1 - price.batch_discount
        runs = 2 if p.cache else 1
        out.append({"plan": p.name, "requests": len(groups) + n_retry, "input_tokens": inp, "output_tokens": outp,
                    "runs": runs, "usd": round(usd * runs, 4)})
        total += usd * runs
    return {"held_out": len(held), "plans": out, "total_usd": round(total, 4), "model": model,
            "cheap_model": cheap_model, "assumptions": {"retry_rate": retry_rate, "overhead_tokens": overhead,
                                                        "output_tokens_per_record": output_tokens_per_record,
                                                        "tokens": "chars/4 estimate", "prices": prices.source}}


def render(rep: dict) -> str:
    L = [f"replay · {rep['workload']} · {rep['records']['held_out']} held-out records "
         f"({rep['records']['tuning']} for tuning)"]
    cols = ["plan", "cache", "correct", "unres.", "req.", "retries", "tokens in/cached/out", "cost", "per correct",
            "Δ vs direct [95%]", "elapsed s", "regr. (≤95%)"]
    direct = next(r for r in rep["rows"] if r["plan"] == "direct" and r["cache_state"] == "none")
    rows = []
    for r in rep["rows"]:
        d = ("—" if r is direct or r["cost_per_correct"] is None or not direct["cost_per_correct"]
             else f"{r['cost_per_correct'] / direct['cost_per_correct'] - 1:+.1%}"
             + (f" [{-r['saving_ci'][1]:+.0%},{-r['saving_ci'][0]:+.0%}]" if r.get("saving_ci") else ""))
        scored = r.get("labeled_n") if r["quality_basis"] == "expected answers" else None
        rows.append([r["plan"], r["cache_state"], f"{r['correct']}/{r['n'] if scored is None else scored}", str(r["unresolved"]), str(r["requests"]),
                     str(r["retry_requests"]), f"{r['input_tokens']:,}/{r['cached_input_tokens']:,}/{r['output_tokens']:,}",
                     "unknown" if r["cost_usd"] is None else f"${r['cost_usd']:.4f}",
                     "-" if r["cost_per_correct"] is None else f"${r['cost_per_correct']:.5f}", d,
                     f"{r['elapsed_seconds']:.1f}", str(len(r["regressions"])) + (
                         f" (≤{r['regression_rate_upper']:.0%})" if r.get("regression_rate_upper") is not None else "")])
    w = [max(len(c), *(len(x[i]) for x in rows)) for i, c in enumerate(cols)]
    L.append("")
    L.append("  ".join(c.ljust(w[i]) for i, c in enumerate(cols)))
    L.append("  ".join("-" * x for x in w))
    L += ["  ".join(v.ljust(w[i]) for i, v in enumerate(x)) for x in rows]
    L.append("")
    L.append(f"quality basis: {direct['quality_basis']}")
    if direct["quality_basis"] == "expected answers" and direct.get("labeled_n", direct["n"]) != direct["n"]:
        L.append(f"Only {direct['labeled_n']}/{direct['n']} records labeled. Cost includes all requests. "
                 "Per correct uses only known correct answers.")
    for n in dict.fromkeys(x for r in rep["rows"] for x in r["note"].split("; ") if x.startswith("shared prefix")):
        L.append("note: " + n)
    if any(r["tokens_estimated"] for r in rep["rows"]):
        L.append("token counts are estimated (chars/4) for at least one backend")
    rec = rep["recommendation"]
    L.append("")
    L.append(("RECOMMEND: " if not rec["fallback"] else "FALL BACK: ") + f"{rec['plan']}"
             + (f" ({rec['cache_state']} cache)" if rec["cache_state"] not in ("none",) else "") + f" — {rec['reason']}")
    for v in rec["verdicts"]:
        if v["reasons"]:
            L.append(f"  {v['plan']} [{v['cache_state']}]: " + "; ".join(v["reasons"]))
    return "\n".join(L)


# ------------------------------------------------------------------- helpers for the CLI and the suite
def mock_backends(w: Workload, profile: Optional[dict] = None, sleep: bool = False) -> Backends:
    """Simulated primary (mock-large), cheap (mock-small) and batch backends from the workload's expected
    answers. `profile` (or the workload's provenance["mock"]) sets their parameters; see junyir.mockllm."""
    from .mockllm import MockBatchLLM, MockLLM

    prof = profile or w.provenance.get("mock") or {}
    exp = w.expected
    texts = {r.id: r.text for r in w.records}
    enums = {f: s["enum"] for f, s in Schema(w.schema).json.get("properties", {}).items() if "enum" in s}
    large = {"model": "mock-large", "price": (3.0, 15.0), "error_rate": 0.02, "crowding": 0.002,
             "latency": 1.2, "per_out": 0.01, **prof.get("large", {})}
    small = {"model": "mock-small", "price": (0.25, 1.25), "error_rate": 0.08, "crowding": 0.004,
             "latency": 0.5, "per_out": 0.004, **prof.get("small", {})}
    hard = set(prof.get("hard", []))
    for d in (large, small):
        d["price"] = tuple(d["price"])
    batch_delay = prof.get("batch_queue_delay", 600.0)  # simulated; real batch APIs take minutes to hours

    def mk(cfg):
        return lambda: MockLLM(exp, texts, enums=enums, hard=hard, sleep=sleep, **cfg)

    return Backends(primary=mk(large), cheap=mk(small),
                    batch=lambda: MockBatchLLM(MockLLM(exp, texts, enums=enums, hard=hard, sleep=sleep, **large),
                                               queue_delay=batch_delay),
                    describe={"kind": "simulated (junyir.mockllm)", "primary": large, "cheap": small,
                              "hard_records": len(hard), "batch_queue_delay_s": batch_delay, "sleep": sleep})


def load_compiled_fn(path: str, fn: str = "solve", *, memoize: bool = True) -> Callable[[Record], Optional[dict]]:
    """A compiled file's function, called on a record's text, run in junyir.compile's subprocess runner.
    Answers are cached per text, so the subprocess starts once per distinct batch."""
    from .compile import run_code

    code = Path(path).read_text()
    cache: dict[str, Any] = {}

    def decode(out):
        if isinstance(out, str):
            try:
                out = json.loads(out)
            except json.JSONDecodeError:
                return None
        return out if isinstance(out, dict) else None

    def solve(rec: Record):
        if not memoize:
            return decode(run_code(code, fn, [rec.text])[0])
        if rec.text not in cache:
            cache[rec.text] = decode(run_code(code, fn, [rec.text])[0])
        return cache[rec.text]

    def prime(records: list[Record]) -> None:
        if not memoize:
            return
        todo = [r.text for r in records if r.text not in cache]
        for t, o in zip(todo, run_code(code, fn, todo) if todo else []):
            cache[t] = decode(o)

    solve.prime = prime  # type: ignore[attr-defined]
    return solve

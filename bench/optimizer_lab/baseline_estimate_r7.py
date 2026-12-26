"""Round 7 of the baseline estimate: a counterfactual derived from the mechanism and read from one run. Offline: no model call, no spend.
Registered in addendum H of PLAN-baseline-estimate.md before this file existed.

    PYTHONPATH=. python -m bench.optimizer_lab.baseline_estimate_r7 --out bench/optimizer_lab/results/baseline-estimate-r7.json

The question: what would these same items have cost one call per item? A grouped call carries the per-call fixed input F once; the
counterfactual pays it once per item. F is identified without a new model call from (S1) the run's own individual full-evidence calls,
or (H1, H2) from earlier ungrouped calls of the same backend on a different task family. Truth is the measured `baseline` route of the
same file. Nothing is fitted; the only data-dependent choice is which calls are individual, from the saved run's routes.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from statistics import median

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "results"

# (file, family). Family = task type; squad48-holdout belongs to squad48.
FILES = (
    ("ops24-claude-code.json", "ops24"),
    ("ops24-claude-lean.json", "ops24"),
    ("ops24-ollama-qwen2.5-1.5b.json", "ops24"),
    ("ops24-fresh-ollama-qwen2.5-1.5b.json", "ops24"),
    ("ops24-fresh2-ollama-qwen2.5-1.5b.json", "ops24"),
    ("squad48-claude-code.json", "squad48"),
    ("squad48-holdout-claude-code.json", "squad48"),
    ("squad48-holdout-claude-lean.json", "squad48"),
    ("squad48-holdout-ollama-qwen2.5-1.5b.json", "squad48"),
    ("squad48-holdout-ollama-k8-qwen2.5-1.5b.json", "squad48"),
)
# Files from the older harness, whose sweep runs put each group's individual calls right after that group's batch call.
INTERLEAVED = {"squad48-claude-code.json"}
# Listed, not used: no per-call usage (adaptive); calls ordered by thread completion (compact-only).
EXCLUDED_FILES = {"squad48-holdout-adaptive-claude-code.json": "no per-call usage in the file"}
EXCLUDED_ROUTES = ("compact-only",)

QUANTITIES = ("total", "output", "cached", "uncached_output", "usd")

# Gates (frozen in addendum H)
H1A_MED_E, H1A_MAX_E, H1A_MED_D, H1A_MAX_D, H1A_CELL_MIN = 0.05, 0.15, 0.03, 0.10, 3
H1B_MED_E, H1B_MAX_E = 0.15, 0.35
H1C_FALSE, H1C_SIGN = 0.10, 0.10
H2_MED_E, H2_MAX_E, H2_MED_D, H2_MAX_D, H2_BACKEND_E = 0.05, 0.15, 0.03, 0.10, 0.08
H3_MED_E = 0.25
H4_COVER, H4_CELL_MIN, H4_WIDTH, H4_LEVEL = 0.80, 0.50, 0.10, 0.90
H5_MIN_E = 0.10
H6_D = 0.05
H7_SHARE = 0.70
NULL_SAVING = 0.05


# ----- loading and call reconstruction --------------------------------------------------------------------------------

def load_files(results=RESULTS, files=FILES):
    out = []
    for name, family in files:
        p = Path(results) / name
        d = json.loads(p.read_text())
        runs = {r["route"]: r for r in d["runs"]}
        out.append({"name": name, "family": family, "backend": d["backend"], "n": d["n"], "runs": runs,
                    "order": [r["route"] for r in d["runs"]]})
    return out


def group_sizes(route: str, n: int):
    m = re.match(r"junyir k=(\d+)$", route)
    k = int(m.group(1)) if m else n
    sizes = [k] * (n // k) + ([n % k] if n % k else [])
    return sizes


def reconstruct(run, n, interleaved=False):
    """Calls of a grouped run as [{kind, k, in, cached, out, usd}], or None when the call count does not match the routes.
    Items are consecutive groups; a group's batch call is followed (older harness) or all batch calls are followed (newer) by the
    individual calls of the items routed single-full."""
    ans = run["answers"]
    ids = sorted(ans)
    if len(ids) != n:
        return None
    sizes = group_sizes(run["route"], n)
    pos, kinds = 0, []
    singles_per_group = []
    for k in sizes:
        grp = ids[pos:pos + k]
        pos += k
        singles_per_group.append(sum(1 for t in grp if ans[t][2] == "single-full"))
    if interleaved:
        for k, s in zip(sizes, singles_per_group):
            kinds.append(("batch", k))
            kinds += [("single", 1)] * s
    else:
        kinds = [("batch", k) for k in sizes] + [("single", 1)] * sum(singles_per_group)
    cd = run["calls_detail"]
    if len(kinds) != len(cd):
        return None
    return [{"kind": kind, "k": k, "in": c["in"], "cached": c["cached"], "out": c["out"], "usd": c["usd"]}
            for (kind, k), c in zip(kinds, cd)]


def baseline_truth(base_run, n):
    cd = base_run["calls_detail"]
    inp = sum(c["in"] for c in cd)
    cached = sum(c["cached"] for c in cd)
    out = sum(c["out"] for c in cd)
    return {"calls": len(cd), "in": inp, "cached": cached, "output": out, "total": inp + out, "uncached_output": inp - cached + out,
            "usd": base_run["usd"], "c1": inp / len(cd), "cv_c": _cv([c["in"] + c["out"] for c in cd]),
            "row_total_matches": abs(base_run["total_tokens"] - (inp + out)) <= 0.01 * (inp + out)}


def treated_actual(calls):
    inp = sum(c["in"] for c in calls)
    cached = sum(c["cached"] for c in calls)
    out = sum(c["out"] for c in calls)
    return {"in": inp, "cached": cached, "output": out, "total": inp + out, "uncached_output": inp - cached + out,
            "usd": sum(c["usd"] for c in calls), "n_calls": len(calls)}


def _cv(xs):
    m = sum(xs) / len(xs)
    if len(xs) < 2 or m == 0:
        return float("nan")
    v = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    return math.sqrt(v) / m


# ----- estimators -------------------------------------------------------------------------------------------------------

def s1(calls, n):
    """In-session unit price: n times the mean usage of the run's individual full-evidence calls."""
    s = [c for c in calls if c["kind"] == "single"]
    if not s:
        return None
    m = len(s)

    def mean(key):
        return sum(c[key] for c in s) / m

    inp, cached, out, usd = n * mean("in"), n * mean("cached"), n * mean("out"), n * mean("usd")
    return {"m": m, "total": inp + out, "output": out, "cached": cached, "uncached_output": inp - cached + out, "usd": usd,
            "cv_c": _cv([c["in"] + c["out"] for c in s]) if m > 1 else float("nan")}


def history(calls, n, f_hat):
    """Identity Y_in = sum over batch calls of in + (n - |B|) F with F borrowed; output rule O1 = sum over batch calls of out."""
    b = [c for c in calls if c["kind"] == "batch"]
    if f_hat is None or not b:
        return None
    inp = sum(c["in"] for c in b) + (n - len(b)) * f_hat
    out = sum(c["out"] for c in b)
    return {"total": inp + out, "output": out}


def o1(calls):
    b = [c for c in calls if c["kind"] == "batch"]
    return sum(c["out"] for c in b) if b else None


def pair_f(base_c1, n_h, in_batch):
    """F from one workload's ungrouped unit price c1 = F + r and its full-evidence grouped call in = F + n r."""
    return (n_h * base_c1 - in_batch) / (n_h - 1)


def history_f(files, target):
    """F estimates for a target file from the other family's files of the same backend: min rule (H1), pair identity (H2)."""
    other = [f for f in files if f["backend"] == target["backend"] and f["family"] != target["family"]]
    if not other:
        return {"h1": None, "h2": None, "sources": []}
    c1s = [baseline_truth(f["runs"]["baseline"], f["n"])["c1"] for f in other]
    pairs = []
    for f in other:
        bo = [r for r in f["order"] if r.startswith("batch-only")]
        if not bo:
            continue
        calls = reconstruct(f["runs"][bo[0]], f["n"], f["name"] in INTERLEAVED)
        if not calls or calls[0]["kind"] != "batch" or calls[0]["k"] != f["n"]:
            continue
        pairs.append(pair_f(baseline_truth(f["runs"]["baseline"], f["n"])["c1"], f["n"], calls[0]["in"]))
    return {"h1": min(c1s), "h2": median(pairs) if pairs else None, "sources": [f["name"] for f in other]}


# ----- per-case metrics --------------------------------------------------------------------------------------------------

def err(y_hat, y):
    return (y_hat - y) / y


def saving(actual, y):
    return 1.0 - actual / y


def case_metrics(y_hat, y, actual):
    """Relative baseline error e, true and estimated saving, saving-point error d."""
    if y_hat is None or not y or y_hat <= 0:
        return None
    s_true, s_hat = saving(actual, y), saving(actual, y_hat)
    return {"y_hat": y_hat, "y": y, "e": err(y_hat, y), "s_true": s_true, "s_hat": s_hat, "d": s_hat - s_true}


def build_cases(files=None):
    files = files if files is not None else load_files()
    cases, unusable = [], []
    for f in files:
        base = baseline_truth(f["runs"]["baseline"], f["n"])
        hist = history_f(files, f)
        inter = f["name"] in INTERLEAVED
        for route in f["order"]:
            if route == "baseline" or route in EXCLUDED_ROUTES:
                continue
            run = f["runs"][route]
            calls = reconstruct(run, f["n"], inter)
            if calls is None:
                unusable.append({"file": f["name"], "route": route, "why": "call count does not match the routes"})
                continue
            act = treated_actual(calls)
            row = {"file": f["name"], "family": f["family"], "backend": f["backend"], "route": route, "n": f["n"],
                   "n_calls": act["n_calls"], "m": sum(1 for c in calls if c["kind"] == "single"),
                   "actual": {q: act[q] for q in QUANTITIES},
                   "truth": {q: base[q] for q in QUANTITIES}, "cv_c_base": base["cv_c"],
                   "h_f": {"h1": hist["h1"], "h2": hist["h2"]}, "est": {}}
            e = s1(calls, f["n"])
            if e is not None:
                row["est"]["s1"] = {q: case_metrics(e[q], base[q], act[q]) for q in QUANTITIES if base[q]}
                row["s1_m"], row["s1_cv_c"] = e["m"], e["cv_c"]
            for key in ("h1", "h2"):
                h = history(calls, f["n"], hist[key])
                if h is not None:
                    row["est"][key] = {"total": case_metrics(h["total"], base["total"], act["total"]),
                                       "output": case_metrics(h["output"], base["output"], act["output"])}
            ov = o1(calls)
            if ov is not None:
                row["est"]["o1"] = {"output": case_metrics(ov, base["output"], act["output"])}
            cases.append(row)
    return cases, unusable


# ----- placebos --------------------------------------------------------------------------------------------------------

def placebos(cases, files):
    """P1: S1 with the unit price of an ungrouped call from a different backend. P2: the baseline of another file with the same
    item count and a different backend (first in the fixed order)."""
    byname = {f["name"]: f for f in files}
    p1, p2 = [], []
    for c in cases:
        if "s1" not in c["est"]:
            continue
        f = byname[c["file"]]
        other = [g for g in files if g["backend"] != f["backend"]]
        if other:
            g = other[0]
            bt = baseline_truth(g["runs"]["baseline"], g["n"])
            y_hat = f["n"] * bt["c1"]  # c1 is in-only; add its mean output
            y_hat += f["n"] * (bt["output"] / bt["calls"])
            p1.append(case_metrics(y_hat, c["truth"]["total"], c["actual"]["total"]))
        same_n = [g for g in files if g["n"] == f["n"] and g["backend"] != f["backend"]]
        if same_n and c["est"]["s1"]["total"]:
            bt = baseline_truth(same_n[0]["runs"]["baseline"], same_n[0]["n"])
            p2.append(case_metrics(c["est"]["s1"]["total"]["y_hat"], bt["total"], c["actual"]["total"]))
    return {"p1": [x for x in p1 if x], "p2": [x for x in p2 if x]}


# ----- intervals -------------------------------------------------------------------------------------------------------

def conformal_q(abs_errs, level=H4_LEVEL):
    n = len(abs_errs)
    if n == 0:
        return float("nan")
    k = min(n, math.ceil(level * (n + 1)))
    return sorted(abs_errs)[k - 1]


def applicable(case):
    """S1 when the run has individual calls, else H2, else H1."""
    for k in ("s1", "h2", "h1"):
        est = case["est"].get(k)
        if est and est.get("total"):
            return k, est["total"]
    return None, None


def interval_rows(cases):
    out = []
    for c in cases:
        k, m = applicable(c)
        if m is None:
            continue
        cal = []
        for o in cases:
            if o["family"] == c["family"]:
                continue
            ko, mo = applicable(o)
            if mo is not None:
                cal.append(abs(mo["e"]))
        q = conformal_q(cal)
        if not (q == q):
            continue
        y_hat, actual = m["y_hat"], c["actual"]["total"]
        lo = y_hat / (1 + q)
        hi = y_hat / (1 - q) if q < 1 else float("inf")
        out.append({"file": c["file"], "route": c["route"], "family": c["family"], "backend": c["backend"], "estimator": k, "q": q,
                    "covered": lo <= c["truth"]["total"] <= hi, "half_width": (actual / y_hat) * q, "n_cal": len(cal)})
    return out


# ----- aggregation and gates --------------------------------------------------------------------------------------------

def _stat(xs, f):
    xs = [x for x in xs if x == x]
    return f(xs) if xs else float("nan")


def _med(xs):
    return _stat(xs, median)


def _max(xs):
    return _stat(xs, max)


def abs_list(ms, key):
    return [abs(m[key]) for m in ms if m]


def cell_stats(ms):
    return {"n": len(ms), "med_abs_e": _med(abs_list(ms, "e")), "max_abs_e": _max(abs_list(ms, "e")),
            "med_abs_d": _med(abs_list(ms, "d")), "max_abs_d": _max(abs_list(ms, "d")),
            "mean_e": _stat([m["e"] for m in ms if m], lambda x: sum(x) / len(x))}


def by_cell(cases, key, quantity):
    cells = {}
    for c in cases:
        m = (c["est"].get(key) or {}).get(quantity)
        if m:
            cells.setdefault((c["backend"], c["family"]), []).append(m)
    return cells


def claim_h1a(cases):
    ms = [m for c in cases if (m := (c["est"].get("s1") or {}).get("total"))]
    pooled = cell_stats(ms)
    cells = {f"{b} / {fam}": cell_stats(v) for (b, fam), v in by_cell(cases, "s1", "total").items()}

    def ok(s):
        return (s["med_abs_e"] <= H1A_MED_E and s["max_abs_e"] <= H1A_MAX_E and s["med_abs_d"] <= H1A_MED_D
                and s["max_abs_d"] <= H1A_MAX_D)

    bad = [k for k, s in cells.items() if s["n"] >= H1A_CELL_MIN and not ok(s)]
    return {"pooled": pooled, "cells": cells, "cells_failing": bad, "pooled_ok": bool(ms) and ok(pooled),
            "holds": bool(ms) and ok(pooled) and not bad}


def claim_h1b(cases):
    ms = [m for c in cases if c["truth"]["usd"] and (m := (c["est"].get("s1") or {}).get("usd"))]
    st = cell_stats(ms)
    return {"stats": st, "holds": bool(ms) and st["med_abs_e"] <= H1B_MED_E and st["max_abs_e"] <= H1B_MAX_E}


def claim_h1c(cases):
    ms = [m for c in cases if (m := (c["est"].get("s1") or {}).get("total"))]
    false = [m for m in ms if m["s_true"] <= 0 and m["s_hat"] >= H1C_FALSE]
    wrong = [m for m in ms if abs(m["s_true"]) > H1C_SIGN and (m["s_hat"] > 0) != (m["s_true"] > 0)]
    return {"n": len(ms), "n_true_nonpositive": sum(1 for m in ms if m["s_true"] <= 0), "false_savings": len(false),
            "wrong_sign": len(wrong), "holds": bool(ms) and not false and not wrong}


def claim_h2(cases, key):
    ms_by_backend, ms = {}, []
    for c in cases:
        if c["m"] != 0:
            continue
        m = (c["est"].get(key) or {}).get("total")
        if m:
            ms.append(m)
            ms_by_backend.setdefault(c["backend"], []).append(m)
    st = cell_stats(ms)
    per = {b: cell_stats(v) for b, v in ms_by_backend.items()}
    ok = (bool(ms) and st["med_abs_e"] <= H2_MED_E and st["max_abs_e"] <= H2_MAX_E and st["med_abs_d"] <= H2_MED_D
          and st["max_abs_d"] <= H2_MAX_D and all(s["med_abs_e"] <= H2_BACKEND_E for s in per.values()))
    return {"pooled": st, "backends": per, "holds": ok}


def claim_h3(cases):
    s1o = [m for c in cases if (m := (c["est"].get("s1") or {}).get("output"))]
    o1o = [m for c in cases if (m := (c["est"].get("o1") or {}).get("output"))]
    a, b = cell_stats(s1o), cell_stats(o1o)
    return {"s1": a, "o1": b, "s1_holds": bool(s1o) and a["med_abs_e"] <= H3_MED_E, "o1_holds": bool(o1o) and b["med_abs_e"] <= H3_MED_E}


def claim_h4(cases):
    rows = interval_rows(cases)
    cells = {}
    for r in rows:
        cells.setdefault(f"{r['backend']} / {r['family']}", []).append(r)
    cov = {k: sum(r["covered"] for r in v) / len(v) for k, v in cells.items()}
    pooled = sum(r["covered"] for r in rows) / len(rows) if rows else float("nan")
    width = _stat([r["half_width"] for r in rows if r["half_width"] == r["half_width"]], lambda x: sum(x) / len(x))
    return {"n": len(rows), "pooled_coverage": pooled, "cell_coverage": cov, "mean_half_width": width,
            "holds": bool(rows) and pooled >= H4_COVER and min(cov.values()) >= H4_CELL_MIN and width <= H4_WIDTH, "rows": rows}


def claim_h5(cases, files):
    pl = placebos(cases, files)
    p1, p2 = _med(abs_list(pl["p1"], "e")), _med(abs_list(pl["p2"], "e"))
    return {"p1_med_abs_e": p1, "p2_med_abs_e": p2, "n1": len(pl["p1"]), "n2": len(pl["p2"]),
            "holds": bool(pl["p1"]) and bool(pl["p2"]) and p1 >= H5_MIN_E and p2 >= H5_MIN_E}


def claim_h6(cases):
    nulls = []
    for c in cases:
        m = (c["est"].get("s1") or {}).get("total")
        if m and (c["route"] == "junyir k=1" or m["s_true"] <= NULL_SAVING):
            nulls.append({"file": c["file"], "route": c["route"], "s_true": m["s_true"], "s_hat": m["s_hat"], "d": m["d"]})
    return {"cases": nulls, "holds": bool(nulls) and all(abs(x["d"]) <= H6_D for x in nulls)}


def claim_h7(cases):
    rows = []
    for c in cases:
        m = (c["est"].get("s1") or {}).get("total")
        if m and c.get("s1_cv_c") == c.get("s1_cv_c") and c["s1_m"] > 1 and c["cv_c_base"] == c["cv_c_base"]:
            bound = 2 * c["cv_c_base"] / math.sqrt(c["s1_m"])
            rows.append({"file": c["file"], "route": c["route"], "m": c["s1_m"], "abs_e": abs(m["e"]), "bound": bound,
                         "within": abs(m["e"]) <= bound})
    share = sum(r["within"] for r in rows) / len(rows) if rows else float("nan")
    return {"n": len(rows), "share_within": share, "holds": bool(rows) and share >= H7_SHARE}


def descriptive(cases):
    """Not gated: rho^2 of the log predicted and log measured baseline totals, the rectifier (mean relative error) per backend,
    the A/A noise floor of the repeated ollama baselines, and cold-versus-warm cached tokens of repeated grouped runs."""
    pts = []
    for c in cases:
        k, m = applicable(c)
        if m:
            pts.append((math.log(m["y_hat"]), math.log(m["y"])))
    rho2 = float("nan")
    if len(pts) > 2:
        xs, ys = zip(*pts)
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        sxy = sum((x - mx) * (y - my) for x, y in pts)
        sxx = sum((x - mx) ** 2 for x in xs)
        syy = sum((y - my) ** 2 for y in ys)
        rho2 = sxy * sxy / (sxx * syy) if sxx and syy else float("nan")
    rect = {}
    for c in cases:
        k, m = applicable(c)
        if m:
            rect.setdefault(f"{c['backend']} ({k})", []).append(m["e"])
    rect = {k: {"n": len(v), "mean_e": sum(v) / len(v)} for k, v in rect.items()}
    return {"rho2_log": rho2, "rectifier_by_backend_and_estimator": rect}


def aa_noise(files):
    tot = [baseline_truth(f["runs"]["baseline"], f["n"])["total"] for f in files if f["family"] == "ops24" and "ollama" in f["backend"]]
    return {"n": len(tot), "totals": tot, "cv": _cv(tot) if len(tot) > 1 else float("nan")}


def verdict(h1a, h1c, h5, h6):
    if h1a["holds"] and h1c["holds"] and h5["holds"] and h6["holds"]:
        return "SUPPORTED"
    heavy = [k for k, s in h1a["cells"].items() if "claude-code" in k]
    if heavy and all(h1a["cells"][k]["med_abs_e"] <= H1A_MED_E and h1a["cells"][k]["max_abs_e"] <= H1A_MAX_E for k in heavy) \
            and h1c["holds"] and h5["holds"] and h6["holds"]:
        return "CANDIDATE"
    return "NOT SUPPORTED"


def score(files=None):
    files = files if files is not None else load_files()
    cases, unusable = build_cases(files)
    h1a, h1b, h1c = claim_h1a(cases), claim_h1b(cases), claim_h1c(cases)
    h2 = {"h1": claim_h2(cases, "h1"), "h2": claim_h2(cases, "h2")}
    h3, h4, h5, h6, h7 = claim_h3(cases), claim_h4(cases), claim_h5(cases, files), claim_h6(cases), claim_h7(cases)
    claims = {
        "S1_verdict": verdict(h1a, h1c, h5, h6),
        "H1a": h1a["holds"], "H1b": h1b["holds"], "H1c": h1c["holds"], "H2_h1": h2["h1"]["holds"], "H2_h2": h2["h2"]["holds"],
        "H3_s1": h3["s1_holds"], "H3_o1": h3["o1_holds"], "H4": h4["holds"], "H5": h5["holds"], "H6": h6["holds"], "H7": h7["holds"],
    }
    return {"claims": claims, "H1a": h1a, "H1b": h1b, "H1c": h1c, "H2": h2, "H3": h3, "H4": h4, "H5": h5, "H6": h6, "H7": h7,
            "descriptive": descriptive(cases), "aa_noise": aa_noise(files), "cases": cases, "unusable": unusable,
            "excluded_files": EXCLUDED_FILES, "excluded_routes": list(EXCLUDED_ROUTES)}


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        return None
    return o


def run(out=None):
    res = score()
    res = _clean(res)
    if out:
        Path(out).write_text(json.dumps(res, indent=1))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    res = run(a.out)
    print(json.dumps(res["claims"], indent=1))


if __name__ == "__main__":
    main()

"""Per-record diagnostic for one workload: run direct calls (with validation and retries) on the replay's held-out
records and save, for every record, the expected answer, the model's answer, attempts, rejected-attempt errors and
which fields were wrong, plus the failure kind. Used to explain a replay's numbers and to measure run-to-run noise.

    ANTHROPIC_API_KEY=... python bench/suite/diagnose.py WORKLOAD.json OUT.json --backend anthropic:claude-sonnet-5-5 --yes
"""
from __future__ import annotations

import argparse
import json
import sys

from carpool.extract import _norm, extract, same_value
from carpool.pricing import PriceTable
from carpool.replay import _price, split
from carpool.workload import load_workload, make_extract_backend


def kind(exp, got, rec_text) -> str:
    if same_value(got, exp):
        return "correct"
    if exp is None:
        return "extra: gave a value where the gold has none"
    if got is None:
        return "missed: gave null where the gold has a span"
    if isinstance(exp, dict):
        if not isinstance(got, dict):
            return "wrong type"
        extra, missing = set(got) - set(exp), set(exp) - set(got)
        if extra and not missing:
            return "arguments: extra parameter(s) included"
        if missing:
            return "arguments: required parameter(s) missing"
        return "arguments: different value(s)"
    if not isinstance(got, str):
        return "wrong type"
    g, e = _norm(got), _norm(exp)
    if g not in _norm(rec_text):
        return "not verbatim"
    if e in g:
        return "verbatim, longer than gold"
    if g in e:
        return "verbatim, shorter than gold"
    return "verbatim, different span"


def recompute(path: str, workload: str) -> None:
    """Re-derive field_kinds and the summary's field_outcomes from a saved diagnostic (no model calls)."""
    d = json.load(open(path))
    text = {r.id: r.text for r in load_workload(workload).records}
    kinds = {}
    for o in d["records"]:
        got = o["got"] or {}
        o["field_kinds"] = {f: kind(e, got.get(f) if o["status"] == "ok" else None, text[o["id"]])
                            for f, e in o["expected"].items()}
        for k in o["field_kinds"].values():
            kinds[k] = kinds.get(k, 0) + 1
    d["summary"]["field_outcomes"] = dict(sorted(kinds.items()))
    json.dump(d, open(path, "w"), indent=1, ensure_ascii=False)
    print(json.dumps(d["summary"], indent=1))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workload")
    ap.add_argument("out")
    ap.add_argument("--backend", required=True)
    ap.add_argument("--holdout", type=float, default=0.7)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--prices")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--recompute", action="store_true", help="re-derive failure kinds from OUT.json, no calls")
    a = ap.parse_args()
    if a.recompute:
        recompute(a.out, a.workload)
        return 0
    w = load_workload(a.workload)
    _, held = split(w.records, a.holdout, a.seed)
    if not a.yes:
        print(f"would run {len(held)} direct requests on {a.backend}; add --yes")
        return 2
    be = make_extract_backend(a.backend, w)
    res = extract(held, w.instructions, w.schema, be, checks=w.checks, group_key=w.group_key, max_batch=1,
                  retries=2, workers=a.workers)
    text = {r.id: r.text for r in held}
    out, kinds = [], {}
    for r in held:
        er = res.records[r.id]
        got = er.data or {}
        fk = {f: kind(r.expected.get(f), got.get(f) if er.ok else None, r.text) for f in r.expected}
        for k in fk.values():
            kinds[k] = kinds.get(k, 0) + 1
        out.append({"id": r.id, "expected": r.expected, "got": er.data, "status": er.status,
                    "attempts": er.attempts, "rejected_errors": er.errors, "field_kinds": fk,
                    "correct": er.ok and same_value(er.data, r.expected)})
    price = PriceTable.load(a.prices) if a.prices else None
    cost, basis = _price(res, price)
    summ = {"backend": a.backend, "records": len(held), "correct": sum(o["correct"] for o in out),
            "retried_records": sum(o["attempts"] > 1 for o in out),
            "unresolved": sum(o["status"] != "ok" for o in out), "field_outcomes": dict(sorted(kinds.items())),
            "cost_usd": None if cost is None else round(cost, 4), "cost_basis": basis, "requests": len(res.requests)}
    json.dump({"summary": summ, "records": out}, open(a.out, "w"), indent=1, ensure_ascii=False)
    print(json.dumps(summ, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())

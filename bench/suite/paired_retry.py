"""Isolate what validation and retries add, with no sampling noise between the two arms.

`direct` and `direct-unchecked` send the same prompts; they differ only in that `direct` retries records whose reply
did not parse or failed the schema or checks. So one set of first attempts serves both arms:

    arm A (unchecked) = the first attempt of every held-out record (extract with validate=False);
    arm B (direct)    = the same first attempts, with the records whose first attempt failed re-asked through the
                        checked path (retries=2), exactly what `direct` does after its first attempt.

The difference B - A is the number of records the retries rescued, measured on identical first attempts.

    ANTHROPIC_API_KEY=... python bench/suite/paired_retry.py WORKLOAD.json OUT.json --backend anthropic:claude-sonnet-5-5 \
        --prices bench/suite/prices.anthropic.json --yes
"""
from __future__ import annotations

import argparse
import json
import sys

from carpool.extract import extract, same_value
from carpool.pricing import PriceTable
from carpool.replay import _price, split
from carpool.workload import load_workload, make_extract_backend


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
    a = ap.parse_args()
    w = load_workload(a.workload)
    _, held = split(w.records, a.holdout, a.seed)
    if not a.yes:
        print(f"would send {len(held)} first-attempt requests plus retries of the failures to {a.backend}; add --yes")
        return 2
    be = make_extract_backend(a.backend, w)
    kw = dict(checks=w.checks, group_key=w.group_key, max_batch=1, workers=a.workers)
    first = extract(held, w.instructions, w.schema, be, validate=False, retries=0, **kw)

    def good(r):  # an answer `direct` would accept on the first attempt
        e = first.records[r.id]
        return e.ok and e.schema_valid and e.checks_passed is not False

    failed = [r for r in held if not good(r)]
    second = extract(failed, w.instructions, w.schema, be, validate=True, retries=2, **kw) if failed else None
    rows, A, B = [], 0, 0
    for r in held:
        e = first.records[r.id]
        ok_a = e.ok and same_value(e.data, r.expected)
        if r in failed:
            e2 = second.records[r.id]
            ok_b = e2.ok and same_value(e2.data, r.expected)
            how = ("unparseable" if any("unparseable" in x for x in e.errors) else
                   "schema" if e.schema_valid is False else "check" if e.checks_passed is False else "other")
            rows.append({"id": r.id, "first_attempt_failure": how, "first_attempt_correct": ok_a,
                         "after_retries_status": e2.status, "after_retries_correct": ok_b,
                         "retry_attempts": e2.attempts})
        else:
            ok_b = ok_a
        A += ok_a
        B += ok_b
    price = PriceTable.load(a.prices) if a.prices else None
    c1, _ = _price(first, price)
    c2, _ = _price(second, price) if second else (0.0, "")
    summ = {"backend": a.backend, "records": len(held), "unchecked_correct": A, "direct_correct": B,
            "rescued_by_retries": B - A, "first_attempts_failed": len(failed),
            "first_attempt_failure_kinds": {k: sum(x["first_attempt_failure"] == k for x in rows)
                                            for k in sorted({x["first_attempt_failure"] for x in rows})},
            "failed_and_recovered_to_ok": sum(x["after_retries_status"] == "ok" for x in rows),
            "still_unresolved": sum(x["after_retries_status"] != "ok" for x in rows),
            "first_attempt_accepted_by_unchecked_but_failing_checks_or_schema":
                sum(1 for r in held if first.records[r.id].ok and (first.records[r.id].schema_valid is False
                                                                  or first.records[r.id].checks_passed is False)),
            "cost_usd": None if c1 is None else round(c1 + (c2 or 0.0), 4)}
    json.dump({"summary": summ, "failed_records": rows}, open(a.out, "w"), indent=1)
    print(json.dumps(summ, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

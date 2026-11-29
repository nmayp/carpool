"""Where routing's losses come from: split each record by who got it right, Haiku (routed) or Sonnet (direct).

    A  Haiku wrong, Sonnet right   the only records a better cheap answer or an escalation can win back
    B  Haiku right, Sonnet wrong   noise in direct's own run: the gold label is hard or ambiguous
    C  both wrong                  `identical` of them with the same wrong answer (label noise or a shared error)

The net loss of routing against direct is A - B. Uses the saved per-record answers in results/real-api/agree/.

    PYTHONPATH=. python bench/suite/error_anatomy.py --out results/real-api/routing-anatomy.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from carpool.extract import same_value
from carpool.workload import load_workload

SETS = [("CLINC150", "clinc150", "clinc150-answers.json"), ("BFCL", "bfcl-simple", "bfcl-simple-answers.json"),
        ("BFCL repeat", "bfcl-simple", "bfcl-simple-repeat1-answers.json"), ("CUAD", "cuad", "cuad-answers.json"),
        ("Banking77", "banking77", "banking77-answers.json"), ("Banking77 repeat", "banking77", "banking77-repeat1-answers.json")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    a = ap.parse_args()
    out = []
    print(f"{'set':17s} {'n':>4s} {'direct':>6s} {'routed':>6s} {'A':>3s} {'B':>3s} {'C':>3s} {'C identical':>11s}")
    for name, wl, af in SETS:
        w = load_workload(f"bench/suite/data/{wl}/workload.json")
        plans = json.loads(Path(f"results/real-api/agree/{af}").read_text())["plans"]

        def ok(plan: str, i: str) -> bool:
            r, g = plans[plan].get(i), w.expected.get(i)
            return bool(r and r["ok"] and r["data"] is not None and g is not None
                        and all(same_value(r["data"].get(f), g.get(f)) for f in g))

        ids = [i for i in plans["direct"] if i in w.expected]
        S, H = {i: ok("direct", i) for i in ids}, {i: ok("routed", i) for i in ids}
        A = [i for i in ids if S[i] and not H[i]]
        B = [i for i in ids if H[i] and not S[i]]
        C = [i for i in ids if not S[i] and not H[i]]
        ident = sum(1 for i in C if plans["direct"][i]["data"] == plans["routed"][i]["data"])
        row = {"set": name, "n": len(ids), "direct_correct": sum(S.values()), "routed_correct": sum(H.values()),
               "A_haiku_wrong_sonnet_right": len(A), "B_haiku_right_sonnet_wrong": len(B), "C_both_wrong": len(C),
               "C_identical_answers": ident, "A_ids": A}
        out.append(row)
        print(f"{name:17s} {len(ids):4d} {row['direct_correct']:6d} {row['routed_correct']:6d} {len(A):3d} {len(B):3d} {len(C):3d} {ident:11d}")
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

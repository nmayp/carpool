"""Does the baseline reach the acceptance gate on a family? (the scope rule of a goal claim, diary 2026-12-09 08:27 rule 4)

Reads finished gpu_arms work directories (one per family) and reports, for one arm (A by default), its acceptance counted two
ways: with episodes cut by the session deadline counted as failures, and with them left out. A family's verdict is "below"
when both are under the gate, "reaches" when both are at or over it, and "undecided" when the incomplete episodes decide it.
Aggregates only; local-model measurement.

    python -m bench.optimizer_lab.baseline_scope implement=WORK1 bugfix_large=WORK2 --label "..." --out results/X.json
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

GATE = 0.9


def family(work: Path, arm="A", gate=GATE):
    rs = [json.loads(f.read_text()) for f in sorted(Path(work).glob("*/result.json"))]
    rs = [r for r in rs if r["arm"] == arm]
    done = [r for r in rs if not r.get("incomplete")]
    acc = sum(r["accepted"] for r in done)
    strict = acc / len(rs) if rs else None            # incomplete counted as failures
    lenient = acc / len(done) if done else None        # incomplete left out
    if strict is None or lenient is None:
        verdict = "undecided"
    elif lenient < gate:
        verdict = "below"
    elif strict >= gate:
        verdict = "reaches"
    else:
        verdict = "undecided"
    return {"arm": arm, "episodes": len(rs), "complete": len(done), "incomplete": len(rs) - len(done), "accepted": acc,
            "acceptance_incomplete_as_failures": round(strict, 4) if strict is not None else None,
            "acceptance_incomplete_left_out": round(lenient, 4) if lenient is not None else None,
            "gate": gate, "verdict": verdict,
            "stop_reasons": dict(Counter(r["stop_reason"] for r in done)),
            "steps_per_episode": round(sum(r["steps"] for r in done) / len(done), 2) if done else None,
            "u_p0_per_accepted": round(sum(r["u_p0"] for r in done) / acc, 1) if acc else None,
            "per_task_accepted": {t: sum(r["accepted"] for r in done if r["task"] == t)
                                  for t in sorted({r["task"] for r in rs})}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("families", nargs="+", help="NAME=WORK_DIR")
    parser.add_argument("--arm", default="A"), parser.add_argument("--label", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = {"label": args.label, "families": {}}
    for item in args.families:
        name, work = item.split("=", 1)
        out["families"][name] = family(Path(work), args.arm)
    text = json.dumps(out, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

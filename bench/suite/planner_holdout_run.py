"""`carpool replay` with the two halves of the split swapped, saving every record's answer per plan.

The earlier routing-modifier study scored plans on the held-out half (hash u < 0.7) and used the tuning half (u >= 0.7) as the
example pool. The planner-holdout study scores on the tuning half (never scored before) and draws `shots:k` examples from the
old held-out half (the records the plan was chosen on, labelled), so evaluation records and examples are disjoint.

    python bench/suite/planner_holdout_run.py OUT-answers.json -- <carpool replay args, e.g. --holdout 0.7 --seed 0>
"""
import json
import sys

from carpool import cli, replay

_orig_split = replay.split
_orig_run = replay.run_plan
_captured: dict = {}


def swapped_split(records, holdout, seed):
    tune, held = _orig_split(records, holdout, seed)
    return held, tune          # (examples/tuning, evaluation) = (old held-out, old tuning)


def _wrapped(plan, w, records, backends, **kw):
    res, inst = _orig_run(plan, w, records, backends, **kw)
    _captured.setdefault(plan.name, {
        i: {"data": r.data, "ok": r.ok, "tier": getattr(r, "tier", None), "route": getattr(r, "route", None)}
        for i, r in res.records.items()})
    return res, inst


def main(argv):
    out, rest = argv[0], argv[argv.index("--") + 1:]
    replay.split = swapped_split
    replay.run_plan = _wrapped
    try:
        code = cli.main(["replay", *rest])
    finally:
        if _captured:
            with open(out, "w") as f:
                json.dump({"expected_from": "workload", "split": "evaluation = old tuning (u >= holdout); example pool = old held-out",
                           "plans": _captured}, f, indent=1, default=str)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

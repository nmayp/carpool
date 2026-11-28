"""Run `carpool replay` and also save every record's answer, route and tier per plan.

The replay report keeps only counts; to say which records a plan got wrong (and whether two cheap passes shared
a wrong answer) the answers are needed. Usage: python bench/suite/replay_capture.py OUT.json -- <carpool replay args>
"""
import json
import sys

from carpool import cli, replay

_orig = replay.run_plan
_captured: dict = {}


def _wrapped(plan, w, records, backends, **kw):
    res, inst = _orig(plan, w, records, backends, **kw)
    # a plan may run twice (cold, then warm); keep the first, which is the cold one
    _captured.setdefault(plan.name, {
        i: {"data": r.data, "ok": r.ok, "tier": getattr(r, "tier", None), "route": getattr(r, "route", None)}
        for i, r in res.records.items()})
    return res, inst


def main(argv):
    out, rest = argv[0], argv[argv.index("--") + 1:]
    replay.run_plan = _wrapped
    try:
        code = cli.main(["replay", *rest])
    finally:
        if _captured:
            with open(out, "w") as f:
                json.dump({"expected_from": "workload", "plans": _captured}, f, indent=1, default=str)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

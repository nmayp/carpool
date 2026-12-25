"""Build v10's plan: v9's twelve chats, steps, order and modes, on the v10 snapshots.

python3 -I build_v10.py CONTROL_SHA FRESH_SHA CHECKS_SHA
    writes runplan-v10.jsonl next to this file from runplan-v9.jsonl: the same step texts and grade, with each arm's
    snapshot in place of v9's and the hidden checks fetched from CHECKS_SHA, a commit on the branch whose checks are
    the same files as v9's a110ef2 (rewritten away after v9).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
V9_CHECKS = "a110ef2dc432ffb8775248b7d0945ca288849139"


def main(control, fresh, checks):
    out = []
    for r in map(json.loads, open(HERE / "runplan-v9.jsonl")):
        assert r["grade"].count(V9_CHECKS) == 1
        out.append({**r, "sha": fresh if r["arm"] == "fresh" else control,
                    "title": r["title"].replace("carpool v9 ", "carpool v10 "),
                    "grade": r["grade"].replace(V9_CHECKS, checks)})
    (HERE / "runplan-v10.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))
    print(len(out), "chats")


if __name__ == "__main__":
    main(*sys.argv[1:4])

"""Build v9's plan: the v8 projects, steps, order and modes, with the fresh arm in place of every lever.

python3 -I build_v9.py CONTROL_SHA FRESH_SHA
    writes runplan-v9.jsonl next to this file from ../../claude-code-concept/frozen/runplan-v8.jsonl: twelve chats,
    v8's step texts, its grade fetching the hidden checks from a110ef2, and one line more that reports the levers the
    plugin applied to the chat.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
V8 = HERE.parent.parent / "claude-code-concept" / "frozen" / "runplan-v8.jsonl"
LEVERS = ('; python3 -I -c \'import glob, json, os; f = sorted(glob.glob(os.path.expanduser("~/.carpool/mod-sessions/'
          '*.json")), key=os.path.getmtime); print("carpool-levers", json.dumps(json.load(open(f[-1])) if f else None))\'')


def main(control, fresh):
    out = []
    for r in map(json.loads, open(V8)):
        arm = "fresh" if r["arm"] == "all" else "control"
        grade = r["grade"].replace("reply with the last line it prints", "reply with the last two lines it prints")
        assert grade != r["grade"] and grade.count("\n\n") == 1
        out.append({**r, "arm": arm, "sha": fresh if arm == "fresh" else control,
                    "title": f"carpool v9 {r['chat']:03d} {r['task']} {r['mode']} {arm}", "grade": grade + LEVERS})
    (HERE / "runplan-v9.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))
    print(len(out), "chats")


if __name__ == "__main__":
    main(*sys.argv[1:3])

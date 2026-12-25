"""Build the v6 plan from the frozen v5 plan: its lean-long and lean-short rows, same exercises, modes, pairs and
arm order, with the "all" arm replaced by every lever plus 5-minute cache writes (commit 07777c6)."""
import json
from pathlib import Path

B = Path(__file__).resolve().parent
SHA = "07777c6584a69f75e5ce8cab31068ddea6e8d584"
rows = [json.loads(l) for l in open(B.parent / "universal" / "runplan-univ.jsonl")]
out = []
for r in rows:
    if r["family"] not in ("lean-long", "lean-short"):
        continue
    r = dict(r)
    r["chat"] = r["chat"] - 20
    if r["arm"] == "all":
        r["arm"], r["sha"] = "all5m", SHA
    r["title"] = f"carpool v6 {r['chat']:03d} {r['family']} {r['mode']} {r['arm']}"
    out.append(r)
assert len(out) == 40 and sorted(r["chat"] for r in out) == list(range(1, 41))
with open(B / "runplan-v6.jsonl", "w") as f:
    for r in out:
        f.write(json.dumps(r) + "\n")
print(len(out), sum(r["mode"] == "interactive" for r in out), "interactive")

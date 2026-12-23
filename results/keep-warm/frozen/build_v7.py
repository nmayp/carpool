"""Build the v7 plan from the frozen v6 plan: pairs 0-4 of lean-long and of lean-short, same exercises and prompts,
lean (1-hour cache, commit f7bd608) against warm (every lever, 5-minute cache writes and keep-warm, commit fbc4f2c,
which is v6's all5m tree plus keep-warm as of 609f416 alone). Every chat pauses 30 minutes between step 1 and step 2. Within a
pair the arm started first alternates."""
import json
from pathlib import Path

B = Path(__file__).resolve().parent
WARM = "fbc4f2cb1c5f938019364ad9934fb172cfcb85c0"
rows = [json.loads(l) for l in open(B.parent / "v6" / "runplan-v6.jsonl")]
pick = [f"{fam}-{i}" for fam in ("lean-long", "lean-short") for i in range(5)]
by = {}
for r in rows:
    if r["pair"] in pick:
        by.setdefault(r["pair"], {})[r["arm"]] = r
out = []
for k, pair in enumerate(pick):
    order = ("lean", "all5m") if k % 2 == 0 else ("all5m", "lean")
    for arm in order:
        r = dict(by[pair][arm])
        if arm == "all5m":
            r["arm"], r["sha"] = "warm", WARM
        r["mode"], r["base"] = "pause30", "lean"
        r["chat"] = len(out) + 1
        r["title"] = f"carpool v7 {r['chat']:03d} {r['family']} pause30 {r['arm']}"
        out.append(r)
assert len(out) == 20 and len({r["pair"] for r in out}) == 10
with open(B / "runplan-v7.jsonl", "w") as f:
    for r in out:
        f.write(json.dumps(r) + "\n")
print(len(out), [r["arm"] for r in out][:6])

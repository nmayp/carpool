"""Recompute every number in this folder's README from the saved chats, and check the frozen design's hash.

    python3 results/claude-code-full/analyze.py

No network, no model calls, standard library only, under a minute. chats.jsonl holds one line a chat (session ids
removed): its project, family, mode and arm, its hidden check, the tokens and list-price cost Claude Code reported for
steps 1 and 2, and whether it, or its project's other chat, got an extra message before step 2 ended (the check
without disturbed projects). frozen/design-v4.md is the design as frozen, byte for byte (sha256 prefix
ba290f686d017cfb); frozen/after-freeze.md is what was written after it, and frozen/runplan.jsonl is the plan as run
(Deviation 1 changed only its grading message). chats-discarded.jsonl holds the 2 chats set aside. The rule is the design's: paired bootstrap over projects, 10,000 draws, seed 7. Exits 1 if the hash, a token
check, a published figure or a row of the per-project table does not match.
"""
import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RATE = {"in": 2, "read": 0.10, "w1h": 4, "w5m": 2.5, "out": 10}  # USD per million, Sonnet 5.6 list
# plan-quota weights, relative: the design's (the pilot's v3 weights, a 1-hour write counted as input), and the
# 1-hour weight measured later on the plan's meter (results/plan-meter: 1.8, range 1.4 to 1.95)
PLAN_V3 = {"in": 1, "read": 0.03, "w1h": 1, "w5m": 1, "out": 4}
W1H_MEASURED = (1.8, 1.4, 1.95)
PUBLISHED = {  # group -> (saving, lower bound), percent, as the README prints them
    "overall": (46.9, 46.4), "mode queued": (46.6, 45.9), "mode interactive": (47.2, 46.6),
    "family easy": (48.1, 47.4), "family medium": (46.6, 46.0), "family hard": (43.6, 42.1),
    "family project": (46.8, 44.4),
}


def steps(row, plan=PLAN_V3):
    out, bad = defaultdict(float), []
    for m, d in row["steps"].items():
        if "sonnet" in m:
            calc = sum(d[k] * RATE[k] for k in RATE) / 1e6
            if abs(calc - d["cost"]) > 1e-4 + 1e-3 * d["cost"]:
                bad.append((m, round(calc, 5), d["cost"]))
        for k in ("in", "read", "w1h", "w5m", "out", "cost"):
            out[k] += d.get(k, 0)
    out["plan"] = sum(out[k] * plan[k] for k in plan)
    return out, bad


def low95(pairs, f, draws=10000, seed=7):
    rng = random.Random(seed)
    vals = sorted(v for v in (f([pairs[rng.randrange(len(pairs))] for _ in pairs]) for _ in range(draws)) if v is not None)
    return vals[int(0.05 * (len(vals) - 1))] if vals else None


def saving(pick, key="cost"):
    c = sum(p[0][key] for p in pick)
    return 1 - sum(p[1][key] for p in pick) / c if c else None


def per_pass(pick):
    pc, pp = sum(p[2] for p in pick), sum(p[3] for p in pick)
    if not pc or not pp:
        return None
    return 1 - (sum(p[1]["cost"] for p in pick) / pp) / (sum(p[0]["cost"] for p in pick) / pc)


def build(rows, plan=PLAN_V3):
    by, bad = defaultdict(dict), []
    for r in rows:
        u, b = steps(r, plan)
        bad += [(r["chat"], b)] if b else []
        by[r["task"]][r["arm"]] = (u, r["check"]["pass"], r)
    pairs = [(v["control"][0], v["all"][0], int(bool(v["control"][1])), int(bool(v["all"][1])),
              (v["control"][2]["mode"], v["control"][2]["family"], t))
             for t, v in sorted(by.items()) if "control" in v and "all" in v]
    graded = [p for p in pairs if by[p[4][2]]["control"][1] is not None and by[p[4][2]]["all"][1] is not None]
    return by, pairs, graded, bad


def groups(pairs):
    g = {"overall": pairs}
    for p in pairs:
        g.setdefault("mode " + p[4][0], []).append(p)
        g.setdefault("family " + p[4][1], []).append(p)
    return g


def table(by):
    """The README's per-project table, row by row."""
    mark = {True: "pass", False: "FAIL", None: "not graded"}
    order = {"easy": 0, "medium": 1, "hard": 2, "project": 3}
    keyed = {(v["control"][2]["mode"], v["control"][2]["family"], t): v for t, v in by.items() if "control" in v and "all" in v}
    lines = []
    for n, ((mode, fam, task), v) in enumerate(sorted(keyed.items(), key=lambda kv: (kv[0][0] != "queued", order[kv[0][1]], kv[0][2])), 1):
        c, a = v["control"][0]["cost"], v["all"][0]["cost"]
        lines.append(f"| {n} | {mode} | {fam} | {task.removeprefix('ex-')} | ${c:.3f} | ${a:.3f} | {1 - a / c:.0%} | "
                     f"{mark[v['control'][1]]} / {mark[v['all'][1]]} |")
    return lines


def main():
    bad = []
    got = hashlib.sha256((HERE / "frozen" / "design-v4.md").read_bytes()).hexdigest()[:16]
    print(f"design hash {got} {'ok' if got == 'ba290f686d017cfb' else 'MISMATCH, published ba290f686d017cfb'}")
    bad += [] if got == "ba290f686d017cfb" else ["design hash"]
    rows = [json.loads(line) for line in open(HERE / "chats.jsonl")]
    by, pairs, graded, off = build(rows)
    print(f"{len(rows)} chats, {len(pairs)} projects in both arms, {len(graded)} graded in both; "
          f"tokens at list rates give the reported cost in every row: {not off}")
    bad += [f"token check {off}"] if off else []

    print("\n| group | projects | saving | lower bound | cost per pass | its lower bound | plan quota, design weights |")
    print("|---|---|---|---|---|---|---|")
    for name, ps in groups(pairs).items():
        s, lo, cp, cpl, pl = saving(ps), low95(ps, saving), per_pass(ps), low95(ps, per_pass), saving(ps, "plan")
        pub = PUBLISHED.get(name)
        ok = pub is None or (round(100 * s, 1), round(100 * lo, 1)) == pub
        bad += [] if ok else [f"{name}: {100 * s:.1f}/{100 * lo:.1f}, published {pub[0]}/{pub[1]}"]
        print(f"| {name} | {len(ps)} | {100 * s:.1f}% | {100 * lo:.1f}% | {100 * cp:.1f}% | {100 * cpl:.1f}% | {100 * pl:.1f}% |"
              + ("" if ok else f" MISMATCH, published {pub[0]}% / {pub[1]}%"))
    cp, cpl, pl = per_pass(pairs), low95(pairs, per_pass), saving(pairs, "plan")
    fam_cpl = {k: low95(v, per_pass) for k, v in groups(pairs).items() if k.startswith("family")}
    lowest = min(fam_cpl, key=fam_cpl.get)
    checks = [("cost per pass", round(100 * cp, 1), 47.2), ("its lower bound", round(100 * cpl, 1), 46.6),
              (f"lowest family's cost-per-pass bound ({lowest})", round(100 * fam_cpl[lowest], 1), 42.5),
              ("plan quota, design weights", round(100 * pl, 1), 44.9)]
    pc, pa = sum(p[2] for p in graded), sum(p[3] for p in graded)
    lost = [p[4][2] for p in graded if p[2] and not p[3]]
    gained = [p[4][2] for p in graded if p[3] and not p[2]]
    bound = round(100 * (1 - 0.05 ** (1 / len(graded))), 2)
    c, a = sum(p[0]["cost"] for p in pairs), sum(p[1]["cost"] for p in pairs)
    checks += [("passes, control", pc, 154), ("passes, all", pa, 155), ("lost", len(lost), 0),
               ("lost-pass bound", bound, 1.91), ("control list price", round(c, 2), 67.19),
               ("all list price", round(a, 2), 35.69), ("measured spend", round(c + a, 2), 102.88)]
    keep = [r for r in rows if not r["project_disturbed"]]
    _, kp, kg, _ = build(keep)
    checks += [("projects without disturbed ones", len(kp), 132),
               ("their saving", round(100 * saving(kp), 1), 46.8), ("its lower bound", round(100 * low95(kp, saving), 1), 46.3),
               ("their lost passes", len([p for p in kg if p[2] and not p[3]]), 0)]
    print()
    for name, val, pub in checks:
        ok = val == pub
        bad += [] if ok else [f"{name}: {val}, published {pub}"]
        print(f"{name}: {val}" + ("" if ok else f"  MISMATCH, published {pub}"))
    print(f"gained: {gained}")
    w = {h: saving(build(rows, {**PLAN_V3, "w1h": h})[1], "plan") for h in W1H_MEASURED}
    found = (round(100 * w[1.8], 1), round(100 * min(w.values()), 1), round(100 * max(w.values()), 1))
    ok = found == (47.3, 46.4, 47.6)
    bad += [] if ok else [f"plan quota with the measured weight: {found}, published (47.3, 46.4, 47.6)"]
    print(f"plan quota with the measured 1-hour weight: {found[0]}% ({found[1]}% to {found[2]}% over weights 1.4 to "
          f"1.95)" + ("" if ok else "  MISMATCH, published 47.3% (46.4% to 47.6%)"))
    gone = [json.loads(line) for line in open(HERE / "chats-discarded.jsonl")]
    spent = round(sum(v["cost"] for r in gone for v in r["with_grading"].values()), 2)
    bad += [] if (len(gone), spent) == (2, 1.02) else [f"discarded chats: {len(gone)}, ${spent}, published 2, $1.02"]
    print(f"discarded chats: {len(gone)}, ${spent} with their grading turns" + ("" if (len(gone), spent) == (2, 1.02) else "  MISMATCH"))
    print("not in the chats, so not checked here: the measured chats' grading turns (about $30)")

    readme = [l for l in (HERE / "README.md").read_text().splitlines() if re.match(r"\| \d+ \| (queued|interactive) \|", l)]
    mine = table(by)
    diff = [(x, y) for x, y in zip(mine, readme) if x != y] + ([("rows", f"{len(mine)} vs {len(readme)}")] if len(mine) != len(readme) else [])
    print(f"per-project table: {len(mine)} rows, {'all match the README' if not diff else f'{len(diff)} differ'}")
    bad += [f"table row: {d}" for d in diff[:5]]
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

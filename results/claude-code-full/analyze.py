"""Recompute every number in this folder's README from the saved chats, and check the frozen design's hash.

    python3 results/claude-code-full/analyze.py

No network, no model calls, standard library only, a few seconds. chats.jsonl holds one line a chat (session ids
removed): its project, family, mode and arm, its hidden check, the tokens and list-price cost Claude Code reported for
steps 1 and 2, and whether it, or its project's other chat, got an extra message before step 2 ended (the check
without disturbed projects). frozen/design-v4.md is the design as frozen, byte for byte (sha256 prefix
ba290f686d017cfb); frozen/after-freeze.md is what was written after it, and frozen/runplan.jsonl is the plan as run
(Deviation 1 changed only its grading message). chats-discarded.jsonl holds the 2 chats set aside. The rule is the design's: paired bootstrap over projects, 10,000 draws, seed 7. Exits 1 if the hash, a token
check, a published figure or a row of the per-project table does not match, and if a figure this script recomputes is
not on the page as printed, or the page holds a figure it neither recomputes nor declares (../pagecheck.py).
"""
import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from pagecheck import Page  # noqa: E402
RATE = {"in": 2, "read": 0.10, "w1h": 4, "w5m": 2.5, "out": 10}  # USD per million, Sonnet 5.6 list
# plan-quota weights, relative: the design's (the pilot's v3 weights, a 1-hour write counted as input), and the
# 1-hour weight measured later on the plan's meter (results/plan-meter: 1.86, range 0.57 to 2.29)
PLAN_V3 = {"in": 1, "read": 0.03, "w1h": 1, "w5m": 1, "out": 4}
W1H_MEASURED = (1.86, 0.57, 2.29)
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
    found = (round(100 * w[W1H_MEASURED[0]], 1), round(100 * min(w.values()), 1), round(100 * max(w.values()), 1))
    ok = found == (47.5, 42.4, 48.2)
    bad += [] if ok else [f"plan quota with the measured weight: {found}, published (47.5, 42.4, 48.2)"]
    print(f"plan quota with the measured 1-hour weight: {found[0]}% ({found[1]}% to {found[2]}% over weights "
          f"{W1H_MEASURED[1]} to {W1H_MEASURED[2]})" + ("" if ok else "  MISMATCH, published 47.5% (42.4% to 48.2%)"))
    gone = [json.loads(line) for line in open(HERE / "chats-discarded.jsonl")]
    spent = round(sum(v["cost"] for r in gone for v in r["with_grading"].values()), 2)
    bad += [] if (len(gone), spent) == (2, 1.02) else [f"discarded chats: {len(gone)}, ${spent}, published 2, $1.02"]
    print(f"discarded chats: {len(gone)}, ${spent} with their grading turns" + ("" if (len(gone), spent) == (2, 1.02) else "  MISMATCH"))

    readme = [l for l in (HERE / "README.md").read_text().splitlines() if re.match(r"\| \d+ \| (queued|interactive) \|", l)]
    mine = table(by)
    diff = [(x, y) for x, y in zip(mine, readme) if x != y] + ([("rows", f"{len(mine)} vs {len(readme)}")] if len(mine) != len(readme) else [])
    print(f"per-project table: {len(mine)} rows, {'all match the README' if not diff else f'{len(diff)} differ'}")
    bad += [f"table row: {d}" for d in diff[:5]]

    # every figure as the pages print it
    g = groups(pairs)
    sv = {k: (100 * saving(v), 100 * low95(v, saving)) for k, v in g.items()}
    n, lo_fam = len(pairs), min((k for k in g if k.startswith("family")), key=lambda k: sv[k][1])
    lo_mode = min((k for k in g if k.startswith("mode")), key=lambda k: sv[k][1])
    page = Page(HERE / "README.md")
    for row in mine:
        page.want(row)
    page.want(f"| list price, steps 1-2, {n} projects | ${c:.2f} | ${a:.2f} | **{sv['overall'][0]:.1f}%** | {sv['overall'][1]:.1f}% |")
    for k in ("mode queued", "mode interactive", "family easy", "family medium", "family hard", "family project"):
        page.want(f"| {k.replace('mode ', '')} ({len(g[k])}) | | | {sv[k][0]:.1f}% | {sv[k][1]:.1f}% |")
    page.want(f"| cost per pass | | | {100 * cp:.1f}% | {100 * cpl:.1f}% (lowest family: {lowest.replace('family ', '')}, "
              f"{100 * fam_cpl[lowest]:.1f}%) |")
    page.want(f"| plan quota (estimated) | | | {found[0]}% ({found[1]}% to {found[2]}%) | |")
    page.want(f"| hidden checks passed | {pc} / {len(graded)} | {pa} / {len(graded)} | {len(lost)} lost, {len(gained)} gained | "
              f"lost-pass rate <= {bound:.2f}% |")
    page.want(f"1 - 0.05^(1/{len(graded)}) with none lost")
    page.want(f"count a 1-hour cache write like input: {100 * pl:.1f}%.")
    page.want(f"which gives the {found[0]}% above.")
    page.want(f"${c + a:.2f} list for the measured steps")
    page.want(f"and ${spent:.2f} for {len(gone)} chats discarded below")
    page.want(f"set aside (${spent:.2f})")
    page.want(f"with their grading turns (${spent:.2f})")
    page.want(f"{len(kp)} projects, saving {100 * saving(kp):.1f}% (lower bound {100 * low95(kp, saving):.1f}%), "
              f"{len([p for p in kg if p[2] and not p[3]])} lost.")
    page.want(f"| | | | **total** | **${c:.2f}** | **${a:.2f}** | **{sv['overall'][0]:.1f}%** | |")
    page.want(f"**met**: {sv['overall'][1]:.1f}% overall, {sv[lo_fam][1]:.1f}% in the lowest family, "
              f"{sv[lo_mode][1]:.1f}% in the lower mode.")
    page.want(f"**met**: {100 * cpl:.1f}% overall, {100 * fam_cpl[lowest]:.1f}% in the lowest family")
    # the pilot's tasks are five on each of its two codebases, and they picked the arm
    bases = {p[4][2] if p[4][2].startswith("ex-") else p[4][2].split("-")[0] for p in graded}
    fam_n = sum(1 for p in graded if p[4][1] == "project")
    fresh = [p for p in graded if p[4][1] != "project"]
    b_dist, b_fresh = (round(100 * (1 - 0.05 ** (1 / k)), 2) for k in (len(bases), len(fresh)))
    bad += [] if (len(bases), b_dist, len(fresh), b_fresh) == (147, 2.02, 145, 2.04) else [f"distinct projects: {len(bases)}, {b_dist}%; fresh {len(fresh)}, {b_fresh}%"]
    page.want(f"so the run has {len(bases)} distinct projects, {len(fresh)} of them new to the choice.")
    page.want(f"Over the {len(bases)} distinct projects it is {b_dist:.2f}%, and over the {len(fresh)} the pilot did\nnot use to pick the arm, {b_fresh:.2f}%: both above the 2% goal.")
    page.want(f"**not met**: {b_dist:.2f}% over the {len(bases)} distinct projects, none lost. The frozen rule counted the pilot's "
              f"{fam_n} tasks as {fam_n} projects and gives {bound:.2f}% over {len(graded)}")
    page.want(f"without them it is {b_fresh:.2f}% over {len(fresh)}. With [v8]")
    page.given("both are under the 2% goal |")  # v8's result, checked by results/claude-code-concept/analyze.py
    page.want(f"over the\n{len(graded)} tasks as the frozen rule counted them.")
    page.want(f"| zero lost baseline passes | **met**: {len(lost)} of {pc} |")
    page.want(f"The published run came to ${c + a:.2f}")
    for t in ("Sonnet 5.6", "one-sided 95% lower bound", "| 15-25% lower cost, lower bound >= 15%", "cost per pass, lower bound >= 15%",
              "upper bound on lost passes <= 2%", "both above the 2% goal", "Python 3.9", "Python 3.10", "about $108 (at $0.35 a chat)"):
        page.given(t)
    page.given("write at 1.86 times input (0.57 to 2.29;")  # the plan-meter test's result, checked by results/plan-meter/fit.py
    page.unchecked("about $30 more for the grading turns (mean $0.098 over 160 read)", "the grading turns were not saved")
    page.unchecked("step 2 3.5 and 5 minutes late", "the steps' times are not in the saved chats")
    # the page's counts
    fam = {k.removeprefix("family "): len(v) for k, v in g.items() if k.startswith("family")}
    page.want(f"**Projects:** {n}. {n - fam['project']} Exercism Python practice exercises")
    page.want(f"the pilot's {fam['project']} tasks. Families: easy (difficulty 1-2, {fam['easy']}), medium (3-5,\n"
              f"  {fam['medium']}), hard (6-10, {fam['hard']}), project (the pilot's {fam['project']}).")
    page.want(f"{len(g['mode interactive'])} projects. The other {len(g['mode queued'])} ran in queued mode")
    page.want(f"the {len(gone)} rows they finished set aside")
    page.want(f"holds the {len(gone)} chats set aside")
    page.want(f"The grading turns of the {len(rows)} measured chats")
    page.want(f"It replays the {len(rows)} chats as run")
    page.want(f"The {sum(1 for r in rows if r['mode'] == 'interactive')} interactive chats each wait")
    page.want(f"every grading turn of the `all` arm ({sum(1 for r in rows if r['arm'] == 'all')})")
    # the extra messages: chats 7 to 14 and 36 by number, then the retry lines, then two queued chats sent step 2 late
    extra = {r["chat"]: r for r in rows if r["extra_message"]}
    named = set(range(7, 15)) | {36}
    rest = [c for c in extra if c not in named]
    bad += [] if named <= set(extra) else [f"chats {sorted(named - set(extra))} have no extra message"]
    bad += [] if sum(1 for c in rest if extra[c]["mode"] == "queued") >= 2 else ["fewer than two queued chats with a late step 2"]
    page.want(f"chats {min(named)}-{max(named - {36})} got step 2 twice")
    page.want(f"it. {len(rest) - 2} more chats got the retry line")
    page.want(f"Leaving out those {len({r['task'] for r in rows if r['project_disturbed']})} projects")
    for t in ("step 2 at least 65 minutes after step 1", "10,000 draws", "about 20 cloud containers at once",
              "some ran past 65 minutes", "each wait 65 minutes between their steps", "runs 6 chats at a time"):
        page.given(t)  # the design's pause, the bootstrap's draws, the account's limit, the bench's defaults
    page.unchecked("the first 28 sessions", "the sessions that finished nothing were not saved")
    page.unchecked("(up to about 100)", "the steps' times are not in the saved chats")
    page.unchecked("All 310\n  match", "the chats' raw results are not saved, only the costs recounted from them")
    page.unchecked("A plain one\n  takes 6-7 model calls. The one with more (9)", "the grading turns were not saved")
    bad += page.report()
    front = Page(HERE.parents[1] / "README.md", strict=False)
    front.want(f"| [Full run](results/claude-code-full/README.md): {n} short projects, on a setup with many unused connectors | "
               f"{len(rows)} | **{sv['overall'][0]:.1f}%** ({sv['overall'][1]:.1f}%); queued {sv['mode queued'][0]:.1f}%, "
               f"interactive {sv['mode interactive'][0]:.1f}% | {len(lost)} of {pc} |")
    front.want(f"estimated from the tokens it is {found[0]}% for the full run.")
    front.want(f"- **{sv['overall'][0]:.1f}% lower cost** over {n} projects ({len(rows)} chats) on a setup full of unused connectors "
               f"({sv['overall'][1]:.1f}% lower bound), with **{len(lost)} of {pc} passes lost**.")
    bad += front.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

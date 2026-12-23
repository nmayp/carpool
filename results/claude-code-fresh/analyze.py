"""Recompute every number in this folder's README from the saved chats, check the frozen design's hashes and the
levers each chat recorded, and set v9 beside v8 on the same projects.

    python3 results/claude-code-fresh/analyze.py

No network, no model calls, standard library only, a few seconds. chats.jsonl holds one line a chat (session ids
removed): its project, mode and arm, its hidden check, the levers the plugin recorded for it, the tokens and list-price
cost Claude Code reported for steps 1 and 2, the pause before step 2 (interactive chats), and whether it, or its
project's other chat, got an extra message before its grade. frozen/ holds the design as frozen before any chat, with
the plan, its builder and the recorder; SHA256SUMS lists their hashes. The full run's functions
(../claude-code-full/analyze.py) build the pairs and the bootstrap, with its rule: paired over projects, 10,000 draws,
seed 7. Exits 1 if a hash, a token check or the levers check fails, if a figure this script recomputes is not on the
page as printed, or if the page holds a figure it neither recomputes nor declares (../pagecheck.py).
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from pagecheck import Page  # noqa: E402

_spec = importlib.util.spec_from_file_location("full_analyze", HERE.parent / "claude-code-full" / "analyze.py")
full = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(full)
EXPECT = {"fresh": ["trim", "startup-audit", "clear-cold"], "control": []}  # the design's delivery check


def costs(rows):
    """Total list price by kind of token, in dollars: what the cache writes, reads and output each cost."""
    out = {k: 0.0 for k in full.RATE}
    for r in rows:
        for d in r["steps"].values():
            for k in full.RATE:
                out[k] += d.get(k, 0) * full.RATE[k] / 1e6
    return out


def main():
    bad = []
    sums = [line.split() for line in (HERE / "frozen" / "SHA256SUMS").read_text().splitlines() if line.strip()]
    for want, name in sums:
        p = HERE / "frozen" / name
        got = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "missing"
        bad += [] if got == want else [f"frozen/{name}: sha256 {got[:16]}, SHA256SUMS says {want[:16]}"]
    design = dict((n, h) for h, n in sums)["design-v9.md"]
    print(f"frozen files: {len(sums)} hashes checked; design sha256 {design[:16]}")

    plan = {r["chat"]: r for r in map(json.loads, open(HERE / "frozen" / "runplan-v9.jsonl"))}
    rows = [json.loads(line) for line in open(HERE / "chats.jsonl")]
    for r in rows:
        p = plan[r["chat"]]
        bad += [] if (r["task"], r["mode"], r["arm"]) == (p["task"], p["mode"], p["arm"]) else [f"chat {r['chat']}: not as planned"]
    off = [r["chat"] for r in rows if sorted(r["levers"] or []) != sorted(EXPECT[r["arm"]])
           or (r["arm"] == "fresh" and r["levers_from_start"] is not True)]
    print(f"levers as designed: {len(rows) - len(off)} of {len(rows)} chats" + (f"; off design: {off}" if off else ""))
    bad += [f"chats off design: {off}"] if off else []
    as_all = [{**r, "arm": "all" if r["arm"] == "fresh" else r["arm"]} for r in rows]  # the full run's arm names
    by, pairs, graded, tok = full.build(as_all)
    bad += [f"token check, chat {c}: {b}" for c, b in tok]
    print(f"{len(rows)} chats of {len(plan)} planned, {len(pairs)} pairs, {len(graded)} graded in both arms; "
          f"token checks {'all pass' if not tok else f'{len(tok)} fail'}")

    c, a = sum(p[0]["cost"] for p in pairs), sum(p[1]["cost"] for p in pairs)
    pc, pa = sum(p[2] for p in graded), sum(p[3] for p in graded)
    lost = [p[4][2] for p in graded if p[2] and not p[3]]
    gained = [p[4][2] for p in graded if p[3] and not p[2]]
    g = full.groups(pairs)
    sv = {k: (100 * full.saving(v), 100 * full.low95(v, full.saving)) for k, v in g.items()}
    cp, cpl = full.per_pass(graded), full.low95(graded, full.per_pass)
    w = {h: full.saving(full.build(as_all, {**full.PLAN_V3, "w1h": h})[1], "plan") for h in full.W1H_MEASURED}
    plan_q = (100 * w[full.W1H_MEASURED[0]], 100 * min(w.values()), 100 * max(w.values()))
    for k, (s, lo) in sv.items():
        print(f"{k} ({len(g[k])}): saving {s:.1f}%, lower bound {lo:.1f}%")
    print(f"cost per pass: {100 * cp:.1f}%, lower bound {100 * cpl:.1f}%" if cp is not None else "cost per pass: none")
    print(f"plan quota estimate: {plan_q[0]:.1f}% ({plan_q[1]:.1f}% to {plan_q[2]:.1f}%)")
    print(f"passes: control {pc}, fresh {pa} of {len(graded)}; lost {lost}, gained {gained}")
    cost_met = sv["overall"][1] >= 15 and cpl is not None and 100 * cpl >= 15
    print(f"cost goal (both lower bounds at least 15%): {'met' if cost_met else 'not met'}")
    lost_bound = 100 * (1 - 0.05 ** (1 / len(graded)))
    print(f"lost-pass upper bound over {len(graded)} projects: {lost_bound:.1f}%")

    # where the money went: cache writes, cache reads and output, each as a share of the control arm's cost
    cc = costs([r for r in rows if r["arm"] == "control"])
    cf = costs([r for r in rows if r["arm"] == "fresh"])
    share = {k: 100 * cc[k] / c for k in ("w1h", "read", "out")}
    cut = {k: 100 * (cc[k] - cf[k]) / c for k in ("w1h", "read", "out")}
    print("control cost: " + ", ".join(f"{k} {share[k]:.0f}%" for k in share)
          + "; saving by kind: " + ", ".join(f"{k} {cut[k]:.1f} points" for k in cut))

    # v8 on the same projects: its control arm (the same client, the same steps) and its policy arm (a usage profile)
    v8 = [json.loads(line) for line in open(HERE.parent / "claude-code-concept" / "chats.jsonl")]
    mine = {p[4][2] for p in pairs}
    b8, p8, _, _ = full.build([r for r in v8 if r["task"] in mine])
    c8 = sum(p[0]["cost"] for p in p8)
    drift = 100 * (c / c8 - 1)
    print(f"v8 on the same projects: control ${c8:.2f} (v9's control {drift:+.1f}%), all levers with a profile "
          f"{100 * full.saving(p8):.1f}%")
    disturbed = sorted({r["task"] for r in rows if r["project_disturbed"] or r["extra_message"]})
    print(f"projects with an extra message before step 2 ended: {len(disturbed)}")
    pauses = sorted(r["pause_min"] for r in rows if r["mode"] == "interactive")
    print(f"interactive pauses: {pauses[0]} to {pauses[-1]} minutes" if pauses else "no interactive chats yet")
    clients = sorted({r["client"] for r in rows})
    print(f"client: Claude Code {', '.join(clients)}")
    bad += [] if len(clients) == 1 else [f"more than one client version: {clients}"]
    per = sorted(1 - p[1]["cost"] / p[0]["cost"] for p in pairs)
    print(f"pair savings {per[0]:.0%} to {per[-1]:.0%}")

    if "--no-page" in sys.argv:
        sys.exit(1 if bad else 0)
    page = Page(HERE / "README.md")
    mark = {True: "pass", False: "FAIL", None: "not graded"}
    v8cost = {t: (v["control"][0]["cost"], v["all"][0]["cost"]) for t, v in b8.items()}
    for n, p in enumerate(sorted(pairs, key=lambda p: (p[4][0] != "interactive", p[4][2])), 1):
        t = p[4][2]
        page.want(f"| {n} | {p[4][0]} | {t[3:]} | ${p[0]['cost']:.3f} | ${p[1]['cost']:.3f} | "
                  f"{1 - p[1]['cost'] / p[0]['cost']:.0%} | {1 - v8cost[t][1] / v8cost[t][0]:.0%} | "
                  f"{mark[by[t]['control'][1]]} / {mark[by[t]['all'][1]]} |")
    page.want(f"| | | **total** | **${c:.2f}** | **${a:.2f}** | **{sv['overall'][0]:.1f}%** | "
              f"{100 * full.saving(p8):.1f}% | |")
    page.want(f"| list price, steps 1-2, {len(pairs)} projects | ${c:.2f} | ${a:.2f} | **{sv['overall'][0]:.1f}%** | "
              f"{sv['overall'][1]:.1f}% |")
    for k in ("mode interactive", "mode queued"):
        page.want(f"| {k[5:]} ({len(g[k])}) | | | {sv[k][0]:.1f}% | {sv[k][1]:.1f}% |")
    if cp is not None:
        page.want(f"| cost per pass | | | {100 * cp:.1f}% | {100 * cpl:.1f}% |")
    page.want(f"| plan quota (estimated) | | | {plan_q[0]:.1f}% ({plan_q[1]:.1f}% to {plan_q[2]:.1f}%) | |")
    page.want(f"| hidden checks passed | {pc} / {len(graded)} | {pa} / {len(graded)} | {len(lost)} lost, {len(gained)} gained | |")
    page.want(f"sha256 begins `{design[:16]}`")
    page.want(f"Claude Code {clients[0]}")
    page.want(f"{len(rows) - len(off)} of {len(rows)} chats")
    page.want(f"{len(disturbed)} projects had an extra message")
    page.want(f"from {per[0]:.0%} to {per[-1]:.0%}")
    page.want(f"{pauses[0]} to {pauses[-1]} minutes")
    page.want(f"cache writes are {share['w1h']:.0f}% of the control arm's cost, cache reads {share['read']:.0f}% and "
              f"output {share['out']:.0f}%")
    page.want(f"writes {cut['w1h']:.1f} points, reads {cut['read']:.1f} and output {cut['out']:.1f}")
    page.want(f"v9's control arm cost {drift:+.1f}% against v8's")
    page.want(f"| lower bound ≥ 15% on total spend | **{'met' if sv['overall'][1] >= 15 else 'not met'}**: "
              f"{sv['overall'][1]:.1f}% |")
    if cp is not None:
        page.want(f"| lower bound ≥ 15% on cost per pass | **{'met' if 100 * cpl >= 15 else 'not met'}**: {100 * cpl:.1f}% |")
    page.want(f"| no lost baseline pass | **{'met' if not lost else 'not met'}**: {len(lost)} of {pc} |")
    page.want(f"{lost_bound:.1f}%")
    page.want(f"${c + a:.2f} at list price for the measured steps")
    for t in ("2%", "15%", "Sonnet 5.6", "10,000 draws, seed 7", "65 minutes", "one-sided 95% lower bound",
              "clone depth 1", "60 characters", "60,000 tokens", "the last 3", "4 rarely used tools", "150",
              "1.86 times input (0.57 to 2.29", "Python 3.9 or later"):
        page.given(t)  # the goals, the model, the design's rule and pause, the levers' settings
    bad += page.report()

    front = Page(HERE.parents[1] / "README.md", strict=False)
    front.want(f"| [Fresh chat, no history](results/claude-code-fresh/README.md): v8's projects on day one (v9) | "
               f"{len(rows)} | **{sv['overall'][0]:.1f}%** ({sv['overall'][1]:.1f}%); queued {sv['mode queued'][0]:.1f}%, "
               f"interactive {sv['mode interactive'][0]:.1f}% | {len(lost)} of {pc} |")
    bad += front.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

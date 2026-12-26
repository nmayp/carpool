"""Recompute every number in this folder's README from the saved chats, check the frozen design's hashes, and pool the
lost-pass bound with the full run's distinct projects.

    python3 results/claude-code-concept/analyze.py

No network, no model calls, standard library only, a few seconds. chats.jsonl holds one line a chat (session ids
removed): its project, mode and arm, its hidden check, the tokens and list-price cost Claude Code reported for steps 1
and 2, and whether it, or its project's other chat, got an extra message before its grade. frozen/ holds the design
as frozen before any chat, with the plan, the builder, the helper's brief and its recorder; SHA256SUMS lists their
hashes. The full run's functions (../claude-code-full/analyze.py) build the pairs and the bootstrap, with its rule:
paired over projects, 10,000 draws, seed 7. Exits 1 if a hash or a token check fails, if a figure this script
recomputes is not on the page as printed, or if the page holds a figure it neither recomputes nor declares
(../pagecheck.py).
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
bound = lambda n: 100 * (1 - 0.05 ** (1 / n))  # noqa: E731  the upper bound on the lost-pass rate with none lost


def base(task):
    """A distinct project: an exercise is its own; the pilot's tasks are five on each of two codebases."""
    return task if task.startswith("ex-") else task.split("-")[0]


def main():
    bad = []
    sums = [line.split() for line in (HERE / "frozen" / "SHA256SUMS").read_text().splitlines() if line.strip()]
    for want, name in sums:
        p = HERE / "frozen" / name
        got = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "missing"
        bad += [] if got == want else [f"frozen/{name}: sha256 {got[:16]}, SHA256SUMS says {want[:16]}"]
    design = dict((n, h) for h, n in sums)["design-v8.md"]
    print(f"frozen files: {len(sums)} hashes checked; design sha256 {design[:16]}")

    plan = {r["chat"]: r for r in map(json.loads, open(HERE / "frozen" / "runplan-v8.jsonl"))}
    rows = [json.loads(line) for line in open(HERE / "chats.jsonl")]
    for r in rows:
        p = plan[r["chat"]]
        bad += [] if (r["task"], r["mode"], r["arm"]) == (p["task"], p["mode"], p["arm"]) else [f"chat {r['chat']}: not as planned"]
    by, pairs, graded, tok = full.build(rows)
    bad += [f"token check, chat {c}: {b}" for c, b in tok]
    print(f"{len(rows)} chats of {len(plan)} planned, {len(pairs)} pairs, {len(graded)} graded in both arms; "
          f"token checks {'all pass' if not tok else f'{len(tok)} fail'}")

    # this run
    c, a = sum(p[0]["cost"] for p in pairs), sum(p[1]["cost"] for p in pairs)
    pc, pa = sum(p[2] for p in graded), sum(p[3] for p in graded)
    lost = [p[4][2] for p in graded if p[2] and not p[3]]
    gained = [p[4][2] for p in graded if p[3] and not p[2]]
    g = full.groups(pairs)
    sv = {k: (100 * full.saving(v), 100 * full.low95(v, full.saving)) for k, v in g.items()}
    cp, cpl = full.per_pass(graded), full.low95(graded, full.per_pass)
    w = {h: full.saving(full.build(rows, {**full.PLAN_V3, "w1h": h})[1], "plan") for h in full.W1H_MEASURED}
    plan_q = (100 * w[full.W1H_MEASURED[0]], 100 * min(w.values()), 100 * max(w.values()))
    for k, (s, lo) in sv.items():
        print(f"{k} ({len(g[k])}): saving {s:.1f}%, lower bound {lo:.1f}%")
    print(f"cost per pass: {100 * cp:.1f}%, lower bound {100 * cpl:.1f}%" if cp is not None else "cost per pass: none")
    print(f"plan quota estimate: {plan_q[0]:.1f}% ({plan_q[1]:.1f}% to {plan_q[2]:.1f}%)")
    print(f"passes: control {pc}, all {pa} of {len(graded)}; lost {lost}, gained {gained}")

    # pooled with the full run: each distinct project once
    f_rows = [json.loads(line) for line in open(HERE.parent / "claude-code-full" / "chats.jsonl")]
    _, _, f_graded, _ = full.build(f_rows)
    f_lost = [p[4][2] for p in f_graded if p[2] and not p[3]]
    f_bases = {base(p[4][2]) for p in f_graded}
    f_fresh = {p[4][2] for p in f_graded if p[4][1] != "project"}
    mine = {p[4][2] for p in graded}
    overlap = mine & (f_bases | f_fresh)
    bad += [] if not overlap else [f"projects already in the full run: {sorted(overlap)}"]
    n_all, n_fresh = len(f_bases | mine), len(f_fresh | mine)
    b_all, b_fresh = bound(n_all), bound(n_fresh)
    met = not lost and not f_lost and b_all <= 2 and b_fresh <= 2
    print(f"pooled: {n_all} distinct projects, bound {b_all:.2f}%; {n_fresh} new to the arm choice, bound {b_fresh:.2f}%; "
          f"lost in the full run {len(f_lost)}; goal {'met' if met else 'not met'}")
    disturbed = sorted({r["task"] for r in rows if r["project_disturbed"] or r["extra_message"]})
    print(f"projects with an extra message before step 2 ended: {len(disturbed)}")
    clients = sorted({r["client"] for r in rows})
    print(f"client: Claude Code {', '.join(clients)}")
    bad += [] if len(clients) == 1 else [f"more than one client version: {clients}"]
    out = lambda rs: sum(s["out"] for r in rs for s in r["steps"].values()) / len(rs) / 1000  # noqa: E731
    o8, of = out(rows), out(f_rows)
    per = sorted(1 - p[1]["cost"] / p[0]["cost"] for p in pairs)
    print(f"output tokens a chat: {o8:.1f}k here, {of:.1f}k in the full run; pair savings {per[0]:.0%} to {per[-1]:.0%}")

    page = Page(HERE / "README.md")
    mark = {True: "pass", False: "FAIL", None: "not graded"}
    for n, p in enumerate(sorted(pairs, key=lambda p: (p[4][0] != "interactive", p[4][2])), 1):
        t = p[4][2]
        page.want(f"| {n} | {p[4][0]} | {t[3:]} | ${p[0]['cost']:.3f} | ${p[1]['cost']:.3f} | "
                  f"{1 - p[1]['cost'] / p[0]['cost']:.0%} | {mark[by[t]['control'][1]]} / {mark[by[t]['all'][1]]} |")
    page.want(f"| | | **total** | **${c:.2f}** | **${a:.2f}** | **{sv['overall'][0]:.1f}%** | |")
    page.want(f"| list price, steps 1-2, {len(pairs)} projects | ${c:.2f} | ${a:.2f} | **{sv['overall'][0]:.1f}%** | "
              f"{sv['overall'][1]:.1f}% |")
    for k in ("mode interactive", "mode queued"):
        page.want(f"| {k[5:]} ({len(g[k])}) | | | {sv[k][0]:.1f}% | {sv[k][1]:.1f}% |")
    if cp is not None:
        page.want(f"| cost per pass | | | {100 * cp:.1f}% | {100 * cpl:.1f}% |")
    page.want(f"| plan quota (estimated) | | | {plan_q[0]:.1f}% ({plan_q[1]:.1f}% to {plan_q[2]:.1f}%) | |")
    page.want(f"| hidden checks passed | {pc} / {len(graded)} | {pa} / {len(graded)} | {len(lost)} lost, {len(gained)} gained | |")
    page.want(f"over the {n_all} distinct projects of the two runs it is **{b_all:.2f}%**, and over the {n_fresh} new to "
              f"the arm\nchoice **{b_fresh:.2f}%**")
    page.want(f"sha256 begins `{design[:16]}`")
    page.want(f"Claude Code {clients[0]}")
    page.want(f"{len(disturbed)} projects had an extra message")
    page.want(f"every pair saved, from {per[0]:.0%} to {per[-1]:.0%}")
    page.want(f"{o8:.1f}k output tokens a chat against {of:.1f}k")
    page.want(f"| no lost baseline pass | **met**: {len(lost)} of {pc} |")
    page.want(f"| lower bound ≥ 15% on total spend | **met**: {sv['overall'][1]:.1f}% overall and in its one family; "
              f"queued {sv['mode queued'][1]:.1f}%, interactive {sv['mode interactive'][1]:.1f}% |")
    if cp is not None:
        page.want(f"| lower bound ≥ 15% on cost per pass | **met**: {100 * cpl:.1f}% |")
    page.want(f"| any-loss upper bound ≤ 2% | **{'met' if met else 'not met'}**, pooled with the full run as the design set: "
              f"{b_all:.2f}% over {n_all} distinct projects, {b_fresh:.2f}% over the {n_fresh} new to the arm choice |")
    page.want(f"${c + a:.2f} at list price for the measured steps")
    for t in ("2%", "15%", "Sonnet 5.6", "10,000 draws, seed 7", "65 minutes", "46.9%", "1.86 times input (0.57 to 2.29",
              "17 whose", "about $4 (at $0.35 a chat)", "147 distinct projects", "2.02%", "one-sided 95% lower bound", "clone depth 1",
              "Python 3.9 or later", "Python 3.10 or later", "replays the 12 chats", "The 6 interactive chats"):
        page.given(t)  # the goals, the model, the design's rule and pause, the full run's results, the bench's estimate
    page.unchecked("65.4 to 65.6 minutes", "the steps' times are not in the saved chats")
    bad += page.report()

    front = Page(HERE.parents[1] / "README.md", strict=False)
    front.want(f"| [New projects](results/claude-code-concept/README.md): {len(pairs)} exercises no earlier test used (v8) | "
               f"{len(rows)} | **{sv['overall'][0]:.1f}%** ({sv['overall'][1]:.1f}%); queued {sv['mode queued'][0]:.1f}%, "
               f"interactive {sv['mode interactive'][0]:.1f}% | {len(lost)} of {pc} |")
    front.want(f"Over the {n_all} distinct projects of the full run and v8, none lost, the lost-pass rate is at most "
               f"{b_all:.2f}% ({b_fresh:.2f}% over the {n_fresh} new to the arm choice), under the 2% goal.")
    bad += front.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

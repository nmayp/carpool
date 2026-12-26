"""Recompute every number in this folder's README from the saved chats, check the frozen designs' hashes and the
levers each chat recorded, and set v9 beside v8 and v10 beside v9 on the same projects.

    python3 results/claude-code-fresh/analyze.py

No network, no model calls, standard library only, a few seconds. chats.jsonl (v9) and chats-v10.jsonl (v10) hold one
line a chat (session ids removed): its project, mode and arm, its hidden check, the levers the plugin recorded for it,
the tokens and list-price cost Claude Code reported for steps 1 and 2, the pause before step 2 (interactive chats), and
whether it, or its project's other chat, got an extra message before its grade. frozen/ holds each design as frozen
before any of its chats, with the plan, its builder and the recorder; SHA256SUMS (v9) and SHA256SUMS-v10 list their
hashes. The full run's functions (../claude-code-full/analyze.py) build the pairs and the bootstrap, with its rule:
paired over projects, 10,000 draws, seed 7. Exits 1 if a hash, a token check or the levers check fails, if a figure
this script recomputes is not on the page as printed, or if the page holds a figure it neither recomputes nor declares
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
# each design's delivery check: the levers a fresh chat records from its start, and none for control
TESTS = {"v9": ("chats.jsonl", "runplan-v9.jsonl", ["trim", "startup-audit", "clear-cold"]),
         "v10": ("chats-v10.jsonl", "runplan-v10.jsonl", ["trim", "startup-audit", "startup-text", "clear-cold"])}


def costs(rows):
    """Total list price by kind of token, in dollars: what the cache writes, reads and output each cost."""
    out = {k: 0.0 for k in full.RATE}
    for r in rows:
        for d in r["steps"].values():
            for k in full.RATE:
                out[k] += d.get(k, 0) * full.RATE[k] / 1e6
    return out


def hashes(bad):
    """Check every frozen file against its SHA256SUMS list; return name -> hash."""
    out = {}
    for sums in ("SHA256SUMS", "SHA256SUMS-v10"):
        lines = [line.split() for line in (HERE / "frozen" / sums).read_text().splitlines() if line.strip()]
        for want, name in lines:
            p = HERE / "frozen" / name
            got = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "missing"
            bad += [] if got == want else [f"frozen/{name}: sha256 {got[:16]}, {sums} says {want[:16]}"]
            out[name] = want
    print(f"frozen files: {len(out)} hashes checked; design sha256 v9 {out['design-v9.md'][:16]}, "
          f"v10 {out['design-v10.md'][:16]}")
    return out


def run(tag, bad):
    """One test's figures, from its chats and its frozen plan."""
    chats, planfile, expect = TESTS[tag]
    plan = {r["chat"]: r for r in map(json.loads, open(HERE / "frozen" / planfile))}
    rows = [json.loads(line) for line in open(HERE / chats)]
    for r in rows:
        p = plan[r["chat"]]
        ok = (r["task"], r["mode"], r["arm"]) == (p["task"], p["mode"], p["arm"])
        bad += [] if ok else [f"{tag} chat {r['chat']}: not as planned"]
    want = {"fresh": expect, "control": []}
    off = [r["chat"] for r in rows if sorted(r["levers"] or []) != sorted(want[r["arm"]])
           or (r["arm"] == "fresh" and r["levers_from_start"] is not True)]
    bad += [f"{tag} chats off design: {off}"] if off else []
    as_all = [{**r, "arm": "all" if r["arm"] == "fresh" else r["arm"]} for r in rows]  # the full run's arm names
    by, pairs, graded, tok = full.build(as_all)
    bad += [f"{tag} token check, chat {c}: {b}" for c, b in tok]
    f = {"rows": rows, "plan": plan, "off": off, "by": by, "pairs": pairs, "graded": graded, "tok": tok}
    f["c"], f["a"] = sum(p[0]["cost"] for p in pairs), sum(p[1]["cost"] for p in pairs)
    f["pc"], f["pa"] = sum(p[2] for p in graded), sum(p[3] for p in graded)
    f["lost"] = [p[4][2] for p in graded if p[2] and not p[3]]
    f["gained"] = [p[4][2] for p in graded if p[3] and not p[2]]
    g = full.groups(pairs)
    f["g"] = g
    f["sv"] = {k: (100 * full.saving(v), 100 * full.low95(v, full.saving)) for k, v in g.items()}
    f["cp"], f["cpl"] = full.per_pass(graded), full.low95(graded, full.per_pass)
    w = {h: full.saving(full.build(as_all, {**full.PLAN_V3, "w1h": h})[1], "plan") for h in full.W1H_MEASURED}
    f["plan_q"] = (100 * w[full.W1H_MEASURED[0]], 100 * min(w.values()), 100 * max(w.values()))
    f["lost_bound"] = 100 * (1 - 0.05 ** (1 / len(graded)))
    cc = costs([r for r in rows if r["arm"] == "control"])
    cf = costs([r for r in rows if r["arm"] == "fresh"])
    f["share"] = {k: 100 * cc[k] / f["c"] for k in ("w1h", "read", "out")}
    f["cut"] = {k: 100 * (cc[k] - cf[k]) / f["c"] for k in ("w1h", "read", "out")}
    f["disturbed"] = sorted({r["task"] for r in rows if r["project_disturbed"] or r["extra_message"]})
    f["pauses"] = sorted(r["pause_min"] for r in rows if r["mode"] == "interactive")
    f["clients"] = sorted({r["client"] for r in rows})
    bad += [] if len(f["clients"]) == 1 else [f"{tag}: more than one client version: {f['clients']}"]
    f["per"] = sorted(1 - p[1]["cost"] / p[0]["cost"] for p in pairs)
    f["cost_met"] = f["sv"]["overall"][1] >= 15 and f["cpl"] is not None and 100 * f["cpl"] >= 15

    print(f"\n{tag}: levers as designed in {len(rows) - len(off)} of {len(rows)} chats" + (f"; off design: {off}" if off else ""))
    print(f"{tag}: {len(rows)} chats of {len(plan)} planned, {len(pairs)} pairs, {len(graded)} graded in both arms; "
          f"token checks {'all pass' if not tok else f'{len(tok)} fail'}")
    for k, (s, lo) in f["sv"].items():
        print(f"{tag}: {k} ({len(g[k])}): saving {s:.1f}%, lower bound {lo:.1f}%")
    print(f"{tag}: cost per pass: {100 * f['cp']:.1f}%, lower bound {100 * f['cpl']:.1f}%" if f["cp"] is not None
          else f"{tag}: cost per pass: none")
    print(f"{tag}: plan quota estimate: {f['plan_q'][0]:.1f}% ({f['plan_q'][1]:.1f}% to {f['plan_q'][2]:.1f}%)")
    print(f"{tag}: passes: control {f['pc']}, fresh {f['pa']} of {len(graded)}; lost {f['lost']}, gained {f['gained']}")
    print(f"{tag}: cost goal (both lower bounds at least 15%): {'met' if f['cost_met'] else 'not met'}")
    print(f"{tag}: lost-pass upper bound over {len(graded)} projects: {f['lost_bound']:.1f}%")
    print(f"{tag}: control cost: " + ", ".join(f"{k} {f['share'][k]:.0f}%" for k in f["share"])
          + "; saving by kind: " + ", ".join(f"{k} {f['cut'][k]:.1f} points" for k in f["cut"]))
    print(f"{tag}: projects with an extra message before step 2 ended: {len(f['disturbed'])}")
    print(f"{tag}: interactive pauses: {f['pauses'][0]} to {f['pauses'][-1]} minutes" if f["pauses"] else f"{tag}: no interactive chats")
    print(f"{tag}: client: Claude Code {', '.join(f['clients'])}; pair savings {f['per'][0]:.0%} to {f['per'][-1]:.0%}")
    return f


def want_test(page, f, design, ref, ref_by):
    """The figures one test's section prints, ref being the earlier test whose per-project saving sits beside it."""
    mark = {True: "pass", False: "FAIL", None: "not graded"}
    sv, g, cp, cpl, pq = f["sv"], f["g"], f["cp"], f["cpl"], f["plan_q"]
    refcost = {t: (v["control"][0]["cost"], v["all"][0]["cost"]) for t, v in ref_by.items()}
    for n, p in enumerate(sorted(f["pairs"], key=lambda p: (p[4][0] != "interactive", p[4][2])), 1):
        t = p[4][2]
        page.want(f"| {n} | {p[4][0]} | {t[3:]} | ${p[0]['cost']:.3f} | ${p[1]['cost']:.3f} | "
                  f"{1 - p[1]['cost'] / p[0]['cost']:.0%} | {1 - refcost[t][1] / refcost[t][0]:.0%} | "
                  f"{mark[f['by'][t]['control'][1]]} / {mark[f['by'][t]['all'][1]]} |")
    page.want(f"| | | **total** | **${f['c']:.2f}** | **${f['a']:.2f}** | **{sv['overall'][0]:.1f}%** | "
              f"{ref:.1f}% | |")
    page.want(f"| list price, steps 1-2, {len(f['pairs'])} projects | ${f['c']:.2f} | ${f['a']:.2f} | "
              f"**{sv['overall'][0]:.1f}%** | {sv['overall'][1]:.1f}% |")
    for k in ("mode interactive", "mode queued"):
        page.want(f"| {k[5:]} ({len(g[k])}) | | | {sv[k][0]:.1f}% | {sv[k][1]:.1f}% |")
    if cp is not None:
        page.want(f"| cost per pass | | | {100 * cp:.1f}% | {100 * cpl:.1f}% |")
    page.want(f"| plan quota (estimated) | | | {pq[0]:.1f}% ({pq[1]:.1f}% to {pq[2]:.1f}%) | |")
    page.want(f"| hidden checks passed | {f['pc']} / {len(f['graded'])} | {f['pa']} / {len(f['graded'])} | "
              f"{len(f['lost'])} lost, {len(f['gained'])} gained | |")
    page.want(f"sha256 begins `{design[:16]}`")
    page.want(f"Claude Code {f['clients'][0]}")
    page.want(f"{len(f['rows']) - len(f['off'])} of {len(f['rows'])} chats")
    page.want(f"{len(f['disturbed'])} projects had an extra message")
    page.want(f"from {f['per'][0]:.0%} to {f['per'][-1]:.0%}")
    page.want(f"{f['pauses'][0]} to {f['pauses'][-1]} minutes")
    page.want(f"cache writes are {f['share']['w1h']:.0f}% of the control arm's cost, cache reads "
              f"{f['share']['read']:.0f}% and output {f['share']['out']:.0f}%")
    page.want(f"writes {f['cut']['w1h']:.1f} points, reads {f['cut']['read']:.1f} and output {f['cut']['out']:.1f}")
    page.want(f"| lower bound ≥ 15% on total spend | **{'met' if sv['overall'][1] >= 15 else 'not met'}**: "
              f"{sv['overall'][1]:.1f}% |")
    if cp is not None:
        page.want(f"| lower bound ≥ 15% on cost per pass | **{'met' if 100 * cpl >= 15 else 'not met'}**: "
                  f"{100 * cpl:.1f}% |")
    page.want(f"| no lost baseline pass | **{'met' if not f['lost'] else 'not met'}**: {len(f['lost'])} of {f['pc']} |")
    page.want(f"{f['lost_bound']:.1f}%")
    page.want(f"${f['c'] + f['a']:.2f} at list price for the measured steps")


def main():
    bad = []
    sums = hashes(bad)
    v9, v10 = run("v9", bad), run("v10", bad)

    # v8 on v9's projects: its control arm (the same client, the same steps) and its policy arm (a usage profile)
    v8 = [json.loads(line) for line in open(HERE.parent / "claude-code-concept" / "chats.jsonl")]
    mine = {p[4][2] for p in v9["pairs"]}
    b8, p8, _, _ = full.build([r for r in v8 if r["task"] in mine])
    c8 = sum(p[0]["cost"] for p in p8)
    drift9 = 100 * (v9["c"] / c8 - 1)
    s8 = 100 * full.saving(p8)
    drift10 = 100 * (v10["c"] / v9["c"] - 1)
    print(f"\nv8 on v9's projects: control ${c8:.2f} (v9's control {drift9:+.1f}%), all levers with a profile {s8:.1f}%")
    print(f"v10's control arm against v9's on the same projects: {drift10:+.1f}%")

    if "--no-page" in sys.argv:
        sys.exit(1 if bad else 0)
    page = Page(HERE / "README.md")
    want_test(page, v9, sums["design-v9.md"], s8, b8)
    want_test(page, v10, sums["design-v10.md"], v9["sv"]["overall"][0], v9["by"])
    page.want(f"v9's control arm cost {drift9:+.1f}% against v8's")
    page.want(f"v10's control arm cost {drift10:+.1f}% against v9's")
    for t in ("2%", "15%", "Sonnet 5.6", "10,000 draws, seed 7", "65 minutes", "one-sided 95% lower bound",
              "clone depth 1", "60 characters", "60,000 tokens", "the last 3", "4 rarely used tools", "150",
              "1.86 times input (0.57 to 2.29", "Python 3.9 or later"):
        page.given(t)  # the goals, the model, the designs' rule and pause, the levers' settings
    bad += page.report()

    front = Page(HERE.parents[1] / "README.md", strict=False)
    for tag, f, what in (("v9", v9, "v8's projects on day one (v9)"),
                         ("v10", v10, "v8's projects on day one, start-up text cut on (v10)")):
        sv = f["sv"]
        front.want(f"| [Fresh chat, no history](results/claude-code-fresh/README.md): {what} | {len(f['rows'])} | "
                   f"**{sv['overall'][0]:.1f}%** ({sv['overall'][1]:.1f}%); queued {sv['mode queued'][0]:.1f}%, "
                   f"interactive {sv['mode interactive'][0]:.1f}% | {len(f['lost'])} of {f['pc']} |")
    front.want(f"v9's day-one chats saved {v9['sv']['overall'][0]:.1f}%")
    front.want(f"v10's saved {v10['sv']['overall'][0]:.1f}% (lower bound {v10['sv']['overall'][1]:.1f}%)")
    front.want(f"- **{v10['sv']['overall'][0]:.1f}% lower cost** on a new user's first chats ({len(v10['rows'])} chats, "
               f"{v10['sv']['overall'][1]:.1f}% lower bound), with {len(v10['lost'])} of {len(v10['graded'])} lost.")
    bad += front.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

"""Recompute this folder's published keep-warm figures with the frozen analyzer, and check the frozen files' hashes.

    python3 results/keep-warm/analyze.py

No network, no model calls, standard library only, a few seconds. frozen/ holds four of the six files hashed before
the first chat (frozen/SHA256SUMS lists all six): the design, the plan, the plan's build script and the analyzer.
The other two, the helpers' brief and the recorder, name private paths and an environment, so only their hashes are
published. results-v7.jsonl holds the 20 chats as recorded, session ids removed. The frozen analyzer runs unchanged
on it; its output and every figure on this folder's README are then compared. Exits 1 on any difference.
"""
import hashlib
import json
import re
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from pagecheck import Page  # noqa: E402
PUBLISHED = {  # README: family -> (pairs, lean $, warm $, saving %, lower bound %, refreshes $, passes lean, warm)
    "lean-long": (5, 2.21, 2.62, -18.8, -28.6, 0.083, 25, 25),
    "lean-short": (5, 1.57, 1.81, -15.7, -30.2, 0.067, 5, 5),
    "overall": (10, 3.78, 4.44, -17.5, -25.7, 0.149, 30, 30),
}


def main():
    bad = []
    sums = [line.split() for line in (HERE / "frozen" / "SHA256SUMS").read_text().splitlines() if line.strip()]
    for want, name in sums:
        f = HERE / "frozen" / name
        if not f.exists():  # only the two files with private paths are left out; any other must be here
            print(f"{name}: withheld (private paths), hash {want[:16]}")
            bad += [] if name in ("helper-v7.md", "rec_v7.py") else [f"{name} is missing"]
            continue
        got = hashlib.sha256(f.read_bytes()).hexdigest()
        print(f"{name}: {'ok' if got == want else 'MISMATCH'}")
        bad += [] if got == want else [f"hash of {name}"]

    # the frozen analyzer reads results-v7.jsonl beside its own file: run it as if it sat in this folder
    code = (HERE / "frozen" / "analyze_v7.py").read_text()
    buf, run = StringIO(), {"__file__": str(HERE / "analyze_v7.py"), "__name__": "__main__"}
    with redirect_stdout(buf):
        exec(compile(code, str(HERE / "frozen" / "analyze_v7.py"), "exec"), run)
    out = json.loads(buf.getvalue())
    # the analyzer rounds refreshes to 4 places; the README gives 3, so take them unrounded from its own functions
    full, refresh_cost = run["full"], run["refresh_cost"]
    exact = {fam: sum(refresh_cost(full[k]["all"]) for k in full if fam in ("overall", full[k]["base"]["family"]))
             for fam in PUBLISHED}
    print(f"{out['rows']} chats, {out['pairs']} pairs; token check failed for {out['token_check_failed'] or 'none'}; "
          f"pause not held for {out['hold_failed'] or 'none'}")
    bad += [f"token check {out['token_check_failed']}"] if out["token_check_failed"] else []

    saved = json.loads((HERE / "v7-pairs.json").read_text())
    for fam, pub in PUBLISHED.items():
        v = out["overall"] if fam == "overall" else out["families"][fam]
        got = (v["pairs"], v["base_usd"], v["all_usd"], round(100 * v["saving"], 1), round(100 * v["low95"], 1),
               round(exact[fam], 3), v["passes_base"], v["passes_all"])
        same = got == pub and (v["cpp"], v["cpp_low95"]) == (v["saving"], v["low95"]) and not v["lost"]
        # v7-pairs.json was written from the same analyzer: its result must match too
        old = saved["result"][fam]
        same = same and all(old[k] == (len(v[k]) if isinstance(v[k], list) else v[k]) for k in old)
        bad += [] if same else [f"{fam}: {got}, published {pub}"]
        print(f"{fam}: {got[0]} pairs, ${got[1]:.2f} -> ${got[2]:.2f}, saving {got[3]}% (lower bound {got[4]}%), "
              f"refreshes ${got[5]:.3f}, passes {got[6]} / {got[7]}" + ("" if same else "  MISMATCH"))
    n = out["exercise_pairs"]
    pooled = 1 - 0.05 ** (1 / (n + 155 + 110 + 60))
    checks = [("exercise pairs", n, 30), ("lost-pass bound alone, %", round(100 * out["lost_bound_alone"], 1), 9.5),
              ("frozen analyzer's pooled bound (v4 to v6 counted as 320), %", round(100 * out["lost_bound_pooled_v4_v6"], 2), 0.85),
              ("pooled bound with v4 to v6's real 325, %", round(100 * pooled, 2), 0.84),
              ("frozen rule met", out["meets_rule"], False)]
    for what, val, pub in checks:
        bad += [] if val == pub else [f"{what}: {val}, published {pub}"]
        print(f"{what}: {val}" + ("" if val == pub else f"  MISMATCH, published {pub}"))

    # the estimates in "Why it lost", by the formula they were made with: the pause bridged by 6 refreshes and no
    # rewrite after it, then a chat left open paying 12 more refreshes of 1.3 times the context
    rows = [json.loads(line) for line in open(HERE / "results-v7.jsonl")]
    pairs = {}
    for r in rows:
        pairs.setdefault(r["pair"], {})[r["arm"]] = r
    usd = lambda r: sum(v["cost"] for v in r["steps"].values())
    tb = tw = tcf = tab = 0.0
    made_all, each, tops = [], [], []
    for k, v in sorted(pairs.items()):
        w = v["warm"]
        logs = [json.loads(x) for x in w["log"] if '"read"' in x and json.loads(x)["at"] < w["t_grade"]]
        costs = [x["in"] * 2e-6 + x["read"] * 0.1e-6 + x["write"] * 2.5e-6 + x["out"] * 10e-6 for x in logs]
        top = max(x["read"] for x in logs)
        made = sum(1 for x in logs if x["read"] >= top * 0.99)
        cw = usd(w) + sum(costs)
        cf = cw - top * 2.4e-6 + (6 - made) * top * 0.1e-6
        tb, tw, tcf, tab = tb + usd(v["lean"]), tw + cw, tcf + cf, tab + cf + 12 * 1.3 * top * 0.1e-6
        made_all.append((made, len(logs)))
        tops.append(top)
        each += costs
    (lo_p, hi_p), (lo_a, hi_a) = [(min(x[i] for x in made_all), max(x[i] for x in made_all)) for i in (0, 1)]
    print(f"estimates: bridged ${tcf:.2f} ({100 * (1 - tcf / tb):.1f}% saving), then left open ${tab:.2f} "
          f"({100 * (tab / tb - 1):.1f}% dearer); refreshes per warm chat {lo_p} to {hi_p} in the pause, {lo_a} to {hi_a} in all, "
          f"each ${min(each):.3f} to ${max(each):.3f}")

    # every figure as the page prints it
    pct = lambda x: f"{100 * x:.1f}%"
    k_ = lambda x: f"{round(x / 1000):.0f}k"
    page = Page(HERE / "README.md")
    o = out["overall"]
    for fam in PUBLISHED:
        v = o if fam == "overall" else out["families"][fam]
        b = "**" if fam == "overall" else ""
        page.want(f"| {fam} | {v['pairs']} | ${v['base_usd']:.2f} | ${v['all_usd']:.2f} | {b}{pct(v['saving'])}{b} | {b}{pct(v['low95'])}{b} | "
                  f"${exact[fam]:.3f} | {v['passes_base']} / {v['passes_all']} |")
    page.want(f"**{pct(-o['saving'])} dearer**")
    page.want(f"Its lower bound was\n{pct(o['low95'])}")
    # how much of the gap the refreshes were, and what the warm arm's steps cost and wrote without them
    steps_usd = {a: sum(v["cost"] for r in rows if r["arm"] == a for v in r["steps"].values()) for a in ("lean", "warm")}
    writes = {a: sum(v.get("w5m", 0) + v.get("w1h", 0) for r in rows if r["arm"] == a for v in r["steps"].values()) for a in steps_usd}
    page.want(f"The refreshes cost ${exact['overall']:.2f} of the ${o['all_usd'] - o['base_usd']:.2f} gap; without them the warm arm was still\n"
              f"{100 * (steps_usd['warm'] / steps_usd['lean'] - 1):.1f}% dearer")
    page.want(f"({k_(writes['warm'])} cache-write tokens against {k_(writes['lean'])})")
    page.want(f"{o['passes_base']} of {n} passed in both arms")
    page.want(f"at most {100 * out['lost_bound_alone']:.1f}% from this test alone ({n} exercise pairs), or {100 * pooled:.2f}% "
              f"pooled with v4 to v6 ({n + 325})")
    page.want(f"and printed {100 * out['lost_bound_pooled_v4_v6']:.2f}%.")
    # v4 to v7 ran the same exercises again: the distinct projects are the full run's (its pilot tasks on two codebases)
    seen = {json.loads(x)["task"] for x in open(HERE.parent / "claude-code-full" / "chats.jsonl")}
    seen |= {c["task"] for t in ("v5", "v6") for x in open(HERE.parent / "claude-code-universal" / f"chats-{t}.jsonl")
             for c in json.loads(x)["checks"]}
    seen |= {t for r in rows for t in r["tasks"]}
    bases = {t if t.startswith("ex-") else t.split("-")[0] for t in seen}
    page.want(f"over the {len(bases)} distinct projects of all four tests the\nbound is {100 * (1 - 0.05 ** (1 / len(bases))):.2f}%, above the 2% goal (")
    frozen_n = int(re.search(r"0\.05 \*\* \(1 / \(n \+ (\d+)\)\)", (HERE / "frozen" / "analyze_v7.py").read_text()).group(1))
    page.want(f"frozen analyzer counted v4 to v6 as {frozen_n},")
    page.want(f"where bridging the pause took about {int(30 // 4.5)}.")  # a 30-minute pause, a refresh every 4.5 minutes
    page.want(f"after {lo_p} to {hi_p} refreshes in the pause ({lo_a} to {hi_a} in all)")
    page.want(f"for about {2 * lo_a} to {2 * hi_a} refreshes in all")  # the same budget at half the price a refresh
    page.want(f"the warm arm would have cost ${tcf:.2f}, an {100 * (1 - tcf / tb):.1f}% saving.")
    page.want(f"to about ${tab:.2f}, {100 * (tab / tb - 1):.1f}% dearer.")
    page.want(f"${tb + tw:.2f} at list price for the measured steps and refreshes")
    page.want(f"the published run came to ${tb + tw:.2f} at list price, refreshes included")
    # where holding the 5-minute cache stops being the cheaper one: Sonnet 5.6 list price per million tokens
    w5, w1, rd = 2.50, 4.00, 0.10
    k = round((w1 - w5) / rd)
    page.want(f"comes back within about {round(4.5 * k + 5, -1):.0f}\nminutes ({k} refreshes)")
    page.want(f"Each one cost about ${min(each):.3f} to ${max(each):.3f} at list price.")
    for t in ("the rule needed +15%", "saved only 1 to 4% in such pauses",  # the rule; v5's result (claude-code-universal)
              "(it said 55 exercise pairs for its 60)", "so 0.75 of them paid", "95% lower bound", "Sonnet 5.6",
              "costs $2.50 to write, then $0.10 a refresh every 4.5\nminutes", "costs $4.00 to write", "at 0.1 of input",
              "where at list price it is 0.05", "(0.05 of input a token at list price)", "(1.25)",
              "Python 3.9", "Python 3.10", "about $7 (at $0.35 a chat)", "$0.150 for the refreshes, rounded twice from $0.1495, and $8.22 for the total",
              "A call that ends within 4.5 minutes", "read at 0.1 of input, where Sonnet 5.6's list price is 0.05"):  # an earlier page's errors; the timer's design
        page.given(t)
    page.unchecked("refreshes ran at 4.5, 9 and 13.5 minutes, each\n  read 52,025 tokens", "the probe's log is not published")
    page.unchecked("refresh (4.5 minutes later)", "the first cloud check's log is not published")
    # the page's counts
    idx = sorted({int(r["pair"].rsplit("-", 1)[1]) for r in rows})
    page.want(f"(v7,\n{o['pairs']} lean pairs)")
    page.want(f"pairs {idx[0]} to {idx[-1]} of v6's lean-long and lean-short families")
    page.want(f"paid for {lo_a} or {hi_a} reads\n  of a {round(min(tops), -4):,.0f} to {round(max(tops), -4):,.0f}-token chat")
    page.want(f"12 refreshes over about {12 * 4.5 + 5:.0f} minutes")  # 12 refreshes 4.5 minutes apart, the last good 5 more
    page.want(f"(the {len(rows)} chats as recorded")
    page.want(f"so there are {n}.")
    for t in ("a pause of 5 to 60 minutes", "one fork 30 seconds before the cache expires", "keeps it 5 minutes\nmore",
              "at most 12 refreshes a pause", "With 6 refreshes", "pay 12 more refreshes", "about 40 minutes",
              "at most 12 refreshes a call", "The design said 50 exercise pairs"):
        page.given(t)  # the lever's timer and cap, the estimate's inputs, an earlier page's figure, the design
    cloud = "seen in the first cloud check, whose log is not published"
    for t in ("go about 5 minutes after a turn", "let go about 5 minutes after a turn", "context 54,457 tokens",
              "read 54,635 from the cache, wrote 0", "context 71,531 tokens", "refresh: read 71,531, wrote 0",
              "its first request read 71,531 from the cache"):
        page.unchecked(t, cloud)
    page.unchecked("only 20,000 to 30,000 tokens", "the saved chats do not split a chat's own writes from those it read")
    page.unchecked("started 44 minutes later", "the chats' start times are not in the saved chats")
    page.unchecked("a message 7.5 minutes after the turn", "the first cloud check's log is not published")
    page.unchecked("The probe cost $0.17, the first checks $0.55", "their logs are not published")
    page.want("sha256 begins `" + next(w for w, n in (x.split() for x in (HERE / "frozen" / "SHA256SUMS").read_text().splitlines() if x.strip()) if n == "design-v7.md")[:16] + "`")
    bad += page.report()
    # the plugin's guide and the Claude Code results page repeat the result
    guide = Page(HERE.parents[1] / "docs" / "guides" / "connections.md", strict=False)
    guide.want(f"tested with a 30-minute pause and cost {pct(-o['saving'])} more")
    bad += guide.report()
    front = Page(HERE.parents[1] / "docs" / "CLAUDE-CODE-RESULTS.md", strict=False)
    front.want(f"{o['pairs']} lean pairs with a 30-minute pause came out {pct(-o['saving'])} dearer (lower bound "
               f"{100 * o['low95']:.1f}%), with {len(o['lost'])} of {n} exercises lost")
    front.want(f"The refreshes were ${exact['overall']:.2f} of the ${o['all_usd'] - o['base_usd']:.2f} gap")
    bad += front.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

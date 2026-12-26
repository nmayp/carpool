"""Recompute every number in this folder's README from the saved chats, and check the two frozen designs' hashes.

    python3 results/claude-code-universal/analyze.py

No network, no model calls, standard library only, a few seconds. chats-v5.jsonl and chats-v6.jsonl hold one line a
chat (session ids removed): its pair, family, mode and arm, the hidden check of each exercise, and the tokens and
list-price cost Claude Code reported for steps 1 and 2. frozen/ holds each design as it was frozen, byte for byte:
its hash is the sha256 of design, plan and build script, in that order. The rule (frozen in both designs): per family,
a paired bootstrap over pairs, 10,000 draws, seed 7; the one-sided 95% lower bound of the saving on total spend and on
cost per pass must be at least 15%, with no baseline pass lost. Exits 1 if a hash, a token check or a published
figure does not match.
"""
import hashlib
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from pagecheck import Page  # noqa: E402
RATE = {"in": 2e-6, "read": 0.10e-6, "w1h": 4e-6, "w5m": 2.5e-6, "out": 10e-6}  # Sonnet 5.6 list, per token
FROZEN = {"v5": ("021cf9adac8d169c", ["design-univ.md", "runplan-univ.jsonl", "build_univ.py"]),
          "v6": ("4945535b0570ecd1", ["design-v6.md", "runplan-v6.jsonl", "build_v6.py"])}
# (test, family or "family mode") -> (saving, lower bound) as the README publishes them, in percent
PUBLISHED = {
    ("v5", "long"): (35.6, 31.4), ("v5", "lean-long"): (1.4, -5.5), ("v5", "lean-short"): (4.4, 2.5),
    ("v6", "lean-long"): (23.2, 16.4), ("v6", "lean-short"): (25.3, 22.4),
    ("v5", "long queued"): (32.5, 25.1), ("v5", "long interactive"): (38.3, 35.7),
    ("v6", "lean-long queued"): (30.4, 21.3), ("v6", "lean-long interactive"): (15.5, 8.2),
    ("v6", "lean-short queued"): (22.1, 18.7), ("v6", "lean-short interactive"): (28.6, 27.0),
    ("shipped", "all"): (29.6, 25.9), ("shipped", "queued"): (29.8, 25.0), ("shipped", "interactive"): (29.5, 23.1),
}


def rows(test):
    return [json.loads(line) for line in open(HERE / f"chats-{test}.jsonl")]


def cost(r):
    return sum(v["cost"] for v in r["steps"].values())


def tokens_match(r):
    tok = sum(sum(v[k] * RATE[k] for k in RATE) for v in r["steps"].values())
    return abs(tok - cost(r)) <= 0.01 * cost(r) + 1e-6


def passes(r):
    return {c["task"]: c["pass"] for c in r["checks"]}


def paired(rs):
    pairs = defaultdict(dict)
    for r in rs:
        pairs[(r["family"], r["pair"])]["base" if r["arm"] == r["base"] else "carpool"] = r
    return {k: v for k, v in pairs.items() if len(v) == 2}


def stats(pairs, keys, draws=10_000, seed=7):
    def agg(ks):
        cb = sum(cost(pairs[k]["base"]) for k in ks)
        ca = sum(cost(pairs[k]["carpool"]) for k in ks)
        pb = sum(sum(passes(pairs[k]["base"]).values()) for k in ks)
        pa = sum(sum(passes(pairs[k]["carpool"]).values()) for k in ks)
        return 1 - ca / cb, (1 - (ca / pa) / (cb / pb)) if pa and pb else float("nan"), cb, ca, pb, pa
    s, cpp, cb, ca, pb, pa = agg(keys)
    rng = random.Random(seed)
    boot = [agg([rng.choice(keys) for _ in keys]) for _ in range(draws)]
    low = sorted(b[0] for b in boot)[int(0.05 * draws)]
    cpp_low = sorted(b[1] for b in boot)[int(0.05 * draws)]
    lost = [(k[1], t) for k in keys for t, ok in passes(pairs[k]["base"]).items()
            if ok and not passes(pairs[k]["carpool"])[t]]
    return {"pairs": len(keys), "saving": s, "low": low, "cpp": cpp, "cpp_low": cpp_low, "base": cb, "carpool": ca,
            "passed": (pb, pa), "lost": lost}


def main():
    bad = []
    for test, (want, files) in FROZEN.items():
        got = hashlib.sha256(b"".join((HERE / "frozen" / test / f).read_bytes() for f in files)).hexdigest()[:16]
        print(f"{test} design hash {got} {'ok' if got == want else 'MISMATCH, published ' + want}")
        bad += [] if got == want else [f"{test} hash"]
    found = {}
    for test in ("v5", "v6"):
        rs = rows(test)
        off = [r["chat"] for r in rs if not tokens_match(r)]
        print(f"{test}: {len(rs)} chats; tokens at list rates give the reported cost in every row: {not off}")
        bad += [f"{test} token check {off}"] if off else []
        pairs = paired(rs)
        for fam in ("long", "lean-long", "lean-short"):
            ks = sorted(k for k in pairs if k[0] == fam)
            if not ks:
                continue
            found[(test, fam)] = stats(pairs, ks)
            for m in ("queued", "interactive"):
                km = [k for k in ks if pairs[k]["base"]["mode"] == m]
                found[(test, f"{fam} {m}")] = stats(pairs, km)
        n = sum(len(pairs[k]["base"]["tasks"]) for k in pairs)
        found[(test, "exercise pairs")] = n
    # as Carpool ships: long from v5 (1-hour writes), both lean families from v6 (5-minute writes)
    shipped = {**{k: v for k, v in paired(rows("v5")).items() if k[0] == "long"},
               **{k: v for k, v in paired(rows("v6")).items() if k[0] != "long"}}
    ks = sorted(shipped)
    found[("shipped", "all")] = stats(shipped, ks)
    for m in ("queued", "interactive"):
        found[("shipped", m)] = stats(shipped, [k for k in ks if shipped[k]["base"]["mode"] == m])

    print("\n| test | family | pairs | base -> Carpool (list price) | saving | lower bound | cost per pass, lower bound | passed base / Carpool | lost |")
    print("|---|---|---|---|---|---|---|---|---|")
    for key, (pub_s, pub_low) in PUBLISHED.items():
        f = found[key]
        s, low = round(100 * f["saving"], 1), round(100 * f["low"], 1)
        ok = (s, low) == (pub_s, pub_low)
        bad += [] if ok else [f"{key}: {s}/{low}, published {pub_s}/{pub_low}"]
        print(f"| {key[0]} | {key[1]} | {f['pairs']} | ${f['base']:.2f} -> ${f['carpool']:.2f} | {s}% | {low}% | "
              f"{100 * f['cpp_low']:.1f}% | {f['passed'][0]} / {f['passed'][1]} | {len(f['lost'])} |"
              + ("" if ok else f" MISMATCH, published {pub_s}% / {pub_low}%"))
    n5, n6 = found[("v5", "exercise pairs")], found[("v6", "exercise pairs")]
    fams = [("v5", "long"), ("v5", "lean-long"), ("v5", "lean-short"), ("v6", "lean-long"), ("v6", "lean-short")]
    lost = sum(len(found[k]["lost"]) for k in fams)
    bound = {label: round(100 * (1 - 0.05 ** (1 / n)), 2) for label, n in
             (("v5 alone", n5), ("v6 alone", n6), ("pooled with the full run's 155", n5 + n6 + 155))}
    # every other figure on the page that comes from the chats: (what, computed, as published)
    money = {f"{t} {fam} list price, base -> Carpool": (round(found[(t, fam)]["base"], 2), round(found[(t, fam)]["carpool"], 2))
             for t, fam in fams + [("shipped", "all")]}
    checks = [(k, v, pub) for (k, v), pub in zip(money.items(), [(6.15, 3.96), (4.02, 3.97), (2.47, 2.36), (4.05, 3.11),
                                                                  (2.41, 1.80), (12.62, 8.88)])]
    checks += [(f"{t} {fam} exercises passed, base / Carpool", found[(t, fam)]["passed"], pub)
               for (t, fam), pub in zip(fams, [(50, 50), (50, 50), (10, 10), (49, 49), (10, 10)])]
    checks += [("pairs, queued / interactive, as shipped", (found[("shipped", "queued")]["pairs"],
                                                            found[("shipped", "interactive")]["pairs"]), (18, 12)),
               ("lost baseline passes", lost, 0), ("exercise pairs, v5 / v6", (n5, n6), (110, 60)),
               ("lost-pass bound, v5 alone", bound["v5 alone"], 2.69), ("lost-pass bound, v6 alone", bound["v6 alone"], 4.87),
               ("lost-pass bound, pooled over 325", bound["pooled with the full run's 155"], 0.92),
               ("list price of the measured steps, v5", round(sum(cost(r) for r in rows("v5")), 2), 22.93),
               ("list price of the measured steps, v6", round(sum(cost(r) for r in rows("v6")), 2), 11.38),
               ("cost per pass has the same lower bound as total spend in every family",
                all(round(found[k]["cpp_low"], 6) == round(found[k]["low"], 6) for k in fams), True)]
    # the verdicts: each family under its own test's frozen rule, and the mix of the two tests (made after both)
    rule = lambda k: found[k]["low"] >= 0.15 and found[k]["cpp_low"] >= 0.15 and not found[k]["lost"]
    checks += [("v5 rule (every family >= 15%, none lost) met", all(rule(("v5", f)) for f in ("long", "lean-long", "lean-short")), False),
               ("v5 rule met by long", rule(("v5", "long")), True),
               ("v6 rule (both lean families >= 15%, none lost) met", all(rule(("v6", f)) for f in ("lean-long", "lean-short")), True),
               ("the mix as shipped (long from v5, lean from v6) clears 15%, made after both tests", rule(("shipped", "all")), True)]
    print()
    for what, val, pub in checks:
        ok = val == pub
        bad += [] if ok else [f"{what}: {val}, published {pub}"]
        print(f"{what}: {val}" + ("" if ok else f"  MISMATCH, published {pub}"))

    # every figure as the pages print it
    pct = lambda x, d=1: f"{100 * x:.{d}f}".replace("-", "−") + "%"
    F = lambda t, fam: found[(t, fam)]
    tasks = {(t, fam): sum(len(v["base"]["tasks"]) for k, v in paired(rows(t)).items() if k[0] == fam) for t, fam in fams}
    chats = {t: {fam: 2 * found[(t, fam)]["pairs"] for _, fam in fams if (t, fam) in found} for t in ("v5", "v6")}
    page = Page(HERE / "README.md")
    labels = {("v5", "long"): ("long", "v5, control → all", True), ("v5", "lean-long"): ("lean-long", "v5, lean → all (1-hour writes)", False),
              ("v5", "lean-short"): ("lean-short", "v5, lean → all (1-hour writes)", False),
              ("v6", "lean-long"): ("lean-long", "v6, lean → all5m", True), ("v6", "lean-short"): ("lean-short", "v6, lean → all5m", True)}
    for k, (fam, test, bold) in labels.items():
        f, b = F(*k), "**" if labels[k][2] else ""
        both = f"{f['passed'][0]} / {tasks[k]} both" if f["passed"][0] == f["passed"][1] else f"{f['passed'][0]} / {f['passed'][1]} of {tasks[k]}"
        page.want(f"| {fam} | {test} | ${f['base']:.2f} → ${f['carpool']:.2f} | {b}{pct(f['saving'])}{b} | {pct(f['low'])} | {both} |")
    sh = F("shipped", "all")
    page.want(f"| three families as shipped (long v5, lean v6; mixed after both tests) | | ${sh['base']:.2f} → ${sh['carpool']:.2f} | "
              f"**{pct(sh['saving'])}** | {pct(sh['low'])} | |")
    for m in ("queued", "interactive"):
        f = F("shipped", m)
        page.want(f"| {m} ({f['pairs']} pairs) | | | {pct(f['saving'])} | {pct(f['low'])} | |")
    for t, fam in (("v5", "long"), ("v6", "lean-long"), ("v6", "lean-short")):
        q, i = F(t, f"{fam} queued"), F(t, f"{fam} interactive")
        page.want(f"| {fam} queued / interactive ({t}) | {q['pairs']} / {i['pairs']} | {pct(q['saving'])} / {pct(i['saving'])} | "
                  f"{pct(q['low'])} / {pct(i['low'])} |")
    b5, b6, bp = bound["v5 alone"], bound["v6 alone"], bound["pooled with the full run's 155"]
    page.want(f"the lost-pass rate is at most {b5:.2f}% by v5 alone,")
    # v5 and v6 ran the full run's exercises again: the distinct projects are the full run's (its pilot tasks on two codebases)
    import json as _json
    seen = {_json.loads(x)["task"] for x in open(HERE.parent / "claude-code-full" / "chats.jsonl")}
    seen |= {c["task"] for t in ("v5", "v6") for x in open(HERE / f"chats-{t}.jsonl") for c in _json.loads(x)["checks"]}
    bases = {t if t.startswith("ex-") else t.split("-")[0] for t in seen}
    bd = round(100 * (1 - 0.05 ** (1 / len(bases))), 2)
    bad += [] if (len(bases), bd) == (147, 2.02) else [f"distinct projects {len(bases)}, bound {bd}%, published 147, 2.02%"]
    page.want(f"{b6:.2f}% by v6 alone. Pooled with the full run, the {n5 + n6 + 155} exercise pairs give {bp:.2f}%")
    page.want(f"over the {len(bases)} distinct projects of the three tests it is **{bd:.2f}%**.")
    v5c, v6c = sum(cost(r) for r in rows("v5")), sum(cost(r) for r in rows("v6"))
    page.want(f"Measured steps came to ${v5c:.2f} at list price in v5 and ${v6c:.2f} in v6.")
    page.want(f"The published runs came to ${v5c:.2f} and ${v6c:.2f} at list price")
    page.want(f"long {pct(F('v5', 'long')['low'])} (v5); lean-long {pct(F('v6', 'lean-long')['low'])} and lean-short "
              f"{pct(F('v6', 'lean-short')['low'])} (v6,")
    page.want(f"with 1-hour writes its lean families gave {pct(F('v5', 'lean-long')['low'])} and {pct(F('v5', 'lean-short')['low'])} |")
    page.want(f"| lower bound ≥ 15% on total spend, overall | {pct(sh['low'])} for the three families as shipped.")
    base_passes = sum(F(*k)["passed"][0] for k in fams)
    page.want(f"| no lost baseline pass | **met**: {lost} of {base_passes} |")
    page.want(f"**not met**: {bd:.2f}% over the {len(bases)} distinct projects of this test and the full run; {bp:.2f}% only if the "
              f"{n5 + n6 + 155} exercise pairs were independent, which they are not; {b5:.2f}% and {b6:.2f}% by each test alone.")
    page.given("it is under the 2% goal |")
    page.given("later brought it under the 2% goal.")  # v8's result, checked by results/claude-code-concept/analyze.py
    li = F("v6", "lean-long interactive")
    page.want(f"measured: queued {pct(F('shipped', 'queued')['low'])}, interactive {pct(F('shipped', 'interactive')['low'])} overall; "
              f"lean-long interactive alone {pct(li['low'])} ({li['pairs']} pairs)")
    points = [F(t, fam)["saving"] for t, fam in (("v5", "long"), ("v6", "lean-long"), ("v6", "lean-short"))]
    page.want(f"the point savings are {pct(min(points), 0)} to {pct(max(points), 0)}")
    page.want(f"a lean setup then saves what v5 measured ({100 * F('v5', 'lean-long')['saving']:.0f} to "
              f"{pct(F('v5', 'lean-short')['saving'], 0)})")
    for t in ("Sonnet 5.6", "with 5-minute writes at $2.50 a million and 1-hour writes at\n  $4.00", "one-sided 95% lower bound",
              "must be at least 15%", "≥ 15%", "a consistent 15 to 25%", "($2.50 a million) instead of 1 hour ($4.00)",
              "Python 3.9", "Python 3.10", "(at $0.35 a chat: about $21 for v5's 60 chats and $14 for v6's 40)",
              "155 projects, 46.9%", "any-loss upper bound ≤ 2%", "at least 15% on every family's lower bound",  # the full run's result, checked by results/claude-code-full/analyze.py
              "17.5% dearer over a 30-minute pause",  # the keep-warm test's result, checked by results/keep-warm/analyze.py
              "(32.6% for 32.5%, $12.61 → $8.87 for $12.62 → $8.88, and\n$11.37 for $11.38)"):  # an earlier page's errors
        page.given(t)
    page.unchecked("Grading turns (about $0.10 to $0.19 each) and a\n  $0.18 smoke check", "their costs are not in the saved chats")
    page.unchecked("2.1.355 in v5 and 2.1.356 in v6", "the client versions are not in the saved chats")
    # the page's counts
    per = {found[k]["pairs"] for k in fams}
    inter = {found[(t, f"{fam} interactive")]["pairs"] for t, fam in fams}
    bad += [] if len(per) == len(inter) == 1 else [f"families differ in pairs {per} or interactive pairs {inter}"]
    p_each, i_each = max(per), max(inter)
    page.want(f"{len(rows('v5'))} chats) and v6 (`4945535b0570ecd1`, {len(rows('v6'))} chats)")
    page.want(f"**Families**, {p_each} pairs each:")
    page.want(f"**Modes:** {i_each} of every family's {p_each} pairs ran in interactive mode")
    page.want(f"The other {p_each - i_each} ran in queued mode")
    page.want(f"none in {n5 + n6} exercise pairs (v5 {n5}, v6 {n6})")
    page.want(f"the plan has {n6}.")
    ni = {t: sum(1 for r in rows(t) if r["mode"] == "interactive") for t in ("v5", "v6")}
    page.want(f"The {ni['v5']} interactive\nchats of v5, and the {ni['v6']} of v6")
    for t in ("10,000 draws", "at least 65 minutes after step 1", "Writing them for 5 minutes", "pauses 5 to 60 minutes",
              "Pauses of 5 to 60 minutes", "in 10 lean pairs", "raised from 12 to 24 live chats", "The v6 design said 55",
              "each wait 65 minutes between their steps", "`all5m` uses 5 minutes and the others use 1 hour",
              "comes back within about 70 minutes"):
        page.given(t)  # the designs, list-price lifetimes and the keep-warm test's size (checked by results/keep-warm/analyze.py)
    page.unchecked("no more than 20 ran at once", "the chats' start and end times are not in the saved chats")
    page.unchecked("(about 100k tokens of context)", "the saved chats hold each chat's totals, not the size of its context")
    bad += page.report()
    front = Page(HERE.parents[1] / "README.md", strict=False)
    lo, ll, ls = F("v5", "long"), F("v5", "lean-long"), F("v5", "lean-short")
    front.want(f"| [Long chains](results/claude-code-universal/README.md), five exercises a chat, same setup (v5) | {chats['v5']['long']} | "
               f"**{pct(lo['saving'])}** ({pct(lo['low'])}) | {len(lo['lost'])} of {lo['passed'][0]} |")
    front.want(f"| Lean setup, every lever, 1-hour cache writes (v5) | {chats['v5']['lean-long'] + chats['v5']['lean-short']} | "
               f"{pct(ll['saving'])} ({pct(ll['low'])}) long, {pct(ls['saving'])} ({pct(ls['low'])}) short | "
               f"{len(ll['lost']) + len(ls['lost'])} of {ll['passed'][0] + ls['passed'][0]} |")
    gl, gs = F("v6", "lean-long"), F("v6", "lean-short")
    front.want(f"| Lean setup, every lever, 5-minute cache writes as `carpool code` sets them (v6) | "
               f"{chats['v6']['lean-long'] + chats['v6']['lean-short']} | **{pct(gl['saving'])}** ({pct(gl['low'])}) long, "
               f"**{pct(gs['saving'])}** ({pct(gs['low'])}) short | {len(gl['lost']) + len(gs['lost'])} of {gl['passed'][0] + gs['passed'][0]} |")
    front.want(f"then a lean setup saves {pct(ll['saving'])} to {pct(ls['saving'])} (v5, above)")
    front.want(f"a lean setup saved {pct(ll['saving'])} to {pct(ls['saving'])} with the 1-hour cache and "
               f"{pct(gl['saving'])} to {pct(gs['saving'])} with 5-minute cache writes")
    bad += front.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

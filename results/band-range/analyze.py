"""Recompute the band's range check (Test 2b) from its saved runs, by its frozen scoring rule.

    python3 results/band-range/analyze.py

No network, no model calls, standard library only, under a second. frozen/DESIGN-2b.md is the design, byte for byte,
hashed with the two scripts that ran and scored the test (frozen/SHA256SUMS). Those two name this container's paths,
so only their hashes are published; the scoring below is the frozen score() copied, with the paths taken out. runs.jsonl
holds the 22 runs (session ids removed): each one's hidden check, list price and every request's token counts.
Exits 1 if the hash, the task list or a published figure differs, or if README.md shows a figure this neither recomputes
nor declares (results/pagecheck.py).
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from pagecheck import Page  # noqa: E402

FIXTURES = HERE.parents[1] / "bench" / "optimizer_lab" / "fixtures"
# as frozen (run.py and run2b.py): plan units at the point weights, the 9 plan-meter weight pairs and the size factors
POINT = (0.03, 4)
SET = [(0.02, 4), (0.025, 4), (0.025, 5), (0.03, 3), (0.03, 4), (0.03, 5), (0.035, 3), (0.035, 4), (0.04, 4)]
SIZE = (0.9, 1.1)
T, K = 5070, 3882 / 2.97
WIDEN = 0.02
# README.md ("how it works") and this folder's README
PUBLISHED = {"pairs": 10, "inside_widened_range": 9, "inside_band_range": 6, "pooled predicted %": 9.5,
             "pooled realized %": 10.0, "passed": [10, 10], "the miss": "flatten_large"}


def units(reqs, r, o):
    return sum(q["input_tokens"] + q["cache_creation_input_tokens"] + r * q["cache_read_input_tokens"]
               + o * q["output_tokens"] for q in reqs)


def saved(reqs, r, f=1.0):
    first, s = None, 0.0
    for q in reqs:
        cr = q["cache_read_input_tokens"]
        s += f * T * (r if cr > 0 else 1)
        if first is None:
            first = cr
        s += f * K * (r if cr > first + K else 1)
    return s


def tasks():
    """The design's tasks: the first 10, sorted by name, of bugfix_large2 and bugfix_large3 together."""
    names = [n for d in ("bugfix_large2", "bugfix_large3") for n in json.load(open(FIXTURES / d / "tasks.json"))]
    return sorted(names)[:10]


def main():
    bad = []
    for line in (HERE / "frozen" / "SHA256SUMS").read_text().splitlines():
        want, name = line.split()
        f = HERE / "frozen" / ("DESIGN-2b.md" if name == "DESIGN-2b.md" else name)
        if not f.exists():  # only the two scripts with container paths are left out; the design must be here
            print(f"{name}: withheld (container paths), hash {want[:16]}")
            bad += [] if name in ("run.py", "run2b.py") else [f"{name} is missing"]
            continue
        ok = hashlib.sha256(f.read_bytes()).hexdigest() == want
        print(f"{name}: {'ok' if ok else 'MISMATCH'}")
        bad += [] if ok else [f"hash of {name}"]
    rows = {(r["task"], r["arm"]): r for r in map(json.loads, open(HERE / "runs.jsonl"))}
    names = [n for n in tasks() if (n, "policy") in rows and (n, "control") in rows]
    if len(names) != 10:
        bad.append(f"tasks with both arms: {len(names)}")
    band = wide = 0
    sp = sc = ss = 0.0
    misses, table = [], []
    pct = lambda x: f"{100 * x:.1f}%"
    print(f"\n{'task':<16} {'predicted':>9}  {'band range':<17} {'real':>6}  inside")
    for n in names:
        p, c = rows[(n, "policy")]["requests"], rows[(n, "control")]["requests"]
        at = lambda r, o, f: saved(p, r, f) / (units(p, r, o) + saved(p, r, f))
        share = at(*POINT, 1.0)
        v = [at(r, o, f) for r, o in SET for f in SIZE] + [share]
        lo, hi = min(v), max(v)
        real = 1 - units(p, *POINT) / units(c, *POINT)
        band += lo <= real <= hi
        inside = lo - WIDEN <= real <= hi + WIDEN
        wide += inside
        misses += [] if inside else [n]
        sp, sc, ss = sp + units(p, *POINT), sc + units(c, *POINT), ss + saved(p, POINT[0])
        how = "yes" if lo <= real <= hi else "yes, with the 2 points" if inside else "**no**"
        table.append(f"| {n.removesuffix('_large')} | {pct(share)} | {pct(lo)} to {pct(hi)} | {pct(real)} | {how} | {len(p)} / {len(c)} |")
        print(f"{n:<16} {100 * share:8.1f}%  {100 * lo:5.1f}% to {100 * hi:5.1f}%  {100 * real:5.1f}%  "
              f"{'yes' if inside else 'NO'}{'' if lo <= real <= hi else ' (widened)' if inside else ''}"
              f"  requests {len(p)} / {len(c)}")
    found = {"pairs": len(names), "inside_widened_range": wide, "inside_band_range": band,
             "pooled predicted %": round(100 * ss / (sp + ss), 1), "pooled realized %": round(100 * (1 - sp / sc), 1),
             "passed": [sum(rows[(n, a)]["passed"] for n in names) for a in ("policy", "control")],
             "the miss": ", ".join(misses)}
    print()
    for k, pub in PUBLISHED.items():
        ok = found[k] == pub
        bad += [] if ok else [f"{k}: {found[k]}, published {pub}"]
        print(f"{k}: {found[k]}" + ("" if ok else f"  MISMATCH, published {pub}"))
    print(f"calibrated by the frozen rule (at least 8 of 10 inside the widened range): {wide >= 8}")
    usd = sum(r['usd'] for r in rows.values())
    print(f"list price of all {len(rows)} runs, warm-up included: ${usd:.2f}")
    page = Page(HERE / "README.md")
    for row in table:
        page.want(row)
    page.want(f"**Result: {wide} of {len(names)} real savings fell inside the range the band would show, and over all {len(names)} it predicted "
              f"{found['pooled predicted %']}% where the\nreal saving was {found['pooled realized %']}%.**")
    page.want(f"- {band} of {len(names)} fell inside the range without the 2 points, {wide} of {len(names)} with them.")
    page.want(f"- The miss, {', '.join(m.removesuffix('_large') for m in misses)}, is a task where the run without Carpool took one more request.")
    page.want(f"(10 / 10 in each arm). The {len(rows)} runs cost ${usd:.2f} at list price.")
    bad += [] if found["passed"] == [len(names)] * 2 else ["passes"]
    import datetime
    first_at = min(datetime.datetime.fromtimestamp(r['delivered']['at'] / 1000, datetime.timezone.utc)
                   for r in rows.values() if r.get('delivered')).strftime('%H:%M:%S.%f')[:10]
    page.unchecked("hashed at 22:51:30Z, 13\n  seconds before the first run", "the hash time is not saved; the first run's "
                   f"first lever arrived at {first_at}Z")
    for t in ("spans the 9 plan-meter weight pairs", "and 2 points more on each side", "The 2 points were declared",
              "1 − the policy run's plan units", "input and cache writes 1).",
              "The frozen rule needed 8 of 10", "cache read 0.03, output\n  4", "within 10%", "at 1.86 on a plan",
              "Python 3.9", "about $2 at list price", "the first 10, sorted by name", "an earlier test (Test 2)"):  # the design's rule and weights; the plan-meter result; requirements
        page.given(t)
    page.want("sha256 begins `" + next(w for w, n in (x.split() for x in (HERE / "frozen" / "SHA256SUMS").read_text().splitlines() if x.strip()) if n == "DESIGN-2b.md")[:16] + "`")
    bad += page.report()
    # the overview page (the README's band section moved there) repeats the result
    front = Page(HERE.parents[1] / "docs" / "guides" / "overview.md", strict=False)
    front.want(f"{wide} of {len(names)} real savings fell inside the range, and over all {len(names)} the box predicted "
               f"{found['pooled predicted %']}% where the real saving was {found['pooled realized %']}%")
    bad += front.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()

"""Which plan-meter weight for a 1-hour cache write fits every reading of the 5-hour limit in the paired block.

    python3 results/plan-meter/fit.py

requests.csv: every request that ran in the block (t_s seconds from the plan's start, when its reply came back; the
helper that served as the ruler, this test's own chat, and the three child chats A2 (5-minute cache), B2 and C2
(1-hour cache)), with its exact token counts. readings.csv: the 5-hour limit's reading, in whole percent, as each
helper reply brought it. Units: an input token and a 5-minute write count 1, a cache read `wr`, an output token `wo`,
a 1-hour write `h`; an Opus token `mo` times a Sonnet one. A reading of L% means the units counted by then passed
L * S - M0 for one size S of a percent; a weight fits when one S meets every reading, the requests counted `lag`
seconds before the reading, plus a steady `b` units a minute that nothing in the block logged (other use of the
account).
"""
import csv
import itertools
from pathlib import Path

HERE = Path(__file__).parent
REQ = [(float(r["t_s"]), r["source"], r["model"], *(int(r[k]) for k in ("input", "write_5m", "write_1h", "read", "output")))
       for r in csv.DictReader(open(HERE / "requests.csv"))]
REQ.sort()
READ = [(float(r["t_s"]), int(r["five_hour_percent"])) for r in csv.DictReader(open(HERE / "readings.csv"))]


def units(q, h, wr, wo, mo, q5):
    _, src, model, i, w5, w1h, r, o = q
    u = i + w5 * (q5 if src == "A2" else 1.0) + w1h * h + r * wr + o * wo
    return u * (mo if model == "opus" else 1.0)


def fits(h, wr=0.03, wo=4, mo=1.67, lag=0.0, b=0.0, q5=1.0):
    """The range of S (units a percent) that meets every reading, or None."""
    cum, j, seen = 0.0, 0, []
    for t, five in READ:
        while j < len(REQ) and REQ[j][0] <= t - lag:
            cum += units(REQ[j], h, wr, wo, mo, q5)
            j += 1
        seen.append((cum + b * max(t, 0) / 60, five))
    level = {}
    for (a, fa), (c, fc) in zip(seen, seen[1:]):
        if fc < fa:
            return None
        for L in range(fa + 1, fc + 1):
            level[L] = (a, c)
    lo, hi = 0.0, float("inf")
    for i, k in itertools.combinations(sorted(level), 2):
        lo = max(lo, (level[k][0] - level[i][1]) / (k - i))
        hi = min(hi, (level[k][1] - level[i][0]) / (k - i))
    return (lo, hi) if len(level) >= 2 and lo <= hi else None


H = [x / 20 for x in range(20, 61)]  # 1.0 to 3.0
NUIS = list(itertools.product([0.02, 0.03, 0.04], [3, 4, 5], [1.0, 1.67, 2.5], [0, 2, 5, 10, 20]))


def h_range(b, q5=1.0):
    ok = [h for h in H if any(fits(h, *n, b=b, q5=q5) for n in NUIS)]
    return (ok[0], ok[-1]) if ok else None


if __name__ == "__main__":
    print(f"{len(REQ)} requests, {len(READ)} readings, levels {READ[0][1]} to {READ[-1][1]}")
    print("unlogged use (units/min) -> 1-hour write weights that fit every reading (5-minute weight 1)")
    for b in range(0, 80001, 5000):
        r = h_range(b)
        print(f"  {b:>6}: {'none' if not r else f'{r[0]:.2f} to {r[1]:.2f}'}")
    print("equal weights (h = 1) fit at any unlogged rate:",
          any(fits(1.0, *n, b=b) for n in NUIS for b in range(0, 80001, 2500)))
    print("the 5-minute child's own weight q free (h, q pairs that fit, b 45k to 65k):")
    for b in range(45000, 65001, 5000):
        pairs = [(h, q) for h in H for q in [x / 20 for x in range(10, 41)] if any(fits(h, *n, b=b, q5=q) for n in NUIS)]
        hs, qs = sorted({p[0] for p in pairs}), sorted({p[1] for p in pairs})
        print(f"  {b}: h {hs[0] if hs else '-'} to {hs[-1] if hs else '-'}, q {qs[0] if qs else '-'} to {qs[-1] if qs else '-'}")

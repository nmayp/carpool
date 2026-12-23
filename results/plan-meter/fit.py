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


_SUMS = {}


def _sums(lag):
    """For each reading, the token counts of the requests counted by then, by kind: Sonnet then Opus, each as input,
    5-minute writes (A2 apart), 1-hour writes, reads, output. units() is linear in its weights, so the units by a
    reading are these sums weighed; computed once a lag rather than once a fit."""
    if lag not in _SUMS:
        acc, j, out = [0] * 12, 0, []
        for t, _ in READ:
            while j < len(REQ) and REQ[j][0] <= t - lag:
                _, src, model, i, w5, w1h, r, o = REQ[j]
                m = 6 if model == "opus" else 0
                for k, v in enumerate((i, 0 if src == "A2" else w5, w5 if src == "A2" else 0, w1h, r, o)):
                    acc[m + k] += v
                j += 1
            out.append(tuple(acc))
        _SUMS[lag] = out
    return _SUMS[lag]


_LINE = {}
_MINUTES = [max(t, 0) / 60 for t, _ in READ]


def _line(wr, wo, mo, lag, q5):
    """The units by each reading as p + h * q: all but the 1-hour writes in p, the 1-hour writes in q."""
    key = (wr, wo, mo, lag, q5)
    if key not in _LINE:
        p, q = [], []
        for x in _sums(lag):
            p.append(x[0] + x[1] + q5 * x[2] + wr * x[4] + wo * x[5] + mo * (x[6] + x[7] + q5 * x[8] + wr * x[10] + wo * x[11]))
            q.append(x[3] + mo * x[9])
        _LINE[key] = (p, q)
    return _LINE[key]


# Where the reading rises: level L was crossed between readings ia and ic. That depends on the readings alone, not on
# the weights, so it is found once. A reading that falls fits no weight at all.
_FALLS = any(fc < fa for (_, fa), (_, fc) in zip(READ, READ[1:]))
_CROSS = [(L, i, i + 1) for i, ((_, fa), (_, fc)) in enumerate(zip(READ, READ[1:])) for L in range(fa + 1, fc + 1)]


def fits(h, wr=0.03, wo=4, mo=1.67, lag=0.0, b=0.0, q5=1.0):
    """The range of S (units a percent) that meets every reading, or None."""
    if _FALLS:
        return None
    p, q = _line(wr, wo, mo, lag, q5)
    level = {L: (p[a] + h * q[a] + b * _MINUTES[a], p[c] + h * q[c] + b * _MINUTES[c]) for L, a, c in _CROSS}
    lo, hi = 0.0, float("inf")
    for i, k in itertools.combinations(sorted(level), 2):
        lo = max(lo, (level[k][0] - level[i][1]) / (k - i))
        hi = min(hi, (level[k][1] - level[i][0]) / (k - i))
        if lo > hi:  # lo only rises and hi only falls, so no S can meet every reading
            return None
    return (lo, hi) if len(level) >= 2 and lo <= hi else None


H = [x / 20 for x in range(20, 61)]  # 1.0 to 3.0
NUIS = list(itertools.product([0.02, 0.03, 0.04], [3, 4, 5], [1.0, 1.67, 2.5], [0, 2, 5, 10, 20]))


def h_range(b, q5=1.0):
    ok = [h for h in H if any(fits(h, *n, b=b, q5=q5) for n in NUIS)]
    return (ok[0], ok[-1]) if ok else None


# as results/plan-meter/README.md publishes them
PUBLISHED_H = {40000: (1.8, 1.95), 45000: (1.75, 1.95)}  # every other rate 0 to 80k: none
PUBLISHED_HQ = {45000: ((1.7, 1.95), (0.85, 1.05)), 50000: ((1.6, 1.9), (0.8, 0.95)), 55000: ((1.55, 1.85), (0.65, 0.85)),
                60000: ((1.45, 1.75), (0.6, 0.7)), 65000: ((1.4, 1.65), (0.5, 0.6))}
DESIGN = "84d26fab5cd4a4e2"  # sha256 prefix of design.txt

if __name__ == "__main__":
    import hashlib
    import sys
    bad = []
    got = hashlib.sha256((HERE / "design.txt").read_bytes()).hexdigest()[:16]
    print(f"design.txt hash {got} {'ok' if got == DESIGN else 'MISMATCH, published ' + DESIGN}")
    bad += [] if got == DESIGN else ["design hash"]
    print(f"{len(REQ)} requests, {len(READ)} readings, levels {READ[0][1]} to {READ[-1][1]}")
    bad += [] if (len(REQ), len(READ), READ[0][1], READ[-1][1]) == (245, 234, 38, 44) else ["requests, readings or levels"]
    # the fast sums against units(), request by request, at a few settings
    for h, wr, wo, mo, lag, q5 in [(1.8, 0.03, 4, 1.67, 0, 1.0), (1.4, 0.02, 5, 2.5, 20, 0.6), (3.0, 0.04, 3, 1.0, 5, 2.0)]:
        p, q = _line(wr, wo, mo, lag, q5)
        for k, (t, _) in enumerate(READ):
            slow = sum(units(r, h, wr, wo, mo, q5) for r in REQ if r[0] <= t - lag)
            if abs(p[k] + h * q[k] - slow) > 1e-6 * max(1.0, slow):
                bad.append(f"fast sums differ from units() at reading {k}")
                break
    print("unlogged use (units/min) -> 1-hour write weights that fit every reading (5-minute weight 1)")
    for b in range(0, 80001, 5000):
        r = h_range(b)
        print(f"  {b:>6}: {'none' if not r else f'{r[0]:.2f} to {r[1]:.2f}'}")
        bad += [] if r == PUBLISHED_H.get(b) else [f"h at {b}: {r}, published {PUBLISHED_H.get(b)}"]
    equal = any(fits(1.0, *n, b=b) for n in NUIS for b in range(0, 80001, 2500))
    print("equal weights (h = 1) fit at any unlogged rate:", equal)
    bad += ["equal weights fit"] if equal else []
    print("the 5-minute child's own weight q free (h, q pairs that fit, b 45k to 65k):")
    for b in range(45000, 65001, 5000):
        pairs = [(h, q) for h in H for q in [x / 20 for x in range(10, 41)] if any(fits(h, *n, b=b, q5=q) for n in NUIS)]
        hs, qs = sorted({p[0] for p in pairs}), sorted({p[1] for p in pairs})
        print(f"  {b}: h {hs[0] if hs else '-'} to {hs[-1] if hs else '-'}, q {qs[0] if qs else '-'} to {qs[-1] if qs else '-'}")
        found = ((hs[0], hs[-1]), (qs[0], qs[-1])) if hs else None
        bad += [] if found == PUBLISHED_HQ[b] else [f"h, q at {b}: {found}, published {PUBLISHED_HQ[b]}"]
    print("the answer's ranges: 1.75 to 1.95 with the 5-minute weight fixed, 1.4 to 1.95 with it free")
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")

"""Which plan-meter weight for a 1-hour cache write fits every reading of the 5-hour limit in the paired block.

    python3 results/plan-meter/fit.py

requests.csv: every request that ran in the block (t_s seconds from the plan's start, when its reply came back; the
helper that served as the ruler, this test's own chat, and the three child chats A2 (5-minute cache), B2 and C2
(1-hour cache)), with its exact token counts. readings.csv: the 5-hour limit's reading, in whole percent, as each
helper reply brought it. Units: an input token and a 5-minute write count 1, a cache read `wr`, an output token `wo`,
a 1-hour write `h`; an Opus token `mo` times a Sonnet one. A reading of L% means the units counted by then passed
L * S - M0 for one size S of a percent; a weight fits when one S meets every reading, the requests counted `lag`
seconds before the reading, plus a steady `b` units a minute that nothing in the block logged (other use of the
account). b_range() solves for every such b exactly; fits() tests one b, and the check below holds the two together.
Every figure on README.md is recomputed here or declared an input (results/pagecheck.py).
"""
import csv
import itertools
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from pagecheck import Page  # noqa: E402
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


def b_range(h, wr=0.03, wo=4, mo=1.67, lag=0.0, q5=1.0):
    """Every steady unlogged rate b >= 0 at which this setting meets every reading, as (lo, hi), or None. Each pair of
    crossed levels i < k bounds S from both sides by lines in b: S >= (low_k - high_i) / (k - i) and
    S <= (high_k - low_i) / (k - i), and S >= 0. One S meets them all when every lower line stays under every upper
    one, which is a bound on b for each pair of lines."""
    if _FALLS or len(_CROSS) < 2:
        return None
    p, q = _line(wr, wo, mo, lag, q5)
    lv = sorted((L, p[a] + h * q[a], _MINUTES[a], p[c] + h * q[c], _MINUTES[c]) for L, a, c in _CROSS)
    lows, ups = [(0.0, 0.0)], []  # S >= x0 + b * x1, S <= y0 + b * y1
    for (i, ai, mai, ci, mci), (k, ak, mak, ck, mck) in itertools.combinations(lv, 2):
        d = k - i
        lows.append(((ak - ci) / d, (mak - mci) / d))
        ups.append(((ck - ai) / d, (mck - mai) / d))
    lo, hi = 0.0, float("inf")
    for x0, x1 in lows:
        for y0, y1 in ups:
            s, r = x1 - y1, y0 - x0  # x0 + b x1 <= y0 + b y1  <=>  b s <= r
            if s > 0:
                hi = min(hi, r / s)
            elif s < 0:
                lo = max(lo, r / s)
            elif r < 0:
                return None
            if lo > hi:
                return None
    return (lo, hi)


H = [x / 20 for x in range(20, 61)]  # 1.0 to 3.0
NUIS = list(itertools.product([0.02, 0.03, 0.04], [3, 4, 5], [1.0, 1.67, 2.5], [0, 2, 5, 10, 20]))
Q = [x / 20 for x in range(10, 41)]  # the 5-minute chat's own weight, free: 0.5 to 2
Q_WIDE = [x / 20 for x in range(0, 61)]  # 0 to 3
DESIGN = "84d26fab5cd4a4e2"  # sha256 prefix of design.txt


def spans(iv):
    """The union of intervals, merged: a list of (lo, hi)."""
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def k(x, step=1000):
    return f"{round(x / step) * step / 1000:.0f}k"


if __name__ == "__main__":
    import hashlib
    bad = []
    got = hashlib.sha256((HERE / "design.txt").read_bytes()).hexdigest()[:16]
    print(f"design.txt hash {got} {'ok' if got == DESIGN else 'MISMATCH, published ' + DESIGN}")
    bad += [] if got == DESIGN else ["design hash"]
    print(f"{len(REQ)} requests, {len(READ)} readings, levels {READ[0][1]} to {READ[-1][1]}")
    # the fast sums against units(), request by request, at a few settings
    for h, wr, wo, mo, lag, q5 in [(1.85, 0.03, 4, 1.67, 0, 1.0), (1.35, 0.02, 5, 2.5, 20, 0.5), (3.0, 0.04, 3, 1.0, 5, 2.0)]:
        p, q = _line(wr, wo, mo, lag, q5)
        for i, (t, _) in enumerate(READ):
            slow = sum(units(r, h, wr, wo, mo, q5) for r in REQ if r[0] <= t - lag)
            if abs(p[i] + h * q[i] - slow) > 1e-6 * max(1.0, slow):
                bad.append(f"fast sums differ from units() at reading {i}")
                break
    # b_range against fits(): inside the span every b fits, outside none does
    for h in (1.35, 1.75, 1.85, 2.0, 2.25):
        for n in NUIS[::9]:
            for q5 in (0.5, 1.0, 2.0):
                r = b_range(h, *n, q5=q5)
                for b in range(0, 100001, 1000):
                    inside = r is not None and r[0] + 1e-6 < b < r[1] - 1e-6
                    outside = r is None or b < r[0] - 1e-6 or b > r[1] + 1e-6
                    if (inside and fits(h, *n, b=b, q5=q5) is None) or (outside and fits(h, *n, b=b, q5=q5) is not None):
                        bad.append(f"b_range and fits() differ at h {h}, {n}, q {q5}, b {b}")
    fixed = {h: [r for n in NUIS if (r := b_range(h, *n))] for h in H}
    fixed = {h: iv for h, iv in fixed.items() if iv}
    wide = {}  # (h, q) -> the rates that fit, any setting
    for h in H:
        for q5 in Q_WIDE:
            iv = [r for n in NUIS if (r := b_range(h, *n, q5=q5))]
            if iv:
                wide[(h, q5)] = iv
    free = {}
    for (h, q5), iv in wide.items():
        if q5 in Q:
            free.setdefault(h, ([], []))
            free[h][0].extend(iv)
            free[h][1].append(q5)
    point = max(fixed, key=lambda h: (len(fixed[h]), -abs(h - 1.85)))
    fix_lo, fix_hi = min(fixed), max(fixed)
    free_lo, free_hi = min(free), max(free)
    wide_lo = min(h for h, _ in wide)
    eq_q = sorted(q5 for h, q5 in wide if h == 1.0)  # equal counting: only where the 5-minute chat counts for nothing
    equal = 1.0 in fixed or any(q5 > 0 for q5 in eq_q)
    print(f"1-hour write weights that fit, 5-minute weight 1: {fix_lo} to {fix_hi}; the most settings at {point}")
    print(f"with q free 0.5 to 2: {free_lo} to {free_hi}; with q 0 to 3: from {wide_lo}; equal weights fit at q {eq_q}")
    page = Page(HERE / "README.md")
    rows = []
    for h, iv in fixed.items():
        s_ = spans(iv)
        rows.append(f"| {h:.2f} | {len(iv)} | {s_[0][0]:,.0f} to {s_[-1][1]:,.0f} |")
        print(f"  {rows[-1]}" + ("" if len(s_) == 1 else f"  ({len(s_) - 1} gap(s))"))
    for r in rows:
        page.want(r)
    gaps = [f"{h:.2f}" for h, iv in fixed.items() if len(spans(iv)) > 1]
    page.want("Some rates inside the spans of " + ", ".join(gaps[:-1]) + f" and {gaps[-1]} fit no setting.")
    for h, (iv, qs) in free.items():
        s_ = spans(iv)
        qq = f"{min(qs):.2f}" if min(qs) == max(qs) else f"{min(qs):.2f} to {max(qs):.2f}"
        row = f"| {h:.2f} | {s_[0][0]:,.0f} to {s_[-1][1]:,.0f} | {qq} |"
        print(f"  {row}")
        page.want(row)
    lows = [h for h, (_, qs) in free.items() if min(qs) == Q[0]]
    page.want(f"At {min(lows):.2f} to {max(lows):.2f}, `q` sits at the bottom of its window")
    page.want(f"down to\n{wide_lo:.2f} with `q` from 0 to 3")
    page.want(f"a `q` below {Q[0]:g} fits lower weights still")
    page.want(f"A 1-hour write counts about **{point:.2f}×** a 5-minute one")
    page.want(f"the range is\n**{fix_lo:.2f} to {fix_hi:.1f}**")
    page.want(f"Without that assumption it is **{free_lo:.2f} to {free_hi:.2f}**")
    page.want(f"Carpool uses {point:.2f} and carries the {free_lo:.2f} to {free_hi:.2f} range")
    page.want(f"counts a 1-hour write at {point:.2f} plan units and gives every plan figure the range\n  over {free_lo:.2f} to {free_hi:.2f}")
    page.want(f"price 1-hour writes on the plan at {point:.2f} too")
    bad += [] if not equal else ["equal weights fit"]
    page.want(f"fixed at 1 or free from {min(q5 for q5 in Q_WIDE if q5 not in eq_q):g} to {Q_WIDE[-1]:g}. It fits only at `q` = "
              + " or ".join(f"{q5:g}" for q5 in eq_q) + ".")
    page.want(f"{len(REQ)} requests and {len(READ)} readings. The 5-hour limit went from {READ[0][1]}% to {READ[-1][1]}%")
    page.want(f"Settings that fit (of {len(NUIS)})")
    page.want(f"That makes {len(NUIS)} settings")
    page.want("The read weight runs " + " to ".join(f"{x:g}" for x in (NUIS[0][0], NUIS[-1][0])) + " and the output weight "
              + " to ".join(f"{x:g}" for x in (NUIS[0][1], NUIS[-1][1])))
    page.want("An Opus token counts " + ", ".join(f"{x:g}" for x in sorted({n[2] for n in NUIS})[:-1])
              + f" or {sorted({n[2] for n in NUIS})[-1]:g}×")
    page.want(f"lag runs {NUIS[0][3]} to {NUIS[-1][3]} s")
    page.want(f"each 1-hour weight from {H[0]:.1f} to {H[-1]:.1f}")
    page.want(f"Every other weight from {H[0]:.1f} to {H[-1]:.1f} fits no setting")
    page.want(f"`q` free from {Q[0]:g} to {Q[-1]:g}:")
    rate = lambda d: (min(a for iv in d for a, _ in iv), max(b for iv in d for _, b in iv))
    rf, rq = rate(list(fixed.values())), rate([v[0] for v in free.values()])
    page.want(f"About {k(rf[0])} to {k(rf[1])} units a minute")
    page.want(f"({k(rq[0])} to {k(rq[1])} with `q` free)")
    # the size of a percent at the point, at the middle of each fitting setting's rates
    S = [fits(point, *n, b=(r[0] + r[1]) / 2) for n in NUIS if (r := b_range(point, *n))]
    s_lo, s_hi = min(x[0] for x in S), max(x[1] for x in S)
    page.want(f"{k(s_lo, 10000)} to {k(s_hi, 10000)} plan units a point here")
    page.want(f"The reading resolves {k(s_lo, 10000)} to {k(s_hi, 10000)} units.")
    wr = {c: sum(r[4] + r[5] for r in REQ if r[1] == c) for c in ("A2", "B2", "C2")}
    share = [wr["A2"] / s_hi, wr["A2"] / s_lo, point * wr["B2"] / s_hi, point * wr["C2"] / s_lo]
    page.want(f"A2 wrote {wr['A2']:,} tokens, B2 {wr['B2']:,} and C2 {wr['C2']:,}: at the fitted weights each chat's\n"
              f"  writes came to {min(share):.1f} to {max(share):.1f} of a point.")
    # what the block cost at list price, per million tokens: Sonnet 5.6 and Opus 5.5
    rates = {"sonnet": (2, 2.5, 4, 0.10, 10), "opus": (4, 5, 8, 0.20, 20)}
    usd = lambda rs: sum(sum(x * y for x, y in zip(r[3:], rates[r[2]])) for r in rs) / 1e6
    ruler, kids = usd([r for r in REQ if r[1] == "helper"]), usd([r for r in REQ if r[1] in wr])
    me = [r for r in REQ if r[1] == "me"]
    page.want(f"${usd(REQ):.2f}: the ruler ${ruler:.2f}, the three chats ${kids:.2f} and this chat ${usd(me):.2f} ({len(me)}\n"
              f"requests on Opus 5.5).")
    page.want(f"about ${usd(REQ):.0f} of usage at list price")
    cal = json.loads((HERE.parents[1] / "carpool" / "data" / "savings_calibration.json").read_text())["plan_write_1h"]
    page.want(f"`plan_write_1h: {cal}`")
    tsx = (HERE.parents[1] / "hooks" / "register.tsx").read_text()
    band = [float(x) for x in re.search(r"export const W1H: \[number, number, number\] = \[([^\]]+)\]", tsx).group(1).split(",")]
    bad += [] if cal == band == [point, free_lo, free_hi] else [f"calibration {cal} and band {band}, fit {[point, free_lo, free_hi]}"]
    for t in ("a 1-hour write costs 2× input and a 5-minute one 1.25×, a ratio of 1.6",  # list price
              "gave 1.8, 1.75 to 1.95 and 1.4 to 1.95", "in steps of 5,000 units a minute", "from 45,000 to 65,000",
              "this chat at $0.50 and the block at about $8.30", "at 0.1 of input where its list price is 0.05",
              "(Sonnet 5.6, Read only)", "Claude Code chats (Sonnet 5.6)", "six Reads of about 25.7k", "Opus 5.5's",
              "test's 80% stop rule", "Python 3.9", "`q` from 0 to 3",
              "write weight `q` free from 0.5 to 2", "half the ruler's", "(5-minute write 1)"):
        page.given(t)
    page.unchecked("the weekly limit ended at 77%", "the weekly limit's reading is not in readings.csv")
    bad += page.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")

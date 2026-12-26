"""Which 1-hour weights fit every reading if the use this block did not log changed its rate once.

    python3 results/plan-meter/one_change.py

fit.py assumes that use ran at one steady rate b. Here it may run at b1 units a minute until minute m0 and b2 after,
m0 any half minute of the block, with the 5-minute chat's writes counting as the ruler's (q = 1) and the other
weights over fit.py's 135 settings. For one setting, h and m0, the readings bound the size S of a percent from both
sides by lines in (b1, b2), as in fit.py's b_range(); one S meets them all when every lower line stays under every
upper one, which is a set of half-planes in (b1, b2). The setting fits when they leave a point with b1, b2 >= 0,
found by clipping a box with each half-plane in turn. Standard library only, Python 3.9 or later; three to five minutes, most of it with `q` free.
fit.py checks the range with q = 1 itself.
"""
import itertools
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import fit  # noqa: E402

M = fit._MINUTES
LV = sorted(fit._CROSS)
M0 = [x / 2 for x in range(1, 35)]  # 0.5 to 17 minutes; the block's readings run to 17.5
BIG = 1e8  # units a minute: far above any rate that fits


def halfplanes(h, nu, m0, q5=1.0):
    """r0 + r1 * b1 + r2 * b2 >= 0, one for each pair of a lower and an upper line on S (and S >= 0)."""
    wr, wo, mo, lag = nu
    p, q = fit._line(wr, wo, mo, lag, q5)
    at = lambda j: None if j is None else (p[j] + h * q[j], min(M[j], m0), max(M[j] - m0, 0.0))
    lv = [(L, at(a), at(c)) for L, a, c in LV]
    lows, ups = [(0.0, 0.0, 0.0)], []
    for (i, ai, ci), (k, ak, ck) in itertools.combinations(lv, 2):
        d = k - i
        if ak is not None and ci is not None:
            lows.append(((ak[0] - ci[0]) / d, (ak[1] - ci[1]) / d, (ak[2] - ci[2]) / d))
        if ck is not None and ai is not None:
            ups.append(((ck[0] - ai[0]) / d, (ck[1] - ai[1]) / d, (ck[2] - ai[2]) / d))
    return [(y0 - x0, y1 - x1, y2 - x2) for x0, x1, x2 in lows for y0, y1, y2 in ups]


def clip(poly, r0, r1, r2):
    """The part of a convex polygon where r0 + r1 x + r2 y >= 0."""
    out, n = [], len(poly)
    for i in range(n):
        (x, y), (u, v) = poly[i], poly[(i + 1) % n]
        f, g = r0 + r1 * x + r2 * y, r0 + r1 * u + r2 * v
        if f >= 0:
            out.append((x, y))
        if (f >= 0) != (g >= 0):
            t = f / (f - g)
            out.append((x + t * (u - x), y + t * (v - y)))
    return out


def fits(h, nu, m0, q5=1.0):
    """A point (b1, b2) that meets every reading, or None."""
    poly = [(0.0, 0.0), (BIG, 0.0), (BIG, BIG), (0.0, BIG)]
    # scale each half-plane so the tolerance below means the same for every one
    hp = []
    for r0, r1, r2 in halfplanes(h, nu, m0, q5):
        s = max(abs(r1), abs(r2), 1.0)
        hp.append((r0 / s, r1 / s, r2 / s))
    for r0, r1, r2 in sorted(hp, key=lambda r: r[0]):  # the most binding first, so a setting that fails fails fast
        poly = clip(poly, r0 + 1e-9, r1, r2)
        if not poly:
            return None
    return (sum(x for x, _ in poly) / len(poly), sum(y for _, y in poly) / len(poly))


def any_fit(h, q5=1.0, first=None):
    """The first setting and m0 at which h fits, trying `first` before the rest."""
    order = ([first] if first else []) + [(nu, m0) for nu in fit.NUIS for m0 in M0]
    for nu, m0 in order:
        b = fits(h, nu, m0, q5)
        if b:
            return nu, m0, b
    return None


def any_q(h, first=None):
    """The first q (fit.Q, 0.5 to 2), setting and m0 at which h fits, trying `first` (q, setting, m0) first."""
    if first and fits(h, first[1], first[2], first[0]):
        return first
    for q5 in sorted(fit.Q, key=lambda q: abs(q - first[0]) if first else 0):  # the last step's q, then the nearest
        f = any_fit(h, q5)
        if f:
            return (q5,) + f[:2]
    return None


def walk(start, test):
    """The weights, in steps of 0.01 down and up from `start`, that fit, to the first that does not on each side; each
    step tries the last step's setting first. Every weight between the two ends fits."""
    out = {start: test(start, None)}
    for step in (-1, 1):
        h, last = start, out[start]
        while 0 < (h := round(h + step / 100, 2)) <= 5:
            f = test(h, last)
            if not f:
                break
            out[h], last = f, f
    return min(out), max(out)


def main():
    import time
    from pagecheck import Page
    t = time.time()
    lo1, hi1 = walk(1.86, lambda h, last: any_fit(h, first=last[:2] if last else None))
    print(f"q = 1: {lo1:.2f} to {hi1:.2f} fit ({time.time() - t:.0f} s)")
    lo, hi = walk(1.86, any_q)
    print(f"q free from {fit.Q[0]:g} to {fit.Q[-1]:g}: {lo:.2f} to {hi:.2f} fit; {lo - 0.01:.2f} and {hi + 0.01:.2f} "
          f"fit at no q, setting or half minute ({time.time() - t:.0f} s)")
    page = Page(HERE / "README.md", strict=False)
    page.want(f"({lo:.2f} to {hi:.2f} with the 5-minute chat's writes free from {fit.Q[0]:g} to {fit.Q[-1]:g} as well)")
    page.want(f"With `q` free from {fit.Q[0]:g} to {fit.Q[-1]:g} as well, every weight from {lo:.2f} to {hi:.2f} fits.")
    page.want(f"every weight from {lo1:.2f} to {hi1:.2f} fits some setting")
    bad = page.report()
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery figure checked here reproduced")


if __name__ == "__main__":
    main()

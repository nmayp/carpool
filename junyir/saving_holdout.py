"""A randomized holdout for measuring what Junyir saves in real use, and the saving it gives with a range.

The only way to know what a user saved, without a model of what the same work would have cost, is to run some of that user's sessions
without Junyir, chosen by a coin the user does not control. This module holds the two pieces that need no model call:

* ``assign``: a deterministic coin per session (sha256 of a local salt and a local key such as a counter; nothing from the work itself).
* ``estimate_saving``: the saving, and its range, from the logged totals of both arms.

A record holds counts only: the arm, the number of tasks of the session and its token and dollar totals. No prompt, reply, path or id.

The estimate is per task (a session's cost divided by its task count, known before the session starts), the ratio of the user-averaged arm
means, so that heavy and light users weigh the same. Only users that have at least one session in each arm contribute (this depends on the
coins and not on the costs, so it does not bias the comparison).

The range (default) inverts a randomization test: for each candidate saving, the costs the user would have paid without Junyir are known
for every session, so relabelling the sessions within each user gives the exact distribution of the test statistic whatever the shape of the
costs. It comes from the logged sessions themselves. It is exact when a Junyir session saves the same fraction whatever the session; with a
saving that varies from session to session it was measured to keep its coverage on real users' costs (see below), but it is not guaranteed.
Measured on real users' costs: ``bench/optimizer_lab/results/baseline-estimate-r27-exact.json`` (this range) and ``...-r26-holdout.json``
(the percentile bootstrap of ``method="bootstrap"``, which undercovers for all sessions). On real stored sessions whose saving varies by
session, this range kept 86.0 to 93.3% coverage at 90% in 24 cells (``bench/optimizer_lab/results/baseline-estimate-r29-real.json``).

The range is for the AVERAGE saving per task over the user's sessions. It is not a range for one session: a single session can fall outside
it, as one worked example did (``bench/optimizer_lab/results/worked-example-r26.json``), and a range for one session built from the two arms
covered under 80% in 5 of 9 cells (the same r29 file), so none is offered.
"""
from __future__ import annotations

import hashlib

import math

CURRENCIES = ("total", "usd", "calls")
COUNTS = ("calls", "uncached", "cache_read", "output")
ARMS = ("junyir", "solo")
METHODS = ("bootstrap", "randomization")
MIN_PER_ARM = 2
RATIO_GRID = tuple(math.exp(math.log(0.02) + i * math.log(250) / 40) for i in range(41))   # Junyir cost over solo cost, 0.02 to 5
BISECT_STEPS = 14
MAX_PERMUTED_CELLS = 200_000_000


def assign(salt: str, key: str, share: float = 0.5) -> bool:
    """True when the session runs with Junyir. The same salt and key always give the same answer."""
    if not 0.0 < share < 1.0:
        raise ValueError("share must be strictly between 0 and 1")
    h = hashlib.sha256(f"{salt}:{key}".encode()).digest()
    return int.from_bytes(h[:8], "big") / 2.0 ** 64 < share


def record(arm: str, tasks: int, *, calls: float = 0, uncached: float = 0, cache_read: float = 0, output: float = 0, usd: float = 0.0,
           user: str = "") -> dict:
    """One session's log line. ``user`` is a local label (not an account); leave it empty for a single user."""
    if arm not in ARMS:
        raise ValueError(f"arm must be one of {ARMS}")
    if tasks < 1:
        raise ValueError("a session has at least one task")
    vals = {"calls": calls, "uncached": uncached, "cache_read": cache_read, "output": output, "usd": usd}
    if any(v < 0 for v in vals.values()):
        raise ValueError("counts and dollars must not be negative")
    return {"arm": arm, "tasks": int(tasks), "user": str(user), **vals}


def session_cost(r: dict, currency: str) -> float:
    """The cost of a session in one currency: total tokens (uncached input + cache reads + output), dollars, or model calls."""
    if currency == "total":
        return float(r["uncached"] + r["cache_read"] + r["output"])
    if currency == "usd":
        return float(r["usd"])
    if currency == "calls":
        return float(r["calls"])
    raise ValueError(f"currency must be one of {CURRENCIES}")


def _cells(records: list, currency: str) -> list:
    """Per-task costs by user and arm, for the users that have both arms."""
    import numpy as np

    by: dict = {}
    for r in records:
        if r["arm"] not in ARMS:
            raise ValueError(f"arm must be one of {ARMS}")
        by.setdefault(r["user"], {"junyir": [], "solo": []})[r["arm"]].append(session_cost(r, currency) / r["tasks"])
    cells = [(np.asarray(v["junyir"], float), np.asarray(v["solo"], float)) for _, v in sorted(by.items()) if v["junyir"] and v["solo"]]
    if not cells:
        raise ValueError("no user has a session in each arm")
    for arm, k in (("junyir", 0), ("solo", 1)):
        if sum(len(c[k]) for c in cells) < MIN_PER_ARM:
            raise ValueError(f"need at least {MIN_PER_ARM} sessions in the {arm} arm")
    return cells


def _rejects(count: int, perms: int, level: float) -> bool:
    """A test of size 1 - level rejects when its p-value, (1 + count) / (perms + 1), is at most 1 - level (compared without float noise)."""
    return 1 + count <= (1.0 - level) * (perms + 1) * (1.0 + 1e-9)


def _randomization_range(cells: list, t: float, c: float, level: float, perms: int, seed: int) -> tuple:
    """The saving range by inverting a randomization test. For a candidate cost ratio r = 1 - s0, a Junyir session would have cost 1 / r times
    as much without Junyir; relabelling the sessions of each user (keeping the number of Junyir sessions of each user) then gives the exact
    distribution of z = (T - r C) / (T + r C), T and C the user-averaged arm means. The range is the set of r that a test of size 1 - level
    does not reject, with the same permutations for every r. Valid when the saving is the same fraction in every session."""
    import numpy as np

    rng = np.random.default_rng(seed)
    y = np.concatenate([np.concatenate([a[1], a[0]]) for a in cells])
    is_c = np.concatenate([np.r_[np.zeros(len(a[1]), bool), np.ones(len(a[0]), bool)] for a in cells])
    ns = np.array([len(a[0]) + len(a[1]) for a in cells])
    ks = np.array([len(a[0]) for a in cells], float)
    starts = np.r_[0, np.cumsum(ns)[:-1]]
    if perms * len(y) > MAX_PERMUTED_CELLS:
        raise ValueError("too many sessions for this many permutations")
    labels = np.zeros((perms, len(y)), bool)
    for st, n, k in zip(starts, ns, ks.astype(int)):
        keys = rng.random((perms, n))
        labels[:, st:st + n] = keys <= np.partition(keys, k - 1, axis=1)[:, k - 1:k]

    def z_stat(lab: np.ndarray, r: float, y0: np.ndarray) -> np.ndarray:
        tr = np.add.reduceat(np.where(lab, r * y0, 0.0), starts, axis=1) / ks
        co = np.add.reduceat(np.where(lab, 0.0, y0), starts, axis=1) / (ns - ks)
        big_t, big_c = tr.mean(axis=1), co.mean(axis=1)
        den = big_t + r * big_c
        return np.where(den > 0, (big_t - r * big_c) / np.where(den > 0, den, 1.0), 0.0)

    def accepted(r: float) -> bool:
        y0 = np.where(is_c, y / r, y)
        z0 = abs(float(z_stat(is_c[None, :], r, y0)[0]))
        count = int(np.sum(np.abs(z_stat(labels, r, y0)) >= z0 - 1e-12))
        return not _rejects(count, perms, level)

    # Test the no-effect ratio directly. Grid interpolation can otherwise exclude zero
    # even with identical costs when the two arm means round differently.
    grid = sorted(set(RATIO_GRID) | {1.0, min(max(t / c, RATIO_GRID[0]), RATIO_GRID[-1])})
    ok = [accepted(r) for r in grid]
    if not any(ok):                          # the estimate lies beyond the grid (Junyir cost below 2% of solo): report the grid edge
        edge = 100.0 * (1.0 - grid[0 if t / c < grid[0] else -1])
        return edge, edge
    i_lo, i_hi = ok.index(True), len(ok) - 1 - ok[::-1].index(True)
    r_lo, r_hi = grid[0], grid[-1]
    if i_lo > 0:
        a, b = grid[i_lo - 1], grid[i_lo]                    # a rejected, b accepted
        for _ in range(BISECT_STEPS):
            m = (a * b) ** 0.5
            a, b = (a, m) if accepted(m) else (m, b)
        r_lo = b
    if i_hi < len(grid) - 1:
        a, b = grid[i_hi], grid[i_hi + 1]                    # a accepted, b rejected
        for _ in range(BISECT_STEPS):
            m = (a * b) ** 0.5
            a, b = (m, b) if accepted(m) else (a, m)
        r_hi = a
    return 100.0 * (1.0 - r_hi), 100.0 * (1.0 - r_lo)


def estimate_saving(records: list, currency: str = "total", level: float = 0.90, draws: int | None = None, seed: int = 0,
                    method: str = "randomization") -> dict:
    """The saving in percent (1 - Junyir / solo, per task) with its range. ``u_pct`` is the larger distance from the estimate to an end
    of the range, the u of (S +- u)%. ``method``: "randomization" (default: inversion of a randomization test, ``draws`` permutations, default 999;
    exact for any cost distribution when the saving is the same fraction in every session) or "bootstrap" (percentile bootstrap, ``draws``
    resamples, default 1000; undercovers on heavy-tailed costs, kept for comparison)."""
    import numpy as np

    if not 0.0 < level < 1.0:
        raise ValueError("level must be strictly between 0 and 1")
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}")
    cells = _cells(records, currency)
    t = float(np.mean([c[0].mean() for c in cells]))
    c = float(np.mean([c[1].mean() for c in cells]))
    if c <= 0:
        raise ValueError("the solo arm has no cost")
    if math.isclose(t, c, rel_tol=1e-14):
        t = c  # Do not display a signed difference caused only by floating-point summation.
    s = 100.0 * (1.0 - t / c)
    if method == "randomization":
        lo, hi = _randomization_range(cells, t, c, level, 999 if draws is None else draws, seed)
    else:
        draws = 1000 if draws is None else draws
        rng = np.random.default_rng(seed)
        bt = np.mean([a[0][rng.integers(0, len(a[0]), (draws, len(a[0])))].mean(axis=1) for a in cells], axis=0)
        bc = np.mean([a[1][rng.integers(0, len(a[1]), (draws, len(a[1])))].mean(axis=1) for a in cells], axis=0)
        ok = bc > 0
        boot = 100.0 * (1.0 - bt[ok] / bc[ok])
        lo, hi = np.percentile(boot, [50.0 * (1.0 - level), 100.0 - 50.0 * (1.0 - level)])
    return {"currency": currency, "method": method, "saving_pct": s, "low_pct": float(lo), "high_pct": float(hi),
            "u_pct": float(max(s - lo, hi - s)), "level": level, "users": len(cells),
            "sessions": {"junyir": sum(len(a[0]) for a in cells), "solo": sum(len(a[1]) for a in cells)}}


def format_saving(res: dict) -> str:
    """The estimate in the form (S +- u)%, with the sign of the range checked: a range that includes 0 is flagged."""
    s = f"({res['saving_pct']:.0f} ± {res['u_pct']:.0f})%"
    return s + (" (not distinguishable from 0)" if res["low_pct"] <= 0.0 <= res["high_pct"] else "")

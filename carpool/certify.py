"""Certify that a cheaper plan is as good as direct calls: a paired non-inferiority test on the records where the two disagree.

The fixed rules this replaces ("within 2 records", "at least 30 records") carry no error rate. Here the question is statistical:
with a one-sided confidence level `1 - alpha`, is the plan's accuracy at most `margin` below direct's on the same records?

Notation, for one comparison on `n` records (plan versus direct, same records, answers scored right or wrong):

    a  both right          b  plan wrong, direct right (the plan *lost* the record)
    d  both wrong          c  plan right, direct wrong (the plan *gained* it)

The accuracy difference is `D = (c - b) / n` (plan minus direct); only `b` and `c` move it. Records are the sample; the models'
own run-to-run randomness is not part of the test (a repeated direct run shows how large it is).

Public API:

- `paired_counts(plan_ok, direct_ok)` -> `(a, b, c, d)`
- `newcombe_bounds(a, b, c, d, alpha)` and `tango_bounds(b, c, n, alpha)` -> one-sided `(lower, upper)` bounds on `D`, each at `1 - alpha`
- `noninferiority(a, b, c, d, margin, alpha, method)` -> `Verdict` (`non-inferior`, `inferior` or `inconclusive`)
- `required_n(discordance, margin, true_diff, alpha, power)` and `simulated_power(...)`
- `ConfidenceSequence`, `sequential_replay(diffs, margin, alpha)`: an anytime-valid version that can stop early
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from statistics import NormalDist
from typing import Optional, Sequence

_N01 = NormalDist()


def z_one_sided(alpha: float) -> float:
    """The normal quantile for a one-sided test at level `alpha` (1.6449 for 0.05)."""
    if not 0 < alpha < 0.5:
        raise ValueError("alpha must be in (0, 0.5)")
    return _N01.inv_cdf(1 - alpha)


def paired_counts(plan_ok: Sequence[bool], direct_ok: Sequence[bool]) -> tuple[int, int, int, int]:
    """(a, b, c, d) = (both right, plan wrong/direct right, plan right/direct wrong, both wrong)."""
    if len(plan_ok) != len(direct_ok):
        raise ValueError("plan and direct must be scored on the same records")
    a = b = c = d = 0
    for p, q in zip(plan_ok, direct_ok):
        if p and q:
            a += 1
        elif q:
            b += 1
        elif p:
            c += 1
        else:
            d += 1
    return a, b, c, d


def _check(a: int, b: int, c: int, d: int) -> int:
    if min(a, b, c, d) < 0:
        raise ValueError("counts must be non-negative")
    return a + b + c + d


def wilson(x: float, n: float, z: float) -> tuple[float, float]:
    """Wilson score interval for a proportion x/n at normal quantile z."""
    if n <= 0:
        return 0.0, 1.0
    p = x / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def newcombe_bounds(a: int, b: int, c: int, d: int, alpha: float = 0.05) -> tuple[float, float]:
    """One-sided `1 - alpha` lower and upper bounds on D = acc(plan) - acc(direct), Newcombe's hybrid score method for paired
    proportions (Newcombe 1998, method 10): Wilson intervals for the two accuracies, combined with the estimated correlation phi of the
    pairing. The two bounds are the ends of a two-sided `1 - 2*alpha` interval; each alone is one-sided at `1 - alpha`."""
    n = _check(a, b, c, d)
    if n == 0:
        return -1.0, 1.0
    z = z_one_sided(alpha)
    # Newcombe's table, first variable = plan: n11 both right, n12 plan right/direct wrong (= c), n21 plan wrong/direct right (= b), n22 both wrong
    n11, n12, n21, n22 = a, c, b, d
    p1, p2 = (n11 + n12) / n, (n11 + n21) / n
    l1, u1 = wilson(n11 + n12, n, z)
    l2, u2 = wilson(n11 + n21, n, z)
    A = (n11 + n12) * (n21 + n22) * (n11 + n21) * (n12 + n22)
    B = n11 * n22 - n12 * n21
    C = B - n / 2 if B > n / 2 else (0.0 if B >= 0 else B)
    phi = C / math.sqrt(A) if A > 0 else 0.0
    theta = p1 - p2
    lo = theta - math.sqrt(max(0.0, (p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2))
    hi = theta + math.sqrt(max(0.0, (u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2))
    return max(-1.0, lo), min(1.0, hi)


def newcombe_unpaired(x1: int, n1: int, x2: int, n2: int, alpha: float = 0.05) -> tuple[float, float]:
    """One-sided `1 - alpha` lower and upper bounds on p1 - p2 for two independent samples (x1 of n1, x2 of n2), Newcombe's
    hybrid score method for unpaired proportions (Newcombe 1998, method 10). For randomized arms that are not paired, such as
    Claude Code sessions split by a per-session coin."""
    if not (0 <= x1 <= n1 and 0 <= x2 <= n2):
        raise ValueError("need 0 <= x <= n in both samples")
    if n1 == 0 or n2 == 0:
        return -1.0, 1.0
    z = z_one_sided(alpha)
    p1, p2 = x1 / n1, x2 / n2
    l1, u1 = wilson(x1, n1, z)
    l2, u2 = wilson(x2, n2, z)
    lo = p1 - p2 - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    hi = p1 - p2 + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return max(-1.0, lo), min(1.0, hi)


def _tango_z(b: int, c: int, n: int, delta0: float) -> float:
    """Tango's score statistic for H0: D = delta0 (D = P(gained) - P(lost)); the restricted MLE has a closed form."""
    r = n - b - c
    S = c * (1 - delta0) + b * (1 - 3 * delta0) - 2 * r * delta0
    disc = S * S + 8 * n * b * delta0 * (1 - delta0)
    q = (S + math.sqrt(max(0.0, disc))) / (4 * n)
    q = min(max(q, max(0.0, -delta0)), (1 - delta0) / 2)
    var = n * (2 * q + delta0 * (1 - delta0))
    num = c - b - n * delta0
    if var <= 0:
        return 0.0 if num == 0 else math.copysign(math.inf, num)
    return num / math.sqrt(var)


def tango_bounds(b: int, c: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """One-sided `1 - alpha` bounds on D from inverting Tango's score test (Tango 1998). Uses only `b`, `c` and `n`."""
    if n <= 0:
        return -1.0, 1.0
    if b + c > n or min(b, c) < 0:
        raise ValueError("b + c cannot exceed n")
    z = z_one_sided(alpha)
    theta = (c - b) / n

    def root(lo: float, hi: float, target: float, decreasing: bool = True) -> float:
        for _ in range(80):
            mid = (lo + hi) / 2
            if (_tango_z(b, c, n, mid) > target) == decreasing:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    # Z falls as delta0 rises: the lower bound is where Z = +z (below theta), the upper bound where Z = -z (above theta)
    lower = -1.0 if _tango_z(b, c, n, -1.0) <= z else root(-1.0, theta, z)
    upper = 1.0 if _tango_z(b, c, n, 1.0) >= -z else root(theta, 1.0, -z)
    return lower, upper


@dataclass(frozen=True)
class Verdict:
    n: int
    a: int
    b: int
    c: int
    d: int
    difference: float            # plan minus direct, in absolute share of records
    lower: float                 # one-sided 1 - alpha lower bound on the difference
    upper: float                 # one-sided 1 - alpha upper bound
    margin: float
    alpha: float
    method: str
    call: str                    # "non-inferior" | "inferior" | "inconclusive"

    @property
    def non_inferior(self) -> bool:
        return self.call == "non-inferior"

    def as_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def noninferiority(a: int, b: int, c: int, d: int, margin: float, alpha: float = 0.05, method: str = "newcombe") -> Verdict:
    """Is the plan at most `margin` (absolute share, 0.02 = 2 points) below direct? One-sided at `1 - alpha`.

    - `non-inferior`: the lower bound on the difference is above `-margin` (the plan is not worse than the margin);
    - `inferior`: the upper bound is below `-margin` (the plan is worse than the margin);
    - `inconclusive`: the records do not decide.

    `method`: `newcombe` (default), `tango`, or `conservative` (non-inferior only if both certify, inferior only if both
    show it). With no records the answer is `inconclusive`."""
    if not 0 < margin < 1:
        raise ValueError("margin must be in (0, 1)")
    n = _check(a, b, c, d)
    nl, nu = newcombe_bounds(a, b, c, d, alpha)
    tl, tu = tango_bounds(b, c, n, alpha)
    if method == "newcombe":
        lo, hi = nl, nu
    elif method == "tango":
        lo, hi = tl, tu
    elif method == "conservative":
        lo, hi = min(nl, tl), max(nu, tu)
    else:
        raise ValueError("method must be newcombe, tango or conservative")
    call = "non-inferior" if lo > -margin else "inferior" if hi < -margin else "inconclusive"
    return Verdict(n, a, b, c, d, (c - b) / n if n else 0.0, lo, hi, margin, alpha, method, call)


# ------------------------------------------------------------------------------------------ sample size and power
def required_n(discordance: float, margin: float, true_diff: float = 0.0, alpha: float = 0.05, power: float = 0.80) -> int:
    """Records needed to certify non-inferiority at `margin` with probability `power`, when the true difference is `true_diff`
    and `discordance` is the share of records on which plan and direct disagree (`b + c` over `n`).

    n = ((z_alpha * sqrt(p - m^2) + z_beta * sqrt(p - d^2)) / (m + d))^2 for a paired difference (a Wald-type approximation, as in
    Lu and Bean 1995, Nam 1997). It is an approximation: `simulated_power` measures the power of the actual test at this n."""
    p, m, d = discordance, margin, true_diff
    if not 0 < p <= 1:
        raise ValueError("discordance must be in (0, 1]")
    if m <= 0:
        raise ValueError("margin must be positive")
    if m + d <= 0:
        raise ValueError("true difference must be above -margin, or no sample certifies it")
    if p < m * m or p < d * d:
        raise ValueError("discordance cannot be below margin^2 or true_diff^2")
    za, zb = z_one_sided(alpha), _N01.inv_cdf(power)
    n = ((za * math.sqrt(p - m * m) + zb * math.sqrt(p - d * d)) / (m + d)) ** 2
    return max(1, math.ceil(n - 1e-9))


def draw_table(rng: random.Random, n: int, discordance: float, true_diff: float, accuracy: float = 0.9) -> tuple[int, int, int, int]:
    """One simulated table: `discordance` share of records disagree, split so that D = true_diff; the concordant records are
    both right with probability `accuracy`."""
    p_lost, p_gain = (discordance - true_diff) / 2, (discordance + true_diff) / 2
    if p_lost < 0 or p_gain < 0 or discordance > 1:
        raise ValueError("discordance and true_diff are inconsistent")
    a = b = c = d = 0
    for _ in range(n):
        u = rng.random()
        if u < p_lost:
            b += 1
        elif u < p_lost + p_gain:
            c += 1
        elif rng.random() < accuracy:
            a += 1
        else:
            d += 1
    return a, b, c, d


def simulated_power(n: int, discordance: float, margin: float, true_diff: float = 0.0, alpha: float = 0.05, method: str = "newcombe",
                    sims: int = 2000, seed: int = 0, accuracy: float = 0.9) -> float:
    """Share of simulated tables (same `discordance` and `true_diff`) on which `noninferiority` certifies at `margin`."""
    rng = random.Random(seed)
    hit = 0
    for _ in range(sims):
        hit += noninferiority(*draw_table(rng, n, discordance, true_diff, accuracy), margin, alpha, method).non_inferior
    return hit / sims


def coverage(n: int, discordance: float, true_diff: float, alpha: float = 0.05, method: str = "newcombe", sims: int = 2000,
             seed: int = 0, accuracy: float = 0.9) -> float:
    """Simulated coverage of the one-sided lower bound: share of tables whose lower bound is at or below the true difference."""
    rng = random.Random(seed)
    hit = 0
    for _ in range(sims):
        a, b, c, d = draw_table(rng, n, discordance, true_diff, accuracy)
        lo = {"newcombe": newcombe_bounds(a, b, c, d, alpha)[0], "tango": tango_bounds(b, c, n, alpha)[0]}.get(method)
        if lo is None:
            lo = min(newcombe_bounds(a, b, c, d, alpha)[0], tango_bounds(b, c, n, alpha)[0])
        hit += lo <= true_diff + 1e-12
    return hit / sims


# ------------------------------------------------------------------------------------------ sequential
class ConfidenceSequence:
    """An anytime-valid confidence sequence for D, the mean of the per-record difference x_i = [plan right] - [direct right] in {-1, 0, 1}.

    The hedged-capital betting confidence sequence of Waudby-Smith and Ramdas (2024) with predictable plug-in empirical-Bernstein bets:
    with Y = (x + 1) / 2 in [0, 1], a candidate mean m is excluded from below when the capital of a bettor wagering that the mean is above m reaches
    `1 / alpha` (and from above symmetrically). Valid at **every** record at once: stop whenever the bounds decide, with no penalty for
    looking, at the price of wider bounds than the fixed-sample test. Bounds are on a grid of step `2 * step` for D, rounded outward, and
    intersected over time. One-sided `1 - alpha` for each of the two bounds."""

    def __init__(self, alpha: float = 0.05, step: float = 0.001, cap: float = 0.5):
        if not 0 < alpha < 1 or step <= 0 or step >= 0.5:
            raise ValueError("alpha in (0, 1) and 0 < step < 0.5")
        self.alpha, self.cap = alpha, cap
        self.m = [j * step for j in range(int(round(1 / step)) + 1)]
        self.logk_plus = [0.0] * len(self.m)
        self.logk_minus = [0.0] * len(self.m)
        self.t = 0
        self._sum, self._ssq = 0.0, 0.0       # for the plug-in mean and variance
        self._var = 0.25
        self.lower, self.upper = -1.0, 1.0    # bounds on D, running intersection
        self._thr = math.log(1 / alpha)

    def update(self, x: int) -> tuple[float, float]:
        if x not in (-1, 0, 1):
            raise ValueError("x must be -1, 0 or 1")
        y = (x + 1) / 2
        self.t += 1
        t = self.t
        lam = math.sqrt(2 * self._thr / (self._var * t * math.log(1 + t)))
        for j, m in enumerate(self.m):
            lp = lam if m <= 0 else min(lam, self.cap / m)
            lm = lam if m >= 1 else min(lam, self.cap / (1 - m))
            self.logk_plus[j] += math.log(1 + lp * (y - m))
            self.logk_minus[j] += math.log(1 - lm * (y - m))
        mu = (0.5 + self._sum + y) / (t + 1)         # the plug-in estimates for the next bet include this record
        self._sum += y
        self._ssq += (y - mu) ** 2
        self._var = max((0.25 + self._ssq) / (t + 1), 1e-6)
        # lower bound: the first grid point from below that is not excluded; step one grid point back to round outward
        lo_y = 0.0
        for j, m in enumerate(self.m):
            if self.logk_plus[j] < self._thr:
                lo_y = self.m[max(j - 1, 0)]
                break
        hi_y = 1.0
        for j in range(len(self.m) - 1, -1, -1):
            if self.logk_minus[j] < self._thr:
                hi_y = self.m[min(j + 1, len(self.m) - 1)]
                break
        self.lower = max(self.lower, 2 * lo_y - 1)
        self.upper = min(self.upper, 2 * hi_y - 1)
        return self.lower, self.upper


@dataclass(frozen=True)
class SequentialResult:
    margin: float
    stopped_at: Optional[int]    # 1-based record at which the sequence decided, None if it never did
    call: str                    # "non-inferior" | "inferior" | "inconclusive" (never decided on these records)
    lower: float                 # the bounds at the stopping record (or at the last record)
    upper: float
    n: int


def sequential_trajectory(diffs: Sequence[int], alpha: float = 0.05, step: float = 0.001) -> list[tuple[float, float]]:
    """The running (lower, upper) bounds on D after each record."""
    cs = ConfidenceSequence(alpha, step)
    return [cs.update(int(x)) for x in diffs]


def decide_trajectory(traj: Sequence[tuple[float, float]], margin: float) -> SequentialResult:
    """Stop at the first record where the lower bound is above -margin (certify) or the upper bound is below -margin (inferior)."""
    for i, (lo, hi) in enumerate(traj, 1):
        if lo > -margin:
            return SequentialResult(margin, i, "non-inferior", lo, hi, len(traj))
        if hi < -margin:
            return SequentialResult(margin, i, "inferior", lo, hi, len(traj))
    lo, hi = traj[-1] if traj else (-1.0, 1.0)
    return SequentialResult(margin, None, "inconclusive", lo, hi, len(traj))


def sequential_replay(plan_ok: Sequence[bool], direct_ok: Sequence[bool], margin: float, alpha: float = 0.05, step: float = 0.001) -> SequentialResult:
    """Replay saved per-record outcomes in the given order and report when (and how) the confidence sequence decides."""
    if len(plan_ok) != len(direct_ok):
        raise ValueError("plan and direct must be scored on the same records")
    diffs = [int(p) - int(q) for p, q in zip(plan_ok, direct_ok)]
    return decide_trajectory(sequential_trajectory(diffs, alpha, step), margin)


# ------------------------------------------------------------------------------------------ saved replay reports
def checked_paired_counts(
    n: int, direct_correct: int, plan_correct: int, regressions: list[str], improvements: list[str]
) -> tuple[int, int, int, int]:
    """Reconstruct the table from complete paired evidence and check both reported totals."""
    if type(n) is not int or n <= 0 or any(
        type(correct) is not int or not 0 <= correct <= n for correct in (direct_correct, plan_correct)
    ):
        raise ValueError("invalid paired sample size or correctness counts")
    for ids in (regressions, improvements):
        if not isinstance(ids, list) or not all(isinstance(record, str) for record in ids):
            raise ValueError("paired evidence requires explicit regression and improvement ID lists")
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate IDs in paired evidence")
    if set(regressions).intersection(improvements):
        raise ValueError("paired evidence lists overlap")
    b, c = len(regressions), len(improvements)
    a = direct_correct - b
    d = n - a - b - c
    if a < 0 or d < 0 or a + c != plan_correct:
        raise ValueError("paired evidence does not reconcile with the reported correctness counts")
    return a, b, c, d


def certify_report(report: dict, margins: Sequence[float] = (0.02, 0.03, 0.05), alpha: float = 0.05, min_saving: float = 0.60) -> list[dict]:
    """Score every plan of a saved `carpool replay --json` report against its direct row with the paired test. No model calls.

    Per plan: the paired counts (from the row's regressions and improvements), the one-sided bounds on the accuracy difference, the call at each margin,
    the records needed to certify each margin if the plan is exactly as good (at the observed discordance), what certifying costs in direct runs over the
    report's records, and the production records after which the plan's saving has paid for it."""
    z_one_sided(alpha)
    if not margins or any(not 0 < margin < 1 for margin in margins):
        raise ValueError("margins must be in (0, 1)")
    if not 0 <= min_saving <= 1:
        raise ValueError("minimum saving must be in [0, 1]")
    rows = [r for r in report["rows"] if r.get("cache_state") != "warm"]
    baselines = [r for r in rows if r["plan"] == "direct" and r.get("cache_state") == "none"]
    if len(baselines) != 1:
        raise ValueError("the report must have one uncached direct row")
    direct = baselines[0]
    n = direct["n"]
    for r in rows:
        if (type(n) is not int or n <= 0 or r.get("n") != n or r.get("labeled_n") != n
                or r.get("quality_basis") != "expected answers"):
            raise ValueError("certification requires a replay report with expected answers for every held-out record")
    direct_cost = direct.get("cost_usd")
    s_per = direct_cost / n if direct_cost is not None else None
    out = []
    for r in rows:
        if r is direct:
            continue
        a, b, c, d = checked_paired_counts(
            n, direct.get("correct"), r.get("correct"), r.get("regressions"), r.get("improvements")
        )
        row = {"plan": r["plan"], "n": r["n"], "lost": b, "gained": c, "difference": round((c - b) / r["n"], 4), "calls": {}, "required_records": {}}
        plan_cost = r.get("cost_usd")
        saving = 1 - plan_cost / direct_cost if plan_cost is not None and direct_cost else None
        row["saving"] = None if saving is None else round(saving, 4)
        h_per = plan_cost / n if plan_cost is not None else None
        for m in margins:
            v = noninferiority(a, b, c, d, m, alpha, "conservative")
            key = f"{m:.1%}"
            row["calls"][key] = v.call
            row.setdefault("lower", round(v.lower, 4))
            row.setdefault("upper", round(v.upper, 4))
            p = (b + c) / r["n"]
            if p > 0:
                rn = required_n(max(p, m * m + 1e-9), m)
                estimate = {"n": rn, "x_this_report": round(rn / n, 1),
                            "cost_in_direct_runs_of_this_report": None, "break_even_production_records": None}
                if s_per and h_per is not None:
                    total = rn * (s_per + h_per)
                    estimate["cost_in_direct_runs_of_this_report"] = round(total / (n * s_per), 1)
                    if s_per > h_per:
                        estimate["break_even_production_records"] = math.ceil(total / (s_per - h_per))
                row["required_records"][key] = estimate
        row["works"] = {k: bool(v == "non-inferior" and saving is not None and saving >= min_saving) for k, v in row["calls"].items()}
        out.append(row)
    return out


# --------------------------------------------------------------------- exact binomial proportion bound
def clopper_pearson_upper(k: int, n: int, delta: float = 0.10) -> float:
    """One-sided `1 - delta` Clopper-Pearson upper bound on a binomial proportion after `k` events in `n` trials (exact, by bisection on the binomial tail)."""
    if n <= 0:
        return 1.0
    if k >= n:
        return 1.0
    if not 0 <= k:
        raise ValueError("k must be non-negative")

    def tail(p: float) -> float:           # P(X <= k | p)
        if p <= 0:
            return 1.0
        if p >= 1:
            return 0.0
        q = 1 - p
        # sum of the lower tail in log space for stability
        total = 0.0
        for i in range(k + 1):
            total += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log(q))
        return total

    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if tail(mid) > delta:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ------------------------------------------------------------------------------------------ bounded-mean test (judge scores, several reference draws)
@dataclass(frozen=True)
class MeanVerdict:
    n: int
    mean: float
    lower: float
    upper: float
    margin: float
    alpha: float
    method: str
    call: str                      # "non-inferior" | "inferior" | "inconclusive"

    @property
    def non_inferior(self) -> bool:
        return self.call == "non-inferior"

    def as_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def _t_quantile(df: int, alpha: float) -> float:
    """Upper `alpha` quantile of Student's t (Cornish-Fisher expansion of the normal quantile; error below 1e-3 for df >= 10)."""
    z = z_one_sided(alpha)
    g1 = (z ** 3 + z) / 4
    g2 = (5 * z ** 5 + 16 * z ** 3 + 3 * z) / 96
    g3 = (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / 384
    return z + g1 / df + g2 / df ** 2 + g3 / df ** 3


def mean_bounds(xs: Sequence[float], alpha: float = 0.05, method: str = "t", lo: float = -1.0, hi: float = 1.0) -> tuple[float, float]:
    """One-sided `1 - alpha` bounds on the mean of values in [lo, hi]: `t` (Student, approximate), `eb` (the empirical-Bernstein bound of Maurer and
    Pontil 2009, valid for any distribution on the range, wider), `conservative` (the wider of the two) or `betting` (the valid betting bound, see `betting_bounds`)."""
    n = len(xs)
    if n < 2:
        return lo, hi
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    t_half = _t_quantile(n - 1, alpha) * math.sqrt(var / n)
    r = hi - lo
    ln = math.log(2 / alpha)
    # Maurer-Pontil on y = (x - lo) / r in [0, 1]: eps = sqrt(2 V ln(2/delta) / n) + 7 ln(2/delta) / (3 (n - 1))
    eb_half = r * (math.sqrt(2 * (var / (r * r)) * ln / n) + 7 * ln / (3 * (n - 1)))
    if method == "betting":
        return betting_bounds(xs, alpha, lo, hi)
    half = {"t": t_half, "eb": eb_half, "conservative": max(t_half, eb_half)}.get(method)
    if half is None:
        raise ValueError("method must be t, eb, conservative or betting")
    return max(lo, m - half), min(hi, m + half)


def _log_capital(ys: Sequence[float], m: float, side: int, alpha: float, cap: float = 0.5) -> float:
    """log of the capital of a plug-in betting strategy against the claim mean = m (side +1: that the mean is above m, -1: below)."""
    n = len(ys)
    thr = math.log(1 / alpha)
    s1, ssq, logk = 0.5, 0.25, 0.0
    for i, y in enumerate(ys):
        mu_hat = s1 / (i + 1.0 + 0.0) if i else 0.5
        var = max(ssq / (i + 1.0), 1e-3) if i else 0.25
        lam = math.sqrt(2 * thr / (var * n))
        room = (m if side > 0 else 1 - m)
        lam = min(lam, cap / room) if room > 0 else 0.0
        logk += math.log(1 + side * lam * (y - m))
        s1 += y
        ssq += (y - mu_hat) ** 2
    return logk


def betting_bounds(xs: Sequence[float], alpha: float = 0.05, lo: float = -1.0, hi: float = 1.0, orders: int = 25, step: float = 0.002) -> tuple[float, float]:
    """One-sided `1 - alpha` bounds on the mean of values in [lo, hi], valid for **any** distribution on the range at the given sample size: the
    hedged-capital betting bound of Waudby-Smith and Ramdas (2024) with predictable plug-in bets, the capital **averaged over `orders` fixed random
    orders** of the records (an average of e-values is an e-value, so validity is kept and the dependence on the record order is lost)."""
    n = len(xs)
    if n < 2:
        return lo, hi
    r = hi - lo
    ys = [(x - lo) / r for x in xs]
    rng = random.Random(12345)
    perms = []
    for _ in range(orders):
        p = ys[:]
        rng.shuffle(p)
        perms.append(p)
    thr = math.log(1 / alpha)

    def capital(m: float, side: int) -> float:
        logs = [_log_capital(p, m, side, alpha) for p in perms]
        top = max(logs)
        return top + math.log(sum(math.exp(v - top) for v in logs) / len(logs))

    # the capital against "mean <= m" falls as m grows, against "mean >= m" it falls as m shrinks: bisection, rounded outward
    a_, b_ = 0.0, 1.0                                   # largest rejected m for the lower bound
    while b_ - a_ > step:
        mid = (a_ + b_) / 2
        a_, b_ = (mid, b_) if capital(mid, +1) >= thr else (a_, mid)
    lower_y = a_
    a_, b_ = 0.0, 1.0                                   # smallest rejected m for the upper bound
    while b_ - a_ > step:
        mid = (a_ + b_) / 2
        a_, b_ = (a_, mid) if capital(mid, -1) >= thr else (mid, b_)
    upper_y = b_
    return lo + r * lower_y, lo + r * upper_y


def noninferiority_mean(xs: Sequence[float], margin: float, alpha: float = 0.05, method: str = "conservative") -> MeanVerdict:
    """Is the mean of per-record differences `xs` (plan minus reference, each in [-1, 1]) above `-margin`? One-sided `1 - alpha`.
    Use it for a judge's preference score, or for a plan's correctness minus the mean correctness of several reference draws.
    The default is the conservative bound: the Student bound alone is degenerate when the values have no variance (all zero)."""
    if margin <= 0:
        raise ValueError("margin must be positive")
    n = len(xs)
    lo, hi = mean_bounds(xs, alpha, method)
    m = sum(xs) / n if n else 0.0
    call = "non-inferior" if lo > -margin else "inferior" if hi < -margin else "inconclusive"
    return MeanVerdict(n, m, lo, hi, margin, alpha, method, call)


# ------------------------------------------------------------------------------------------ certificates that label only the disagreements
@dataclass(frozen=True)
class DisagreementResult:
    n: int
    n_disagree: int
    labelled: int
    difference: float            # (gained - lost) / n over the labelled records scaled to all disagreements: the point estimate
    lower: float
    upper: float
    margin: float
    alpha: float
    method: str                  # "sequential" or "full"
    call: str
    stopped_early: bool

    @property
    def non_inferior(self) -> bool:
        return self.call == "non-inferior"

    def as_dict(self) -> dict:
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def _prod_lower(pi_lo: float, pi_hi: float, mu_lo: float) -> float:
    return pi_hi * mu_lo if mu_lo < 0 else pi_lo * mu_lo


def _prod_upper(pi_lo: float, pi_hi: float, mu_hi: float) -> float:
    return pi_hi * mu_hi if mu_hi > 0 else pi_lo * mu_hi


def certify_disagreements(ids: Sequence, plan: dict, direct: dict, label, margin: float, alpha: float = 0.05, equal=None,
                          seed: int = 0, sequential: bool = True, step: float = 0.002) -> DisagreementResult:
    """Non-inferiority of `plan` against `direct` that asks for correctness labels **only where the two answers differ**.

    Where `equal(plan[i], direct[i])` the scored correctness is identical, so the record contributes exactly 0 to the difference without a label. `label(i)` returns
    `(plan_correct, direct_correct)` and is called only for disagreeing records. Writing `D = pi * mu` (`pi` the chance that answers differ, `mu` the mean difference given
    that they differ):
    - `sequential=True`: records are labelled in a random order, `mu` is bounded by the anytime-valid betting sequence (`ConfidenceSequence`) at error `alpha / 3`, `pi` by a
      Wilson bound at `alpha / 3` on each side, and labelling stops as soon as the bound on `D` decides (so the labels used are at most the number of disagreements);
    - `sequential=False`: every disagreement is labelled and Tango's bound on `(lost, gained, n)` is used (Newcombe's needs the correctness of the agreeing records).
    `equal` must be a property of the answer values that the scorer respects (equal values must score equal)."""
    equal = equal or (lambda a, b: a == b)
    ids = list(ids)
    n = len(ids)
    if n == 0:
        raise ValueError("no records")
    delta = [i for i in ids if not equal(plan[i], direct[i])]
    N = len(delta)
    rng = random.Random(seed)
    order = delta[:]
    rng.shuffle(order)
    if not sequential:
        b = c = 0
        for i in order:
            p_ok, d_ok = label(i)
            b += (not p_ok) and bool(d_ok)
            c += bool(p_ok) and not d_ok
        lo, hi = tango_bounds(b, c, n, alpha)
        call = "non-inferior" if lo > -margin else "inferior" if hi < -margin else "inconclusive"
        return DisagreementResult(n, N, N, (c - b) / n, lo, hi, margin, alpha, "full", call, False)
    z = z_one_sided(alpha / 3)
    pi_lo, pi_hi = wilson(N, n, z)
    cs = ConfidenceSequence(alpha / 3, step)
    xs = []
    lo, hi = _prod_lower(pi_lo, pi_hi, -1.0), _prod_upper(pi_lo, pi_hi, 1.0)         # nothing labelled yet: mu anywhere in [-1, 1]
    call, stopped = "inconclusive", False
    if lo > -margin:
        call = "non-inferior"
    for t, i in enumerate(order, 1):
        if call != "inconclusive":
            stopped = True
            break
        p_ok, d_ok = label(i)
        x = int(bool(p_ok)) - int(bool(d_ok))
        xs.append(x)
        mu_lo, mu_hi = cs.update(x)
        lo, hi = _prod_lower(pi_lo, pi_hi, mu_lo), _prod_upper(pi_lo, pi_hi, mu_hi)
        if lo > -margin:
            call = "non-inferior"
        elif hi < -margin:
            call = "inferior"
    stopped = stopped or (call != "inconclusive" and len(xs) < N)
    est = (N / n) * (sum(xs) / len(xs)) if xs else 0.0
    return DisagreementResult(n, N, len(xs), est, lo, hi, margin, alpha, "sequential", call, stopped)

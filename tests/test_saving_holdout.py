"""The randomized holdout of junyir.saving_holdout: the coin, the log line, the saving and its range."""
from __future__ import annotations

import functools
import inspect

import numpy as np
import pytest

from junyir import saving_holdout as sh

_boot = functools.partial(sh.estimate_saving, method="bootstrap")


def _recs(rows):
    """rows: (user, arm, tasks, total tokens)."""
    return [sh.record(arm, tasks, uncached=total, user=user) for user, arm, tasks, total in rows]


def test_assign_is_deterministic_and_balanced():
    a = [sh.assign("salt", str(k)) for k in range(4000)]
    assert a == [sh.assign("salt", str(k)) for k in range(4000)]
    assert 0.47 < np.mean(a) < 0.53
    assert 0.17 < np.mean([sh.assign("salt", str(k), 0.2) for k in range(4000)]) < 0.23
    assert a != [sh.assign("other", str(k)) for k in range(4000)]
    assert np.mean([x == y for x, y in zip(a, [sh.assign("other", str(k)) for k in range(4000)])]) < 0.55


@pytest.mark.parametrize("share", [0.0, 1.0, -0.1, 1.5])
def test_assign_rejects_bad_share(share):
    with pytest.raises(ValueError):
        sh.assign("s", "k", share)


def test_record_validates_and_holds_counts_only():
    r = sh.record("junyir", 3, calls=5, uncached=10, cache_read=20, output=30, usd=1.5, user="u")
    assert set(r) == {"arm", "tasks", "user", "calls", "uncached", "cache_read", "output", "usd"}
    for bad in ({"arm": "x", "tasks": 1}, {"arm": "solo", "tasks": 0}, {"arm": "solo", "tasks": 1, "output": -1}, {"arm": "solo", "tasks": 1, "usd": -0.1}):
        with pytest.raises(ValueError):
            sh.record(**bad)


def test_session_cost_by_currency():
    r = sh.record("solo", 2, calls=7, uncached=1, cache_read=20, output=300, usd=4.0)
    assert sh.session_cost(r, "total") == 321.0
    assert sh.session_cost(r, "usd") == 4.0
    assert sh.session_cost(r, "calls") == 7.0
    with pytest.raises(ValueError):
        sh.session_cost(r, "other")


def test_constant_costs_give_the_exact_saving_and_a_point_range():
    res = sh.estimate_saving(_recs([("a", "solo", 2, 200)] * 3 + [("a", "junyir", 2, 100)] * 3))
    assert res["saving_pct"] == pytest.approx(50.0) and res["low_pct"] == pytest.approx(50.0) and res["high_pct"] == pytest.approx(50.0)
    assert res["u_pct"] == pytest.approx(0.0) and res["sessions"] == {"junyir": 3, "solo": 3} and res["users"] == 1


def test_the_cost_is_divided_by_the_task_count():
    res = sh.estimate_saving(_recs([("a", "solo", 2, 200), ("a", "solo", 2, 200), ("a", "junyir", 4, 400), ("a", "junyir", 4, 400)]))
    assert res["saving_pct"] == pytest.approx(0.0)


def test_users_weigh_the_same_whatever_their_session_count():
    rows = [("a", "solo", 1, 100)] * 3 + [("a", "junyir", 1, 50)] * 3 + [("b", "solo", 1, 1000), ("b", "junyir", 1, 1000)]
    res = sh.estimate_saving(_recs(rows))
    assert res["saving_pct"] == pytest.approx(100 * (1 - 525 / 550))        # user-averaged; the pooled ratio would be 100 * (1 - 287.5 / 325)


def test_a_user_with_one_arm_only_is_left_out():
    rows = [("a", "solo", 1, 100)] * 2 + [("a", "junyir", 1, 50)] * 2 + [("c", "junyir", 1, 999999)] * 5
    res = sh.estimate_saving(_recs(rows))
    assert res["saving_pct"] == pytest.approx(50.0) and res["users"] == 1 and res["sessions"] == {"junyir": 2, "solo": 2}


def test_refuses_without_enough_data():
    with pytest.raises(ValueError, match="each arm"):
        sh.estimate_saving(_recs([("a", "solo", 1, 100), ("b", "junyir", 1, 50)]))
    with pytest.raises(ValueError, match="at least 2"):
        sh.estimate_saving(_recs([("a", "solo", 1, 100), ("a", "junyir", 1, 50)]))
    with pytest.raises(ValueError, match="no cost"):
        sh.estimate_saving(_recs([("a", "solo", 1, 0), ("a", "solo", 1, 0), ("a", "junyir", 1, 5), ("a", "junyir", 1, 5)]))
    with pytest.raises(ValueError):
        sh.estimate_saving([{"arm": "x", "tasks": 1, "user": "a", "calls": 0, "uncached": 1, "cache_read": 0, "output": 0, "usd": 0}])
    for level in (0.0, 1.0):
        with pytest.raises(ValueError):
            sh.estimate_saving(_recs([("a", "solo", 1, 1)] * 2 + [("a", "junyir", 1, 1)] * 2), level=level)


def _noisy(n, effect, seed, sd=1.0):
    rng = np.random.default_rng(seed)
    return _recs([("a", "solo", 1, float(np.exp(rng.normal(5, sd)))) for _ in range(n)]
                 + [("a", "junyir", 1, float(np.exp(rng.normal(5, sd))) * (1 - effect)) for _ in range(n)])


def test_range_orders_and_u_is_the_larger_distance():
    res = _boot(_noisy(60, 0.5, 1))
    assert res["low_pct"] < res["high_pct"] and res["low_pct"] < res["saving_pct"] < res["high_pct"]
    assert res["u_pct"] == pytest.approx(max(res["saving_pct"] - res["low_pct"], res["high_pct"] - res["saving_pct"]))
    assert res["u_pct"] > 0 and res["level"] == 0.9


def test_range_narrows_with_more_sessions_and_with_a_lower_level():
    narrow, wide = _boot(_noisy(400, 0.5, 2), seed=3), _boot(_noisy(25, 0.5, 2), seed=3)
    assert 0.2 < narrow["u_pct"] / wide["u_pct"] < 0.6
    a, b = _boot(_noisy(60, 0.5, 4), level=0.5, seed=5), _boot(_noisy(60, 0.5, 4), level=0.9, seed=5)
    assert a["high_pct"] - a["low_pct"] < b["high_pct"] - b["low_pct"]


def test_same_seed_same_range_and_the_estimate_does_not_depend_on_the_seed():
    r = _noisy(40, 0.3, 6)
    assert _boot(r, seed=1) == _boot(r, seed=1)
    a, b = _boot(r, seed=1), _boot(r, seed=2)
    assert a["saving_pct"] == b["saving_pct"] and a["low_pct"] != b["low_pct"]


def test_coverage_on_synthetic_costs_is_near_nominal():
    hit = sum(1 for k in range(150) for r in [_boot(_noisy(80, 0.4, 100 + k, sd=0.8), draws=300, seed=k)] if r["low_pct"] <= 40 <= r["high_pct"])
    assert 0.80 <= hit / 150 <= 0.97


def test_currencies_read_their_own_fields():
    rows = [sh.record(a, 1, calls=c, uncached=u, usd=d, user="x") for a, c, u, d in
            (("solo", 10, 100, 1.0), ("solo", 10, 100, 1.0), ("junyir", 5, 100, 0.25), ("junyir", 5, 100, 0.25))]
    assert sh.estimate_saving(rows, "calls")["saving_pct"] == pytest.approx(50.0)
    assert sh.estimate_saving(rows, "total")["saving_pct"] == pytest.approx(0.0)
    assert sh.estimate_saving(rows, "usd")["saving_pct"] == pytest.approx(75.0)


def test_format_shows_the_range_and_flags_a_range_that_includes_zero():
    assert sh.format_saving({"saving_pct": 50.4, "u_pct": 2.6, "low_pct": 47.0, "high_pct": 53.0}) == "(50 ± 3)%"
    assert sh.format_saving({"saving_pct": 3.0, "u_pct": 8.0, "low_pct": -5.0, "high_pct": 11.0}).endswith("(not distinguishable from 0)")
    assert "not distinguishable" in sh.format_saving({"saving_pct": 0.0, "u_pct": 8.0, "low_pct": 0.0, "high_pct": 8.0})


def test_nothing_but_counts_is_stored_or_returned():
    res = sh.estimate_saving(_noisy(10, 0.2, 7))
    assert set(res) == {"currency", "method", "saving_pct", "low_pct", "high_pct", "u_pct", "level", "users", "sessions"}
    src = inspect.getsource(sh)
    assert "session_id" not in src and "prompt" not in src.replace("No prompt", "") and "open(" not in src


def test_range_ends_on_a_case_with_a_known_distribution():
    # solo per-task costs 1 and 3 (mean 1, 2 or 3 with chances 1/4, 1/2, 1/4), Junyir always 1: the resampled saving is 0, 50 or 66.67
    rows = _recs([("a", "solo", 1, 1), ("a", "solo", 1, 3), ("a", "junyir", 1, 1), ("a", "junyir", 1, 1)])
    wide = _boot(rows, level=0.9, draws=20000, seed=1)
    assert wide["low_pct"] == pytest.approx(0.0, abs=1e-9) and wide["high_pct"] == pytest.approx(200 / 3, abs=1e-9)
    mid = _boot(rows, level=0.4, draws=20000, seed=1)
    assert mid["low_pct"] == pytest.approx(50.0, abs=1e-9) and mid["high_pct"] == pytest.approx(50.0, abs=1e-9)
    assert wide["saving_pct"] == pytest.approx(100 * (1 - 1 / 2))


def test_session_counts_are_per_arm():
    res = sh.estimate_saving(_recs([("a", "solo", 1, 9)] * 2 + [("a", "junyir", 1, 3)] * 3))
    assert res["sessions"] == {"junyir": 3, "solo": 2}


# ---- the randomization range -------------------------------------------------------------------------------------------------------------

def _exact_range(rows, level=0.9, grid=np.exp(np.linspace(np.log(0.05), np.log(3.0), 400))):
    """Independent check: full enumeration of the relabellings (the Junyir count of each user fixed), the same z statistic."""
    import itertools
    users = {}
    for r in rows:
        users.setdefault(r["user"], []).append((r["arm"] == "junyir", r["uncached"] / r["tasks"]))
    keep = []
    for u, v in sorted(users.items()):
        k = sum(1 for a, _ in v if a)
        keep.append((np.array([y for _, y in v]), np.array([a for a, _ in v]), k))

    def z(labels_per_user, r, y0s):
        tt = np.mean([ (r * y0[l]).mean() for y0, l in zip(y0s, labels_per_user)])
        cc = np.mean([ y0[~l].mean() for y0, l in zip(y0s, labels_per_user)])
        return (tt - r * cc) / (tt + r * cc)
    acc = []
    for r in grid:
        y0s = [np.where(a, y / r, y) for y, a, k in keep]
        z0 = abs(z([a for _, a, _ in keep], r, y0s))
        combos = [[np.isin(np.arange(len(y)), c) for c in itertools.combinations(range(len(y)), k)] for y, a, k in keep]
        zs = [abs(z(ls, r, y0s)) for ls in itertools.product(*combos)]
        acc.append(np.mean(np.array(zs) >= z0 - 1e-12) > 1 - level)
    acc = np.array(acc)
    return 100 * (1 - grid[acc].max()), 100 * (1 - grid[acc].min())


def test_randomization_range_matches_a_full_enumeration():
    rng = np.random.default_rng(11)
    rows = []
    for user, (n_s, n_c) in (("a", (3, 3)), ("b", (2, 4))):
        for _ in range(n_s):
            rows.append(sh.record("solo", 1, uncached=float(np.exp(rng.normal(5, 0.7))), user=user))
        for _ in range(n_c):
            rows.append(sh.record("junyir", 1, uncached=float(np.exp(rng.normal(5, 0.7))) * 0.5, user=user))
    lo, hi = _exact_range(rows)
    got = sh.estimate_saving(rows, method="randomization", draws=4000, seed=1)
    assert got["low_pct"] == pytest.approx(lo, abs=4.0) and got["high_pct"] == pytest.approx(hi, abs=4.0)
    assert got["high_pct"] - got["low_pct"] > 10


def test_randomization_constant_costs_give_a_point_range():
    res = sh.estimate_saving(_recs([("a", "solo", 1, 200)] * 10 + [("a", "junyir", 1, 100)] * 10), method="randomization")
    assert res["method"] == "randomization" and res["saving_pct"] == pytest.approx(50.0)
    assert res["low_pct"] == pytest.approx(50.0, abs=0.01) and res["high_pct"] == pytest.approx(50.0, abs=0.01)


def test_randomization_range_contains_the_estimate_and_has_a_level():
    r = _noisy(40, 0.5, 21, sd=1.2)
    a, b = sh.estimate_saving(r, method="randomization", level=0.9, seed=2), sh.estimate_saving(r, method="randomization", level=0.5, seed=2)
    assert a["low_pct"] < a["saving_pct"] < a["high_pct"] and b["low_pct"] < b["saving_pct"] < b["high_pct"]
    assert b["high_pct"] - b["low_pct"] < a["high_pct"] - a["low_pct"]
    assert a["u_pct"] == pytest.approx(max(a["saving_pct"] - a["low_pct"], a["high_pct"] - a["saving_pct"]))
    assert sh.estimate_saving(r, method="randomization", seed=2) == sh.estimate_saving(r, method="randomization", seed=2)
    assert a["saving_pct"] == sh.estimate_saving(r, seed=2)["saving_pct"]


def _heavy(seed, effect, users=4, n=30, sd=2.0):
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(users):
        for _ in range(n):
            junyir = rng.random() < 0.5
            y = float(np.exp(rng.normal(5 + u, sd)))
            rows.append(sh.record("junyir" if junyir else "solo", 1, uncached=y * ((1 - effect) if junyir else 1), user=str(u)))
    return rows


def test_randomization_range_covers_on_heavy_tailed_costs_and_rarely_claims_a_false_saving():
    cover = sum(1 for k in range(200) for r in [sh.estimate_saving(_heavy(500 + k, 0.5), method="randomization", draws=99, seed=k)]
                if r["low_pct"] <= 50 <= r["high_pct"])
    false = sum(1 for k in range(200) if sh.estimate_saving(_heavy(900 + k, 0.0), method="randomization", draws=99, seed=k)["low_pct"] > 0)
    assert cover / 200 >= 0.86 and false / 200 <= 0.10


def test_randomization_default_permutations_and_limits(monkeypatch):
    seen = {}
    monkeypatch.setattr(sh, "_randomization_range", lambda cells, t, c, level, perms, seed: seen.update(perms=perms) or (0.0, 1.0))
    sh.estimate_saving(_noisy(5, 0.5, 1), method="randomization")
    assert seen["perms"] == 999
    sh.estimate_saving(_noisy(5, 0.5, 1), method="randomization", draws=50)
    assert seen["perms"] == 50
    r = _noisy(40, 0.3, 9)
    assert _boot(r) == _boot(r, draws=1000)
    assert sh.estimate_saving(r)["method"] == "randomization"
    monkeypatch.undo()
    monkeypatch.setattr(sh, "MAX_PERMUTED_CELLS", 100)
    with pytest.raises(ValueError, match="too many"):
        sh.estimate_saving(_noisy(30, 0.5, 1), method="randomization", draws=99)
    with pytest.raises(ValueError, match="method"):
        sh.estimate_saving(_noisy(5, 0.5, 1), method="other")


def test_randomization_users_without_both_arms_are_left_out_and_edges_are_clipped():
    rows = [("a", "solo", 1, 100)] * 6 + [("a", "junyir", 1, 50)] * 6 + [("c", "junyir", 1, 999999)] * 5
    res = sh.estimate_saving(_recs(rows), method="randomization")
    assert res["users"] == 1 and res["saving_pct"] == pytest.approx(50.0)
    zero = sh.estimate_saving(_recs([("a", "solo", 1, 100)] * 10 + [("a", "junyir", 1, 0)] * 10), method="randomization")
    assert zero["saving_pct"] == pytest.approx(100.0) and zero["high_pct"] == pytest.approx(98.0, abs=1e-6) and zero["low_pct"] == pytest.approx(98.0, abs=1e-6)


def test_a_p_value_equal_to_the_size_rejects():
    rows = _recs([("a", "solo", 1, 200)] * 10 + [("a", "junyir", 1, 100)] * 10)
    res = sh.estimate_saving(rows, method="randomization", draws=9, level=0.9)       # smallest possible p-value is 1 / 10, the size
    assert res["low_pct"] == pytest.approx(50.0, abs=0.01) and res["high_pct"] == pytest.approx(50.0, abs=0.01)


def test_the_permutation_budget_is_inclusive_and_the_upper_edge_is_reported(monkeypatch):
    rows = _noisy(5, 0.5, 3)
    n = len(rows)
    monkeypatch.setattr(sh, "MAX_PERMUTED_CELLS", 99 * n)
    sh.estimate_saving(rows, method="randomization", draws=99)
    monkeypatch.setattr(sh, "MAX_PERMUTED_CELLS", 99 * n - 1)
    with pytest.raises(ValueError, match="too many"):
        sh.estimate_saving(rows, method="randomization", draws=99)
    monkeypatch.undo()
    worse = sh.estimate_saving(_recs([("a", "solo", 1, 10)] * 10 + [("a", "junyir", 1, 100)] * 10), method="randomization")
    assert worse["saving_pct"] == pytest.approx(-900.0) and worse["low_pct"] == pytest.approx(-400.0) and worse["high_pct"] == pytest.approx(-400.0)


def test_the_test_rejects_when_the_p_value_is_at_most_the_size():
    assert sh._rejects(9, 99, 0.9) and not sh._rejects(10, 99, 0.9)       # p = 0.10 rejects, 0.11 does not
    assert sh._rejects(0, 9, 0.9) and not sh._rejects(1, 9, 0.9)
    assert sh._rejects(4, 99, 0.95) and not sh._rejects(5, 99, 0.95)
    assert sh._rejects(49, 99, 0.5) and not sh._rejects(50, 99, 0.5)


def test_the_range_ends_are_found_to_the_resolution_of_the_search(monkeypatch):
    r = _noisy(30, 0.5, 31, sd=1.0)
    a = sh.estimate_saving(r, method="randomization", draws=99, seed=4)
    monkeypatch.setattr(sh, "BISECT_STEPS", 30)
    b = sh.estimate_saving(r, method="randomization", draws=99, seed=4)
    assert abs(a["low_pct"] - b["low_pct"]) < 0.01 and abs(a["high_pct"] - b["high_pct"]) < 0.01


def test_the_seed_changes_the_permutations_and_not_the_estimate():
    r = _noisy(30, 0.5, 41, sd=1.5)
    a, b = sh.estimate_saving(r, draws=99, seed=1), sh.estimate_saving(r, draws=99, seed=2)
    assert a["saving_pct"] == b["saving_pct"] and (a["low_pct"], a["high_pct"]) != (b["low_pct"], b["high_pct"])

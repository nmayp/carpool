"""carpool/certify.py: the paired non-inferiority test, sample size, and the anytime-valid confidence sequence."""
import math
import random

import pytest

from carpool import certify as ct

Z = ct.z_one_sided(0.05)


def test_z_and_paired_counts():
    assert Z == pytest.approx(1.6448536, abs=1e-6)
    assert ct.paired_counts([1, 1, 0, 0, 1], [1, 0, 1, 0, 1]) == (2, 1, 1, 1)
    with pytest.raises(ValueError):
        ct.paired_counts([1], [1, 0])
    with pytest.raises(ValueError):
        ct.z_one_sided(1.0)


def test_wilson_known_values():
    lo, hi = ct.wilson(0, 10, Z)
    assert lo == 0.0 and hi == pytest.approx(Z * Z / (10 + Z * Z))
    lo, hi = ct.wilson(5, 10, 1.96)
    assert (lo + hi) / 2 == pytest.approx(0.5) and lo == pytest.approx(0.2366, abs=1e-3)


def test_tango_no_discordance_closed_form():
    # b = c = 0: the bound solves -n d / sqrt(-n d (1 + d)) = z, i.e. d = -z^2 / (n + z^2)
    lo, hi = ct.tango_bounds(0, 0, 100)
    assert lo == pytest.approx(-Z * Z / (100 + Z * Z), abs=1e-9) and hi == pytest.approx(-lo, abs=1e-9)
    # so 100 identical answers cannot certify a 2-point margin, but 150 can
    assert not ct.noninferiority(100, 0, 0, 0, 0.02, method="tango").non_inferior
    assert ct.noninferiority(150, 0, 0, 0, 0.02, method="tango").non_inferior


def test_tango_bound_solves_the_score_equation():
    for b, c, n in [(5, 6, 105), (10, 2, 100), (0, 4, 60), (7, 0, 90), (20, 20, 100)]:
        lo, hi = ct.tango_bounds(b, c, n)
        assert ct._tango_z(b, c, n, lo) == pytest.approx(Z, abs=1e-6)
        assert ct._tango_z(b, c, n, hi) == pytest.approx(-Z, abs=1e-6)
        assert lo < (c - b) / n < hi


def test_large_sample_matches_the_wald_interval():
    n, b, c = 1_000_000, 50_000, 40_000
    d = (c - b) / n
    se = math.sqrt((b + c - n * d * d) / n) / math.sqrt(n)
    for lo, hi in (ct.tango_bounds(b, c, n), ct.newcombe_bounds(n - b - c - 100_000, b, c, 100_000)):
        assert lo == pytest.approx(d - Z * se, abs=2e-5) and hi == pytest.approx(d + Z * se, abs=2e-5)


def test_symmetry_swapping_plan_and_direct_negates_the_bounds():
    for a, b, c, d in [(80, 5, 10, 5), (60, 12, 3, 25), (0, 3, 9, 0), (100, 0, 0, 0), (40, 7, 7, 46)]:
        lo, hi = ct.newcombe_bounds(a, b, c, d)
        lo2, hi2 = ct.newcombe_bounds(a, c, b, d)
        assert lo == pytest.approx(-hi2) and hi == pytest.approx(-lo2)
        n = a + b + c + d
        tlo, thi = ct.tango_bounds(b, c, n)
        tlo2, thi2 = ct.tango_bounds(c, b, n)
        assert tlo == pytest.approx(-thi2, abs=1e-9) and thi == pytest.approx(-tlo2, abs=1e-9)


def test_bounds_are_monotone_and_ordered():
    prev = -2.0
    for c in range(0, 15):                      # more gains, same losses: the lower bound rises
        lo, hi = ct.newcombe_bounds(80 - c, 5, c, 15)
        assert lo >= prev - 1e-12 and lo <= (c - 5) / 100 <= hi
        prev = lo
    # more records with the same rates: tighter
    w1 = ct.newcombe_bounds(80, 5, 5, 10)
    w2 = ct.newcombe_bounds(800, 50, 50, 100)
    assert (w2[1] - w2[0]) < (w1[1] - w1[0])


def test_edge_cases():
    assert ct.newcombe_bounds(0, 0, 0, 0) == (-1.0, 1.0) and ct.tango_bounds(0, 0, 0) == (-1.0, 1.0)
    v = ct.noninferiority(0, 0, 0, 0, 0.02)
    assert v.call == "inconclusive" and v.difference == 0.0
    lo, hi = ct.newcombe_bounds(0, 0, 0, 50)             # all wrong in both: accuracies are 0, bounds stay finite
    assert -0.1 < lo <= 0 <= hi < 0.1
    lo, hi = ct.newcombe_bounds(0, 10, 0, 0)             # plan wrong everywhere direct is right
    assert hi < 0 and lo > -1.0001
    with pytest.raises(ValueError):
        ct.noninferiority(1, 0, 0, 0, 0.0)
    with pytest.raises(ValueError):
        ct.noninferiority(-1, 0, 0, 0, 0.02)
    with pytest.raises(ValueError):
        ct.noninferiority(1, 0, 0, 0, 0.02, method="nope")
    with pytest.raises(ValueError):
        ct.tango_bounds(60, 60, 100)


def test_calls_and_methods():
    # 100 records, plan gained 10 lost 2: clearly non-inferior at 2 points, never "inferior"
    v = ct.noninferiority(80, 2, 10, 8, 0.02)
    assert v.call == "non-inferior" and v.difference == pytest.approx(0.08) and v.lower > -0.02
    # lost 12 gained 2: shown inferior at 2 points
    v = ct.noninferiority(78, 12, 2, 8, 0.02)
    assert v.call == "inferior" and v.upper < -0.02
    # lost 3 gained 1: not decided at 100 records
    assert ct.noninferiority(90, 3, 1, 6, 0.02).call == "inconclusive"
    # a wider margin certifies what a narrower one cannot
    assert ct.noninferiority(91, 1, 1, 7, 0.02).call == "inconclusive"
    assert ct.noninferiority(91, 1, 1, 7, 0.05).call == "non-inferior"
    # conservative = the wider of the two methods
    n_ = ct.noninferiority(85, 4, 6, 5, 0.03, method="newcombe")
    t_ = ct.noninferiority(85, 4, 6, 5, 0.03, method="tango")
    c_ = ct.noninferiority(85, 4, 6, 5, 0.03, method="conservative")
    assert c_.lower == pytest.approx(min(n_.lower, t_.lower)) and c_.upper == pytest.approx(max(n_.upper, t_.upper))
    assert set(c_.as_dict()) >= {"lower", "upper", "call", "margin"}


def test_required_n_formula_and_monotonicity():
    p, m = 0.08, 0.02
    want = math.ceil(((Z * math.sqrt(p - m * m) + ct._N01.inv_cdf(0.8) * math.sqrt(p)) / m) ** 2)
    assert ct.required_n(p, m) == want == 1233
    assert ct.required_n(p, 0.05) < ct.required_n(p, 0.03) < ct.required_n(p, 0.02)
    assert ct.required_n(0.15, 0.03) > ct.required_n(0.05, 0.03)           # more discordance, more records
    assert ct.required_n(p, 0.03, true_diff=0.01) < ct.required_n(p, 0.03)  # a better plan needs fewer
    assert ct.required_n(p, 0.03, power=0.9) > ct.required_n(p, 0.03)
    with pytest.raises(ValueError):
        ct.required_n(0.0, 0.02)
    with pytest.raises(ValueError):
        ct.required_n(0.0001, 0.05)
    with pytest.raises(ValueError):
        ct.required_n(0.1, 0.02, true_diff=-0.03)


def test_simulated_power_near_target_and_certifies_at_required_n():
    n = ct.required_n(0.10, 0.05)
    for method in ("tango", "newcombe"):
        pw = ct.simulated_power(n, 0.10, 0.05, method=method, sims=800, seed=1)
        assert 0.68 <= pw <= 0.90, (method, pw)
    # a plan that is really 10 points worse is almost never certified
    assert ct.simulated_power(n, 0.15, 0.05, true_diff=-0.10, sims=300, seed=2) < 0.02


@pytest.mark.parametrize("method", ["newcombe", "tango"])
def test_coverage_of_the_lower_bound(method):
    for disc, dtrue in [(0.04, -0.03), (0.08, 0.0), (0.15, 0.03), (0.15, -0.03)]:
        cov = ct.coverage(100, disc, dtrue, method=method, sims=1200, seed=3)
        assert cov >= 0.93, (method, disc, dtrue, cov)


def test_sequential_bounds_shrink_and_contain_the_fixed_sample_estimate():
    cs = ct.ConfidenceSequence()
    seen = []
    for x in [0] * 60 + [1] + [0] * 40 + [-1] + [0] * 60:
        seen.append(cs.update(x))
    lo, hi = seen[-1]
    assert -1 <= lo < 0 < hi <= 1 and (hi - lo) < (seen[29][1] - seen[29][0])
    assert all(a[0] <= b[0] and a[1] >= b[1] for a, b in zip(seen, seen[1:]))     # running intersection only tightens
    # wider than the fixed-sample interval at the same data: the price of looking at every record
    flo, fhi = ct.tango_bounds(1, 1, 162)
    assert lo < flo and hi > fhi
    with pytest.raises(ValueError):
        cs.update(2)


def test_sequential_decisions():
    # a plan identical to direct on 400 records: certified at 5 points, not at 1 point
    res = ct.sequential_replay([True] * 400, [True] * 400, 0.05)
    assert res.call == "non-inferior" and 0 < res.stopped_at < 400
    assert ct.sequential_replay([True] * 400, [True] * 400, 0.01).call == "inconclusive"
    # a plan that loses every other record is shown inferior early
    plan = [i % 2 == 0 for i in range(200)]
    res = ct.sequential_replay(plan, [True] * 200, 0.05)
    assert res.call == "inferior" and res.stopped_at < 60
    assert ct.decide_trajectory([], 0.02).call == "inconclusive"


def test_sequential_sequence_covers_the_truth_at_every_record():
    rng = random.Random(7)
    miss = 0
    runs = 150
    for _ in range(runs):
        truth = 0.0
        cs = ct.ConfidenceSequence(step=0.01)
        bad = False
        for _t in range(120):
            u = rng.random()
            x = -1 if u < 0.05 else 1 if u < 0.10 else 0      # mean 0
            lo, hi = cs.update(x)
            bad |= not (lo <= truth <= hi)
        miss += bad
    # each side is one-sided 95%: the chance that either bound ever excludes the truth is at most 10%
    assert miss / runs <= 0.10


def test_clopper_pearson_upper_known_values():
    # zero events: 1 - delta^(1/n)
    assert ct.clopper_pearson_upper(0, 10, 0.05) == pytest.approx(1 - 0.05 ** (1 / 10), abs=1e-9)
    assert ct.clopper_pearson_upper(0, 30, 0.10) == pytest.approx(1 - 0.10 ** (1 / 30), abs=1e-9)
    assert ct.clopper_pearson_upper(10, 10, 0.1) == 1.0 and ct.clopper_pearson_upper(0, 0) == 1.0
    # more events, higher bound; more trials, lower bound; the bound is above the point estimate
    assert ct.clopper_pearson_upper(3, 50) > ct.clopper_pearson_upper(2, 50) > ct.clopper_pearson_upper(1, 50)
    assert ct.clopper_pearson_upper(2, 200) < ct.clopper_pearson_upper(2, 50) and ct.clopper_pearson_upper(5, 100) > 0.05
    # exactness: the tail probability at the bound equals delta
    import math as m
    k, n, d = 4, 40, 0.10
    p = ct.clopper_pearson_upper(k, n, d)
    tail = sum(m.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))
    assert tail == pytest.approx(d, abs=1e-9)


def test_t_quantile_and_mean_bounds():
    assert ct._t_quantile(10, 0.05) == pytest.approx(1.8125, abs=2e-3) and ct._t_quantile(30, 0.05) == pytest.approx(1.6973, abs=1e-3)
    xs = [0.0, 1.0, -1.0, 0.0] * 25
    lo, hi = ct.mean_bounds(xs, 0.05, "t")
    m = 0.0
    sd = (sum((x - m) ** 2 for x in xs) / 99) ** 0.5
    assert lo == pytest.approx(m - ct._t_quantile(99, 0.05) * sd / 10) and hi == pytest.approx(-lo)
    elo, ehi = ct.mean_bounds(xs, 0.05, "eb")
    assert elo < lo and ehi > hi                                   # empirical Bernstein is the wider, distribution-free bound
    assert ct.mean_bounds(xs, 0.05, "conservative") == (elo, ehi)
    assert ct.mean_bounds([0.5], 0.05) == (-1.0, 1.0)
    with pytest.raises(ValueError):
        ct.mean_bounds(xs, 0.05, "nope")


def test_noninferiority_mean_calls():
    ahead = [1.0] * 30 + [0.0] * 70
    assert ct.noninferiority_mean(ahead, 0.05, method="t").call == "non-inferior"
    assert ct.noninferiority_mean(ahead * 20, 0.05).call == "non-inferior"      # the conservative default needs more records than the Student bound
    behind = [-1.0] * 30 + [0.0] * 70
    assert ct.noninferiority_mean(behind, 0.05, method="t").call == "inferior" and ct.noninferiority_mean(behind * 20, 0.05).call == "inferior"
    assert ct.noninferiority_mean([0.0] * 10, 0.05).call == "inconclusive" and ct.noninferiority_mean([], 0.05).n == 0
    with pytest.raises(ValueError):
        ct.noninferiority_mean(ahead, 0)


def _world(seed, n=600, flip=0.05):
    r = random.Random(seed)
    gold, direct, plan = {}, {}, {}
    for i in range(n):
        g = r.randint(0, 9)
        d = g if r.random() < 0.9 else r.randint(0, 9)
        p = d if r.random() >= flip else r.randint(0, 9)
        gold[i], direct[i], plan[i] = g, d, p
    return list(range(n)), gold, direct, plan


def test_certify_disagreements_labels_only_where_answers_differ():
    ids, gold, direct, plan = _world(1)
    asked = []

    def label(i):
        asked.append(i)
        return plan[i] == gold[i], direct[i] == gold[i]
    res = ct.certify_disagreements(ids, plan, direct, label, 0.05, sequential=False)
    assert set(asked) == {i for i in ids if plan[i] != direct[i]} and res.labelled == res.n_disagree == len(asked)
    a, b, c, d = ct.paired_counts([plan[i] == gold[i] for i in ids], [direct[i] == gold[i] for i in ids])
    assert (res.lower, res.upper) == pytest.approx(ct.tango_bounds(b, c, len(ids)))
    asked.clear()
    seq = ct.certify_disagreements(ids, plan, direct, label, 0.05, sequential=True)
    assert set(asked) <= {i for i in ids if plan[i] != direct[i]} and seq.labelled == len(asked) <= seq.n_disagree


def test_certify_disagreements_identical_answers_need_no_labels_and_a_worse_plan_stops_early():
    ids, gold, direct, _ = _world(2)
    calls = []
    res = ct.certify_disagreements(ids, direct, direct, lambda i: calls.append(i) or (True, True), 0.03)
    assert calls == [] and res.n_disagree == 0 and res.call == "non-inferior"           # 600 identical answers certify 3 points with no label
    small = ct.certify_disagreements(ids[:100], direct, direct, lambda i: (True, True), 0.02)
    assert small.call == "inconclusive"                                                  # but not 2 points on 100 records
    worse = {i: (direct[i] if i % 2 else (direct[i] + 1) % 10) for i in ids}              # the plan disagrees on half of the records
    res = ct.certify_disagreements(ids, worse, direct, lambda i: (worse[i] == gold[i], direct[i] == gold[i]), 0.03)
    assert res.call == "inferior" and res.stopped_early and res.labelled < res.n_disagree


def test_certify_disagreements_validity_by_simulation():
    """The lower bound on D covers the true difference in at least 93% of simulated worlds (nominal 95%), at the end of labelling."""
    miss, runs = 0, 120
    for s in range(runs):
        rng = random.Random(100 + s)
        n, q, pd, true_d = 400, 0.12, 0.08, 0.0
        ids = list(range(n))
        plan, direct, gold = {}, {}, {}
        for i in ids:
            u = rng.random()
            plan[i], direct[i], gold[i] = 1, 1, 1
            if u < q:
                v = rng.random()
                # among disagreements: gained (plan right), lost (plan wrong), both wrong
                if v < (pd + true_d) / 2 / q:
                    plan[i], direct[i], gold[i] = 1, 0, 1
                elif v < pd / q:
                    plan[i], direct[i], gold[i] = 0, 1, 1
                else:
                    plan[i], direct[i], gold[i] = 0, 2, 1
        res = ct.certify_disagreements(ids, plan, direct, lambda i: (plan[i] == gold[i], direct[i] == gold[i]), 0.03, seed=s, step=0.01)
        miss += not (res.lower <= true_d <= res.upper)
    assert miss / runs <= 0.07


def test_betting_bounds_contain_the_mean_and_are_tighter_than_the_conservative_bound():
    import random
    rng = random.Random(3)
    xs = [rng.choice([-1, 0, 0, 0, 1]) * 0.5 for _ in range(80)]
    lo, hi = ct.mean_bounds(xs, 0.05, "betting")
    clo, chi = ct.mean_bounds(xs, 0.05, "conservative")
    m = sum(xs) / len(xs)
    assert -1 <= lo < m < hi <= 1
    assert lo > clo and hi < chi


def test_betting_bound_is_valid_at_the_null():
    import random
    rng = random.Random(7)
    bad = sum(ct.mean_bounds([rng.choice([-1, 0, 1]) for _ in range(40)], 0.05, "betting")[0] > 0 for _ in range(300))
    assert bad / 300 <= 0.07


def test_betting_bound_degenerate_and_tiny_inputs():
    assert ct.mean_bounds([0.0] * 30, 0.05, "betting")[0] < 0 < ct.mean_bounds([0.0] * 30, 0.05, "betting")[1]
    assert ct.mean_bounds([0.1], 0.05, "betting") == (-1.0, 1.0)
    assert ct.noninferiority_mean([0.0] * 400, 0.05, 0.05, "betting").non_inferior

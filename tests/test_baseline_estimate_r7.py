"""Round 7 (addendum H): tests on synthetic data only, written before the real scoring run. The synthetic sessions follow the model of the
derivation exactly (call input F + sum of item input, one call per item as the counterfactual), so the identity must be recovered, the
delta-method error budget must match a simulation, and a deliberately wrong estimator must fail. The last tests read the committed result."""
import json
import math
import random
from pathlib import Path

import pytest

from bench.optimizer_lab import baseline_estimate_r7 as r7

RNG = random.Random(7)


# ----- synthetic call-level files (same shape as results/*.json) --------------------------------------------------------

def ids(n):
    return [f"T{i + 1:02d}" for i in range(n)]


def single_call(F, fc, r, o, price=(1.25e-6, 0.05e-6, 5e-6)):
    cached = fc
    unc = F - fc + r
    return {"in": F + r, "cached": cached, "out": o, "s": 1.0, "usd": round(unc * price[0] + cached * price[1] + o * price[2], 5)}


def run_row(route, calls, answers, n):
    tot = sum(c["in"] + c["out"] for c in calls)
    cached = sum(c["cached"] for c in calls)
    routes = {}
    for a in answers.values():
        routes[a[2]] = routes.get(a[2], 0) + 1
    return {"route": route, "accepted": f"{n}/{n}", "calls": len(calls), "total_tokens": tot, "uncached+output": tot - cached,
            "cached_input": cached, "usd": round(sum(c["usd"] for c in calls), 4), "fallbacks": {}, "routes": routes,
            "calls_detail": calls, "answers": answers}


def make_file(tmp, name, backend, n, F, fc, rs, os_, singles=(), group=None, interleaved=False):
    """A file with a baseline, a batch-only run and a junyir run whose `singles` items were re-asked individually."""
    tid = ids(n)
    base_calls = [single_call(F, fc, rs[i], os_[i]) for i in range(n)]
    base = run_row("baseline", base_calls, {t: ["a", "s", "single-full"] for t in tid}, n)
    runs = [base]
    sizes = [n] if group is None else [group] * (n // group)
    start = 0
    # batch-only: one grouped call, full evidence
    bcalls, ans = [], {}
    for k in sizes:
        sl = slice(start, start + k)
        bcalls.append({"in": F + sum(rs[sl]), "cached": fc, "out": sum(os_[sl]) + 10, "s": 1.0, "usd": 0.01})
        for t in tid[sl]:
            ans[t] = ["a", "s", "batch-full"]
        start += k
    runs.append(run_row("batch-only#1" if group is None else "ref-grouped", bcalls, ans, n))
    # junyir run with singles
    ans2 = {t: ["a", "s", "batch-compact"] for t in tid}
    calls2 = []
    start = 0
    per_group = []
    for k in sizes:
        sl = slice(start, start + k)
        calls2.append({"in": F + 0.6 * sum(rs[sl]), "cached": fc, "out": sum(os_[sl]) + 10, "s": 1.0, "usd": 0.01})
        grp = [i for i in singles if start <= i < start + k]
        per_group.append([single_call(F, fc, rs[i], os_[i]) for i in grp])
        for i in grp:
            ans2[tid[i]] = ["a", "s", "single-full"]
        start += k
    if interleaved:
        seq = []
        for b, s in zip(calls2, per_group):
            seq += [b] + s
        calls2 = seq
    else:
        calls2 = calls2 + [c for s in per_group for c in s]
    route = "junyir" if group is None else "junyir k=%d" % group
    runs.append(run_row(route, calls2, ans2, n))
    (Path(tmp) / name).write_text(json.dumps({"backend": backend, "tasks": "x", "n": n, "runs": runs}))
    return runs


def synth_files(tmp, F=26000, fc=15000, r_mean=500, cv=0.3, n=(24, 48), sing=(3, 4), seed=1):
    rng = random.Random(seed)
    specs = []
    for i, (fam, nn, m) in enumerate((("fam1", n[0], sing[0]), ("fam2", n[1], sing[1]))):
        rs = [max(20.0, rng.gauss(r_mean * (1 + 0.8 * i), cv * r_mean)) for _ in range(nn)]
        os_ = [max(5.0, rng.gauss(30, 6)) for _ in range(nn)]
        make_file(tmp, f"{fam}.json", "sim-heavy", nn, F, fc, rs, os_, singles=tuple(sorted(rng.sample(range(nn), m))))
        specs.append((f"{fam}.json", fam))
    return tuple(specs)


# ----- reconstruction ----------------------------------------------------------------------------------------------------

def test_group_sizes():
    assert r7.group_sizes("junyir k=4", 10) == [4, 4, 2]
    assert r7.group_sizes("batch-only#1", 7) == [7]
    assert r7.group_sizes("junyir k=1", 3) == [1, 1, 1]


def test_reconstruct_orders_batch_and_single_calls(tmp_path):
    n = 8
    rs, os_ = [100.0] * n, [20.0] * n
    runs = make_file(tmp_path, "x.json", "b", n, 1000, 500, rs, os_, singles=(1, 6), group=4, interleaved=False)
    c = r7.reconstruct(runs[2], n, interleaved=False)
    assert [x["kind"] for x in c] == ["batch", "batch", "single", "single"]
    runs = make_file(tmp_path, "y.json", "b", n, 1000, 500, rs, os_, singles=(1, 6), group=4, interleaved=True)
    c = r7.reconstruct(runs[2], n, interleaved=True)
    assert [x["kind"] for x in c] == ["batch", "single", "batch", "single"]
    # reading an interleaved file as batches-first puts a batch call in the individual position: the kinds differ
    c2 = r7.reconstruct(runs[2], n, interleaved=False)
    assert [x["kind"] for x in c2] == ["batch", "batch", "single", "single"]
    assert c2[1]["kind"] != c[1]["kind"]


def test_reconstruct_rejects_count_mismatch(tmp_path):
    n = 6
    runs = make_file(tmp_path, "x.json", "b", n, 1000, 500, [100.0] * n, [20.0] * n, singles=(2,))
    bad = dict(runs[2])
    bad["calls_detail"] = bad["calls_detail"][:-1]
    assert r7.reconstruct(bad, n) is None


# ----- the identity ------------------------------------------------------------------------------------------------------

def test_s1_is_exact_when_items_are_alike(tmp_path):
    n = 12
    runs = make_file(tmp_path, "x.json", "b", n, 20000, 15000, [400.0] * n, [30.0] * n, singles=(0, 5))
    calls = r7.reconstruct(runs[2], n)
    base = r7.baseline_truth(runs[0], n)
    est = r7.s1(calls, n)
    assert est["total"] == pytest.approx(base["total"])
    assert est["output"] == pytest.approx(base["output"])
    assert est["cached"] == pytest.approx(base["cached"])
    assert est["usd"] == pytest.approx(base["usd"], rel=1e-9)


def test_s1_needs_an_individual_call(tmp_path):
    n = 6
    runs = make_file(tmp_path, "x.json", "b", n, 1000, 500, [100.0] * n, [20.0] * n, singles=())
    assert r7.s1(r7.reconstruct(runs[2], n), n) is None


def test_history_identity_recovers_baseline_with_exact_f(tmp_path):
    """Y_in = sum over batch calls of in + (n - |B|) F is exact when the batch call carries every item's full input."""
    n = 10
    rs = [RNG.uniform(100, 900) for _ in range(n)]
    runs = make_file(tmp_path, "x.json", "b", n, 25000, 15000, rs, [25.0] * n, singles=())
    calls = r7.reconstruct(runs[1], n)          # batch-only#1, full evidence
    base = r7.baseline_truth(runs[0], n)
    h = r7.history(calls, n, 25000)
    y_in = base["in"]
    assert h["total"] - h["output"] == pytest.approx(y_in)
    assert r7.history(calls, n, None) is None


def test_history_identity_with_wrong_f_is_off_by_n_minus_calls_times_the_error(tmp_path):
    n = 10
    runs = make_file(tmp_path, "x.json", "b", n, 25000, 15000, [300.0] * n, [25.0] * n, singles=())
    calls = r7.reconstruct(runs[1], n)
    good, bad = r7.history(calls, n, 25000)["total"], r7.history(calls, n, 25500)["total"]
    assert bad - good == pytest.approx((n - 1) * 500)


def test_pair_identity_recovers_f(tmp_path):
    n = 24
    rs = [RNG.uniform(200, 1200) for _ in range(n)]
    F = 1234.0
    runs = make_file(tmp_path, "x.json", "b", n, F, 0, rs, [20.0] * n)
    base = r7.baseline_truth(runs[0], n)
    calls = r7.reconstruct(runs[1], n)
    # mean ungrouped input is F + mean r; the grouped call is F + n mean r
    assert r7.pair_f(base["c1"], n, calls[0]["in"]) == pytest.approx(F)


def test_output_rule_o1_is_the_sum_of_batch_outputs(tmp_path):
    n = 8
    runs = make_file(tmp_path, "x.json", "b", n, 1000, 500, [100.0] * n, [20.0] * n, singles=(2,))
    calls = r7.reconstruct(runs[2], n)
    assert r7.o1(calls) == sum(c["out"] for c in calls if c["kind"] == "batch")


# ----- the error budget (derivation check) -------------------------------------------------------------------------------

def test_s1_error_matches_the_delta_method_budget():
    """Random singles from n items: Var(e) = cv_c^2 / m (1 - m/n) for the mean call input, cv_c = cv_r r / (F + r)."""
    F, r_mean, cv_r, n, m, trials = 26000.0, 800.0, 0.4, 48, 4, 4000
    rng = random.Random(3)
    sq = 0.0
    for _ in range(trials):
        rs = [max(10.0, rng.gauss(r_mean, cv_r * r_mean)) for _ in range(n)]
        y = sum(F + r for r in rs)
        pick = rng.sample(rs, m)
        y_hat = n * sum(F + r for r in pick) / m
        sq += ((y_hat - y) / y) ** 2
    rms = math.sqrt(sq / trials)
    cv_c = cv_r * r_mean / (F + r_mean)
    pred = cv_c / math.sqrt(m) * math.sqrt(1 - m / n)
    assert rms == pytest.approx(pred, rel=0.12)


def test_s1_is_biased_when_the_individual_calls_are_the_hard_items():
    """Verifier-rejected items are not a random sample: take the m largest items as the individual calls."""
    F, n, m = 2000.0, 40, 5
    rng = random.Random(5)
    rs = sorted(max(10.0, rng.gauss(800, 300)) for _ in range(n))
    y = sum(F + r for r in rs)
    y_hat = n * sum(F + r for r in rs[-m:]) / m
    assert y_hat > y * 1.10                    # light harness, large selection effect
    F = 26000.0
    y = sum(F + r for r in rs)
    y_hat = n * sum(F + r for r in rs[-m:]) / m
    assert 0 < (y_hat - y) / y < 0.03          # heavy harness: the same selection matters little


def test_behaviour_effect_is_outside_the_identity():
    """The treated session also skips a share of the items for a reason that is not grouping. The estimator, built from the run's own
    calls, returns the grouping-only baseline, so the gap to the measured baseline equals the behaviour effect."""
    F, n, r, o = 26000.0, 30, 600.0, 30.0
    baseline_total = n * (F + r + o)                     # the agent without Junyir does all n items, one call each
    done = 20                                            # with Junyir it handles 20 items in one call and drops 10 for other reasons
    treated_total = F + done * r + done * o
    calls = [{"kind": "batch", "k": done, "in": F + done * r, "cached": 0, "out": done * o, "usd": 0.0},
             {"kind": "single", "k": 1, "in": F + r, "cached": 0, "out": o, "usd": 0.0}]
    est = r7.s1(calls, done)["total"]                    # the identity covers the items the run handled
    assert est == pytest.approx(done * (F + r + o))
    assert baseline_total - est == pytest.approx((n - done) * (F + r + o))


# ----- metrics, intervals, gates -----------------------------------------------------------------------------------------

def test_case_metrics_signs():
    m = r7.case_metrics(y_hat=1000.0, y=800.0, actual=200.0)
    assert m["e"] == pytest.approx(0.25)
    assert m["s_true"] == pytest.approx(0.75) and m["s_hat"] == pytest.approx(0.80)
    assert m["d"] == pytest.approx(0.05)
    assert r7.case_metrics(None, 1.0, 1.0) is None and r7.case_metrics(0.0, 1.0, 1.0) is None


def test_conformal_quantile():
    assert r7.conformal_q([0.01 * i for i in range(1, 10)]) == pytest.approx(0.09)   # ceil(0.9*10) = 9th
    assert r7.conformal_q([0.05, 0.02, 0.01]) == pytest.approx(0.05)                  # ceil(0.9*4) = 4 > 3 -> max
    assert r7.conformal_q([]) != r7.conformal_q([])


def _case(file, family, backend, route, e, actual_frac=0.2, m_s1=3, with_s1=True):
    y = 1000.0
    y_hat = y * (1 + e)
    actual = actual_frac * y
    mt = r7.case_metrics(y_hat, y, actual)
    c = {"file": file, "family": family, "backend": backend, "route": route, "n": 10, "m": m_s1 if with_s1 else 0,
         "actual": {"total": actual}, "truth": {"total": y, "usd": 1.0}, "cv_c_base": 0.02, "est": {}}
    if with_s1:
        c["est"]["s1"] = {"total": mt, "usd": r7.case_metrics(1.0 * (1 + e), 1.0, 0.2), "output": mt}
        c["s1_m"], c["s1_cv_c"] = m_s1, 0.01
    else:
        c["est"]["h2"] = {"total": mt, "output": mt}
        c["est"]["h1"] = {"total": mt, "output": mt}
    c["est"]["o1"] = {"output": mt}
    return c


def test_claim_h1a_passes_and_fails_on_known_errors():
    good = [_case("a", "fam1", "bk", f"r{i}", e) for i, e in enumerate((0.01, -0.02, 0.03, 0.0))]
    assert r7.claim_h1a(good)["holds"]
    bad = good + [_case("b", "fam2", "bk", "r9", 0.20)]
    assert not r7.claim_h1a(bad)["holds"]                    # max |e| above 15%
    drift = [_case("a", "fam1", "bk", f"r{i}", 0.08) for i in range(4)]
    assert not r7.claim_h1a(drift)["holds"]                  # median |e| above 5%


def test_claim_h1a_checks_each_cell_with_enough_cases():
    a = [_case("a", "fam1", "bk1", f"r{i}", 0.01) for i in range(4)]
    b = [_case("b", "fam2", "bk2", f"r{i}", 0.09) for i in range(3)]
    res = r7.claim_h1a(a + b)
    assert "bk2 / fam2" in res["cells_failing"]
    assert not res["holds"]


def test_claim_h1c_false_saving_and_sign():
    # true saving -20% (actual 1200 of a baseline 1000), estimate says +10%
    c = _case("a", "fam1", "bk", "r0", 0.0, actual_frac=1.2)
    c["est"]["s1"]["total"] = r7.case_metrics(1330.0, 1000.0, 1200.0)
    res = r7.claim_h1c([c])
    assert res["false_savings"] == 0 and res["n_true_nonpositive"] == 1       # estimate +10.0%: just under the line
    c2 = _case("a", "fam1", "bk", "r1", 0.0, actual_frac=1.2)
    c2["est"]["s1"]["total"] = r7.case_metrics(1500.0, 1000.0, 1200.0)
    assert r7.claim_h1c([c2])["false_savings"] == 1
    wrong = _case("a", "fam1", "bk", "r2", 0.0, actual_frac=0.5)
    wrong["est"]["s1"]["total"] = r7.case_metrics(400.0, 1000.0, 500.0)      # estimated saving -25%, true +50%
    assert r7.claim_h1c([wrong])["wrong_sign"] == 1


def test_claim_h2_uses_only_runs_without_individual_calls():
    cs = [_case("a", "fam1", "bk", f"r{i}", 0.02, with_s1=False) for i in range(3)] + [_case("a", "fam1", "bk", "s", 0.5)]
    for key in ("h1", "h2"):
        res = r7.claim_h2(cs, key)
        assert res["pooled"]["n"] == 3 and res["holds"]
    bad = [_case("a", "fam1", "bk", "r", 0.12, with_s1=False)]
    assert not r7.claim_h2(bad, "h2")["holds"]


def test_claim_h4_conformal_coverage_is_computed_from_the_other_family():
    cs = [_case("a", "fam1", "bk", f"r{i}", 0.01 * i) for i in range(6)] + [_case("b", "fam2", "bk", f"s{i}", 0.01 * i) for i in range(6)]
    res = r7.claim_h4(cs)
    assert res["n"] == 12 and res["pooled_coverage"] == 1.0
    for row in res["rows"]:
        assert row["n_cal"] == 6                              # calibration never includes the case's own family


def test_claim_h6_null_cases():
    c = _case("a", "fam1", "bk", "junyir k=1", 0.0, actual_frac=1.2)
    assert r7.claim_h6([c])["holds"]
    c["est"]["s1"]["total"] = r7.case_metrics(1500.0, 1000.0, 1200.0)         # reports +20% saving where the truth is -20%
    assert not r7.claim_h6([c])["holds"]


def test_claim_h7_budget():
    cs = [_case("a", "fam1", "bk", f"r{i}", 0.01) for i in range(5)]
    assert r7.claim_h7(cs)["holds"]                          # bound = 2 * 0.02 / sqrt(3) = 0.023
    cs = [_case("a", "fam1", "bk", f"r{i}", 0.05) for i in range(5)]
    assert not r7.claim_h7(cs)["holds"]


def test_verdict_logic():
    ok = {"holds": True}
    cells_ok = {"claude-code / squad48": {"med_abs_e": 0.01, "max_abs_e": 0.02}}
    assert r7.verdict({"holds": True, "cells": cells_ok}, ok, ok, ok) == "SUPPORTED"
    assert r7.verdict({"holds": False, "cells": cells_ok}, ok, ok, ok) == "CANDIDATE"
    assert r7.verdict({"holds": False, "cells": {"ollama / squad48": {"med_abs_e": 0.3, "max_abs_e": 0.4}}}, ok, ok, ok) == "NOT SUPPORTED"
    assert r7.verdict({"holds": True, "cells": cells_ok}, ok, {"holds": False}, ok) == "NOT SUPPORTED"
    assert r7.verdict({"holds": True, "cells": cells_ok}, ok, ok, {"holds": False}) == "NOT SUPPORTED"   # a null-case failure is never a candidate


# ----- whole pipeline on synthetic files ---------------------------------------------------------------------------------

def test_pipeline_on_synthetic_files_recovers_the_baseline(tmp_path):
    specs = synth_files(tmp_path)
    files = r7.load_files(tmp_path, specs)
    res = r7.score(files)
    cases = res["cases"]
    assert not res["unusable"]
    s1 = [c for c in cases if "s1" in c["est"]]
    assert len(s1) == 2                                      # one junyir run per file has individual calls
    for c in s1:
        assert abs(c["est"]["s1"]["total"]["e"]) < 0.02      # heavy harness, alike items
    # runs without individual calls get the history estimators; F comes from the other family only
    h = [c for c in cases if c["m"] == 0]
    assert h and all(c["est"]["h2"]["total"] for c in h)
    for c in h:
        assert abs(c["est"]["h2"]["total"]["e"]) < 0.03
        assert c["est"]["h1"]["total"]["e"] != c["est"]["h2"]["total"]["e"]


def test_history_f_never_uses_the_target_family(tmp_path):
    specs = synth_files(tmp_path)
    files = r7.load_files(tmp_path, specs)
    f1, f2 = files
    hist = r7.history_f(files, f1)
    assert hist["sources"] == [f2["name"]]
    lone = r7.history_f([f1], f1)
    assert lone["h1"] is None and lone["h2"] is None


def test_wrong_model_placebo_fails(tmp_path):
    specs = list(synth_files(tmp_path))
    # a light backend of the same sizes, to be the "other backend" of the placebo
    rng = random.Random(9)
    for fam, n in (("fam1", 24), ("fam2", 48)):
        make_file(tmp_path, f"light-{fam}.json", "sim-light", n, 1200, 0, [rng.uniform(200, 900) for _ in range(n)], [25.0] * n,
                  singles=(1, 2))
        specs.append((f"light-{fam}.json", fam))
    files = r7.load_files(tmp_path, tuple(specs))
    res = r7.score(files)
    assert res["H5"]["p1_med_abs_e"] > 0.5 and res["H5"]["p2_med_abs_e"] > 0.5
    assert res["H5"]["holds"]


def test_noise_floor_and_descriptives_are_reported(tmp_path):
    specs = synth_files(tmp_path)
    res = r7.score(r7.load_files(tmp_path, specs))
    assert res["aa_noise"]["n"] == 0                          # no ollama files in the synthetic set
    assert 0.0 <= res["descriptive"]["rho2_log"] <= 1.0 or res["descriptive"]["rho2_log"] != res["descriptive"]["rho2_log"]


def test_clean_turns_nan_into_null():
    out = r7._clean({"a": float("nan"), "b": [1.0, float("inf")], "c": {"d": 2}})
    assert out == {"a": None, "b": [1.0, None], "c": {"d": 2}}


def test_excluded_inputs_are_listed():
    assert "squad48-holdout-adaptive-claude-code.json" in r7.EXCLUDED_FILES
    assert "compact-only" in r7.EXCLUDED_ROUTES


# ----- the committed result (skipped until the scoring run exists) -------------------------------------------------------

RESULT = Path(__file__).resolve().parents[1] / "bench" / "optimizer_lab" / "results" / "baseline-estimate-r7.json"


@pytest.mark.skipif(not RESULT.exists(), reason="round 7 not scored yet")
def test_committed_result_has_no_private_strings():
    text = RESULT.read_text()
    for needle in ("/home/", "/root/", "/tmp/", "@", "password", "api_key", "sk-ant", "Bearer "):
        assert needle not in text, needle


@pytest.mark.skipif(not RESULT.exists(), reason="round 7 not scored yet")
def test_rerun_reproduces_the_committed_claims():
    committed = json.loads(RESULT.read_text())
    again = r7.run(None)
    assert again["claims"] == committed["claims"]
    assert again["H1a"]["pooled"]["med_abs_e"] == pytest.approx(committed["H1a"]["pooled"]["med_abs_e"])

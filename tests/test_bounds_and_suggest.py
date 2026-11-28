import json

from carpool.replay import Row, Thresholds, add_intervals, recommend, wilson
from carpool.suggest import apply, evaluate, suggest
from carpool.types import Completion
from carpool.workload import load_workload

INV = "bench/suite/data/invoices/workload.json"


def row(plan, cost, correct, n=100, regs=()):
    return Row(plan, "none", n, correct, correct / n, "expected answers", n, 0, 10, 0, 0, 0, 0, 0, cost, "reported",
               0, 0, cost / correct, 1.0, 1.0, False, {}, regressions=list(regs))


def test_wilson_and_intervals():
    lo, hi = wilson(0, 48)
    assert lo == 0 and 0.07 < hi < 0.08  # zero in 48: upper bound about 7.4%
    ids = [str(i) for i in range(100)]
    d, g = row("direct", 1.0, 100), row("grouped", 0.2, 98, regs=["0", "1"])
    add_intervals(d, d, set(ids), set(ids), ids, 0)
    add_intervals(g, d, set(ids[2:]), set(ids), ids, 0)
    assert g.quality_ci[0] < 0.98 < g.quality_ci[1] and g.regression_rate_upper > 0.02
    assert 0.78 < g.saving_ci[0] <= g.saving_ci[1] < 0.81


def test_bounds_mode_is_stricter():
    ids = [str(i) for i in range(30)]
    d, g = row("direct", 1.0, 30, n=30), row("grouped", 0.9, 30, n=30)
    for r in (d, g):
        add_intervals(r, d, set(ids), set(ids), ids, 0)
    assert recommend([d, g], Thresholds(min_saving=0.05))["plan"] == "grouped"
    rec = recommend([d, g], Thresholds(min_saving=0.05, use_bounds=True, max_regression_rate=0.05))
    assert rec["plan"] == "direct"
    reasons = rec["verdicts"][1]["reasons"]
    assert any("could be as high as" in x for x in reasons)  # 0 of 30 still allows ~11%


def test_suggest_keeps_only_checks_that_never_reject_correct_answers(tmp_path):
    w = load_workload(INV)
    proposals = [
        {"type": "grounded", "fields": ["vendor"]},
        {"type": "matches", "field": "invoice_no", "pattern": "IN-\\d+"},      # rejects other prefixes: drop
        {"type": "one_of", "field": "currency", "values": ["EUR", "USD", "GBP"]},
        {"type": "in_range", "field": "total", "min": -1e9, "max": 1e9},     # catches nothing: drop
        {"type": "nonsense"},
    ]

    def model(prompt):
        assert "CORRECT ANSWER" in prompt and "NEVER reject a correct answer" in prompt
        return Completion("```json\n" + json.dumps(proposals) + "\n```", cost_usd=0.01, model="m")

    rep = suggest(w, model)
    kept = {json.dumps(k, sort_keys=True) for k in rep["kept"]}
    assert kept == {json.dumps(proposals[0], sort_keys=True), json.dumps(proposals[2], sort_keys=True)}
    ev = {json.dumps(e["check"], sort_keys=True): e for e in rep["evaluations"]}
    assert ev[json.dumps(proposals[1], sort_keys=True)]["false_rejections"] > 0
    assert ev[json.dumps(proposals[4], sort_keys=True)]["valid"] is False
    out = apply(INV, rep["kept"], str(tmp_path / "w.json"))
    d = json.loads(open(out).read())
    assert len(d["checks"]) == 4  # the two existing checks plus the two kept ones
    assert apply(str(tmp_path / "w.json"), rep["kept"]) and len(json.loads(open(out).read())["checks"]) == 4  # no duplicates


def test_evaluate_without_known_answers():
    w = load_workload(INV)
    for r in w.records:
        r.meta.pop("expected", None)
    assert "error" in suggest(w, lambda p: Completion("[]"))
    assert evaluate({"type": "grounded", "fields": ["vendor"]}, w)["catch_rate"] is None

"""The opt-in --noninferiority-margin rule of the planner: a paired test replaces "min records" and "max quality drop"; the default is unchanged."""
import json

import pytest

from carpool.cli import main
from carpool.replay import Row, Thresholds, recommend


def row(plan, cost, correct, n=100, regs=0, imps=0):
    return Row(plan, "none", n, correct, correct / n, "expected answers", n, 0, 10, 0, 0, 0, 0, 0, cost, "reported",
               0, 0, cost / max(correct, 1), 1.0, 1.0, False, {}, regressions=[f"r{i}" for i in range(regs)],
               improvements=[f"i{i}" for i in range(imps)], labeled_n=n)


def test_default_is_unchanged():
    t = Thresholds()
    assert t.noninferiority_margin is None
    d, g = row("direct", 1.0, 100), row("grouped", 0.2, 100)
    assert recommend([d, g], t)["plan"] == "grouped"                       # the old rule: 100 records, no drop, saves 80%
    d, g = row("direct", 1.0, 100), row("grouped", 0.2, 98, regs=2)
    assert recommend([d, g], t)["plan"] == "direct"                        # max_quality_drop 0: any drop disqualifies


def test_identical_answers_on_100_records_cannot_certify_two_points():
    d, g = row("direct", 1.0, 100), row("grouped", 0.2, 100)
    rec = recommend([d, g], Thresholds(noninferiority_margin=0.02))
    assert rec["plan"] == "direct" and rec["fallback"]
    why = rec["verdicts"][1]["reasons"]
    assert any("not certified as good as direct within 2.0%" in x and "lost 0 and gained 0 of 100" in x for x in why)
    # three points and 100 records: -2.6 points is above -3
    assert recommend([d, g], Thresholds(noninferiority_margin=0.03))["plan"] == "grouped"
    # enough records
    d, g = row("direct", 1.0, 300, n=300), row("grouped", 0.2, 300, n=300)
    assert recommend([d, g], Thresholds(noninferiority_margin=0.02))["plan"] == "grouped"


def test_min_records_and_quality_drop_do_not_apply_when_the_test_is_on():
    # 20 records: the old rule refuses on size alone; the test gives its own reason, and a clear gain is certified even on few records
    d, g = row("direct", 1.0, 10, n=20), row("grouped", 0.2, 20, n=20, imps=10)
    assert recommend([d, g], Thresholds())["reason"].startswith("insufficient evidence")
    rec = recommend([d, g], Thresholds(noninferiority_margin=0.05))
    assert rec["plan"] == "grouped"
    # a plan 2 records worse than direct is allowed by max_quality_drop=0.05 but not certified at a 2-point margin
    d, g = row("direct", 1.0, 100), row("grouped", 0.2, 98, regs=2)
    assert recommend([d, g], Thresholds(max_quality_drop=0.05))["plan"] == "grouped"
    assert recommend([d, g], Thresholds(max_quality_drop=0.05, noninferiority_margin=0.02))["plan"] == "direct"


def test_a_plan_that_is_clearly_worse_is_refused_with_the_reason():
    d, g = row("direct", 1.0, 100), row("grouped", 0.2, 85, regs=15)
    rec = recommend([d, g], Thresholds(noninferiority_margin=0.05))
    assert rec["plan"] == "direct" and "inferior" in rec["verdicts"][1]["reasons"][0]


def test_other_rules_still_apply():
    d, g = row("direct", 1.0, 300, n=300), row("grouped", 0.99, 300, n=300)
    rec = recommend([d, g], Thresholds(noninferiority_margin=0.02))
    assert rec["plan"] == "direct" and any("saves" in x for x in rec["verdicts"][1]["reasons"])


@pytest.mark.parametrize("labeled_n", [0, 1, None])
def test_missing_labels_cannot_certify_a_plan(labeled_n):
    correct = 1 if labeled_n == 1 else 1000
    d, g = row("direct", 1.0, correct, n=1000), row("grouped", 0.2, correct, n=1000)
    d.labeled_n = g.labeled_n = labeled_n
    if labeled_n == 0:
        d.quality_basis = g.quality_basis = "passed schema and checks"
    rec = recommend([d, g], Thresholds(noninferiority_margin=0.02))
    assert rec["fallback"]
    assert "expected answers for every held-out record" in rec["verdicts"][1]["reasons"][0]


def test_selection_accounts_for_multiple_candidates():
    d, g, r = (row(plan, cost, 150, n=150)
               for plan, cost in (("direct", 1.0), ("grouped", 0.2), ("routed", 0.3)))
    thresholds = Thresholds(noninferiority_margin=0.02)
    assert recommend([d, g], thresholds)["plan"] == "grouped"
    assert recommend([d, g, r], thresholds)["fallback"]


def test_cli_flag(tmp_path, capsys):
    from tests.test_replay import SCHEMA, workload

    w = workload(60)
    (tmp_path / "r.jsonl").write_text("\n".join(json.dumps({"id": r.id, "text": r.text, "expected": r.expected}) for r in w.records))
    (tmp_path / "w.json").write_text(json.dumps({"name": "inv", "instructions": w.instructions, "schema": SCHEMA, "records": "r.jsonl",
                                                 "checks": w.check_specs, "provenance": w.provenance}))
    out = tmp_path / "rep.json"
    assert main(["replay", str(tmp_path / "w.json"), "--plans", "grouped", "--json", str(out), "--noninferiority-margin", "0.02"]) == 0
    rep = json.loads(out.read_text())
    assert rep["provenance"]["thresholds"]["noninferiority_margin"] == 0.02
    assert all(r["labeled_n"] == r["n"] for r in rep["rows"])
    with pytest.raises(SystemExit, match="between 0 and 1"):
        main(["replay", str(tmp_path / "w.json"), "--noninferiority-margin", "2"])
    (tmp_path / "r.jsonl").write_text(json.dumps({"id": "unlabeled", "text": "record"}) + "\n")
    with pytest.raises(SystemExit, match="expected answers for every held-out"):
        main(["replay", str(tmp_path / "w.json"), "--plans", "grouped", "--holdout", "1",
              "--noninferiority-margin", "0.02"])

"""`carpool certify`: score a saved replay report with the paired test."""
import json
from pathlib import Path

import pytest

from carpool.certify import certify_report
from carpool.cli import main


def row(plan, n, correct, cost, regs=0, imps=0, state="none"):
    return {"plan": plan, "cache_state": state, "n": n, "correct": correct, "cost_usd": cost,
            "regressions": [f"r{i}" for i in range(regs)], "improvements": [f"i{i}" for i in range(imps)],
            "quality_basis": "expected answers", "labeled_n": n}


def report():
    return {"rows": [row("direct", 100, 100, 10.0), row("grouped", 100, 100, 1.0), row("routed", 100, 90, 0.5, regs=10),
                     row("grouped+cache", 100, 100, 0.2, state="warm")]}


def test_certify_report_calls_and_counts():
    out = {r["plan"]: r for r in certify_report(report(), (0.02, 0.05))}
    assert set(out) == {"grouped", "routed"}                      # direct and warm rows are not scored
    g, r = out["grouped"], out["routed"]
    assert (g["lost"], g["gained"], r["lost"], r["gained"]) == (0, 0, 10, 0)
    assert g["calls"]["2.0%"] == "inconclusive" and g["calls"]["5.0%"] == "non-inferior"   # 100 identical records: bound -2.6 points
    assert r["calls"]["5.0%"] == "inferior" and r["works"]["5.0%"] is False
    assert g["works"]["5.0%"] is True and g["saving"] == 0.9


def test_required_records_and_break_even_present_when_there_is_discordance():
    r = next(x for x in certify_report(report()) if x["plan"] == "routed")
    need = r["required_records"]["2.0%"]
    assert need["n"] > 1000 and need["break_even_production_records"] > need["n"] and need["x_this_report"] > 10


def test_no_direct_row_is_an_error():
    with pytest.raises(ValueError):
        certify_report({"rows": [row("grouped", 10, 10, 1.0)]})


def test_cli_prints_and_json(tmp_path, capsys):
    p = tmp_path / "rep.json"
    p.write_text(json.dumps(report()))
    main(["certify", str(p), "--margins", "0.05"])
    out = capsys.readouterr().out
    assert "grouped:" in out and "routed: lost 10, gained 0" in out and "margin  5.0%: non-inferior and cheap enough: works" in out
    main(["certify", str(p), "--json"])
    assert json.loads(capsys.readouterr().out)[0]["plan"] == "grouped"
    with pytest.raises(SystemExit, match="direct row"):
        q = tmp_path / "bad.json"
        q.write_text(json.dumps({"rows": []}))
        main(["certify", str(q)])


def test_legacy_report_cannot_certify_without_label_coverage():
    rep = json.loads(Path("results/real-api/agree/bfcl-simple.json").read_text())
    with pytest.raises(ValueError, match="expected answers for every"):
        certify_report(rep)


@pytest.mark.parametrize("label_count", [0, 1])
def test_report_requires_complete_label_coverage(label_count):
    rep = report()
    rep["rows"][1]["labeled_n"] = label_count
    with pytest.raises(ValueError, match="expected answers for every"):
        certify_report(rep)


def test_missing_pairing_cannot_certify_an_inferior_plan():
    rep = {"rows": [row("direct", 1000, 950, 10.0), row("grouped", 1000, 700, 1.0)]}
    with pytest.raises(ValueError, match="reconcile"):
        certify_report(rep)
    del rep["rows"][1]["regressions"]
    with pytest.raises(ValueError, match="explicit regression"):
        certify_report(rep)


def test_accuracy_can_be_compared_when_baseline_is_free():
    rep = report()
    rep["rows"][0]["cost_usd"] = 0.0
    r = next(x for x in certify_report(rep) if x["plan"] == "routed")
    assert r["saving"] is None
    assert r["calls"]["5.0%"] == "inferior"
    assert r["required_records"]["2.0%"]["cost_in_direct_runs_of_this_report"] is None

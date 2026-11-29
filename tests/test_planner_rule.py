import json
from pathlib import Path

from bench.suite.planner_rule import RUNS, choose


def row(s, plan, loss, sav):
    return {"set": s, "plan": plan, "correct": 100 - loss, "direct_correct": 100, "net_loss_vs_direct": loss, "saving_vs_direct": sav}


def test_choose_picks_largest_saving_among_qualifying_in_both_runs():
    r1 = [row("x", "direct", 2, .94), row("x", "direct+shots:4", 1, .85), row("x", "direct+shots:12", 1, .70)]
    r2 = [row("x", "direct", 2, .94), row("x", "direct+shots:4", 3, .85), row("x", "direct+shots:12", 2, .70)]
    assert choose([r1, r2])["x"]["choice"] == "direct"          # shots:4 fails in run 2
    r2[0]["net_loss_vs_direct"] = 3
    assert choose([r1, r2])["x"]["choice"] == "direct+shots:12"
    r2[2]["net_loss_vs_direct"] = 5
    assert choose([r1, r2])["x"]["choice"] == "keep direct (Sonnet)"


def test_saved_runs_give_expected_choices():
    res = choose([json.loads(Path(p).read_text()) for p in RUNS])
    assert {s: v["choice"] for s, v in res.items()} == {"clinc150": "direct", "bfcl-simple": "direct+shots:4",
                                                         "cuad": "direct+shots:4", "banking77": "direct+shots:4"}

import json

from bench.suite import planner_holdout_score as ps
from carpool.replay import split
from carpool.workload import load_workload


def _fake(tmp_path, s, sonnet_wrong, haiku_wrong, son_cost=1.0, h_cost=0.1):
    w = load_workload(f"bench/suite/data/{ps.SETS[s][0]}/workload.json")
    ev = [r.id for r in split(w.records, 0.7, 0)[0]]

    def answers(wrong):
        return {i: {"ok": True, "data": ({"__x": 1} if i in wrong else dict(w.expected[i]))} for i in ev}

    def report(plans, costs):
        return {"rows": [{"plan": p, "cache_state": "none", "cost_usd": c} for p, c in zip(plans, costs)]}

    for d, plans, wrongs, costs in (("sonnet", ["direct"], [sonnet_wrong], [son_cost]),
                                    ("haiku-run1", ["direct+shots:4"], [haiku_wrong], [h_cost]),
                                    ("haiku-run2", ["direct+shots:4"], [haiku_wrong], [h_cost])):
        (tmp_path / d).mkdir(exist_ok=True)
        (tmp_path / d / f"{s}-answers.json").write_text(json.dumps({"plans": {p: answers(x) for p, x in zip(plans, wrongs)}}))
        (tmp_path / d / f"{s}.json").write_text(json.dumps(report(plans, costs)))
    (tmp_path / "rule.json").write_text(json.dumps({"choice": {s: {"choice": "direct+shots:4"}}}))
    return ev


def test_score_pass_and_fail(tmp_path):
    ev = _fake(tmp_path, "banking77", set(), set())
    _fake(tmp_path, "banking77", set(), set(ev[:2]))
    r = ps.score(tmp_path, ("banking77",))["sets"]["banking77"]
    assert r["works"] is True and r["runs"]["haiku-run1"]["direct+shots:4"]["net_loss_vs_sonnet"] == 2
    _fake(tmp_path, "banking77", set(), set(ev[:3]))
    assert ps.score(tmp_path, ("banking77",))["sets"]["banking77"]["works"] is False   # 3 records lost
    _fake(tmp_path, "banking77", set(), set(), h_cost=0.5)
    assert ps.score(tmp_path, ("banking77",))["sets"]["banking77"]["works"] is False   # only 50% cheaper

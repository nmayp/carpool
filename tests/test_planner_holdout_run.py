from bench.suite.planner_holdout_run import swapped_split
from carpool.replay import split
from carpool.workload import load_workload


def test_swapped_split_is_old_split_reversed_and_disjoint():
    w = load_workload("bench/suite/data/banking77/workload.json")
    tune, held = split(w.records, 0.7, 0)
    pool, ev = swapped_split(w.records, 0.7, 0)
    assert [r.id for r in ev] == [r.id for r in tune] and [r.id for r in pool] == [r.id for r in held]
    assert not {r.id for r in pool} & {r.id for r in ev}
    assert all(r.expected for r in pool + ev)

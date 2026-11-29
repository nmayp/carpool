"""The BFCL converter, offline, on a tiny fixture in the leaderboard's file format."""
import importlib.util
import json
from pathlib import Path

from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("real_bfcl", ROOT / "bench/suite/real_bfcl.py")
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)


def q(i, request, props, required):
    return {"id": f"simple_{i}", "question": [[{"role": "user", "content": request}]],
            "function": [{"name": "f.g", "description": "d",
                          "parameters": {"type": "dict", "properties": props, "required": required}}]}


QS = [
    q(0, "Area for base 10 and height 5.", {"base": {"type": "integer"}, "height": {"type": "integer"},
                                            "unit": {"type": "string"}}, ["base", "height"]),
    q(1, "City is Paris.", {"city": {"type": "string"}}, ["city"]),
    q(2, "Weather in Rome, in units please.", {"city": {"type": "string"}, "unit": {"type": "string"}}, ["city"]),
    q(3, "Two ways.", {"a": {"type": "string"}}, ["a"]),
]
ANS = [
    {"id": "simple_0", "ground_truth": [{"f.g": {"base": [10], "height": [5], "unit": ["units", ""]}}]},
    {"id": "simple_1", "ground_truth": [{"f.g": {"city": ["Paris"]}}]},
    {"id": "simple_2", "ground_truth": [{"f.g": {"city": ["Rome"], "unit": ["units", ""]}}]},   # "units" in the request
    {"id": "simple_3", "ground_truth": [{"f.g": {"a": ["x", "y"]}}]},                         # two acceptable values
]


def test_only_unambiguous_gold_is_kept_and_optionals_are_dropped():
    recs, n = rb.build(QS, ANS, n=10, seed=1)
    ids = sorted(r["id"] for r in recs)
    assert ids == ["simple_0", "simple_1"] and n == 2
    r0 = [r for r in recs if r["id"] == "simple_0"][0]
    assert r0["expected"] == {"name": "f.g", "arguments": {"base": 10, "height": 5}}   # unit omitted
    assert "Function specification" in r0["text"] and "base 10" in r0["text"]


def test_workload_and_tool_call_check(tmp_path, monkeypatch):
    monkeypatch.setattr(rb, "OUT", tmp_path)
    (tmp_path / "q.json").write_text("\n".join(map(json.dumps, QS)))
    (tmp_path / "a.json").write_text("\n".join(map(json.dumps, ANS)))
    rb.main(str(tmp_path / "q.json"), str(tmp_path / "a.json"), n=10, seed=1)
    w = load_workload(str(tmp_path / "workload.json"))
    assert len(w.records) == 2 and w.provenance["license"] == "Apache 2.0"
    chk = w.checks[0]
    for r in w.records:
        assert chk(r, r.expected) is None                      # the gold call is a valid call
    assert chk(w.records[0], {"name": "other", "arguments": {}}) is not None


def test_nested_object_gold_is_skipped():
    qs = [q(9, "Paint a 20 by 12 wall.", {"area": {"type": "dict"}}, ["area"])]
    ans = [{"id": "simple_9", "ground_truth": [{"f.g": {"area": [{"width": [20], "height": [12]}]}}]}]
    assert rb.build(qs, ans, n=5, seed=1) == ([], 0)

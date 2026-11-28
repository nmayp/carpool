"""The few-shot CLINC150 converter and the few-shot savings prediction, offline, on a tiny fixture."""
import importlib.util
import json
from pathlib import Path

from carpool.replay import split
from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


fs = _load("real_clinc150_fewshot", "bench/suite/real_clinc150_fewshot.py")
LABELS = [f"intent{i}" for i in range(40)] + ["oos"]


def _fixture(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    recs = [{"id": f"c-{i:03d}", "text": f"utterance {i}", "expected": {"intent": LABELS[i % 41]}} for i in range(120)]
    (src / "records.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    (src / "workload.json").write_text(json.dumps({
        "name": "clinc150", "instructions": "Classify.", "records": "records.jsonl", "provenance": {"license": "CC BY 3.0"},
        "schema": {"type": "object", "additionalProperties": False, "required": ["intent"],
                   "properties": {"intent": {"type": "string", "enum": LABELS}}},
        "checks": [{"type": "one_of", "field": "intent", "values": LABELS}]}))
    return src


def test_examples_come_only_from_the_tuning_split_and_leave_the_held_out_set_unchanged(tmp_path):
    src, out = _fixture(tmp_path), tmp_path / "out"
    before = load_workload(str(src / "workload.json"))
    held_before = {r.id for r in split(before.records, 0.7, 0)[1]}
    info = fs.build(src, out, n=10, n_oos=2, seed=1)
    after = load_workload(str(out / "workload.json"))
    ex = set(json.loads((out / "workload.json").read_text())["provenance"]["few_shot"]["example_ids"])
    assert info["examples"] == len(ex) == 10
    assert not ex & held_before                                   # never a held-out record
    assert ex.isdisjoint(r.id for r in after.records)             # and not a record to be classified
    assert {r.id for r in split(after.records, 0.7, 0)[1]} == held_before
    assert sum(ln.startswith("- ") for ln in after.instructions.splitlines()) == 10
    assert 1 <= sum(" -> oos" in ln for ln in after.instructions.splitlines()) <= 2   # the fixture has few oos
    assert (out / "LICENSE.md").read_text().count("CC BY 3.0") >= 1


def test_build_is_deterministic(tmp_path):
    src = _fixture(tmp_path)
    fs.build(src, tmp_path / "a", n=8, n_oos=1, seed=5)
    fs.build(src, tmp_path / "b", n=8, n_oos=1, seed=5)
    assert (tmp_path / "a/workload.json").read_text() == (tmp_path / "b/workload.json").read_text()


def test_committed_fewshot_workload_is_valid_and_its_examples_are_tuning_records():
    w = load_workload(str(ROOT / "bench/suite/data/clinc150-fewshot/workload.json"))
    ids = set(w.provenance["few_shot"]["example_ids"])
    base = load_workload(str(ROOT / "bench/suite/data/clinc150/workload.json"))
    tune = {r.id for r in split(base.records, 0.7, 0)[0]}
    assert ids <= tune and len(ids) == w.provenance["few_shot"]["n"]
    assert len(w.records) == len(base.records) - len(ids)


def test_plan_grammar_allows_cache_and_batch_together():
    from carpool.replay import parse_plan
    p = parse_plan("grouped+cache+batch")
    assert p.cache and p.batch and p.base == "grouped"
    assert parse_plan("direct+cache").cache


def test_plan_cost_cache_and_batch_arithmetic():
    sm = _load("savings_model", "bench/suite/savings_model.py")

    class P:
        input, output, read, write, batch_discount = 2.0, 10.0, 0.1, 2.5, 0.5

    plain = sm.plan_cost(10, 1, 1000, 100, 10, P)
    assert abs(plain - 10 * (1100 * 2.0 + 10 * 10.0) / 1e6) < 1e-12
    cached = sm.plan_cost(10, 1, 1000, 100, 10, P, cache=True)
    assert abs(cached - (1000 * 2.5 + 9 * 1000 * 0.1 + 10 * (100 * 2.0 + 100)) / 1e6) < 1e-12
    assert abs(sm.plan_cost(10, 1, 1000, 100, 10, P, batch=True) - plain / 2) < 1e-12

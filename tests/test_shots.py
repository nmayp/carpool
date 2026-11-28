"""The shots:k lever: nearest labelled tuning-split examples, never held-out records, no network."""
import json

from carpool.extract import Record
from carpool.replay import Backends, parse_plan, run_plan
from carpool.shots import ShotIndex, with_shots
from carpool.workload import Workload


def _recs():
    rows = [("a1", "my card has not arrived yet", "card_arrival"), ("a2", "where is my new card, still waiting", "card_arrival"),
            ("b1", "i lost my phone and card", "lost_or_stolen_card"), ("b2", "someone stole my wallet", "lost_or_stolen_card"),
            ("c1", "top up failed again", "top_up_failed"), ("q1", "my card still has not arrived", "card_arrival"),
            ("q2", "unlabelled record", None)]
    return [Record(i, t, {"expected": {"intent": e}} if e else {}) for i, t, e in rows]


def test_nearest_is_by_text_similarity_and_skips_unlabelled():
    idx = ShotIndex(_recs())
    assert len(idx.items) == 6  # the record without an expected answer is not an example
    near = [r.id for r in idx.nearest("card has not arrived", 2)]
    assert set(near) <= {"a1", "a2", "q1"} and "c1" not in near


def test_with_shots_puts_pairs_before_the_record_nearest_last():
    idx = ShotIndex(_recs()[:5])
    out = with_shots(idx, "my card has not arrived", 2)
    assert out.endswith("my card has not arrived")
    assert out.count("Example output:") == 2
    assert json.dumps({"intent": "card_arrival"}) in out
    assert out.index("my card has not arrived yet") > out.index("Example input")


def test_lever_uses_only_tuning_records_and_sends_examples():
    recs = _recs()[:6]
    held = recs[5:]  # q1 is held out
    sent = []

    def backend(prompt):
        from carpool.types import Completion
        sent.append(str(prompt))
        return Completion(text=json.dumps({"id": "q1", "intent": "card_arrival"}), input_tokens=1, output_tokens=1)

    schema = {"type": "object", "properties": {"intent": {"type": "string"}}, "required": ["intent"]}
    w = Workload(name="t", instructions="Classify.", schema=schema, records=recs, checks=[], group_key=None) \
        if "group_key" in Workload.__dataclass_fields__ else None
    assert w is not None
    b = Backends(primary=lambda: backend)
    res, _ = run_plan(parse_plan("direct+shots:2"), w, held, b)
    assert sent and "Example input" in sent[0]
    assert sent[0].count("Example output:") == 2
    # the held-out record's own answer must never be among the examples
    assert sent[0].count("my card still has not arrived") == 1


def test_cheap_single_with_shots_plan_runs_offline_through_replay():
    """`direct+routed+shots:4`: the cheap model answers one record per request with examples; failures escalate."""
    from tests.test_replay import workload
    from carpool.replay import mock_backends, replay

    w = workload(60)
    plan = parse_plan("direct+routed+shots:4")
    assert plan.routed == "cascade" and ("shots", "4") in plan.levers
    rep = replay(w, [plan], mock_backends(w))
    row = next(r for r in rep["rows"] if r["plan"] == "direct+routed+shots:4")
    assert row["n"] == rep["records"]["held_out"] and row["requests"] >= row["n"]
    assert set(row["models"]) >= {"mock-small"}  # the cheap model answered first


def test_shots_without_tuning_records_is_an_error():
    from tests.test_replay import workload
    from carpool.replay import mock_backends, replay

    import pytest

    with pytest.raises(ValueError, match="shots needs labelled tuning records"):
        replay(workload(40), [parse_plan("direct+shots:2")], mock_backends(workload(40)), holdout=1.0)

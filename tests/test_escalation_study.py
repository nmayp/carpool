"""The pure helpers of the escalation study, offline."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("escalation_study", Path(__file__).resolve().parents[1] / "bench/suite/escalation_study.py")
es = importlib.util.module_from_spec(spec)
spec.loader.exec_module(es)


def test_length_rule_learns_a_cut_or_nothing():
    assert es.learn_len([(10, False), (20, False), (30, True), (40, True), (50, True)]) == 30
    assert es.learn_len([(10, False), (20, False), (30, False), (40, False)]) is None
    assert es.learn_len([(1, False), (2, False)]) is None          # fewer than 3 in any tail


def test_answer_signature_is_the_value_for_one_field_and_the_null_pattern_for_several():
    assert es.sig({"intent": "oos"}, ["intent"]) == '"oos"'
    assert es.sig({"a": None, "b": "x"}, ["a", "b"]) == "N|V"
    assert es.sig(None, ["a"]) == "none"


def test_wilson_upper_bound_is_above_the_rate_and_shrinks_with_n():
    assert es.wilson_upper(2, 30) > 2 / 30
    assert es.wilson_upper(2, 300) < es.wilson_upper(2, 30)
    assert es.wilson_upper(0, 30) > 0


def test_same_value_rec_needs_both_ok_and_equal_fields():
    a = {"ok": True, "data": {"x": "A b"}}
    assert es.same_value_rec(a, {"ok": True, "data": {"x": "a  B"}})
    assert not es.same_value_rec(a, {"ok": False, "data": None})
    assert not es.same_value_rec(a, {"ok": True, "data": {"x": "c"}})

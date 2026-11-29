import json
import re

import pytest

from carpool.cli import main
from carpool.extract import (Record, as_records, build_prefix, build_prompt, extract, grounded, in_range,
                             matches, one_of, parse_plain, parse_reply, required, score)
from carpool.mockllm import MockBatchLLM, MockLLM
from carpool.schema import Schema, validate
from carpool.types import CachedPrompt, Completion

SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "amount": {"type": "number"}},
    "required": ["name", "amount"],
    "additionalProperties": False,
}


def recs(n=6):
    return [{"id": f"r{i}", "text": f"Order by Person{i} for {100 + i} EUR.",
             "expected": {"name": f"Person{i}", "amount": 100 + i}} for i in range(n)]


class Scripted:
    """Answers from a function of (record id, record text, attempt number seen in the prompt)."""

    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        rows = []
        for rid, body in re.findall(r"### RECORD (\S+)\n(.*?)(?=\n\n### RECORD |\n*\Z)", prompt, re.S):
            m = re.search(r"Attempt (\d+)\.", body)
            d = self.answer(rid, body, int(m.group(1)) if m else 1)
            if d is not None:
                rows.append({"id": rid, "data": d})
        return Completion(json.dumps(rows), input_tokens=len(prompt) // 4, output_tokens=10)


def good(rid, body, attempt):
    i = int(rid[1:])
    return {"name": f"Person{i}", "amount": 100 + i}


# --- schema ---------------------------------------------------------------------

def test_schema_validator_basics():
    assert validate({"name": "a", "amount": 1}, SCHEMA) == []
    assert validate({"name": "a"}, SCHEMA) == ["$.amount: required"]
    assert "expected number" in validate({"name": "a", "amount": "1"}, SCHEMA)[0]
    assert validate({"name": "a", "amount": 1, "x": 1}, SCHEMA) == ["$.x: not allowed"]
    assert validate(True, {"type": "number"})  # bools are not numbers
    assert validate(None, {"type": ["string", "null"]}) == []
    assert validate("2026-02-30", {"type": "string", "format": "date"})
    assert validate("2026-02-28", {"type": "string", "format": "date"}) == []
    assert validate(5, {"enum": [1, 2]}) and validate(3, {"minimum": 4})
    s = {"$defs": {"P": {"type": "integer"}}, "type": "array", "items": {"$ref": "#/$defs/P"}, "maxItems": 2}
    assert validate([1, 2], s) == [] and validate([1, "x"], s) and validate([1, 2, 3], s)


def test_pydantic_schema():
    pydantic = pytest.importorskip("pydantic")

    class Order(pydantic.BaseModel):
        name: str
        amount: float

    sch = Schema(Order)
    data, errs = sch.check({"name": "x", "amount": "3.5"})
    assert errs == [] and data == {"name": "x", "amount": 3.5}  # pydantic coerces
    _, errs = sch.check({"name": "x"})
    assert errs and "amount" in errs[0]
    res = extract(recs(3), "Extract.", Order, Scripted(good), max_batch=3)
    assert all(r.ok for r in res)


# --- records and parsing ----------------------------------------------------------

def test_record_ids_must_be_unique_and_nonempty():
    with pytest.raises(ValueError, match="duplicate"):
        as_records([{"id": "a", "text": "x"}, {"id": "a", "text": "y"}])
    with pytest.raises(ValueError):
        as_records([{"id": " ", "text": "x"}])
    r = Record.from_dict({"id": 1, "name": "x", "expected": {"a": 1}})
    assert r.id == "1" and "expected" not in r.text and r.expected == {"a": 1}


def test_parse_reply_binds_by_id():
    text = json.dumps([{"id": "a", "data": {"v": 1}}, {"id": "b", "data": {"v": 2}}, {"id": "b", "data": {"v": 3}},
                       {"id": "zz", "data": {"v": 9}}, {"id": "c", "data": "nope"}])
    ok, bad = parse_reply("```json\n" + text + "\n```", ["a", "b", "c", "d"])
    assert ok == {"a": {"v": 1}}
    assert bad == {"b": "duplicate id in reply", "c": "no data object", "d": "missing from reply"}
    ok, bad = parse_reply("no json here", ["a"])
    assert ok == {} and bad == {"a": "unparseable reply"}


def test_parse_plain_is_positional():
    ok, bad = parse_plain('A[1]: {"v": 1}\nA[3]: {"v": 3}\nA[9]: {"v": 9}', ["a", "b", "c"])
    assert ok == {"a": {"v": 1}, "c": {"v": 3}} and bad == {"b": "missing from reply"}


def test_prompt_has_stable_prefix_and_ids():
    sch = Schema(SCHEMA)
    pre = build_prefix("Extract.", sch)
    rs = as_records(recs(2))
    p = build_prompt(pre, rs, {r.id: r.text for r in rs}, cache=True)
    assert isinstance(p, CachedPrompt) and p.prefix == pre and p.startswith(pre)
    assert "### RECORD r0" in p and "### RECORD r1" in p and "expected" not in p
    assert not isinstance(build_prompt(pre, rs, {r.id: r.text for r in rs}), CachedPrompt)


# --- the engine -------------------------------------------------------------------

def test_grouped_requests_and_all_ok():
    b = Scripted(good)
    res = extract(recs(6), "Extract.", SCHEMA, b, max_batch=4)
    assert len(b.prompts) == 2 and len(res.ok) == 6 and res.retries == 0
    assert [r.route for r in res] == ["group"] * 6
    assert score(res, {r["id"]: r["expected"] for r in recs(6)})["correct"] == 6


def test_only_failures_are_retried_with_feedback_and_checked_again():
    def flaky(rid, body, attempt):
        if rid == "r2" and attempt == 1:
            return {"name": "Person9", "amount": 102}  # copied from elsewhere: not in r2's text
        if rid == "r4" and attempt == 1:
            return None  # dropped
        return good(rid, body, attempt)

    b = Scripted(flaky)
    res = extract(recs(6), "Extract.", SCHEMA, b, checks=[grounded("name", "amount")], max_batch=6)
    assert len(b.prompts) == 3  # one group + one retry each for r2 and r4
    retried = sorted(re.findall(r"### RECORD (\S+)", "".join(b.prompts[1:])))
    assert retried == ["r2", "r4"]
    assert "was rejected: check: name='Person9' does not appear" in "".join(b.prompts[1:])
    assert res["r2"].ok and res["r2"].attempts == 2 and res["r2"].route == "single"
    assert res["r4"].errors == ["attempt 1: missing from reply"]
    assert res.retries == 2


def test_retry_results_are_checked_and_unresolved_reported():
    bad = Scripted(lambda rid, body, a: {"name": "Nobody", "amount": 1})
    res = extract(recs(3), "Extract.", SCHEMA, bad, checks=[grounded("name")], max_batch=3, retries=2)
    assert len(res.unresolved) == 3
    r = res["r0"]
    assert r.data is None and r.candidate == {"name": "Nobody", "amount": 1} and r.attempts == 3
    assert len(r.errors) == 3 and all("does not appear" in e for e in r.errors)
    assert res.data()["r0"] is None  # unresolved records never pose as results


def test_schema_failures_are_distinct_from_check_failures():
    b = Scripted(lambda rid, body, a: {"name": "Person0", "amount": "100"} if a == 1 else good(rid, body, a))
    res = extract(recs(1), "Extract.", SCHEMA, b)
    assert res["r0"].ok and res["r0"].errors[0].startswith("attempt 1: schema: $.amount: expected number")


def test_direct_and_grouped_use_the_same_rules():
    def flaky(rid, body, a):
        return {"name": "Wrong", "amount": 1} if rid == "r1" and a == 1 else good(rid, body, a)

    for size in (1, 6):
        res = extract(recs(6), "Extract.", SCHEMA, Scripted(flaky), checks=[grounded("name")], max_batch=size)
        assert len(res.ok) == 6 and res["r1"].attempts == 2


def test_validate_false_accepts_and_does_not_retry():
    b = Scripted(lambda rid, body, a: {"name": 5})
    res = extract(recs(2), "Extract.", SCHEMA, b, validate=False, max_batch=2)
    assert len(b.prompts) == 1 and all(r.ok for r in res) and not any(r.schema_valid for r in res)
    sc = score(res, {r["id"]: r["expected"] for r in recs(2)})
    assert sc["resolved"] == 2 and sc["correct"] == 0 and sc["schema_valid"] == 0


def test_request_failure_fails_its_records_then_retries():
    calls = {"n": 0}

    def boom(prompt):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("slow provider")
        return Scripted(good)(prompt)

    res = extract(recs(3), "Extract.", SCHEMA, boom, max_batch=3, workers=1)
    assert all(r.ok for r in res) and "request failed: TimeoutError" in res["r0"].errors[0]


def test_group_key_and_size_limits():
    rows = recs(6)
    for r in rows:
        r["lang"] = "de" if int(r["id"][1:]) % 2 else "en"
    b = Scripted(good)
    extract(rows, "Extract.", SCHEMA, b, max_batch=10, group_key="lang")
    assert len(b.prompts) == 2
    assert all(len(set(re.findall(r"### RECORD r(\d)", p))) == 3 for p in b.prompts)
    b2 = Scripted(good)
    extract(recs(6), "Extract.", SCHEMA, b2, max_batch=10, max_group_chars=60)
    assert len(b2.prompts) == 3


def test_dedup_extracts_identical_records_once():
    rows = recs(3) + [{"id": "copy", "text": recs(3)[1]["text"]}]
    b = Scripted(good)
    res = extract(rows, "Extract.", SCHEMA, b, max_batch=10, dedup=True)
    assert len(re.findall(r"### RECORD", b.prompts[0])) == 3
    assert res["copy"].route == "dedup" and res["copy"].data == res["r1"].data and res["copy"].ok


def test_compiled_answers_are_validated_and_abstentions_go_to_the_model():
    def code(rec):
        if rec.id == "r0":
            return {"name": "Person0", "amount": 100}
        if rec.id == "r1":
            return {"name": "Ghost", "amount": 101}  # wrong: fails the check, model redoes it
        return None

    b = Scripted(good)
    res = extract(recs(3), "Extract.", SCHEMA, b, checks=[grounded("name")], compiled=code)
    assert res["r0"].route == "compiled" and res["r0"].attempts == 0
    assert res["r1"].ok and res["r1"].route != "compiled" and "compiled code" in res["r1"].errors[0]
    assert sorted(re.findall(r"### RECORD (\S+)", b.prompts[0])) == ["r1", "r2"]


def test_compression_first_attempt_only_and_checks_use_original():
    def cut(text, instructions):
        return text.split(" for ")[0]  # loses the amount

    def model(rid, body, a):
        i = int(rid[1:])
        return {"name": f"Person{i}", "amount": (100 + i) if f"{100 + i}" in body else 0}

    b = Scripted(model)
    res = extract(recs(2), "Extract.", SCHEMA, b, checks=[grounded("amount")], compress=cut, max_batch=2)
    assert "EUR" not in b.prompts[0] and "EUR" in b.prompts[1]
    assert all(r.ok for r in res) and all(r.attempts == 2 for r in res)


def test_strong_first_and_retry_backend_routing():
    weak = Scripted(lambda rid, body, a: {"name": "Wrong", "amount": 0})
    strong = Scripted(good)
    res = extract(recs(4), "Extract.", SCHEMA, weak, checks=[grounded("name")], retry_backend=strong,
                  strong_first=lambda r: r.id == "r3", max_batch=4)
    assert all(r.ok for r in res)
    assert res["r3"].tier == "strong" and res["r3"].attempts == 1
    assert res["r0"].tier == "strong" and res["r0"].attempts == 2
    assert len(weak.prompts) == 1 and "r3" not in weak.prompts[0].split("record(s):")[1]


def test_other_checks():
    rec = Record("a", "x")
    assert one_of("c", ["A"])(rec, {"c": "B"}) and not one_of("c", ["A"])(rec, {"c": "A"})
    assert matches("n", r"[A-Z]{2}-\d+")(rec, {"n": "ab-1"}) and not matches("n", r"[A-Z]{2}-\d+")(rec, {"n": "AB-1"})
    assert in_range("v", 0, 10)(rec, {"v": 11}) and not in_range("v", 0, 10)(rec, {"v": 3})
    assert required("v")(rec, {"v": None}) and not required("v")(rec, {"v": 0})
    assert grounded("v")(Record("a", "Total 1,234.50 due"), {"v": 1234.5}) is None


def test_mock_is_deterministic_and_reports_cache_and_batch():
    rows = recs(8)
    exp = {r["id"]: r["expected"] for r in rows}
    texts = {r["id"]: r["text"] for r in rows}
    m1, m2 = MockLLM(exp, texts, error_rate=0.3, seed=1), MockLLM(exp, texts, error_rate=0.3, seed=1)
    r1 = extract(rows, "Extract.", SCHEMA, m1, max_batch=4)
    r2 = extract(rows, "Extract.", SCHEMA, m2, max_batch=4)
    assert r1.rows() == r2.rows()
    m = MockLLM(exp, texts, error_rate=0.0, min_cache_tokens=100)
    res = extract(rows, "Extract.", SCHEMA, m, max_batch=4, cache=True, workers=1)
    calls = res.ledger.calls
    assert calls[0].cache_write_tokens > 0 and calls[0].cached_input_tokens == 0
    assert calls[1].cached_input_tokens == calls[0].cache_write_tokens
    b = MockBatchLLM(MockLLM(exp, texts, error_rate=0.0))
    res_b = extract(rows, "Extract.", SCHEMA, b, max_batch=4)
    res_n = extract(rows, "Extract.", SCHEMA, MockLLM(exp, texts, error_rate=0.0), max_batch=4)
    assert res_b.ledger.calls[0].batch and abs(res_b.ledger.cost_usd - res_n.ledger.cost_usd / 2) < 1e-9


def test_cli_extract(tmp_path, capsys):
    (tmp_path / "records.jsonl").write_text("\n".join(json.dumps(r) for r in recs(5)))
    (tmp_path / "w.json").write_text(json.dumps({
        "name": "orders", "instructions": "Extract.", "schema": SCHEMA, "records": "records.jsonl",
        "checks": [{"type": "grounded", "fields": ["name", "amount"]}]}))
    out = tmp_path / "out.jsonl"
    code = main(["extract", str(tmp_path / "w.json"), "--backend", "mock", "--out", str(out), "--max-batch", "5"])
    rows = [json.loads(l) for l in out.read_text().splitlines()]
    assert len(rows) == 5 and {r["status"] for r in rows} <= {"ok", "unresolved"}
    err = capsys.readouterr().err
    assert "5 records" in err and "schema-valid is not correct" in err
    assert code in (0, 1)


def test_dedup_copy_that_fails_its_own_check_returns_no_data():
    rows = [{"id": "a", "text": "Order by Person1 for 101 EUR.", "ok": True},
            {"id": "b", "text": "Order by Person1 for 101 EUR.", "ok": False}]

    def meta_check(rec, data):
        return None if rec.meta.get("ok") else "flagged in meta"

    res = extract(rows, "Extract.", SCHEMA, Scripted(lambda rid, body, a: {"name": "Person1", "amount": 101}),
                  checks=[meta_check], dedup=True)
    assert res["a"].ok and not res["b"].ok
    assert res["b"].data is None and res["b"].candidate == {"name": "Person1", "amount": 101}
    assert res["b"].checks_passed is False

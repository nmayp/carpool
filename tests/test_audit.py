import importlib.util
import json
from pathlib import Path

import pytest

from carpool.audit import audit, export_workload, load_calls, parse_line, public, redact, render_text
from carpool.cli import main
from carpool.pricing import PriceTable
from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def logs(tmp_path_factory):
    d = tmp_path_factory.mktemp("logs")
    spec = importlib.util.spec_from_file_location("mk", ROOT / "examples/logs/make_sample_logs.py")
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)
    (d / "usage.jsonl").write_text("\n".join(json.dumps(r) for r in mk.rows()) + "\n")
    (d / "litellm.jsonl").write_text("\n".join(json.dumps(r) for r in mk.litellm_rows()) + "\n")
    return d


def test_formats_are_normalised():
    c = parse_line({"workflow": "w", "model": "m", "input_tokens": 10, "output_tokens": 2, "latency_ms": 1500,
                    "attempt": 2, "status": "error", "cost_usd": 0.01})
    assert (c.workflow, c.input_tokens, c.latency_s, c.retry, c.ok, c.cost_basis) == ("w", 10, 1.5, True, False, "reported")
    o = parse_line({"request": {"model": "gpt", "messages": [{"role": "user", "content": "hi"}],
                                "metadata": {"workflow": "chat"}},
                    "response": {"usage": {"prompt_tokens": 9, "completion_tokens": 1,
                                           "prompt_tokens_details": {"cached_tokens": 4}},
                                 "choices": [{"message": {"content": "yo"}}]}})
    assert (o.workflow, o.input_tokens, o.cached_input_tokens, o.source, o.cost_usd) == ("chat", 9, 4, "openai", None)
    a = parse_line({"workflow": "x", "request": {"model": "claude", "system": "s", "messages": []},
                    "response": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 100,
                                           "cache_creation_input_tokens": 20, "output_tokens": 3}}})
    assert (a.input_tokens, a.cached_input_tokens, a.cache_write_tokens, a.source) == (125, 100, 20, "anthropic")
    l = parse_line({"call_type": "completion", "model": "openai/m", "prompt_tokens": 7, "completion_tokens": 2,
                    "response_cost": 0.5, "startTime": 10.0, "endTime": 12.5, "status": "success",
                    "metadata": {"requester_metadata": {"carpool_workflow": "gw"}}, "messages": "hello"})
    assert (l.workflow, l.latency_s, l.cost_usd, l.ok, l.source) == ("gw", 2.5, 0.5, True, "litellm")


def test_unknown_costs_stay_unknown_until_priced(logs):
    calls, warn = load_calls([str(logs / "usage.jsonl")])
    assert warn == []
    rep = audit(calls)
    sc = next(w for w in rep["by_workflow"] if w["workflow"] == "support-classify")
    assert sc["cost_unknown_calls"] == 300 and sc["cost_usd_known"] == 0
    assert "UNKNOWN cost" in render_text(rep)
    priced = audit(load_calls([str(logs / "usage.jsonl")])[0], PriceTable.load(str(ROOT / "examples/prices.example.json")))
    sc = next(w for w in priced["by_workflow"] if w["workflow"] == "support-classify")
    assert sc["cost_unknown_calls"] == 0 and sc["cost_basis"] == {"price table": 300}


def test_detectors_find_the_planted_patterns(logs):
    rep = audit(load_calls([str(logs / "usage.jsonl"), str(logs / "litellm.jsonl")])[0],
                PriceTable.load(str(ROOT / "examples/prices.example.json")))
    kinds = {(c["workflow"], c["kind"]) for c in rep["candidates"]}
    assert ("support-classify", "exact duplicates") in kinds
    assert ("invoice-extract", "per-item fan-out") in kinds
    assert ("invoice-extract", "uncached repeated prefix") in kinds
    assert ("report-summarize", "costly retries") in kinds
    assert ("gateway-invoices", "per-item fan-out") in kinds
    assert not any(c["workflow"] == "chat-assistant" and c["kind"] != "model routing" for c in rep["candidates"])
    ranks = [c["rank"] for c in rep["candidates"]]
    assert ranks == sorted(ranks) and rep["candidates"][0]["usd"] >= rep["candidates"][1]["usd"]
    for c in rep["candidates"]:
        assert c["basis"] and c["assumptions"] and c["evidence"] and c["next_step"]
    inv = next(w for w in rep["by_workflow"] if w["workflow"] == "invoice-extract")
    assert inv["retries"] == 12 and inv["shared_prefix_share"] == 1.0 and inv["latency_p95_s"] > inv["latency_p50_s"]


def test_reports_hold_no_prompt_text_or_secrets(logs, tmp_path):
    calls, _ = load_calls([str(logs / "usage.jsonl")])
    rep = audit(calls)
    blob = json.dumps(public(rep)) + render_text(rep)
    assert "Rule 17" not in blob and "tracking page" not in blob and "Vendor 3" not in blob
    assert "Rule 1" in json.dumps(public(rep, snippets=True))  # only when asked for
    s = redact("key sk-ant-abc123456789XYZ and bearer abcdefghijklmnop, mail a.b" + chr(64) + "example.com, api_key=hunter2")
    assert "sk-ant" not in s and "abcdefghijklmnop" not in s and "example.com" not in s and "hunter2" not in s


def test_read_only_and_cli(logs, tmp_path, capsys):
    before = {p: p.stat().st_mtime for p in logs.iterdir()}
    out = tmp_path / "a.json"
    main(["audit", str(logs / "usage.jsonl"), "--json", str(out), "--top", "3"])
    assert {p: p.stat().st_mtime for p in logs.iterdir()} == before
    d = json.loads(out.read_text())
    assert d["calls"] == 487 and "_prefixes" not in d and len(d["candidates"]) >= 4
    assert "Candidate savings, ranked" in capsys.readouterr().out


def test_export_workload_round_trips_into_replayable_workload(logs, tmp_path):
    calls, _ = load_calls([str(logs / "usage.jsonl")])
    spec = export_workload(calls, "invoice-extract", str(tmp_path / "w"))
    assert spec["provenance"]["records"] == 120 and spec["provenance"]["with_expected"] == 120
    w = load_workload(str(tmp_path / "w" / "workload.json"))
    assert "Rule 5" in w.instructions and w.records[0].text.startswith("Invoice VX-")
    assert w.expected["inv-0-0"]["invoice_no"] == "VX-1000"
    assert set(w.schema["required"]) == {"vendor", "invoice_no", "total", "currency"}
    with pytest.raises(ValueError):
        export_workload(calls, "no-such-workflow", str(tmp_path / "x"))


def test_bad_lines_are_skipped_with_a_warning(tmp_path):
    p = tmp_path / "l.jsonl"
    p.write_text('{"workflow": "a", "input_tokens": 1, "output_tokens": 1}\nnot json\n')
    calls, warn = load_calls([str(p)])
    assert len(calls) == 1 and "skipped 1 line" in warn[0]


def test_snippets_are_redacted_before_they_are_cut():
    from carpool.audit import Call, audit, public

    key = "sk-proj-" + "A" * 40
    text = "Instructions " + "x" * 95 + " " + key + "\nmore rules\n" * 30
    calls = [Call("wf", input_tokens=500, output_tokens=5, _prompt=text + f"item {i}") for i in range(5)]
    snip = public(audit(calls), snippets=True)["prefix_snippets"]["wf"]
    assert "sk-proj" not in snip and "AAAA" not in snip


def test_jsonl_split_only_on_newline(tmp_path):
    """U+2028 and U+2029 are legal inside JSON strings; splitlines() would cut such a record in two."""
    import json

    from carpool.jsonl import lines

    rows = [{"id": "a", "text": "one two three\x85four"}, {"id": "b", "text": "plain"}]
    doc = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n\n"
    assert [json.loads(l) for l in lines(doc)] == rows
    assert len(doc.splitlines()) > len(rows)  # the bug this guards against
    p = tmp_path / "x.jsonl"
    p.write_text(doc, encoding="utf-8")
    from carpool.workload import read_jsonl

    assert read_jsonl(str(p)) == rows


def test_fan_out_candidate_reports_its_share_of_the_workflow_spend(logs):
    """The estimate is the validated model (bench/suite/savings_model.py): prefix * (1 - 1/k) of the input,
    shown as a share of what the workflow spends, so a small prefix reads as a small saving."""
    rep = audit(load_calls([str(logs / "usage.jsonl"), str(logs / "litellm.jsonl")])[0],
                PriceTable.load(str(ROOT / "examples/prices.example.json")))
    fan = [c for c in rep["candidates"] if c["kind"] == "per-item fan-out"]
    assert fan
    for c in fan:
        share = c["evidence"]["share_of_workflow_spend"]
        assert share is None or 0 < share < 1
        if share is not None:
            pct = round(share * 100)
            assert any(f"about {x}% of this workflow's spend" in c["basis"] for x in (pct - 1, pct, pct + 1))

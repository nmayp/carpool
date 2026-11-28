import json

from carpool.audit import audit, load_calls
from carpool.cli import main
from carpool.importers import convert, detect

SYSTEM = "You extract invoice fields. " + "Rule text. " * 300


def otlp(n=6):
    spans = []
    for i in range(n):
        spans.append({
            "traceId": f"{i:032x}", "spanId": f"{i:016x}", "name": "chat gpt-x", "kind": 3,
            "startTimeUnixNano": str(1_795_000_000_000_000_000 + i * 1_000_000_000),
            "endTimeUnixNano": str(1_795_000_000_000_000_000 + i * 1_000_000_000 + 800_000_000),
            "status": {"code": 2 if i == 5 else 0},
            "attributes": [
                {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
                {"key": "gen_ai.provider.name", "value": {"stringValue": "openai"}},
                {"key": "gen_ai.request.model", "value": {"stringValue": "gpt-x"}},
                {"key": "gen_ai.usage.input_tokens", "value": {"intValue": "1250"}},
                {"key": "gen_ai.usage.output_tokens", "value": {"intValue": 30}},
                {"key": "gen_ai.usage.cache_read.input_tokens", "value": {"intValue": "1000"}},
                {"key": "gen_ai.system_instructions", "value": {"stringValue": SYSTEM}},
                {"key": "gen_ai.input.messages", "value": {"stringValue": json.dumps(
                    [{"role": "user", "parts": [{"type": "text", "content": f"Invoice {i}"}]}])}},
            ]})
    spans.append({"name": "db query", "attributes": [{"key": "db.system", "value": {"stringValue": "pg"}}]})
    return {"resourceSpans": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "billing"}}]},
                               "scopeSpans": [{"scope": {"name": "x"}, "spans": spans}]}]}


LANGFUSE = {"data": [
    {"id": f"o{i}", "type": "GENERATION", "traceId": f"t{i}", "name": "extract", "traceName": "invoices",
     "startTime": "2026-11-02T10:00:00.000Z", "endTime": "2026-11-02T10:00:01.500Z", "latency": 1.5,
     "model": "claude-sonnet-5-5", "level": "ERROR" if i == 2 else "DEFAULT",
     "usageDetails": {"input": 200, "cache_read_input_tokens": 1000, "output": 40, "total": 1240},
     "costDetails": {"input": 0.0004, "output": 0.0004, "total": 0.0008}, "totalCost": 0.0008,
     "metadata": {"carpool_workflow": "invoice-extract"} if i else {},
     "input": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Invoice {i}"}],
     "output": {"role": "assistant", "content": "{}"}} for i in range(4)
] + [{"id": "span", "type": "SPAN", "traceId": "t", "startTime": "2026-11-02T10:00:00Z"}], "meta": {}}

HELICONE = {"data": [
    {"request_id": f"r{i}", "request_created_at": "2026-11-02T10:00:00Z", "model": "gpt-x",
     "prompt_tokens": 900, "completion_tokens": 12, "prompt_cache_read_tokens": 0, "prompt_cache_write_tokens": 0,
     "cost": 0.002, "delay_ms": 640, "response_status": 500 if i == 1 else 200,
     "properties": {"carpool-workflow": "tickets"},
     "request_body": {"model": "gpt-x", "messages": [{"role": "system", "content": SYSTEM},
                                                      {"role": "user", "content": "ticket text"}]},
     "response_body": {"choices": [{"message": {"content": "billing"}}]}} for i in range(5)
], "error": None}

LANGSMITH = [
    {"id": f"run{i}", "name": "ChatOpenAI", "run_type": "llm", "status": "success",
     "start_time": "2026-11-02T10:00:00.000000", "end_time": "2026-11-02T10:00:02.000000",
     "prompt_tokens": 500, "completion_tokens": 20, "total_tokens": 520, "total_cost": 0.003,
     "trace_id": f"run{i}", "tags": ["summaries"], "extra": {"metadata": {"ls_model_name": "gpt-x"}},
     "inputs": {"messages": [[{"type": "system", "content": SYSTEM}, {"type": "human", "content": f"doc {i}"}]]},
     "outputs": {"generations": [[{"text": "summary"}]]}} for i in range(3)
] + [{"id": "chain", "name": "Chain", "run_type": "chain", "inputs": {}}]


def test_detection():
    assert detect(otlp()) == "otlp" and detect(LANGFUSE) == "langfuse"
    assert detect(HELICONE) == "helicone" and detect(LANGSMITH) == "langsmith"
    assert detect({"workflow": "w", "input_tokens": 1}) is None  # carpool's own lines are left alone


def test_otlp_spans():
    lines = convert(otlp())
    assert len(lines) == 6  # the non-GenAI span is skipped
    l0 = lines[0]
    assert (l0["workflow"], l0["model"], l0["input_tokens"], l0["cached_input_tokens"]) == ("billing", "gpt-x", 1250, 1000)
    assert l0["latency_ms"] == 800 and lines[5]["status"] == "error" and "Invoice 0" in l0["prompt"]
    assert l0["prompt"].startswith("[system]\nYou extract")


def test_langfuse_buckets_are_made_inclusive():
    lines = convert(LANGFUSE)
    assert len(lines) == 4
    assert lines[1]["input_tokens"] == 1200 and lines[1]["cached_input_tokens"] == 1000  # input excluded cache
    assert lines[1]["cost_usd"] == 0.0008 and lines[1]["workflow"] == "invoice-extract"
    assert lines[0]["workflow"] == "invoices" and lines[2]["status"] == "error" and lines[1]["latency_ms"] == 1500


def test_helicone_and_langsmith():
    h = convert(HELICONE)
    assert len(h) == 5 and h[0]["workflow"] == "tickets" and h[1]["status"] == "error" and h[0]["latency_ms"] == 640
    assert h[0]["response"] == "billing" and "ticket text" in h[0]["prompt"]
    ls = convert(LANGSMITH)
    assert len(ls) == 3 and ls[0]["model"] == "gpt-x" and ls[0]["latency_ms"] == 2000
    assert ls[0]["workflow"] == "summaries" and ls[0]["response"] == "summary" and "doc 0" in ls[0]["prompt"]


def test_audit_reads_exports_directly_and_finds_patterns(tmp_path):
    (tmp_path / "otlp.json").write_text(json.dumps(otlp()))
    (tmp_path / "lf.json").write_text(json.dumps(LANGFUSE))
    (tmp_path / "hc.json").write_text(json.dumps(HELICONE))
    (tmp_path / "ls.jsonl").write_text("\n".join(json.dumps(r) for r in LANGSMITH))
    calls, warn = load_calls([str(p) for p in sorted(tmp_path.iterdir())])
    assert warn == [] and len(calls) == 6 + 4 + 5 + 3
    rep = audit(calls)
    wfs = {w["workflow"]: w for w in rep["by_workflow"]}
    assert set(wfs) >= {"billing", "invoice-extract", "tickets", "summaries"}
    assert wfs["tickets"]["duplicate_calls"] == 4 and wfs["billing"]["shared_prefix_tokens"]
    assert wfs["tickets"]["cost_unknown_calls"] == 0 and wfs["billing"]["cost_unknown_calls"] == 6  # OTel: no cost


def test_cli_import(tmp_path, capsys):
    (tmp_path / "hc.json").write_text(json.dumps(HELICONE))
    out = tmp_path / "usage.jsonl"
    main(["import", str(tmp_path / "hc.json"), "--out", str(out)])
    lines = [json.loads(l) for l in out.read_text().splitlines()]
    assert len(lines) == 5 and "prompt" not in lines[0] and "prompts dropped" in capsys.readouterr().err

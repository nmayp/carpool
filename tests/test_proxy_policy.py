import gzip
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest

from carpool.proxy_policy import CHAT, MESSAGES, RESPONSES, ProxyPolicies, ProxyPolicy, transform_conversation
from carpool.serve import AnthropicUpstream, BackendUpstream, CarpoolServer, HTTPUpstream
from carpool.types import Completion
from test_serve import http_upstream, wait_for_calls


def configured(tmp_path, **values):
    path = tmp_path / "policies.json"
    path.write_text(json.dumps({"trial": True, "default_workflow": "dev", "policies": {"dev": {"model": "large", **values}}}))
    return ProxyPolicies(path)


def upstream_type(path):
    return AnthropicUpstream if path == MESSAGES else HTTPUpstream


def test_native_conversation_cache_preserves_signed_tool_transcript_and_client_cache(tmp_path):
    model = "claude-haiku-5-5"
    policies = configured(tmp_path, model=model, plan="cache-conversation")
    calls = []

    def respond(handler, data):
        calls.append(json.loads(data))
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", "2")
        handler.end_headers()
        handler.wfile.write(b"{}")

    user = {"role": "user", "content": "Inspect the code and run the checks."}
    signed = {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "fixture", "signature": "test-signature"},
        {"type": "tool_use", "name": "Read", "input": {"file_path": "fixture.py"}, "id": "read1"}]}
    result = {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "read1", "content": "a source line\n" * 500}]}
    first = {"model": model, "messages": [user], "thinking": {"type": "adaptive"}, "max_tokens": 30}
    followup = {**first, "messages": [user, signed, result]}
    marked = {**followup, "cache_control": {"type": "ephemeral", "ttl": "1h"}}
    final = {**followup, "tool_choice": {"type": "none"}}
    with http_upstream(respond, AnthropicUpstream) as upstream, CarpoolServer(upstream, policies=policies) as proxy:
        for body in (first, followup, marked, final):
            with post(proxy, MESSAGES, body) as response:
                assert response.read() == b"{}"
    assert calls == [first, {**followup, "cache_control": {"type": "ephemeral"}}, marked, final]


def post(server, path, body):
    request = urllib.request.Request(server.url + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer fixture-key"})
    return urllib.request.urlopen(request, timeout=5)


@pytest.mark.parametrize("path", [CHAT, MESSAGES, RESPONSES])
def test_native_policy_keeps_stream_and_tool_payload(tmp_path, monkeypatch, path):
    policies = configured(tmp_path, plan="model:cheap+effort:low+cache", models={"cheap": "small"}, cache_key="dev")
    calls = []
    if path == MESSAGES:
        event = {"type": "message_start", "message": {"model": "small", "usage": {"input_tokens": 9, "output_tokens": 2}}}
    elif path == RESPONSES:
        event = {"type": "response.completed", "response": {"model": "small", "usage": {"input_tokens": 9, "output_tokens": 2}}}
    else:
        event = {"model": "small", "choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 2}}
    sse = f"data: {json.dumps(event)}\r\n\r\n".encode()
    payload = gzip.compress(sse) if path == MESSAGES else sse

    def respond(handler, data):
        calls.append((handler.path, json.loads(data)))
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        if path == MESSAGES:
            handler.send_header("Content-Encoding", "gzip")
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)

    messages = [{"role": "user", "content": "Inspect README."}]
    original = {"model": "large", "stream": True, "tools": [{"name": "inspect"}]}
    if path == MESSAGES:
        original.update(system="Review the project.", messages=messages, output_config={"effort": "high"})
    elif path == RESPONSES:
        original.update(input=messages, reasoning={"effort": "high", "summary": "auto"})
    else:
        original.update(messages=messages, reasoning_effort="high", stream_options={"include_usage": True})
    monkeypatch.delenv("CARPOOL_KILL_SWITCH", raising=False)
    with http_upstream(respond, upstream_type(path)) as upstream, CarpoolServer(upstream, policies=policies) as proxy:
        suffix = "?beta=true" if path == MESSAGES else ""
        with post(proxy, path + suffix, original) as response:
            assert response.headers.get_content_type() == "text/event-stream" and response.read() == payload
        stats = wait_for_calls(proxy.carpooler)
        assert stats["policy_requests"] == 1 and stats["upstream_input_tokens"] == 9
        monkeypatch.setenv("CARPOOL_KILL_SWITCH", "1")
        with post(proxy, path + suffix, original) as response:
            assert response.read() == payload
    assert calls[0][0] == "/v1" + path + suffix and calls[1][1] == original
    changed = calls[0][1]
    assert changed["model"] == "small" and changed["stream"] is True and changed["tools"] == original["tools"]
    if path == MESSAGES:
        assert changed["messages"] == messages and changed["output_config"]["effort"] == "low"
        assert changed["system"] == [{"type": "text", "text": original["system"], "cache_control": {"type": "ephemeral"}}]
    elif path == RESPONSES:
        assert changed["input"] == messages and changed["reasoning"] == {"effort": "low", "summary": "auto"}
        assert changed["prompt_cache_key"] == "dev"
    else:
        assert changed["messages"] == messages and changed["reasoning_effort"] == "low"
        assert changed["stream_options"] == original["stream_options"] and changed["prompt_cache_key"] == "dev"


def test_anthropic_history_keeps_current_tool_chain():
    messages = [
        {"role": "user", "content": "Earlier task"}, {"role": "assistant", "content": "Earlier answer"},
        {"role": "user", "content": "Review README"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "call1", "name": "read", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "call1", "content": "file"}]},
    ]
    original = {"model": "large", "system": [{"type": "text", "text": "Keep this", "cache_control": {"type": "ephemeral"}}],
                "messages": messages, "stream": True, "tools": [{"name": "read"}]}
    change, cache = transform_conversation(MESSAGES, original, ProxyPolicy("dev", "large", "history:0"))
    assert not cache and change == dict(original, messages=messages[2:])


def test_context_policy_edits_only_configured_retrieval_and_keeps_stateful_responses():
    context = "The deployment is green. " + "The office coffee machine has been disconnected. " * 20
    prompt = f"What is the deployment status? <docs>{context}</docs> Reply briefly."
    body = {"model": "large", "input": prompt, "instructions": "Follow these instructions for the workflow."}
    policy = ProxyPolicy("dev", "large", "trim-system:6+compress-context:0.25", context_tags=("<docs>", "</docs>"))
    changed, _ = transform_conversation(RESPONSES, body, policy)
    assert changed["instructions"] == "Follow" and len(changed["input"]) < len(prompt)
    assert changed["input"].startswith("What is the deployment status? <docs>The deployment is green.")
    assert changed["input"].endswith("</docs> Reply briefly.")
    stateful = dict(body, previous_response_id="resp_prior")
    assert transform_conversation(RESPONSES, stateful, policy) == (stateful, False)


def test_policy_applies_to_prompt_only_backend_adapter(tmp_path, monkeypatch):
    calls = []

    def selected(spec, effort):
        calls.append((spec, effort))
        return lambda prompt: Completion(text="chosen", input_tokens=2, output_tokens=1)

    monkeypatch.setattr("carpool.convo.backend_with_effort", selected)
    monkeypatch.delenv("CARPOOL_KILL_SWITCH", raising=False)
    p = configured(tmp_path, plan="model:cheap+effort:low", models={"cheap": "mock:small"})
    base = BackendUpstream(lambda prompt: Completion(text="original"), spec="mock:large")
    with CarpoolServer(base, policies=p) as proxy:
        with post(proxy, CHAT, {"model": "large", "messages": [{"role": "user", "content": "Inspect README."}]}) as response:
            assert json.load(response)["choices"][0]["message"]["content"] == "chosen"
        assert proxy.carpooler.snapshot()["policy_requests"] == 1
    assert calls == [("mock:small", "low")]


@pytest.mark.parametrize("path", [CHAT, MESSAGES, RESPONSES])
def test_record_toolkit_runs_through_native_api(tmp_path, monkeypatch, path):
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
    (tmp_path / "records.jsonl").write_text('{"id":"tuning","text":"example","expected":{"answer":"example"}}\n')
    instructions = "Return the record text as answer."
    (tmp_path / "workload.json").write_text(json.dumps({"records": "records.jsonl", "instructions": instructions,
                                                        "schema": schema, "checks": [{"type": "grounded", "fields": ["answer"]}]}))
    (tmp_path / "solve.py").write_text('def solve(text):\n    return {"answer": "local"} if text == "local" else None\n')
    policies = configured(tmp_path, kind="records", plan="grouped:k=4,retries=0+dedup+cache+compiled+routed+compress",
                          workload="workload.json", compiled="solve.py", models={"cheap": "small"}, queue_size=4)
    calls = []
    if path == CHAT:
        fmt = {"response_format": {"type": "json_schema", "json_schema": {"name": "record", "schema": schema}}}
    elif path == MESSAGES:
        fmt = {"output_config": {"format": {"type": "json_schema", "schema": schema}}}
    else:
        fmt = {"store": False, "text": {"format": {"type": "json_schema", "name": "record", "schema": schema}}}

    def body(value):
        if path == RESPONSES:
            return {"model": "large", "instructions": instructions, "input": value, **fmt}
        messages = [{"role": "user", "content": value}]
        if path == MESSAGES:
            return {"model": "large", "system": instructions, "messages": messages, "max_tokens": 128, **fmt}
        return {"model": "large", "messages": [{"role": "system", "content": instructions}] + messages, **fmt}

    def respond(handler, data):
        wire = json.loads(data)
        calls.append(wire)
        text = wire["input"] if path == RESPONSES else wire["messages"][-1]["content"]
        markers = re.findall(r"### RECORD (\S+)\n(.*?)(?=\n\n### RECORD |\n*\Z)", text, re.S)
        if wire == body("fallback"):
            result = '{"answer":"fallback"}'
        elif markers:
            result = json.dumps([{"id": rid, "data": {"answer": value}} for rid, value in markers if value != "fallback"])
        else:
            result = "invalid compiled or grouped response"
        if path == MESSAGES:
            provider = {"model": wire["model"], "stop_reason": "end_turn",
                        "content": [{"type": "text", "text": result}], "usage": {"input_tokens": 30, "output_tokens": 7}}
        elif path == RESPONSES:
            provider = {"model": wire["model"], "status": "completed",
                        "output": [{"type": "message", "content": [{"type": "output_text", "text": result, "annotations": []}]}],
                        "usage": {"input_tokens": 30, "output_tokens": 7}}
        else:
            provider = {"model": wire["model"], "choices": [{"finish_reason": "stop", "message": {"content": result}}],
                        "usage": {"prompt_tokens": 30, "completion_tokens": 7}}
        payload = json.dumps(provider).encode()
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)

    def call(proxy, value):
        with post(proxy, path, body(value)) as response:
            d, route = json.load(response), response.headers.get("x-carpool-route")
        if path == RESPONSES:
            text = d["output"][0]["content"][0]["text"]
        elif path == MESSAGES:
            text = d["content"][0]["text"]
        else:
            text = d["choices"][0]["message"]["content"]
        return json.loads(text)["answer"], route

    monkeypatch.delenv("CARPOOL_KILL_SWITCH", raising=False)
    with http_upstream(respond, upstream_type(path)) as upstream, CarpoolServer(
        upstream, policies=policies, max_wait_ms=500,
    ) as proxy:
        values = ["local", "repeat", "repeat", "other"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            out = list(pool.map(lambda value: call(proxy, value), values))
        assert [answer for answer, _ in out] == values
        assert out[0][1] == "compiled" and "dedup" in {route for _, route in out}
        assert len(calls) == 1 and calls[0]["model"] == "small"
        assert call(proxy, "fallback") == ("fallback", None)
        assert calls[-1] == body("fallback")
        assert proxy.carpooler.snapshot()["fallbacks"] == 1

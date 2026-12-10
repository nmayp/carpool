import http.client
import json
import re
import threading
import time
import urllib.request
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from carpool.mock_gateway import MockGateway
from carpool.mockllm import MockLLM
from carpool.serve import AnthropicUpstream, BackendUpstream, Carpooler, CarpoolServer, HTTPUpstream, group_key
from carpool.types import Completion

FIXTURE_CREDENTIAL = "fixture-key"  # a stand-in value for the local test servers, never a real credential


class Upstream:
    """Answers grouped prompts per record (echo), and single requests directly. Records each call."""

    def __init__(self, drop=(), bad_json=()):
        self.calls, self.drop, self.bad_json = [], set(drop), set(bad_json)
        self.lock = threading.Lock()

    def chat(self, body, headers=None):
        with self.lock:
            self.calls.append(body)
        text = "\n".join(m["content"] for m in body["messages"] if isinstance(m["content"], str))
        blocks = re.findall(r"### RECORD (\S+)\n(.*?)(?=\n\n### RECORD |\n*\Z)", text, re.S)
        if blocks:
            rows = []
            for rid, t in blocks:
                if t in self.drop:
                    continue
                if "Output schema" in text and '"answer"' not in text.split("### RECORD")[0]:
                    data = {"n": "x" if t in self.bad_json else len(t)}
                else:
                    data = {"answer": f"echo:{t}"}
                rows.append({"id": rid, "data": data})
            content = json.dumps(rows)
        else:
            content = "single:" + body["messages"][-1]["content"]
        return 200, {"model": body["model"], "choices": [{"message": {"content": content}}],
                     "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.01}}, {}


def req(text, system="Be brief.", **kw):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": text}]
    return {"model": "m", "messages": msgs, **kw}


def fire(cp, bodies, headers=None):
    out = [None] * len(bodies)

    def one(i):
        out[i] = cp.handle(bodies[i], dict(headers or {"authorization": "Bearer k1"}))

    ts = [threading.Thread(target=one, args=(i,)) for i in range(len(bodies))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def test_group_key_rules():
    h = {"authorization": "Bearer a"}
    assert group_key(req("hi"), h) is not None
    assert group_key(req("hi", stream=True), h) is None
    assert group_key(req("hi", tools=[{"type": "function"}]), h) is None
    assert group_key(req("hi", n=2), h) is None
    multi = {"model": "m", "messages": [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
                                        {"role": "user", "content": "c"}]}
    assert group_key(multi, h) is None
    img = {"model": "m", "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}]}
    assert group_key(img, h) is None
    assert group_key(req("hi", response_format={"type": "json_object"}), h) is None
    k1, k2 = group_key(req("a"), h)[0], group_key(req("b"), h)[0]
    assert k1 == k2  # same model, system, settings, caller
    assert group_key(req("a"), {"authorization": "Bearer other"})[0] != k1  # never mix callers
    assert group_key(req("a", system="Other."), h)[0] != k1
    assert group_key(req("a", temperature=0.2), h)[0] != k1


def test_concurrent_items_share_one_call_and_get_their_own_answers():
    up = Upstream()
    cp = Carpooler(up, max_batch=8, max_wait_ms=300)
    out = fire(cp, [req(f"item {i}") for i in range(8)])
    assert len(up.calls) == 1  # 8 items, one grouped call
    for i, (code, body, _) in enumerate(out):
        assert code == 200 and body["choices"][0]["message"]["content"] == f"echo:item {i}"
        assert body["carpool"]["group_size"] == 8 and body["usage"]["prompt_tokens"] > 0
    assert cp.stats["grouped_items"] == 8 and cp.stats["upstream_calls"] == 1
    cp.close()


def test_failed_items_fall_back_to_the_callers_own_request():
    up = Upstream(drop={"item 3"})
    cp = Carpooler(up, max_batch=5, max_wait_ms=300)
    bodies = [req(f"item {i}") for i in range(5)]
    out = fire(cp, bodies)
    assert out[3][1]["choices"][0]["message"]["content"] == "single:item 3"
    assert up.calls[-1] == bodies[3]  # sent upstream exactly as the caller wrote it
    assert cp.stats["fallbacks"] == 1 and all(o[0] == 200 for o in out)
    cp.close()


def test_json_schema_answers_are_validated():
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
    rf = {"type": "json_schema", "json_schema": {"name": "x", "schema": schema}}
    up = Upstream(bad_json={"bb"})
    cp = Carpooler(up, max_batch=3, max_wait_ms=300)
    out = fire(cp, [req("a", response_format=rf), req("bb", response_format=rf), req("ccc", response_format=rf)])
    assert json.loads(out[0][1]["choices"][0]["message"]["content"]) == {"n": 1}
    assert out[1][1]["choices"][0]["message"]["content"] == "single:bb"  # schema failure -> fallback
    cp.close()


def test_different_callers_are_never_grouped_and_kill_switch(monkeypatch):
    up = Upstream()
    cp = Carpooler(up, max_batch=4, max_wait_ms=150)
    out = []
    t1 = threading.Thread(target=lambda: out.extend(fire(cp, [req("a"), req("b")], {"authorization": "Bearer A"})))
    t2 = threading.Thread(target=lambda: out.extend(fire(cp, [req("c"), req("d")], {"authorization": "Bearer B"})))
    t1.start(); t2.start(); t1.join(); t2.join()
    assert len(up.calls) == 2  # one group per caller
    monkeypatch.setenv("CARPOOL_KILL_SWITCH", "1")
    up.calls.clear()
    out = fire(cp, [req("x"), req("y")])
    assert len(up.calls) == 2 and out[0][1]["choices"][0]["message"]["content"].startswith("single:")
    cp.close()


def test_lone_request_is_passed_through_after_the_wait():
    up = Upstream()
    cp = Carpooler(up, max_batch=8, max_wait_ms=50)
    code, body, _ = cp.handle(req("only"), {"authorization": "Bearer z"})
    assert body["choices"][0]["message"]["content"] == "single:only" and "carpool" not in body
    cp.close()


def test_http_grouping_end_to_end_against_mock_gateway(tmp_path):
    texts = {f"t{i}": f"Invoice from Vendor{i}. Amount due: {100 + i} EUR." for i in range(6)}
    exp = {k: {"answer": f"Vendor{k[1:]}"} for k in texts}
    gw = MockGateway({"mock-large": MockLLM(exp, texts, error_rate=0.0, crowding=0.0)}).start()
    log = tmp_path / "u.jsonl"
    try:
        with CarpoolServer(HTTPUpstream(gw.url), max_batch=6, max_wait_ms=400, log_path=str(log)) as srv:
            def post(body, out, i):
                r = urllib.request.Request(srv.url + "/chat/completions", data=json.dumps(body).encode(),
                                           headers={"content-type": "application/json",
                                                    "authorization": "Bearer k", "x-carpool-workflow": "inv"})
                with urllib.request.urlopen(r, timeout=30) as resp:
                    out[i] = (resp.headers.get("content-type"), resp.read().decode())

            out = [None] * 6
            bodies = [{"model": "mock-large", "messages": [{"role": "system", "content": "Who issued it?"},
                                                           {"role": "user", "content": texts[f"t{i}"]}]}
                      for i in range(6)]
            ts = [threading.Thread(target=post, args=(b, out, i)) for i, b in enumerate(bodies)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            answers = [json.loads(o[1])["choices"][0]["message"]["content"] for o in out]
            assert answers == [f"Vendor{i}" for i in range(6)]
            stats = json.loads(urllib.request.urlopen(srv.url.replace("/v1", "") + "/carpool/stats").read())
            assert stats["groups"] == 1 and stats["upstream_calls"] == 1
        lines = [json.loads(l) for l in log.read_text().splitlines()]
        assert lines[0]["carpool_kind"] == "grouped" and lines[0]["carpool_items"] == 6 and lines[0]["workflow"] == "inv"
    finally:
        gw.stop()


@contextmanager
def http_upstream(respond, upstream_type=HTTPUpstream, **options):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_POST(self):
            data = self.rfile.read(int(self.headers["content-length"]))
            respond(self, data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield upstream_type(f"http://127.0.0.1:{server.server_port}/v1", timeout=4, **options)
        finally:
            server.shutdown()
            thread.join()


def send_chunk(handler, data):
    handler.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
    handler.wfile.flush()


def wait_for_calls(carpooler, calls=1):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        stats = carpooler.snapshot()
        if stats["upstream_calls"] == calls:
            return stats
        time.sleep(0.01)
    pytest.fail(f"expected {calls} finished upstream calls, got {carpooler.snapshot()}")


@pytest.mark.parametrize("grouping", [False, True])
def test_native_http_stream_delivers_tool_calls_before_upstream_finishes(tmp_path, grouping):
    first = (b': ready\r\ndata: {"model":"test-model","choices":[{"index":1,"delta":'
             b'{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"lookup"}}]}}]}\r\n\r\n')
    last = (b'data: {"choices":[{"index":1,"delta":{"tool_calls":[{"index":0,'
            b'"function":{"arguments":"{}"}}]},"finish_reason":"tool_calls"}]}\r\n\r\n'
            b'data: {"choices":[],\r\ndata: "usage":{"prompt_tokens":12,"completion_tokens":4,'
            b'"prompt_tokens_details":{"cached_tokens":5},"cache_creation_input_tokens":2,"cost":0}}\r\n\r\n'
            b'data: [DONE]\r\n\r\n')
    release = threading.Event()
    received = []

    def respond(handler, data):
        received.append((handler.path, handler.headers, data))
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Transfer-Encoding", "chunked")
        handler.send_header("X-Request-Id", "stream-1")
        handler.end_headers()
        send_chunk(handler, first)
        if release.wait(timeout=5):
            # Fragment SSE data and its separator across HTTP chunks.
            marker = last.index(b"\r\n\r\ndata: [DONE]") + 3
            send_chunk(handler, last[:marker])
            send_chunk(handler, last[marker:])
            send_chunk(handler, b"")

    raw = json.dumps(req("test prompt", model="test-model", tools=[{"type": "function"}], stream=True,
                         stream_options={"include_usage": True}), indent=2).encode()
    log = tmp_path / "usage.jsonl"
    with http_upstream(respond) as upstream, CarpoolServer(
        upstream, log_path=str(log), **({"max_batch": 6} if grouping else {}),
    ) as proxy:
        request = urllib.request.Request(proxy.url + "/chat/completions", data=raw, headers={
            "Content-Type": "application/json", "Authorization": "Bearer test-credential", "X-Carpool-Workflow": "tool-run",
        })
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                assert response.headers.get_content_type() == "text/event-stream"
                assert response.headers["x-request-id"] == "stream-1"
                assert response.read(len(first)) == first
                release.set()
                assert response.read() == last
        finally:
            release.set()
        stats = wait_for_calls(proxy.carpooler)
        assert stats["requests"] == stats["passthrough"] == stats["upstream_usage_calls"] == 1
        assert stats["groups"] == 0
        assert stats["upstream_costed_calls"] == 1 and stats["upstream_cost_usd"] == 0
        assert stats["upstream_input_tokens"] == 12 and stats["upstream_output_tokens"] == 4
        assert stats["upstream_cached_input_tokens"] == 5 and stats["upstream_cache_write_tokens"] == 2
    [(path, headers, data)] = received
    assert path == "/v1/chat/completions" and data == raw
    assert headers["authorization"] == "Bearer test-credential"
    line = json.loads(log.read_text())
    assert line["workflow"] == "tool-run" and line["model"] == "test-model" and line["cost_usd"] == 0
    assert line["status"] == "ok" and line["cache_write_tokens"] == 2
    assert "test prompt" not in log.read_text() and "test-credential" not in log.read_text()


def test_default_http_passthrough_preserves_json_bytes_status_and_headers(tmp_path):
    reply = b'{"model":"test-model", "choices":[], "usage":{"prompt_tokens":7,"completion_tokens":3}}\n'
    error = b"upstream rate limit\n"
    calls = []

    def respond(handler, data):
        calls.append((handler.path, handler.headers, data))
        limited = "?" in handler.path
        body = error if limited else reply
        handler.send_response(429 if limited else 200)
        handler.send_header("Content-Type", "text/plain" if limited else "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("X-Request-Id", "error-1" if limited else "ok-1")
        if limited:
            handler.send_header("Retry-After", "7")
            handler.send_header("Connection", "X-Hop")
            handler.send_header("X-Hop", "connection-only")
        handler.end_headers()
        handler.wfile.write(body)

    raw = json.dumps(req("could be grouped"), indent=2).encode()
    log = tmp_path / "usage.jsonl"
    with http_upstream(respond) as upstream, CarpoolServer(upstream, log_path=str(log)) as proxy:
        headers = {"Content-Type": "application/json", "Connection": "X-Hop", "X-Hop": "connection-only",
                   "OpenAI-Project": "test-project"}
        with closing(http.client.HTTPConnection("127.0.0.1", proxy.server.server_port, timeout=3)) as client:
            client.request("POST", "/v1/chat/completions", body=raw, headers=headers)
            with client.getresponse() as response:
                assert response.headers["x-request-id"] == "ok-1" and response.read() == reply
            client.request("POST", "/v1/chat/completions?version=test%2Fvalue", body=raw, headers=headers)
            with client.getresponse() as response:
                assert response.status == 429 and response.headers["retry-after"] == "7"
                assert response.headers["x-request-id"] == "error-1" and response.headers["x-hop"] is None
                assert response.headers.get_content_type() == "text/plain" and response.read() == error
        stats = wait_for_calls(proxy.carpooler, 2)
        assert stats["requests"] == stats["passthrough"] == 2 and stats["groups"] == 0
        assert stats["upstream_usage_calls"] == 1 and stats["upstream_costed_calls"] == 0
        assert stats["upstream_input_tokens"] == 7 and stats["upstream_output_tokens"] == 3
    assert [path for path, _, _ in calls] == ["/v1/chat/completions", "/v1/chat/completions?version=test%2Fvalue"]
    assert all(data == raw and h["openai-project"] == "test-project" and h["x-hop"] is None for _, h, data in calls)
    success, failure = [json.loads(line) for line in log.read_text().splitlines()]
    assert success["cost_usd"] is None and success["status"] == "ok"
    assert failure["input_tokens"] is None and failure["status"] == "error"


@pytest.mark.parametrize("interrupted", [False, True])
def test_stream_errors_are_relayed_without_retries(tmp_path, interrupted):
    event = b'data: {"choices":[]}\n\n' if interrupted else b'data: {"error":{"message":"unavailable"}}\n\n'
    calls = []

    def respond(handler, data):
        calls.append(data)
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.send_header("Transfer-Encoding", "chunked")
        handler.end_headers()
        send_chunk(handler, event)
        if not interrupted:
            send_chunk(handler, b"")
        handler.close_connection = True

    log = tmp_path / "usage.jsonl"
    with http_upstream(respond) as upstream, CarpoolServer(upstream, log_path=str(log)) as proxy:
        request = urllib.request.Request(proxy.url + "/chat/completions", data=b'{"stream":true}')
        with urllib.request.urlopen(request, timeout=3) as response:
            if interrupted:
                with pytest.raises(http.client.IncompleteRead) as truncated:
                    response.read()
                assert truncated.value.partial == event
            else:
                assert response.read() == event
        assert wait_for_calls(proxy.carpooler)["upstream_usage_calls"] == 0
    assert len(calls) == 1
    assert json.loads(log.read_text())["status"] == ("interrupted" if interrupted else "error")


def test_backend_upstream_wraps_any_carpool_backend():
    def backend(prompt):
        return Completion(text="hello", input_tokens=10, output_tokens=2, cost_usd=0.001, model="x")

    code, body, _ = BackendUpstream(backend).chat(req("hi"))
    assert code == 200 and body["choices"][0]["message"]["content"] == "hello" and body["usage"]["cost"] == 0.001


def test_native_anthropic_cache_preserves_requests_and_tracks_writes_and_hits():
    system = [{"type": "text", "text": "Follow these instructions."},
              {"type": "text", "text": "Shared reference material. " * 300}]
    request = {"model": "claude-sonnet-5", "system": system, "max_tokens": 200,
               "messages": [{"role": "user", "content": "What is the reference about?"}],
               "tools": [{"name": "lookup", "input_schema": {"type": "object"}}],
               "tool_choice": {"type": "auto"}, "temperature": 0}
    upstream_requests = []
    prefixes = set()
    stream_payloads = []

    def respond(handler, data):
        sent = json.loads(data)
        upstream_requests.append((sent, handler.headers))
        prefix = json.dumps(sent["system"])
        counters = {"input_tokens": 20, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        if "cache_control" in sent["system"][-1]:
            field = "cache_read_input_tokens" if prefix in prefixes else "cache_creation_input_tokens"
            counters[field] = 1600
            prefixes.add(prefix)
        else:
            counters["input_tokens"] += 1600
        content = {"type": "text", "text": "Reference material."}
        if sent.get("stream"):
            events = {
                "message_start": {"message": {"model": sent["model"], "usage": {**counters, "output_tokens": 1}}},
                "content_block_delta": {"index": 0, "delta": {"type": "text_delta", "text": content["text"]}},
                "message_delta": {"delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 8}},
                "message_stop": {},
            }
            payload = "".join(f"event: {event}\ndata: {json.dumps(dict(fields, type=event))}\n\n"
                              for event, fields in events.items()).encode()
            stream_payloads.append(payload)
            mime = "text/event-stream"
        else:
            payload = json.dumps({"model": sent["model"], "content": [content],
                                  "usage": {**counters, "output_tokens": 8}}).encode()
            mime = "application/json"
        handler.send_response(200)
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)

    with http_upstream(respond, AnthropicUpstream, cache_system=True) as upstream, CarpoolServer(upstream) as proxy:
        headers = {"Content-Type": "application/json", "X-Api-Key": "test-credential",
                   "Anthropic-Version": "2023-06-01"}
        url = proxy.url + "/messages"
        with urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(request).encode(),
                                                           headers=headers), timeout=3) as response:
            original = json.load(response)
            assert original["usage"]["cache_creation_input_tokens"] == 1600
        next_request = {**request, "stream": True,
                        "messages": [{"role": "user", "content": "Summarize the reference."}]}
        with urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(next_request).encode(),
                                                           headers=headers), timeout=3) as response:
            stream = response.read()
            assert response.headers.get_content_type() == "text/event-stream"
        assert stream == stream_payloads[0]
        assert original["content"][0]["text"].encode() in stream
        stats = wait_for_calls(proxy.carpooler, 2)
        assert stats["upstream_usage_calls"] == 2 and stats["upstream_output_tokens"] == 16
        assert stats["upstream_input_tokens"] == 3240
        assert stats["upstream_cache_write_tokens"] == stats["upstream_cached_input_tokens"] == 1600
    for (forwarded, headers), original in zip(upstream_requests, [request, next_request]):
        assert headers["anthropic-version"] == "2023-06-01" and headers["x-api-key"] == "test-credential"
        assert forwarded["system"][-1].pop("cache_control") == {"type": "ephemeral"}
        assert forwarded == original


@pytest.mark.parametrize("mode", ["disabled", "existing", "kill-switch", "count-tokens", "plain-system"])
def test_anthropic_cache_respects_existing_policy_and_only_changes_messages(mode, monkeypatch):
    body = {"model": "claude-sonnet-5", "system": "Shared instructions.\n",
            "messages": [{"role": "user", "content": "Hello"}], "max_tokens": 50}
    if mode == "existing":
        body["messages"][0]["content"] = [{"type": "text", "text": "Hello",
                                           "cache_control": {"type": "ephemeral", "ttl": "1h"}}]
    if mode == "kill-switch":
        monkeypatch.setenv("CARPOOL_KILL_SWITCH", "1")
    path = "/messages/count_tokens" if mode == "count-tokens" else "/messages"
    raw = json.dumps(body, indent=2).encode()
    received = []

    def respond(handler, data):
        received.append((handler.path, handler.headers["x-api-key"], data))
        handler.send_response(200)
        handler.send_header("Content-Length", "0")
        handler.end_headers()

    with http_upstream(respond, AnthropicUpstream, cache_system=mode != "disabled",
                       api_key=FIXTURE_CREDENTIAL) as upstream, CarpoolServer(upstream) as proxy:
        request = urllib.request.Request(proxy.url + path, data=raw, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=3) as response:
            assert response.status == 200
    [(upstream_path, key, data)] = received
    assert upstream_path == "/v1" + path and key == FIXTURE_CREDENTIAL
    if mode == "plain-system":
        body["system"] = [{"type": "text", "text": body["system"], "cache_control": {"type": "ephemeral"}}]
        assert json.loads(data) == body
    else:
        assert data == raw


def test_anthropic_sdk_can_stream_a_tool_call_then_submit_the_result(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    model = "claude-sonnet-5-5"
    calls = []
    reply_text = "The order has shipped."
    tool = {"type": "tool_use", "id": "toolu_test", "name": "look_up_order", "input": {}}

    def respond(handler, data):
        sent = json.loads(data)
        calls.append((handler.path, sent))
        message = {"type": "message", "id": "msg_test", "role": "assistant", "model": model,
                   "content": [], "stop_reason": None, "stop_sequence": None}
        if handler.path == "/v1/messages/count_tokens":
            mime, payload = "application/json", b'{"input_tokens":1600}'
        elif sent.get("stream"):
            message["usage"] = {"input_tokens": 30, "output_tokens": 1, "cache_creation_input_tokens": 1500}
            events = [
                ("message_start", {"message": message}),
                ("content_block_start", {"index": 0, "content_block": tool}),
                ("content_block_delta", {"index": 0, "delta": {"type": "input_json_delta",
                                                               "partial_json": '{"order_id":"A123"}'}}),
                ("content_block_stop", {"index": 0}),
                ("message_delta", {"delta": {"stop_reason": "tool_use", "stop_sequence": None},
                                   "usage": {"output_tokens": 15}}),
                ("message_stop", {}),
            ]
            mime = "text/event-stream"
            payload = "".join(f"event: {event}\ndata: {json.dumps(dict(fields, type=event))}\n\n"
                              for event, fields in events).encode()
        else:
            message.update(content=[{"type": "text", "text": reply_text}], stop_reason="end_turn",
                           usage={"input_tokens": 70, "output_tokens": 6, "cache_read_input_tokens": 1500})
            mime, payload = "application/json", json.dumps(message).encode()
        handler.send_response(200)
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)

    tools = [{"name": "look_up_order", "description": "Retrieve an order's status.",
              "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}},
                               "required": ["order_id"]}}]
    order_states = "\n".join(f"State {code:03d} is an internal processing stage. Quote the tool's status for that stage."
                             for code in range(75))
    system = f"Verify the order with the order tool before answering.\n\nOrder status guide\n{order_states}"
    request = {"model": model, "system": system, "tools": tools}
    messages = [{"role": "user", "content": "Where is order A123?"}]
    with http_upstream(respond, AnthropicUpstream, cache_system=True) as upstream, CarpoolServer(upstream) as proxy:
        base_url = proxy.url.removesuffix("/v1")
        with anthropic.Anthropic(base_url=base_url, api_key=FIXTURE_CREDENTIAL, max_retries=0, timeout=3) as client:
            counts = client.messages.count_tokens(**request, messages=messages)
            assert counts.input_tokens == 1600
            with client.messages.stream(**request, messages=messages, max_tokens=64) as stream:
                first = stream.get_final_message()
            [tool_call] = first.content
            assert first.stop_reason == "tool_use" and tool_call.input == {"order_id": "A123"}
            messages += [
                {"role": "assistant", "content": [tool_call.model_dump(exclude_none=True)]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_call.id,
                                               "content": "shipped"}]},
            ]
            final = client.messages.create(**request, messages=messages, max_tokens=64)
            assert final.content[0].text == reply_text and final.usage.cache_read_input_tokens == 1500
        stats = wait_for_calls(proxy.carpooler, 3)
        assert stats["upstream_usage_calls"] == 2 and stats["upstream_output_tokens"] == 21
        assert stats["upstream_cache_write_tokens"] == stats["upstream_cached_input_tokens"] == 1500
    assert calls[0][0] == "/v1/messages/count_tokens" and calls[0][1]["system"] == system
    expected_prefix = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    assert calls[1][1]["system"] == calls[2][1]["system"] == expected_prefix
    assert calls[1][1]["tools"] == calls[2][1]["tools"] == tools
    assert calls[2][1]["messages"] == messages


def test_dev_traffic_capture_keeps_body_and_timing_without_auth_headers(tmp_path):
    from bench.suite import dev_traffic as bench

    received = []

    def respond(handler, data):
        received.append((handler.path, json.loads(data)))
        handler.send_response(200)
        handler.send_header("Content-Length", "0")
        handler.end_headers()

    path = tmp_path / "requests.jsonl"
    body = {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "Explain a failing test."}],
            "max_tokens": 30, "system": "Follow the project's review checklist."}
    with http_upstream(respond) as upstream, bench.private_file(path) as trace:
        with CarpoolServer(bench.CaptureUpstream(upstream.base, trace)) as proxy:
            for endpoint in ("/messages/count_tokens", "/messages?beta=true", "/messages"):
                request = urllib.request.Request(proxy.url + endpoint, data=json.dumps(body).encode(), headers={
                    "content-type": "application/json", "x-api-key": FIXTURE_CREDENTIAL, "anthropic-version": "2023-06-01",
                })
                with urllib.request.urlopen(request, timeout=3) as response:
                    assert response.status == 200
    rows = bench.load_trace(path)
    assert len(rows) == 2 and rows[0]["offset_ms"] == 0 <= rows[1]["offset_ms"]
    assert all(row["body"] == body and row["headers"] == {"anthropic-version": "2023-06-01"} for row in rows)
    assert rows[0]["query"] == {"beta": "true"}
    assert received == [("/v1" + path, body) for path in ("/messages/count_tokens", "/messages?beta=true", "/messages")]
    assert FIXTURE_CREDENTIAL not in path.read_text() and path.stat().st_mode & 0o777 == 0o600


def test_dev_traffic_replay_includes_misses_and_surfaces_quality_regressions(tmp_path, monkeypatch, capsys):
    pytest.importorskip("anthropic")
    from bench.suite import dev_traffic as bench

    model = "claude-sonnet-5-5"
    prefixes, arrivals, cooldowns = set(), [], []

    def respond(handler, data):
        sent = json.loads(data)
        mime = "application/json"
        if handler.path == "/v1/messages/count_tokens":
            payload = json.dumps({"input_tokens": 1200 if sent.get("system") else 20}).encode()
        else:
            arrivals.append(sent)
            marker = bench.cache_ttl(sent)
            prefix = bench.prefix_key(sent)
            usage = {"input_tokens": 1200 if sent.get("system") else 20, "output_tokens": 10}
            if marker:
                field = "cache_read_input_tokens" if prefix in prefixes else "cache_creation_input_tokens"
                usage[field] = 1000
                usage["input_tokens"] -= 1000
                prefixes.add(prefix)
            wrong = marker and sent["messages"][0]["content"] == "Identify the one-off error."
            message = {
                "type": "message", "role": "assistant", "id": "msg_fixture", "model": model,
                "content": [],
                "stop_reason": "end_turn", "stop_sequence": None, "usage": usage,
            }
            content = {"type": "text", "text": "wrong" if wrong else "ok"}
            if sent.get("stream"):
                events = [
                    ("message_start", {"message": {**message, "stop_reason": None}}),
                    ("content_block_start", {"index": 0, "content_block": content}),
                    ("content_block_stop", {"index": 0}),
                    ("message_delta", {"delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 10}}),
                    ("message_stop", {}),
                ]
                mime = "text/event-stream"
                payload = "".join(f"event: {event}\ndata: {json.dumps(dict(fields, type=event))}\n\n"
                                  for event, fields in events).encode()
            else:
                payload = json.dumps(dict(message, content=[content])).encode()
        handler.send_response(200)
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)

    def reset_cache(seconds, arm):
        prefixes.clear()
        cooldowns.append((seconds, arm))

    monkeypatch.setattr(bench, "cool_cache", reset_cache)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FIXTURE_CREDENTIAL)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CARPOOL_KILL_SWITCH", raising=False)
    common = {"model": model, "messages": [{"role": "user", "content": "Check the patch."}], "max_tokens": 30}
    repeated = {**common, "system": "Repository conventions. " * 500}
    followup = {**repeated, "stream": True, "messages": repeated["messages"] + [
        {"role": "assistant", "content": "I reviewed the patch."}, {"role": "user", "content": "Check the tests too."},
    ]}
    one_off = {**common, "system": "Service-specific troubleshooting. " * 500,
               "messages": [{"role": "user", "content": "Identify the one-off error."}]}
    precached = {**common, "system": [{"type": "text", "text": "Existing application policy. " * 500,
                                      "cache_control": {"type": "ephemeral"}}]}
    rows = [{"offset_ms": 10 * i, "body": body, "expect": {"text": "ok"} if i else {}}
            for i, body in enumerate([common, repeated, followup, one_off, precached, precached])]
    trace = tmp_path / "requests.jsonl"
    trace.write_text("\n".join(json.dumps(row) for row in rows))
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"models": {model: {"input": 2.0, "output": 10.0}}, "source": "fixture"}))
    review = tmp_path / "review.jsonl"
    cmd = ["replay", str(trace), "--prices", str(prices), "--workers", "1"]
    with http_upstream(respond) as upstream:
        monkeypatch.setattr(bench, "UPSTREAM", upstream.base)
        assert bench.main(cmd) == 0
        plan = json.loads(capsys.readouterr().out)
        assert plan["mode"] == "plan" and plan["generation_calls_planned"] == 12 and plan["streams"] == 1
        assert plan["cache_cohorts"] == {"no_system_marker": 1, "repeated_prefix": 2,
                                        "one_off_prefix": 1, "existing_cache_policy": 2}
        assert bench.main(cmd + ["--yes", "--max-usd", "0.001"]) == 2
        assert "estimated cost exceeds" in capsys.readouterr().err and not arrivals
        assert bench.main(cmd + ["--yes", "--max-usd", "0.1", "--review", str(review)]) == 0
        summary = json.loads(capsys.readouterr().out)["comparison"]
    assert cooldowns == [(305, "direct"), (305, "Carpool")]
    assert len(arrivals) == 12 and len(review.read_text().splitlines()) == 12
    assert summary["regressed_rows"] == [4] and summary["overall"]["paired_quality_regressions"] == 1
    assert summary["overall"]["carpool"]["cache_read_calls"] == 2
    assert summary["overall"]["carpool"]["cache_miss_calls"] == 4
    assert summary["overall"]["direct"]["cache_read_calls"] == 1
    assert summary["slices"]["cache/existing_cache_policy"]["savings_fraction"] == 0
    assert summary["slices"]["cache/one_off_prefix"]["savings_fraction"] < 0
    assert summary["slices"]["input/below_cache_minimum"]["paired_quality_regressions"] is None
    assert arrivals[:6] == [row["body"] for row in rows]
    assert arrivals[6] == common and arrivals[10:] == [precached, precached]
    assert review.stat().st_mode & 0o777 == 0o600

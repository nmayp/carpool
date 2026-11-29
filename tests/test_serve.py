import json
import re
import threading
import urllib.request

import pytest

from carpool.mock_gateway import MockGateway
from carpool.mockllm import MockLLM
from carpool.serve import BackendUpstream, Carpooler, CarpoolServer, HTTPUpstream, group_key
from carpool.types import Completion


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


def test_http_end_to_end_against_mock_gateway_and_streaming(tmp_path):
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
            s = [None]
            post({**bodies[0], "stream": True}, s, 0)
            assert s[0][0] == "text/event-stream" and "data: [DONE]" in s[0][1]
        lines = [json.loads(l) for l in log.read_text().splitlines()]
        assert lines[0]["carpool_kind"] == "grouped" and lines[0]["carpool_items"] == 6 and lines[0]["workflow"] == "inv"
    finally:
        gw.stop()


def test_backend_upstream_wraps_any_carpool_backend():
    def backend(prompt):
        return Completion(text="hello", input_tokens=10, output_tokens=2, cost_usd=0.001, model="x")

    code, body, _ = BackendUpstream(backend).chat(req("hi"))
    assert code == 200 and body["choices"][0]["message"]["content"] == "hello" and body["usage"]["cost"] == 0.001

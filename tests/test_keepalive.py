"""carpool keepalive: resend timing, what is resent, the relay, and the Claude Code wrapper. No network, no model."""
import gzip
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from carpool import cli, code, keepalive as ka

MIN = 60.0


def body(ttl="1h", model="claude-opus-5-5", **extra):
    cc = {"type": "ephemeral", **({"ttl": ttl} if ttl else {})}
    b = {"model": model, "max_tokens": 32000, "stream": True, "thinking": {"type": "adaptive"},
         "system": [{"type": "text", "text": "s", "cache_control": cc}],
         "messages": [{"role": "user", "content": [{"type": "text", "text": "hi", "cache_control": cc}]}]}
    b.update(extra)
    return b


def usage(inp=2, cw=0, cr=0, out=0):
    return {"inp": inp, "cw": cw, "cr": cr, "out": out}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(status=200, read=20000):
    sent = []

    def send(path, headers, data):
        sent.append((path, headers, json.loads(data)))
        return status, usage(cr=read)
    clock = Clock()
    return ka.KeepAlive(send, clock), clock, sent


def call(k, clock, b, u, status=200, headers=None):
    started = k.request("/v1/messages", headers or {}, b)
    k.response(started, "/v1/messages", headers or {}, b, status, u)


def advance(k, clock, seconds, step=20):
    sent = 0
    end = clock.t + seconds
    while clock.t < end:
        clock.t = min(end, clock.t + step)
        sent += k.tick()
    return sent


def test_resends_every_55_minutes_while_idle_then_stops_after_4_hours():
    k, clock, sent = make()
    call(k, clock, body(), usage(cw=20000))
    assert advance(k, clock, 54 * MIN) == 0
    assert advance(k, clock, 2 * MIN) == 1
    path, headers, b = sent[0]
    assert path == "/v1/messages" and b["max_tokens"] == 0 and b["stream"] is False
    expected = body()
    assert {x: b[x] for x in ("model", "system", "messages", "thinking")} == \
        {x: expected[x] for x in ("model", "system", "messages", "thinking")}
    # at 55, 110, 165, 220 minutes; none after 240 minutes without requests
    assert advance(k, clock, 6 * 60 * MIN) == 3
    assert len(sent) == 4 and k.stats["resends"] == 4 and k.stats["resend_tokens_read"] == 80000


def test_new_request_resets_the_schedule_and_side_calls_count_as_activity():
    k, clock, sent = make()
    call(k, clock, body(), usage(cw=20000))
    advance(k, clock, 50 * MIN)
    call(k, clock, body(model="claude-haiku-5-5"), usage(cw=300))  # a small side call: activity, not the request kept
    assert advance(k, clock, 6 * MIN) == 1                       # still 55 minutes after the main request
    assert sent[0][2]["model"] == "claude-opus-5-5"
    call(k, clock, body(), usage(cr=20000, cw=500))
    assert advance(k, clock, 54 * MIN) == 0 and advance(k, clock, 2 * MIN) == 1


def test_timed_from_the_start_of_the_request_not_the_end_of_a_long_reply():
    k, clock, sent = make()
    started = k.request("/v1/messages", {}, body())
    clock.t += 6 * MIN  # a six-minute reply
    k.response(started, "/v1/messages", {}, body(), 200, usage(cw=20000))
    assert advance(k, clock, 48 * MIN) == 0 and advance(k, clock, 2 * MIN) == 1


def test_nothing_is_resent_on_a_5_minute_cache_or_after_a_failed_request():
    k, clock, sent = make()
    call(k, clock, body(ttl=None), usage(cw=20000))
    assert advance(k, clock, 3 * 60 * MIN) == 0
    call(k, clock, body(), usage(), status=529)
    assert advance(k, clock, 3 * 60 * MIN) == 0 and not sent


def test_a_refused_resend_is_not_tried_again():
    k, clock, sent = make(status=400)
    call(k, clock, body(), usage(cw=20000))
    advance(k, clock, 4 * 60 * MIN)
    assert len(sent) == 1 and k.stats["resends_refused"] == 1 and k.stats["resends"] == 0
    assert "refused" in k.summary()


def test_resent_headers_drop_encoding_and_request_ids():
    k, clock, sent = make()
    h = {"x-api-key": "k", "anthropic-beta": "b", "content-encoding": "gzip", "x-client-request-id": "r",
         "Accept-Encoding": "gzip"}
    call(k, clock, body(), usage(cw=20000), headers=h)
    advance(k, clock, 56 * MIN)
    hs = {x.lower(): v for x, v in sent[0][1].items()}
    assert hs["x-api-key"] == "k" and hs["anthropic-beta"] == "b" and hs["content-type"] == "application/json"
    assert not {"content-encoding", "x-client-request-id", "accept-encoding"} & set(hs)


def test_a_bridged_break_is_counted_and_priced():
    k, clock, sent = make()
    call(k, clock, body(), usage(cw=20000))
    advance(k, clock, 90 * MIN)  # one resend at 55
    call(k, clock, body(), usage(cr=20000, cw=300))
    assert k.stats["breaks_bridged"] == 1 and k.stats["tokens_kept"] == 20000
    text = k.summary()
    # resend: 20,000 x 0.05 x $4/M = $0.004 ; kept: 20,000 x (2 - 0.05) x $4/M = $0.156
    assert "1 resend(s)" in text and "$0.0040" in text and "$0.1560" in text and "net $0.1520" in text
    assert "no control run" in text
    # a break under an hour is not counted, nor one without resends
    call(k, clock, body(), usage(cr=20300))
    assert k.stats["breaks_bridged"] == 1
    advance(k, clock, 57 * MIN)  # a resend at 55, back at 57: under an hour, the cache was alive anyway
    call(k, clock, body(), usage(cr=20300))
    assert k.stats["breaks_bridged"] == 1
    advance(k, clock, 90 * MIN)  # resends, but the reply shows the cache was lost: not counted
    call(k, clock, body(), usage(cw=20300))
    assert k.stats["breaks_bridged"] == 1
    advance(k, clock, 56 * MIN)  # a resend, then a 5-minute-cache request, then a long break with no resends
    call(k, clock, body(ttl=None), usage(cr=20300))
    advance(k, clock, 2 * 60 * MIN)
    call(k, clock, body(), usage(cr=20300))
    assert k.stats["breaks_bridged"] == 1


def test_a_partly_kept_break_is_credited_for_what_was_read():
    # the live check's numbers: the resend read 17,970; after 70 minutes Claude Code's next turn read 14,011 and
    # wrote 4,004 (it changed the end of its own request). The resends kept 14,011 tokens, not zero.
    k, clock, sent = make(read=17970)
    call(k, clock, body(), usage(cw=17970))
    advance(k, clock, 70 * MIN)
    call(k, clock, body(), usage(cr=14011, cw=4004))
    assert k.stats["breaks_bridged"] == 1 and k.stats["tokens_kept"] == 14011
    assert k.stats["tokens_at_breaks"] == 17972
    assert "14,011 of 17,972 tokens not written again" in k.summary()
    # never more than the resends kept: a read above the last resend's read is credited up to that read
    advance(k, clock, 70 * MIN)
    call(k, clock, body(), usage(cr=30000))
    assert k.stats["tokens_kept"] == 14011 + 17970


def test_is_main_and_wants_1h():
    assert ka.is_main(body()) and not ka.is_main(body(model="claude-haiku-5-5"))
    assert not ka.is_main(body(max_tokens=0)) and not ka.is_main({"model": "m", "messages": []})
    assert ka.wants_1h(body()) and not ka.wants_1h(body(ttl=None)) and not ka.wants_1h(body(ttl="5m"))


def test_usage_of_json_and_stream():
    sse = ("event: message_start\ndata: " + json.dumps({"type": "message_start", "message": {"usage": {
        "input_tokens": 3, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 7, "output_tokens": 1}}})
        + "\n\nevent: message_delta\ndata: " + json.dumps({"type": "message_delta", "usage": {"output_tokens": 9}})
        + "\n\n").encode()
    assert ka.usage_of("text/event-stream", sse) == usage(inp=3, cw=10, cr=7, out=9)
    assert ka.usage_of("application/json", b'{"usage": {"cache_read_input_tokens": 5}}') == usage(inp=0, cr=5)
    assert ka.usage_of("application/json", b"not json") == usage(inp=0)


# --- the relay, against a fake API --------------------------------------------------------------------------------
class FakeAPI:
    def __init__(self):
        self.seen = []
        api = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                data = b'{"ok": true}'
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["content-length"]))
                if self.headers.get("content-encoding") == "gzip":
                    raw = gzip.decompress(raw)
                b = json.loads(raw)
                api.seen.append((b, {k.lower(): v for k, v in self.headers.items()}))
                if b.get("model") == "busy":
                    data, ctype, status = b'{"type":"error","error":{"type":"overloaded_error"}}', "application/json", 529
                elif b.get("stream"):
                    delta = {"type": "message_delta", "usage": {"output_tokens": 5}}
                    edits = (b.get("context_management") or {}).get("edits") or []
                    if any(isinstance(e.get("keep"), dict) for e in edits):  # the API reports what it cleared
                        delta["context_management"] = {"applied_edits": [
                            {"type": ka.CLEAR_THINKING, "cleared_thinking_turns": 2, "cleared_input_tokens": 1234}]}
                    events = [{"type": "message_start", "message": {"usage": {
                        "input_tokens": 2, "cache_creation_input_tokens": 20000, "cache_read_input_tokens": 0,
                        "output_tokens": 1}}}, delta]
                    data = "".join(f"event: x\ndata: {json.dumps(e)}\n\n" for e in events).encode()
                    ctype, status = "text/event-stream", 200
                else:
                    data = json.dumps({"content": [], "usage": {"input_tokens": 2, "cache_read_input_tokens": 20000,
                                                                "output_tokens": 0}}).encode()
                    ctype, status = "application/json", 200
                self.send_response(status)
                self.send_header("content-type", ctype)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def api(monkeypatch):
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    a = FakeAPI()
    yield a
    a.close()


def post(url, b, gz=False, headers=None):
    raw = json.dumps(b).encode()
    h = {"content-type": "application/json", "x-api-key": "test", **(headers or {})}
    if gz:
        raw, h["content-encoding"] = gzip.compress(raw), "gzip"
    req = urllib.request.Request(url + "/v1/messages?beta=true", data=raw, method="POST", headers=h)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_relay_passes_streams_errors_and_other_paths_through_and_resends(api):
    clock = Clock()
    relay = ka.Relay(api.url, clock=clock).start(tick_s=3600)
    try:
        status, data = post(relay.url, body(), gz=True)
        assert status == 200 and b"message_delta" in data and data.count(b"data:") == 2
        assert api.seen[-1][1]["x-api-key"] == "test" and api.seen[-1][0]["stream"] is True
        assert relay.keep.prev_context == 20002  # usage read from the streamed reply
        status, data = post(relay.url, body(model="busy"))
        assert status == 529 and b"overloaded_error" in data
        with urllib.request.urlopen(relay.url + "/v1/models") as r:
            assert r.status == 200 and json.loads(r.read()) == {"ok": True}
        clock.t += 56 * MIN
        assert relay.keep.tick()
        resent, headers = api.seen[-1]
        assert resent["max_tokens"] == 0 and resent["stream"] is False and resent["messages"] == body()["messages"]
        assert headers["x-api-key"] == "test" and "content-encoding" not in headers
        assert relay.keep.stats["resend_tokens_read"] == 20000
    finally:
        relay.stop()


def test_child_env_asks_for_the_1_hour_cache_unless_told_not_to():
    env = ka.child_env("http://127.0.0.1:9", False, {"PATH": "/bin", "FORCE_PROMPT_CACHING_5M": "1", "NO_PROXY": "x"})
    assert env["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:9" and env[ka.TTL_ENV] == "1h"
    assert "FORCE_PROMPT_CACHING_5M" not in env and env["NO_PROXY"].split(",")[:2] == ["127.0.0.1", "localhost"]
    assert "x" in env["NO_PROXY"].split(",")
    assert ka.child_env("u", False, {ka.TTL_ENV: "5m"})[ka.TTL_ENV] == "5m"
    kept = ka.child_env("u", True, {"FORCE_PROMPT_CACHING_5M": "1"})
    assert kept["FORCE_PROMPT_CACHING_5M"] == "1" and ka.TTL_ENV not in kept


FAKE_CLAUDE = r'''
import json, os, sys, urllib.request
assert os.environ.get("CLAUDE_CODE_PROMPT_CACHE_TTL") == "1h"
b = {"model": "claude-opus-5-5", "max_tokens": 100, "stream": True,
     "messages": [{"role": "user", "content": [{"type": "text", "text": "x",
                   "cache_control": {"type": "ephemeral", "ttl": "1h"}}]}]}
req = urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages", data=json.dumps(b).encode(),
                             method="POST", headers={"content-type": "application/json"})
with urllib.request.urlopen(req) as r:
    assert b"message_start" in r.read()
sys.exit(int(sys.argv[1]))
'''


def test_run_starts_claude_through_the_relay_and_returns_its_exit_code(api, tmp_path, capsys):
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE)
    code = ka.run([sys.executable, str(script)], ["3"], upstream=api.url, out=sys.stdout)
    assert code == 3 and len(api.seen) == 1
    assert "keepalive: 0 resend(s)" in capsys.readouterr().out


def test_cli_checks_the_interval_and_passes_arguments_after_the_dashes(api, tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit):
        cli.main(["keepalive", "--every", "70"])
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", api.url)
    monkeypatch.delenv(ka.TTL_ENV, raising=False)
    code = cli.main(["keepalive", "--claude", f"{sys.executable} {script}", "--", "0"])
    assert code == 0 and len(api.seen) == 1


# --- leaving old thinking out once the cache has expired anyway ----------------------------------------------------
def turn(i, thinking=True):
    """One Claude Code turn: the prompt, a thinking + tool call, the tool result, the reply."""
    think = [{"type": "thinking", "thinking": "", "signature": f"s{i}"}] if thinking else []
    return [{"role": "user", "content": [{"type": "text", "text": f"q{i}"}]},
            {"role": "assistant", "content": think + [{"type": "tool_use", "id": f"t{i}", "name": "Read", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": "x"}]},
            {"role": "assistant", "content": [{"type": "text", "text": f"a{i}"}]}]


def chat(n, ttl=None, keep="all", thinking=True, cut_last=False, model="claude-opus-5-5"):
    """A request for turn n: turns 1..n-1 complete, then turn n's prompt (or its tool result, with cut_last)."""
    msgs = [m for i in range(1, n) for m in turn(i, thinking)]
    msgs += turn(n, thinking)[:3] if cut_last else turn(n, thinking)[:1]
    cc = {"type": "ephemeral", **({"ttl": ttl} if ttl else {})}
    msgs[-1] = {**msgs[-1], "content": [{**msgs[-1]["content"][0], "cache_control": cc}]}
    b = {"model": model, "max_tokens": 32000, "stream": True, "messages": msgs,
         "system": [{"type": "text", "text": "s", "cache_control": cc}]}
    if keep is not None:
        b["context_management"] = {"edits": [{"type": ka.CLEAR_THINKING, "keep": keep}]}
    return b


def kept(b):
    return None if b is None else b["context_management"]["edits"][0]["keep"]


def ask(d, b, t, status=200, cleared=0):
    """One request at time t through ThinkingDrop: what is sent, and the answer recorded."""
    new = d.prepare(b, t)
    d.answered(new if new is not None else b, t, status, cleared)
    return new


def test_turns_follow_the_api_rule_tool_results_continue_a_turn():
    msgs = [{"role": "user", "content": "a"}, {"role": "assistant", "content": []},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1"}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "2"}, {"type": "text", "text": "x"}]},
            {"role": "user", "content": []}]
    assert ka.turn_starts(msgs) == [0, 3, 4]


def test_nothing_changes_until_the_cache_has_surely_expired():
    d = ka.ThinkingDrop()
    assert ask(d, chat(1), 0) is None
    assert ask(d, chat(2), 6 * MIN) is None                 # 5-minute cache, 6 minutes: maybe still alive
    assert kept(ask(d, chat(3), 6 * MIN + 391)) == {"type": "thinking_turns", "value": 1}
    assert d.stats["drops"] == 1
    d1 = ka.ThinkingDrop()
    ask(d1, chat(1, ttl="1h"), 0)
    assert ask(d1, chat(2, ttl="1h"), 61 * MIN) is None    # a 1-hour cache is not cold after 61 minutes
    assert ask(d1, chat(3, ttl="1h"), 61 * MIN + 66 * MIN) is None   # 66 minutes: the margin
    assert kept(ask(d1, chat(4, ttl="1h"), 61 * MIN + 66 * MIN + 68 * MIN))["value"] == 1


def test_after_a_drop_every_later_request_keeps_the_same_starting_turn():
    d = ka.ThinkingDrop()
    ask(d, chat(1), 0)
    ask(d, chat(2), 60)
    assert kept(ask(d, chat(3), 60 + 10 * MIN))["value"] == 1          # cold: keep from turn 3 on
    assert kept(ask(d, chat(3, cut_last=True), 60 + 11 * MIN))["value"] == 1  # same turn, tool result
    assert kept(ask(d, chat(4), 60 + 12 * MIN))["value"] == 2          # turns 3 and 4
    assert kept(ask(d, chat(5), 60 + 13 * MIN))["value"] == 3
    assert d.stats["drops"] == 1
    assert kept(ask(d, chat(6), 60 + 30 * MIN))["value"] == 1          # another cold break moves the start
    assert d.stats["drops"] == 2


def test_no_drop_without_old_thinking_the_edit_or_keep_all():
    for kwargs in ({"thinking": False}, {"keep": None}, {"keep": {"type": "thinking_turns", "value": 3}}):
        d = ka.ThinkingDrop()
        ask(d, chat(1, **kwargs), 0)
        assert ask(d, chat(2, **kwargs), 30 * MIN) is None and d.stats["drops"] == 0
    d = ka.ThinkingDrop()
    assert ask(d, chat(2), 0) is None  # the first request this relay sees: it cannot know the cache's age
    assert d.prepare({"model": "claude-haiku-5-5", "max_tokens": 5, "messages": chat(3)["messages"]}, 99 * MIN) is None
    assert d.prepare(None, 0) is None


def test_the_body_from_claude_code_is_not_touched():
    d = ka.ThinkingDrop()
    ask(d, chat(1), 0)
    b = chat(2)
    new = d.prepare(b, 30 * MIN)
    assert kept(b) == "all" and kept(new)["value"] == 1 and new["messages"] == b["messages"]


def test_a_cut_or_rewritten_conversation_starts_over():
    d = ka.ThinkingDrop()
    ask(d, chat(1), 0)
    ask(d, chat(2), 60)
    assert kept(ask(d, chat(3), 30 * MIN))["value"] == 1
    assert ask(d, chat(2), 31 * MIN) is None                 # rewound before the starting turn
    d2 = ka.ThinkingDrop()
    ask(d2, chat(1), 0)
    ask(d2, chat(2), 60)
    ask(d2, chat(3), 30 * MIN)
    b = chat(4)
    b["messages"][8] = {"role": "user", "content": [{"type": "text", "text": "changed"}]}
    assert ask(d2, b, 31 * MIN) is None                       # the starting turn's message is not the same


def test_string_or_list_content_and_moved_cache_marks_are_the_same_conversation():
    d = ka.ThinkingDrop()
    ask(d, chat(1), 0)
    b2 = chat(2)
    b2["messages"][0] = {"role": "user", "content": "q1"}     # Claude Code sends the first message as a string later
    assert kept(ask(d, b2, 30 * MIN))["value"] == 1
    b3 = chat(3)
    b3["messages"][4] = {"role": "user", "content": [{"type": "text", "text": "q2", "cache_control": {"type": "ephemeral"}}]}
    assert kept(ask(d, b3, 31 * MIN))["value"] == 2


def test_a_failed_request_or_another_model_does_not_count_as_a_fresh_cache():
    d = ka.ThinkingDrop()
    ask(d, chat(1), 0)
    ask(d, chat(2), 5 * MIN, status=529)                     # not answered: the cache was not refreshed
    assert kept(ask(d, chat(3), 8 * MIN))["value"] == 1
    d2 = ka.ThinkingDrop()
    ask(d2, chat(1), 0)
    assert ask(d2, chat(2, model="claude-sonnet-5-5"), 30 * MIN) is None  # never seen on this model: unknown


def test_resends_keep_the_cache_alive_so_nothing_is_dropped_and_they_carry_the_same_keep():
    d = ka.ThinkingDrop()
    sent = []

    def send(path, headers, data):
        sent.append(json.loads(data))
        return 200, usage(cr=20000)
    clock = Clock()
    k = ka.KeepAlive(send, clock, drop=d)
    b1 = chat(1, ttl="1h")
    started = k.request("/v1/messages", {}, b1)
    k.response(started, "/v1/messages", {}, b1, 200, usage(cw=20000))
    d.answered(b1, started[0], 200)
    assert advance(k, clock, 56 * MIN) == 1
    clock.t += 14 * MIN                                       # 70 minutes after the request, 14 after the resend
    assert d.prepare(chat(2, ttl="1h"), clock.t) is None


def test_the_summary_counts_cleared_tokens_once_and_prices_them():
    d = ka.ThinkingDrop()
    ask(d, chat(1, ttl="1h"), 0)
    ask(d, chat(2, ttl="1h"), 70 * MIN, cleared=1000000)
    ask(d, chat(3, ttl="1h"), 71 * MIN, cleared=1000000)      # later requests report it again: not counted again
    line = d.summary("claude-opus-5-5")
    assert "1 restart(s)" in line and "1,000,000 tokens" in line and "$8.00" in line  # 1M x $4 x 2 (1-hour write)


def test_applied_cleared_reads_json_and_streams():
    e = {"context_management": {"applied_edits": [{"type": ka.CLEAR_THINKING, "cleared_input_tokens": 70},
                                                  {"type": "clear_tool_uses_20250919", "cleared_input_tokens": 5}]}}
    assert ka.applied_cleared("application/json", json.dumps({"content": [], **e}).encode()) == 70
    stream = f"event: m\ndata: {json.dumps({'type': 'message_delta', **e})}\n\ndata: not json\n\n".encode()
    assert ka.applied_cleared("text/event-stream", stream) == 70
    assert ka.applied_cleared("application/json", b"<html>") == 0


def test_the_relay_sends_the_drop_upstream_as_plain_json_and_resends_it(api):
    clock = Clock()
    relay = ka.Relay(api.url, clock=clock).start(tick_s=3600)
    try:
        assert post(relay.url, chat(1, ttl="1h"), gz=True)[0] == 200
        assert kept(api.seen[-1][0]) == "all"
        clock.t += 2 * 3600                                   # longer than the resends bridge? no: 4 h stop is later,
        relay.keep.next_ping = None                           # so stop them, as after a sleeping laptop
        status, data = post(relay.url, chat(2, ttl="1h"), gz=True)
        assert status == 200 and b"applied_edits" in data
        upstream, headers = api.seen[-1]
        assert kept(upstream) == {"type": "thinking_turns", "value": 1} and "content-encoding" not in headers
        assert relay.drop.stats["drops"] == 1 and relay.drop.stats["tokens_cleared"] == 1234
        clock.t += 56 * MIN
        assert relay.keep.tick() and kept(api.seen[-1][0]) == {"type": "thinking_turns", "value": 1}
        assert "1 restart(s)" in relay.summary()
    finally:
        relay.stop()
    off = ka.Relay(api.url, clock=clock, drop_thinking=False).start(tick_s=3600)
    try:
        post(off.url, chat(1, ttl="1h"))
        clock.t += 3 * 3600
        post(off.url, chat(2, ttl="1h"))
        assert kept(api.seen[-1][0]) == "all" and "thinking" not in off.summary()
    finally:
        off.stop()


ARGS_CLAUDE = r'''
import json, os, sys, urllib.request
open(os.environ["ARGS_OUT"], "w").write(json.dumps(sys.argv[1:]))
b = {"model": "claude-opus-5-5", "max_tokens": 100, "stream": True,
     "messages": [{"role": "user", "content": [{"type": "text", "text": "x",
                   "cache_control": {"type": "ephemeral", "ttl": "1h"}}]}]}
req = urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages", data=json.dumps(b).encode(),
                             method="POST", headers={"content-type": "application/json"})
with urllib.request.urlopen(req) as r:
    r.read()
'''


def test_carpool_code_explicit_keepalive_uses_the_relay(api, tmp_path, monkeypatch, capsys):
    script, out = tmp_path / "fake_claude.py", tmp_path / "args.json"
    script.write_text(ARGS_CLAUDE)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", api.url)
    monkeypatch.setenv("ARGS_OUT", str(out))
    monkeypatch.delenv(ka.TTL_ENV, raising=False)
    assert cli.main(["code", "--keepalive", "--claude", f"{sys.executable} {script}", "--", "--model", "opus"]) == 0
    args = json.loads(out.read_text())
    assert args[args.index("--model"):args.index("--model") + 2] == ["--model", "opus"] and len(api.seen) == 1
    assert args[0] == "--session-id"  # through the same launcher as every chat, so it is logged and learned from
    settings = json.loads(code.flag_value(args, "--settings"))
    assert "PostToolUse" in settings["hooks"] and settings["env"] == {code.CACHE_5M: "0"}  # grouping kept, 1h pinned
    err = capsys.readouterr().err
    assert "keepalive:" in err and "thinking: 0 restart(s)" in err
    # --keep-thinking alone starts no relay: Claude Code keeps its thinking anyway.
    assert cli.main(["code", "--trim", "--keep-thinking", "--no-savings", "--claude", f"{sys.executable} {script}"]) == 0
    args = json.loads(out.read_text())
    err = capsys.readouterr().err
    assert "direct Claude Code" in err and "keepalive:" not in err
    assert json.loads(code.flag_value(args, "--settings"))["skillListingMaxDescChars"] == 150
    assert "thinking:" not in capsys.readouterr().err


def test_no_resends_and_paid_abandoned_breaks(monkeypatch):
    k, clock, sent = make()
    k.stop_after_s = 0
    call(k, clock, body(), usage(cw=20000))
    assert advance(k, clock, 90 * MIN) == 0 and not sent
    k, clock, _ = make()
    k.send = lambda *args: (200, usage(inp=10, cw=10000, cr=20000))
    call(k, clock, body(), usage(cw=20000))
    assert advance(k, clock, 56 * MIN) == 1
    assert "net $-0.0840" in k.summary()
    options = {}
    monkeypatch.setattr(ka, "run", lambda *args, **kw: options.update(kw))
    assert cli.main(["code", "--no-resends"]) == 0
    assert options["stop_after_s"] == 0 and options["keep_ttl"]

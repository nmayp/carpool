"""Recording pass-through proxy for the Anthropic Messages API (for studying how clients change requests).

Point a client at it with ``ANTHROPIC_BASE_URL=http://127.0.0.1:PORT``; every request is forwarded unchanged to the
real upstream and the response is streamed back unchanged. For POST /v1/messages the request body is saved to
``OUT/req-NNNN.json`` and the usage of the response to ``OUT/index.jsonl``. Credentials are never written: the
authorization, x-api-key and cookie headers are dropped from the saved copy. Bodies contain prompts, so keep OUT
outside the repository and commit only aggregates (see ``request_diff.py``).

    python bench/optimizer_lab/capture_proxy.py --out DIR --port 8765 [--max-requests 60]
    python bench/optimizer_lab/capture_proxy.py --out DIR --port 8766 --mock     # no provider call at all

With ``--mock`` nothing is forwarded: requests with tools get a scripted tool-using conversation (read, edit and
run tests on a two-file toy project), everything else gets a short text or an empty JSON object. That exercises what
the *client* sends back (which depends only on the responses it received) without any provider traffic.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

UPSTREAM = "https://api.anthropic.com"
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding",
       "upgrade", "host", "content-length"}
SECRET = {"authorization", "x-api-key", "cookie", "proxy-authorization"}


def decode(body: bytes, encoding: str) -> bytes:
    encoding = (encoding or "").lower()
    if encoding == "gzip":
        return gzip.decompress(body)
    if encoding == "deflate":
        return zlib.decompress(body)
    return body


def sse_usage(raw: bytes):
    """Merge the usage objects of an event stream (message_start, message_delta) into one dict."""
    usage = {}
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line.startswith("data:"):
            continue
        try:
            event = json.loads(line[5:].strip())
        except ValueError:
            continue
        if event.get("type") == "message_start":
            usage.update((event.get("message") or {}).get("usage") or {})
        elif event.get("type") == "message_delta":
            usage.update(event.get("usage") or {})
    return usage


def _has_real_user_text(message):
    """A user message that starts or continues a task: some text that is not just a system reminder."""
    if message.get("role") != "user":
        return False
    content = message.get("content")
    if isinstance(content, str):
        return bool(content.strip()) and not content.lstrip().startswith("<system-reminder>")
    return isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "text" and (b.get("text") or "").strip()
        and not (b.get("text") or "").lstrip().startswith("<system-reminder>") for b in content)


SCRIPT = {
    1: [("Bash", {"command": "python3 test_calc.py", "description": "Run the tests"}),
        ("Read", {"file_path": "{cwd}/calc.py"}),
        ("Edit", {"file_path": "{cwd}/calc.py", "old_string": "return a - b  # BUG", "new_string": "return a + b"}),
        ("Bash", {"command": "python3 test_calc.py", "description": "Run the tests again"}),
        None],
    2: [("Bash", {"command": "python3 test_calc.py", "description": "Check the tests still pass"}), None],
}


def scripted_turn(body):
    """(turn number, step within the turn) from the shape of the request."""
    messages = body.get("messages") or []
    starts = [i for i, m in enumerate(messages) if _has_real_user_text(m)]
    last = starts[-1] if starts else 0
    step = sum(1 for m in messages[last + 1:] if m.get("role") == "assistant")
    return max(1, len(starts)), step


def sse(events):
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()


def mock_reply(body, seq):
    """A scripted streaming response for the request, or a plain one for requests without tools."""
    tools = body.get("tools") or []
    usage = {"input_tokens": 100, "output_tokens": 50, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    blocks = []
    if not tools:
        blocks = [{"type": "text", "text": "ok"}]
        stop = "end_turn"
    else:
        turn, step = scripted_turn(body)
        script = SCRIPT.get(turn, SCRIPT[2])
        action = script[min(step, len(script) - 1)]
        cwd = os.environ.get("MOCK_CWD", ".")
        blocks.append({"type": "thinking", "thinking": "", "signature": "c2lnbmF0dXJlLWZvci10ZXN0"})
        if action is None:
            blocks.append({"type": "text", "text": "All tests pass now."})
            stop = "end_turn"
        else:
            name, tool_input = action
            tool_input = {k: v.replace("{cwd}", cwd) if isinstance(v, str) else v for k, v in tool_input.items()}
            blocks.append({"type": "text", "text": "Working on it."})
            blocks.append({"type": "tool_use", "id": f"toolu_mock{seq:04d}", "name": name, "input": tool_input})
            stop = "tool_use"
    events = [("message_start", {"type": "message_start", "message": {
        "id": f"msg_mock{seq:04d}", "type": "message", "role": "assistant", "model": body.get("model", "mock"),
        "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}})]
    for index, block in enumerate(blocks):
        start = dict(block)
        if block["type"] == "text":
            start["text"] = ""
        elif block["type"] == "tool_use":
            start["input"] = {}
        elif block["type"] == "thinking":
            start["thinking"], start["signature"] = "", ""
        events.append(("content_block_start", {"type": "content_block_start", "index": index, "content_block": start}))
        if block["type"] == "text":
            delta = {"type": "text_delta", "text": block["text"]}
        elif block["type"] == "tool_use":
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        else:
            delta = {"type": "signature_delta", "signature": block["signature"]}
        events.append(("content_block_delta", {"type": "content_block_delta", "index": index, "delta": delta}))
        events.append(("content_block_stop", {"type": "content_block_stop", "index": index}))
    events.append(("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                     "usage": {"output_tokens": 50}}))
    events.append(("message_stop", {"type": "message_stop"}))
    return sse(events)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # the body ends when the connection closes, so streaming needs no framing
    out: Path
    upstream: str
    max_requests: int
    counter = [0]
    lock = threading.Lock()
    mock = False

    def log_message(self, *args):  # quiet
        pass

    def _forward(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        is_messages = method == "POST" and self.path.split("?")[0].rstrip("/") == "/v1/messages"
        seq, saved = None, None
        if is_messages:
            with self.lock:
                seq = self.counter[0]
                if seq >= self.max_requests:
                    self.send_response(429)
                    self.end_headers()
                    self.wfile.write(b'{"error":"capture limit reached"}')
                    return
                self.counter[0] += 1
            try:
                saved = json.loads(decode(body, self.headers.get("Content-Encoding", "")))
            except Exception:
                saved = {"unparsed_bytes": len(body)}
            (self.out / f"req-{seq:04d}.json").write_text(json.dumps(saved))
        started = time.time()
        if self.mock:
            payload = mock_reply(saved, seq) if is_messages and isinstance(saved, dict) else b"{}"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream" if is_messages else "application/json")
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(payload)
            if is_messages:
                usage = {"input_tokens": 100, "output_tokens": 50}
                with self.lock, (self.out / "index.jsonl").open("a") as handle:
                    handle.write(json.dumps({"seq": seq, "time": started, "status": 200, "request_bytes": len(body),
                                             "usage": usage, "mock": True}) + "\n")
            return
        response = requests.request(method, self.upstream + self.path, headers=headers, data=body, stream=True,
                                    timeout=600, allow_redirects=False)
        self.send_response(response.status_code)
        for key, value in response.headers.items():
            if key.lower() not in HOP:
                self.send_header(key, value)
        self.end_headers()
        raw = bytearray()
        for chunk in response.raw.stream(4096, decode_content=False):
            raw += chunk
            self.wfile.write(chunk)
            self.wfile.flush()
        if is_messages:
            try:
                text = decode(bytes(raw), response.headers.get("Content-Encoding", ""))
            except Exception:
                text = bytes(raw)
            usage = sse_usage(text) if b"event:" in text[:200] or text.startswith(b"data:") else {}
            if not usage:
                try:
                    usage = json.loads(text).get("usage") or {}
                except ValueError:
                    usage = {}
            entry = {"seq": seq, "time": started, "seconds": round(time.time() - started, 2), "status": response.status_code,
                     "request_bytes": len(body), "usage": usage}
            with self.lock, (self.out / "index.jsonl").open("a") as handle:
                handle.write(json.dumps(entry) + "\n")

    def do_POST(self):
        self._forward("POST")

    def do_GET(self):
        self._forward("GET")

    def do_HEAD(self):
        self._forward("HEAD")

    def do_PUT(self):
        self._forward("PUT")

    def do_DELETE(self):
        self._forward("DELETE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--upstream", default=UPSTREAM)
    parser.add_argument("--max-requests", type=int, default=60)
    parser.add_argument("--mock", action="store_true", help="serve scripted responses, forward nothing")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    Handler.out, Handler.upstream, Handler.max_requests, Handler.mock = out, args.upstream, args.max_requests, args.mock
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"recording to {out} on 127.0.0.1:{args.port}, at most {args.max_requests} /v1/messages requests", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

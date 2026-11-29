"""carpool serve: group per-item chat requests on the way to the model, with no change to the calling code.

    carpool serve --upstream https://api.openai.com/v1 --port 4020 --max-batch 16 --max-wait-ms 200
    # then point an OpenAI client (or a LiteLLM proxy model's api_base) at http://localhost:4020/v1

Each incoming /v1/chat/completions request is one item. Requests that can share a call are held for up to
`max_wait_ms` (or until `max_batch` arrive), sent as one grouped request with stable IDs, and every answer
is checked (the ID came back exactly once; with a JSON-schema `response_format`, the answer matches the
schema). Each caller gets an ordinary chat.completion back. Any item whose grouped answer fails is sent
upstream again exactly as the caller wrote it, so the worst case is the direct call plus a wait.

Requests share a call only when all of these match: model, system prompt, response_format, sampling
parameters, and the caller's credentials (an Authorization or api-key header). Requests from different
callers are never put in the same prompt. Requests that cannot be grouped (streaming, tools, several
turns, n > 1, logprobs, images) pass straight through. CARPOOL_KILL_SWITCH=1 passes everything through.

Grouping changes the context each request is answered in. Measure it on your traffic with `carpool replay`
before you rely on it; `GET /carpool/stats` reports what the server did.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional

from .extract import Record, extract
from .types import CachedPrompt, Completion

ANSWER_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string", "minLength": 1}},
                 "required": ["answer"], "additionalProperties": False}
DEFAULT_INSTRUCTIONS = "Answer each request below on its own, exactly as you would if it were the only one."
SAMPLING = ("temperature", "top_p", "presence_penalty", "frequency_penalty", "seed", "stop", "reasoning_effort")
NOT_GROUPABLE = ("tools", "functions", "tool_choice", "function_call", "logprobs", "top_logprobs", "audio",
                 "modalities", "prediction")


def _text(content: Any) -> Optional[str]:
    """Plain text of a message, or None if it has non-text parts (images, audio, files)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if not isinstance(b, dict) or b.get("type") not in ("text", "input_text"):
                return None
            parts.append(str(b.get("text", "")))
        return "\n".join(parts)
    return None


# ------------------------------------------------------------------- upstreams
class HTTPUpstream:
    """An OpenAI-compatible endpoint (a provider, a LiteLLM proxy, a local server)."""

    def __init__(self, base_url: str, api_key: Optional[str] = None, timeout: float = 600):
        self.base, self.key, self.timeout = base_url.rstrip("/"), api_key, timeout

    def chat(self, body: dict, headers: Optional[dict] = None) -> tuple[int, dict, dict]:
        h = {"content-type": "application/json"}
        for k, v in (headers or {}).items():
            if k.lower() in ("authorization", "api-key", "x-api-key") or k.lower().startswith(("x-carpool", "openai-")):
                h[k] = v
        if self.key and not any(k.lower() == "authorization" for k in h):
            h["authorization"] = f"Bearer {self.key}"
        req = urllib.request.Request(f"{self.base}/chat/completions", data=json.dumps(body).encode(), headers=h,
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read()), dict(r.headers)
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read())
            except (ValueError, json.JSONDecodeError):
                payload = {"error": {"message": str(e)}}
            return e.code, payload, dict(e.headers or {})


class BackendUpstream:
    """Any carpool backend (a callable prompt -> Completion) behind the same interface, e.g. Claude Code."""

    def __init__(self, backend: Callable):
        self.backend = backend

    def chat(self, body: dict, headers: Optional[dict] = None) -> tuple[int, dict, dict]:
        msgs = body.get("messages") or []
        system = "\n".join(_text(m.get("content")) or "" for m in msgs if m.get("role") == "system")
        rf = body.get("response_format") or {}
        if rf.get("type") == "json_schema":  # backends such as CLIs cannot enforce it: say it in the prompt
            schema = json.dumps((rf.get("json_schema") or {}).get("schema", {}), sort_keys=True)
            system = (system + "\n\n" if system else "") + f"Reply with only a JSON object matching this JSON Schema: {schema}"
        user = "\n\n".join(_text(m.get("content")) or "" for m in msgs if m.get("role") != "system")
        prompt = CachedPrompt(system + "\n\n", user) if system else user
        try:
            c = self.backend(prompt)
        except Exception as e:  # noqa: BLE001
            return 502, {"error": {"message": f"{type(e).__name__}: {e}"}}, {}
        return 200, _completion_body(body.get("model", ""), c.text, c.input_tokens, c.output_tokens,
                                     c.cached_input_tokens, c.cost_usd), {}


def _completion_body(model: str, text: str, inp: int, out: int, cached: int = 0, cost: float = 0.0,
                     extra: Optional[dict] = None) -> dict:
    d = {"id": "chatcmpl-carpool-" + hashlib.sha256(f"{time.time_ns()}{text[:50]}".encode()).hexdigest()[:16],
         "object": "chat.completion", "created": int(time.time()), "model": model,
         "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
         "usage": {"prompt_tokens": inp, "completion_tokens": out, "total_tokens": inp + out,
                   "prompt_tokens_details": {"cached_tokens": cached}}}
    if cost:
        d["usage"]["cost"] = round(cost, 8)
    if extra:
        d["carpool"] = extra
    return d


def _usage_completion(status: int, body: dict, headers: dict, model: str) -> Completion:
    if status != 200:
        raise RuntimeError(f"upstream {status}: {json.dumps(body)[:300]}")
    u = body.get("usage") or {}
    ch = body.get("choices") or [{}]
    cost = u.get("cost") or headers.get("x-litellm-response-cost") or headers.get("X-Litellm-Response-Cost") or 0
    return Completion(text=_text((ch[0].get("message") or {}).get("content")) or "",
                      input_tokens=int(u.get("prompt_tokens") or 0), output_tokens=int(u.get("completion_tokens") or 0),
                      cached_input_tokens=int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
                      cost_usd=float(cost or 0), model=body.get("model") or model)


# ------------------------------------------------------------------- grouping
@dataclass
class Pending:
    body: dict
    headers: dict
    text: str
    done: threading.Event = field(default_factory=threading.Event)
    status: int = 0
    response: dict = field(default_factory=dict)
    resp_headers: dict = field(default_factory=dict)


@dataclass
class Bucket:
    key: str
    model: str
    system: str
    schema: Optional[dict]
    sampling: dict
    items: list = field(default_factory=list)
    first: float = field(default_factory=time.monotonic)


def group_key(body: dict, headers: dict) -> Optional[tuple]:
    """(key, model, system, schema, sampling, user text) if this request can share a call, else None."""
    if body.get("stream") or (body.get("n") or 1) != 1 or any(body.get(k) for k in NOT_GROUPABLE):
        return None
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return None
    system_parts, users = [], []
    for m in msgs:
        role, t = m.get("role"), _text(m.get("content"))
        if t is None:
            return None
        if role in ("system", "developer") and not users:
            system_parts.append(t)
        elif role == "user":
            users.append(t)
        else:
            return None  # assistant / tool turns: a conversation, not an item
    if len(users) != 1 or not users[0].strip():
        return None
    rf = body.get("response_format") or {}
    schema = None
    if rf.get("type") == "json_schema":
        schema = (rf.get("json_schema") or {}).get("schema")
        if not isinstance(schema, dict) or schema.get("type") != "object":
            return None
    elif rf.get("type") not in (None, "text"):
        return None  # json_object without a schema: nothing to check the answer against
    sampling = {k: body[k] for k in SAMPLING if k in body}
    who = next((v for k, v in headers.items() if k.lower() in ("authorization", "api-key", "x-api-key")), "")
    system = "\n".join(system_parts)
    raw = json.dumps([body.get("model"), system, rf, sampling, hashlib.sha256(who.encode()).hexdigest()],
                     sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest(), body.get("model", ""), system, schema, sampling, users[0]


class Carpooler:
    def __init__(self, upstream, *, max_batch: int = 16, max_wait_ms: float = 200, log_path: Optional[str] = None,
                 workers: int = 16):
        self.up, self.max_batch, self.max_wait = upstream, max(1, max_batch), max_wait_ms / 1000
        self.log_path = log_path
        self._lock = threading.Lock()
        self._buckets: dict[str, Bucket] = {}
        self._pool = ThreadPoolExecutor(workers)
        self._stop = threading.Event()
        self.stats = {"requests": 0, "grouped_items": 0, "groups": 0, "fallbacks": 0, "passthrough": 0,
                      "upstream_calls": 0, "upstream_input_tokens": 0, "upstream_output_tokens": 0,
                      "upstream_cost_usd": 0.0}
        self._flusher = threading.Thread(target=self._loop, daemon=True)
        self._flusher.start()

    # ---- entry point
    def handle(self, body: dict, headers: dict) -> tuple[int, dict, dict]:
        with self._lock:
            self.stats["requests"] += 1
        g = None if os.environ.get("CARPOOL_KILL_SWITCH", "") not in ("", "0") else group_key(body, headers)
        if g is None or self.max_batch == 1:
            return self._passthrough(body, headers, "passthrough")
        key, model, system, schema, sampling, text = g
        p = Pending(body, headers, text)
        flush = None
        with self._lock:
            b = self._buckets.get(key)
            if b is None:
                b = self._buckets[key] = Bucket(key, model, system, schema, sampling)
            b.items.append(p)
            if len(b.items) >= self.max_batch:
                flush = self._buckets.pop(key)
        if flush:
            self._pool.submit(self._run, flush)
        if not p.done.wait(timeout=900):
            return 504, {"error": {"message": "carpool: timed out waiting for the grouped call"}}, {}
        return p.status, p.response, p.resp_headers

    def _loop(self) -> None:
        while not self._stop.is_set():
            now = time.monotonic()
            due = []
            with self._lock:
                for k, b in list(self._buckets.items()):
                    if now - b.first >= self.max_wait:
                        due.append(self._buckets.pop(k))
            for b in due:
                self._pool.submit(self._run, b)
            time.sleep(0.005)

    def close(self) -> None:
        self._stop.set()
        self._pool.shutdown(wait=False)

    # ---- upstream calls
    def _log(self, kind: str, items: int, c: Optional[Completion], headers: dict, model: str) -> None:
        with self._lock:
            self.stats["upstream_calls"] += 1
            if c is not None:
                self.stats["upstream_input_tokens"] += c.input_tokens
                self.stats["upstream_output_tokens"] += c.output_tokens
                self.stats["upstream_cost_usd"] += c.cost_usd
        if not self.log_path or c is None:
            return
        wf = next((v for k, v in headers.items() if k.lower() == "x-carpool-workflow"), None) or "(unlabelled)"
        line = {"ts": time.time(), "workflow": wf, "model": c.model or model, "input_tokens": c.input_tokens,
                "cached_input_tokens": c.cached_input_tokens, "output_tokens": c.output_tokens,
                "cost_usd": c.cost_usd or None, "latency_ms": int(c.seconds * 1000), "status": "ok",
                "carpool_kind": kind, "carpool_items": items}
        with self._lock, open(self.log_path, "a") as f:
            f.write(json.dumps(line) + "\n")

    def _passthrough(self, body: dict, headers: dict, kind: str) -> tuple[int, dict, dict]:
        t0 = time.perf_counter()
        status, resp, rh = self.up.chat(body, headers)
        with self._lock:
            self.stats["passthrough" if kind == "passthrough" else "fallbacks"] += 1
        c = None
        if status == 200:
            try:
                c = _usage_completion(status, resp, rh, body.get("model", ""))
                c.seconds = time.perf_counter() - t0
            except (RuntimeError, ValueError):
                c = None
        self._log(kind, 1, c, headers, body.get("model", ""))
        keep = {k: v for k, v in rh.items() if k.lower().startswith("x-litellm") or k.lower() == "content-type"}
        return status, resp, keep

    def _run(self, b: Bucket) -> None:
        items = b.items
        if len(items) == 1:
            p = items[0]
            p.status, p.response, p.resp_headers = self._passthrough(p.body, p.headers, "passthrough")
            p.done.set()
            return
        recs = [Record(f"r{i}", p.text) for i, p in enumerate(items)]
        headers = items[0].headers  # same credentials for every item (part of the group key)
        group_id = hashlib.sha256(f"{b.key}{time.time_ns()}".encode()).hexdigest()[:12]

        def backend(prompt: str) -> Completion:
            msgs = ([{"role": "system", "content": prompt.prefix}, {"role": "user", "content": prompt.suffix}]
                    if isinstance(prompt, CachedPrompt) else [{"role": "user", "content": prompt}])
            body = {"model": b.model, "messages": msgs, **b.sampling}
            t0 = time.perf_counter()
            status, resp, rh = self.up.chat(body, headers)
            c = _usage_completion(status, resp, rh, b.model)
            c.seconds = time.perf_counter() - t0
            self._log("grouped", len(items), c, headers, b.model)
            return c

        res = extract(recs, b.system or DEFAULT_INSTRUCTIONS, b.schema or ANSWER_SCHEMA, backend, max_batch=len(recs),
                      max_group_chars=10 ** 12, retries=0, cache=True, workers=1)  # one bucket, one call
        with self._lock:
            self.stats["groups"] += 1
            self.stats["grouped_items"] += len(items)
        call = res.ledger.calls[0] if res.ledger.calls else None
        total_in = sum(len(r.text) for r in recs) or 1
        ok = [r for r in recs if res[r.id].ok]
        total_out = sum(len(json.dumps(res[r.id].data)) for r in ok) or 1
        for r, p in zip(recs, items):
            e = res[r.id]
            if not e.ok:  # fall back to the caller's own request, unchanged
                p.status, p.response, p.resp_headers = self._passthrough(p.body, p.headers, "fallback")
                p.done.set()
                continue
            text = json.dumps(e.data, ensure_ascii=False) if b.schema else e.data["answer"]
            share_in, share_out = len(r.text) / total_in, len(json.dumps(e.data)) / total_out
            inp = round(call.input_tokens * share_in) if call else 0
            out = round(call.output_tokens * share_out) if call else 0
            cost = (call.cost_usd * (inp + out) / max(1, call.input_tokens + call.output_tokens)) if call else 0.0
            p.status = 200
            p.response = _completion_body(b.model, text, inp, out, 0, cost,
                                          {"grouped": True, "group_id": group_id, "group_size": len(items),
                                           "note": "usage and cost are this item's share of the grouped call"})
            p.resp_headers = {}
            p.done.set()


# ------------------------------------------------------------------- HTTP server
def make_server(carpooler: Carpooler, host: str = "127.0.0.1", port: int = 4020) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code: int, body: dict, headers: Optional[dict] = None):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            for k, v in (headers or {}).items():
                if k.lower() not in ("content-type", "content-length", "transfer-encoding", "connection"):
                    self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.rstrip("/") in ("/carpool/stats", "/health"):
                return self._send(200, dict(carpooler.stats))
            self._send(404, {"error": {"message": "not found"}})

        def do_POST(self):
            if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
                return self._send(404, {"error": {"message": "carpool serve handles /v1/chat/completions"}})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": {"message": "invalid JSON"}})
            if body.get("stream"):  # answered in full upstream, then sent as one SSE chunk
                b = {k: v for k, v in body.items() if k not in ("stream", "stream_options")}
                code, resp, h = carpooler._passthrough(b, dict(self.headers), "passthrough")
                return self._send_sse(code, resp) if code == 200 else self._send(code, resp, h)
            code, resp, h = carpooler.handle(body, dict(self.headers))
            self._send(code, resp, h)

        def _send_sse(self, code: int, resp: dict):
            ch = (resp.get("choices") or [{}])[0]
            base = {"id": resp.get("id", "chatcmpl-carpool"), "object": "chat.completion.chunk",
                    "created": resp.get("created", int(time.time())), "model": resp.get("model", "")}
            events = [
                {**base, "choices": [{"index": 0, "delta": {"role": "assistant",
                                                            "content": (ch.get("message") or {}).get("content") or ""},
                                      "finish_reason": None}]},
                {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": ch.get("finish_reason", "stop")}],
                 "usage": resp.get("usage")},
            ]
            data = "".join(f"data: {json.dumps(e)}\n\n" for e in events).encode() + b"data: [DONE]\n\n"
            self.send_response(code)
            self.send_header("content-type", "text/event-stream")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return ThreadingHTTPServer((host, port), Handler)


class CarpoolServer:
    """In-process server for tests and examples: `with CarpoolServer(upstream) as s: ... s.url`."""

    def __init__(self, upstream, port: int = 0, **kw):
        self.carpooler = Carpooler(upstream, **kw)
        self.server = make_server(self.carpooler, port=port)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        h, p = self.server.server_address[:2]
        return f"http://{h}:{p}/v1"

    def __enter__(self) -> "CarpoolServer":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.carpooler.close()

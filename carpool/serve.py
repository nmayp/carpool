"""Streaming proxy with optional chat grouping and native Anthropic prompt caching."""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional

from .extract import Record, extract
from .proxy_policy import (ANSWER_SCHEMA, CHAT, MESSAGES, RESPONSES, native_record_response, record_input,
                           record_request, record_text, transform_conversation)
from .replay import Backends, run_plan
from .types import CachedPrompt, Completion

DEFAULT_INSTRUCTIONS = "Answer each request below on its own, exactly as you would if it were the only one."
SAMPLING = ("temperature", "top_p", "presence_penalty", "frequency_penalty", "seed", "stop", "reasoning_effort")
NOT_GROUPABLE = ("tools", "functions", "tool_choice", "function_call", "logprobs", "top_logprobs", "audio",
                 "modalities", "prediction")
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection",
               "te", "trailer", "transfer-encoding", "upgrade"}
USAGE_LIMIT = 1024 * 1024
SSE_SEPARATOR = re.compile(rb"\r?\n\r?\n")


def _end_to_end_headers(headers):
    connection = {name.strip().lower() for k, v in headers.items() if k.lower() == "connection"
                  for name in v.split(",")}
    excluded = HOP_HEADERS | connection
    return [(k, v) for k, v in headers.items() if k.lower() not in excluded]


def _json_object(data: bytes) -> Optional[dict]:
    try:
        value = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _optimizations_enabled() -> bool:
    return os.environ.get("CARPOOL_KILL_SWITCH", "") in ("", "0")


def _can_rewrite(headers) -> bool:
    return (headers.get("content-encoding", "identity").lower() == "identity"
            and headers.get("content-type", "").partition(";")[0].strip().lower() == "application/json"
            and not any(name in headers for name in ("content-digest", "content-md5", "digest", "signature",
                                                     "signature-input", "idempotency-key", "x-idempotency-key")))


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
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HTTPUpstream:
    """An OpenAI-compatible endpoint (a provider, a LiteLLM proxy, a local server)."""

    paths = (CHAT, RESPONSES)
    key_header = "authorization"
    key_prefix = "Bearer "

    def __init__(self, base_url: str, api_key: Optional[str] = None, timeout: float = 600):
        self.base, self.key, self.timeout = base_url.rstrip("/"), api_key, timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def open_request(self, path: str, data: bytes, headers, query: str = ""):
        # urllib sets the host and frames the body for the upstream connection.
        h = {k.lower(): v for k, v in _end_to_end_headers(headers)
             if k.lower() not in ("content-length", "expect", "host")}
        if self.key and "authorization" not in h and self.key_header not in h:
            h[self.key_header] = self.key_prefix + self.key
        req = urllib.request.Request(f"{self.base}{path}{query}", data=data, headers=h, method="POST")
        try:
            return self._opener.open(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            return e  # An upstream HTTP error still has a response to relay.

    def chat(self, body: dict, headers: Optional[dict] = None) -> tuple[int, dict, dict]:
        h = {"content-type": "application/json"}
        for k, v in (headers or {}).items():
            if k.lower() in ("authorization", "api-key", "x-api-key") or k.lower().startswith(("x-carpool", "openai-")):
                h[k] = v
        with self.open_request("/chat/completions", json.dumps(body).encode(), h) as r:
            try:
                return r.status, json.loads(r.read()), dict(r.headers)
            except ValueError:
                if 200 <= r.status < 300:
                    raise
                return r.status, {"error": {"message": r.reason}}, dict(r.headers)


def _has_cache_control(value) -> bool:
    if isinstance(value, dict):
        return "cache_control" in value or any(_has_cache_control(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_cache_control(item) for item in value)
    return False


def _cache_system_prefix(data: bytes) -> bytes:
    body = _json_object(data)
    if body is None or not isinstance(body.get("messages"), list) or not body["messages"]:
        return data
    system = body.get("system")
    if isinstance(system, str) and system.strip():
        system = [{"type": "text", "text": system}]
    elif not (isinstance(system, list) and system and isinstance(system[-1], dict)
              and system[-1].get("type") == "text" and isinstance(system[-1].get("text"), str)
              and system[-1]["text"].strip()):
        return data
    try:
        if _has_cache_control(body):
            return data  # The application already chose its cache policy.
        system[-1]["cache_control"] = {"type": "ephemeral"}
        body["system"] = system
        return json.dumps(body, allow_nan=False).encode()
    except (ValueError, RecursionError):
        return data


class AnthropicUpstream(HTTPUpstream):
    """Anthropic Messages with an optional cache breakpoint at the end of the system prompt."""

    paths = ("/messages", "/messages/count_tokens")
    key_header = "x-api-key"
    key_prefix = ""

    def __init__(self, base_url: str, api_key: Optional[str] = None, timeout: float = 600, *, cache_system=False):
        super().__init__(base_url, api_key, timeout)
        self.cache_system = cache_system

    def open_request(self, path: str, data: bytes, headers, query: str = ""):
        h = {name.lower(): value for name, value in headers.items()}
        if (path == "/messages" and self.cache_system and _optimizations_enabled()
                and _can_rewrite(h)):
            data = _cache_system_prefix(data)
        return super().open_request(path, data, headers, query)


class BackendUpstream:
    """Any carpool backend (a callable prompt -> Completion) behind the same interface, e.g. Claude Code."""

    def __init__(self, backend: Callable, spec: Optional[str] = None):
        self.backend = backend
        self.spec = spec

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
                      cost_usd=float(cost or 0), model=body.get("model") or model,
                      estimated=u.get("prompt_tokens") is None or u.get("completion_tokens") is None)


def _reported_cost(value) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        cost = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return cost if math.isfinite(cost) and cost >= 0 else None


class _ResponseUsage:
    """Read usage from uncompressed JSON or SSE without buffering the relayed body."""

    def __init__(self, response, *, path=CHAT):
        content_type = response.headers.get_content_type()
        self.stream = content_type == "text/event-stream"
        encoding = response.headers.get("content-encoding", "identity").lower()
        self.enabled = encoding in ("identity", "gzip") and (
            self.stream or content_type == "application/json" or content_type.endswith("+json"))
        self._gzip = zlib.decompressobj(16 + zlib.MAX_WBITS) if self.enabled and encoding == "gzip" else None
        self.cost = _reported_cost(response.headers.get("x-litellm-response-cost"))
        self.completion = None
        self.model = ""
        self.error = False
        self._buffer = bytearray()
        self._discard = False
        self.path = path
        self._anthropic_usage = {} if path == MESSAGES else None

    def feed(self, chunk: bytes) -> None:
        if not self.enabled:
            return
        if self._gzip is not None:
            try:
                chunk = self._gzip.decompress(chunk, USAGE_LIMIT + 1)
            except zlib.error:
                self.enabled = False
                return
            if len(chunk) > USAGE_LIMIT or self._gzip.unconsumed_tail:
                self.enabled = False
                return
        if not self.stream:
            if len(self._buffer) + len(chunk) > USAGE_LIMIT:
                self._buffer.clear()
                self.enabled = False
            else:
                self._buffer.extend(chunk)
            return
        # A separator can straddle read boundaries. Resume searching just before the new bytes.
        start = max(0, len(self._buffer) - 3)
        self._buffer.extend(chunk)
        end = 0
        for separator in SSE_SEPARATOR.finditer(self._buffer, start):
            if not self._discard and separator.start() - end <= USAGE_LIMIT:
                lines = self._buffer[end:separator.start()].splitlines()
                self.error |= any(line.removeprefix(b"event:").lstrip(b" ") == b"error"
                                  for line in lines if line.startswith(b"event:"))
                data = b"\n".join(line[5:].removeprefix(b" ") for line in lines if line.startswith(b"data:"))
                self._record(data)
            end = separator.end()
            self._discard = False
        del self._buffer[:end]
        if len(self._buffer) > USAGE_LIMIT:
            self._discard = True
            del self._buffer[:-3]

    def finish(self) -> None:
        if self.enabled and not self.stream:
            self._record(self._buffer)

    def _record(self, data: bytes) -> None:
        if not data or data == b"[DONE]":
            return
        payload = _json_object(data)
        if payload is None:
            return
        if payload.get("error") is not None:
            self.error = True
        if self.path == RESPONSES and isinstance(payload.get("response"), dict):
            self.error |= payload.get("type") == "response.failed"
            payload = payload["response"]
        if self._anthropic_usage is not None and payload.get("type") == "message_start":
            message = payload.get("message")
            if not isinstance(message, dict):
                return
            payload = message
        if isinstance(payload.get("model"), str):
            self.model = payload["model"]
        usage = payload.get("usage")
        if not isinstance(usage, dict):
            return
        cost = _reported_cost(usage.get("cost"))
        if cost is not None:
            self.cost = cost
        if self._anthropic_usage is not None:
            self._record_anthropic_usage(usage)
            return
        if self.path == RESPONSES:
            inp, out = usage.get("input_tokens"), usage.get("output_tokens")
            details = usage.get("input_tokens_details")
        else:
            inp, out = usage.get("prompt_tokens"), usage.get("completion_tokens")
            details = usage.get("prompt_tokens_details")
        if type(inp) is not int or type(out) is not int or min(inp, out) < 0:
            return
        cached = details.get("cached_tokens") if isinstance(details, dict) else None
        written = usage.get("cache_creation_input_tokens")
        self.completion = Completion(text="", input_tokens=inp, output_tokens=out, model=self.model,
                                     cached_input_tokens=cached if type(cached) is int and cached >= 0 else 0,
                                     cache_write_tokens=written if type(written) is int and written >= 0 else 0)

    def _record_anthropic_usage(self, usage: dict) -> None:
        totals = self._anthropic_usage
        for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            value = usage.get(key)
            if type(value) is int and value >= 0:
                totals[key] = value  # Anthropic deltas report cumulative counters.
        if "input_tokens" in totals and "output_tokens" in totals:
            cached = totals.get("cache_read_input_tokens", 0)
            written = totals.get("cache_creation_input_tokens", 0)
            self.completion = Completion(text="", input_tokens=totals["input_tokens"] + cached + written,
                                         output_tokens=totals["output_tokens"], model=self.model,
                                         cached_input_tokens=cached, cache_write_tokens=written)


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
    plain_text: bool = False


@dataclass
class Bucket:
    key: str
    model: str
    system: str
    schema: Optional[dict]
    sampling: dict
    items: list = field(default_factory=list)
    first: float = field(default_factory=time.monotonic)
    policy: Any = None
    path: str = CHAT
    query: str = ""


def group_key(body: dict, headers: dict) -> Optional[tuple]:
    """(key, model, system, schema, sampling, user text) if this request can share a call, else None."""
    if body.get("stream") or (body.get("n") or 1) != 1 or any(body.get(k) for k in NOT_GROUPABLE):
        return None
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return None
    system_parts, users = [], []
    for m in msgs:
        if not isinstance(m, dict):
            return None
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
    if not isinstance(rf, dict):
        return None
    schema = None
    if rf.get("type") == "json_schema":
        spec = rf.get("json_schema")
        schema = spec.get("schema") if isinstance(spec, dict) else None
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
    def __init__(self, upstream, *, max_batch: int = 1, max_wait_ms: float = 200, log_path: Optional[str] = None,
                 workers: int = 16, policies=None):
        if policies is not None and (max_batch > 1 or getattr(upstream, "cache_system", False)):
            raise ValueError("a policy-managed proxy sets grouping and caching in its policies")
        self.up, self.max_batch, self.max_wait = upstream, max(1, max_batch), max_wait_ms / 1000
        self.log_path = log_path
        self.policies = policies
        self._lock = threading.Lock()
        self._buckets: dict[str, Bucket] = {}
        self._pool = ThreadPoolExecutor(workers)
        self._stop = threading.Event()
        self.stats = {"requests": 0, "grouped_items": 0, "groups": 0, "fallbacks": 0, "passthrough": 0,
                      "policy_requests": 0,
                      "upstream_calls": 0, "upstream_input_tokens": 0, "upstream_output_tokens": 0,
                      "upstream_cached_input_tokens": 0, "upstream_cache_write_tokens": 0,
                      "upstream_usage_calls": 0, "upstream_costed_calls": 0, "upstream_cost_usd": 0.0}
        self._flusher = threading.Thread(target=self._loop, daemon=True)
        self._flusher.start()

    # ---- entry point
    def snapshot(self) -> dict:
        with self._lock:
            return dict(self.stats)

    def _grouping_enabled(self) -> bool:
        return self.max_batch > 1 and _optimizations_enabled()

    def handle(self, body: dict, headers: dict, *, allow_grouping: bool = True) -> tuple[int, dict, dict]:
        with self._lock:
            self.stats["requests"] += 1
        g = group_key(body, headers) if allow_grouping and self._grouping_enabled() else None
        if g is None:
            return self._passthrough(body, headers, "passthrough")
        key, model, system, schema, sampling, text = g
        p = Pending(body, headers, text)
        return self._queue(p, Bucket(key, model, system, schema, sampling), self.max_batch)

    def handle_record(self, path, query, body, headers, policy, item):
        # Partition by the complete provider context and generation settings. In particular, never combine
        # callers from different projects even when they send requests with the same model and prompt.
        scope_headers = {k: v for k, v in _end_to_end_headers(headers)
                         if k.lower() not in {"content-length", "x-carpool-item-id"}}
        options = {k: v for k, v in body.items() if k not in {"messages", "input", "system", "instructions"}}
        scope = json.dumps([path, query, policy.name, scope_headers, options], sort_keys=True)
        key = hashlib.sha256(scope.encode()).hexdigest()
        text, plain = item
        pending = Pending(body, headers, text, plain_text=plain)
        new = Bucket(key, policy.model, "", None, {}, policy=policy, path=path, query=query)
        return self._queue(pending, new, policy.queue_size)

    def _queue(self, p, new, size):
        flush = None
        with self._lock:
            b = self._buckets.setdefault(new.key, new)
            b.items.append(p)
            if len(b.items) >= size:
                flush = self._buckets.pop(new.key)
        if flush:
            self._pool.submit(self._finish, flush)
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
                self._pool.submit(self._finish, b)
            time.sleep(0.005)

    def _finish(self, batch):
        if batch.policy is None:
            self._run(batch)
            return
        try:
            if _optimizations_enabled():
                self._run_policy(batch)
        except Exception:  # Fail open to the original request when a plan or plugin fails.
            logging.getLogger(__name__).warning("proxy record plan failed")
        finally:
            for item in batch.items:
                item.done.set()

    def close(self) -> None:
        self._stop.set()
        self._pool.shutdown(wait=False)

    # ---- upstream calls
    def _log(self, kind: str, items: int, c: Optional[Completion], headers: dict, model: str, *,
             cost: Optional[float] = None, status: str = "ok", seconds: Optional[float] = None) -> None:
        if c is not None:
            if cost is None:
                cost = c.cost_usd or None
            if seconds is None:
                seconds = c.seconds
        reported = c if c is not None and not c.estimated else None
        with self._lock:
            self.stats["upstream_calls"] += 1
            if reported is not None:
                self.stats["upstream_usage_calls"] += 1
                self.stats["upstream_input_tokens"] += reported.input_tokens
                self.stats["upstream_output_tokens"] += reported.output_tokens
                self.stats["upstream_cached_input_tokens"] += reported.cached_input_tokens
                self.stats["upstream_cache_write_tokens"] += reported.cache_write_tokens
            if cost is not None:
                self.stats["upstream_costed_calls"] += 1
                self.stats["upstream_cost_usd"] += cost
        if not self.log_path:
            return
        wf = next((v for k, v in headers.items() if k.lower() == "x-carpool-workflow"), None) or "(unlabelled)"
        line = {"ts": time.time(), "workflow": wf, "model": (c.model if c else "") or model,
                "input_tokens": reported.input_tokens if reported else None,
                "output_tokens": reported.output_tokens if reported else None,
                "cached_input_tokens": reported.cached_input_tokens if reported else 0,
                "cache_write_tokens": reported.cache_write_tokens if reported else 0,
                "cost_usd": cost, "latency_ms": int((seconds or 0) * 1000), "status": status,
                "carpool_kind": kind, "carpool_items": items}
        try:
            with self._lock, open(self.log_path, "a") as f:
                f.write(json.dumps(line) + "\n")
        except OSError:
            logging.getLogger(__name__).warning("could not write carpool usage log")

    def _passthrough(self, body: dict, headers: dict, kind: str, *, upstream=None) -> tuple[int, dict, dict]:
        t0 = time.perf_counter()
        status, resp, rh = (upstream or self.up).chat(body, headers)
        with self._lock:
            counter = {"policy": "policy_requests", "fallback": "fallbacks"}.get(kind, "passthrough")
            self.stats[counter] += 1
        c = None
        if status == 200:
            try:
                c = _usage_completion(status, resp, rh, body.get("model", ""))
                c.seconds = time.perf_counter() - t0
            except (RuntimeError, ValueError):
                c = None
        self._log(kind, 1, c, headers, body.get("model", ""), status="ok" if status == 200 else "error",
                  seconds=time.perf_counter() - t0)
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

    def _run_policy(self, batch):
        policy, path = batch.policy, batch.path
        sample = batch.items[0]
        headers = {k: v for k, v in sample.headers.items() if k.lower() != "accept-encoding"}
        records = [Record(f"request-{i}", p.text) for i, p in enumerate(batch.items)]

        def backend(model):
            adapter = None
            if isinstance(self.up, BackendUpstream):
                from .backends import make_backend

                adapter = self.up if model == policy.model else BackendUpstream(make_backend(model))

            def complete(prompt):
                started = time.perf_counter()
                if adapter is not None:
                    status = "error"
                    completion = None
                    try:
                        completion = adapter.backend(prompt)
                        status = "ok"
                        return completion
                    finally:
                        self._log("policy", len(records), completion, {"x-carpool-workflow": policy.name}, model,
                                  status=status, seconds=time.perf_counter() - started)
                wire = record_request(path, sample.body, prompt, model)
                if path != MESSAGES and isinstance(prompt, CachedPrompt) and policy.cache_key:
                    wire["prompt_cache_key"] = policy.cache_key
                data = json.dumps(wire).encode()
                if path == MESSAGES and isinstance(prompt, CachedPrompt):
                    data = _cache_system_prefix(data)
                observed = None
                status = "error"
                try:
                    with self.up.open_request(path, data, headers, batch.query) as response:
                        if response.status != 200:
                            raise ValueError("provider rejected the record plan request")
                        raw = response.read()
                        observed = _ResponseUsage(response, path=path)
                        observed.feed(raw)
                        observed.finish()
                        value = _json_object(raw)
                        text = record_text(path, value) if value is not None else None
                        if text is None:
                            raise ValueError("record plan needs a complete text answer")
                        status = "ok"
                        completion = observed.completion or Completion(text="", model=model, estimated=True)
                        completion.text = text
                        completion.cost_usd = observed.cost or 0
                        completion.seconds = time.perf_counter() - started
                        return completion
                finally:
                    self._log("policy", len(records), observed.completion if observed else None,
                              {**headers, "x-carpool-workflow": policy.name}, model,
                              cost=observed.cost if observed else None, status=status,
                              seconds=time.perf_counter() - started)
            return complete

        backends = Backends(primary=lambda: backend(policy.model),
                            cheap=(lambda: backend(policy.models["cheap"])) if "cheap" in policy.models else None,
                            extra={alias: (lambda m=model: backend(m)) for alias, model in policy.models.items()})
        processed, _ = run_plan(policy.records, policy.workload, records, backends, compiled=policy.compiled,
                                compressor=policy.compressor, threshold=policy.threshold, workers=1)
        model_answers = sum(r.ok and r.route not in ("compiled", "dedup") for r in processed)
        inp = round(sum(c.input_tokens for c in processed.ledger.calls) / max(model_answers, 1))
        out = round(sum(c.output_tokens for c in processed.ledger.calls) / max(model_answers, 1))
        for rec, item in zip(records, batch.items):
            entry = processed[rec.id]
            if entry.ok:
                text = entry.data["answer"] if item.plain_text else json.dumps(entry.data, ensure_ascii=False)
                tokens = (0, 0) if entry.route in ("compiled", "dedup") else (inp, out)
                item.response = native_record_response(path, policy.model, text, *tokens)
                item.status = 200
                item.resp_headers = {"x-carpool-route": entry.route}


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
                return self._send(200, carpooler.snapshot())
            self._send(404, {"error": {"message": "not found"}})

        def do_POST(self):
            path, separator, query = self.path.partition("?")
            path = path.rstrip("/")
            if path.startswith("/v1/"):
                path = path[3:]
            upstream = carpooler.up
            paths = upstream.paths if isinstance(upstream, HTTPUpstream) else (CHAT,)
            if path not in paths:
                self.close_connection = True
                endpoints = ", ".join("/v1" + endpoint for endpoint in paths)
                return self._send(404, {"error": {"message": f"carpool serve handles {endpoints}"}})
            if self.headers.get("transfer-encoding"):
                self.close_connection = True
                return self._send(411, {"error": {"message": "carpool serve requires a Content-Length request"}})
            try:
                length = int(self.headers.get("content-length", 0))
                if length < 0 or len(self.headers.get_all("content-length", [])) > 1:
                    raise ValueError
            except ValueError:
                self.close_connection = True
                return self._send(400, {"error": {"message": "invalid Content-Length"}})
            data = self.rfile.read(length)
            if len(data) != length:
                self.close_connection = True
                return self._send(400, {"error": {"message": "incomplete request body"}})
            headers = dict(self.headers)
            if carpooler.policies is not None and _optimizations_enabled():
                normalized = {k.lower(): v for k, v in headers.items()}
                body = _json_object(data) if _can_rewrite(normalized) else None
                policy = (carpooler.policies.select(path, data, body, normalized, getattr(upstream, "base", None))
                          if body is not None else None)
                if policy is not None:
                    return self._apply_policy(path, data, separator + query, body, headers, policy)
            if isinstance(upstream, HTTPUpstream):
                if path == CHAT and carpooler._grouping_enabled() and not separator:
                    body = _json_object(data)
                    if body is not None and group_key(body, headers) is not None:
                        code, resp, h = carpooler.handle(body, headers)
                        return self._send(code, resp, h)
                return self._relay(path, data, separator + query)

            return self._serve_backend(data)

        def _serve_backend(self, data, kind="passthrough", upstream=None, workflow=None):
            body = _json_object(data)
            if body is None:
                return self._send(400, {"error": {"message": "invalid JSON"}})
            stream = body.get("stream")
            if stream:  # Prompt-only backends return a complete answer.
                body = {k: v for k, v in body.items() if k not in ("stream", "stream_options")}
            headers = dict(self.headers)
            if workflow is not None:
                headers["x-carpool-workflow"] = workflow
            if kind == "passthrough":
                code, resp, h = carpooler.handle(body, headers, allow_grouping=not stream)
            else:
                with carpooler._lock:
                    carpooler.stats["requests"] += 1
                code, resp, h = carpooler._passthrough(body, headers, kind, upstream=upstream)
            return self._send_sse(code, resp) if stream and code == 200 else self._send(code, resp, h)

        def _forward(self, path, data, query, kind="passthrough", workflow=None, upstream=None):
            if isinstance(carpooler.up, HTTPUpstream):
                return self._relay(path, data, query, kind=kind, workflow=workflow)
            return self._serve_backend(data, kind, upstream, workflow)

        def _apply_policy(self, path, data, query, body, headers, policy):
            if policy.records is not None:
                if query and not (path == MESSAGES and query in ("?beta=true", "?beta=false")):
                    return self._forward(path, data, query)
                record = record_input(path, body, policy)
                if record is None:
                    return self._forward(path, data, query)
                code, resp, h = carpooler.handle_record(path, query, body, headers, policy, record)
                if not code:
                    return self._forward(path, data, query, kind="fallback", workflow=policy.name)
                with carpooler._lock:
                    carpooler.stats["requests"] += 1
                    carpooler.stats["policy_requests"] += 1
                return self._send(code, resp, h)

            try:
                transformed, cache = transform_conversation(path, body, policy)
                adapter = None
                if isinstance(carpooler.up, BackendUpstream):
                    from .convo import backend_with_effort

                    routed = transformed.get("model") != body.get("model")
                    effort = transformed.get("reasoning_effort") if transformed.get("reasoning_effort") != body.get("reasoning_effort") else None
                    if routed or effort is not None:
                        spec = transformed["model"] if routed else carpooler.up.spec
                        if not spec:
                            return self._forward(path, data, query)
                        adapter = BackendUpstream(backend_with_effort(spec, effort), spec=spec)
                    if "prompt_cache_key" not in body:
                        transformed.pop("prompt_cache_key", None)
                updated = json.dumps(transformed, allow_nan=False).encode() if transformed != body else data
                if cache:
                    updated = _cache_system_prefix(updated)
            except (ImportError, OSError, ValueError, RecursionError):
                return self._forward(path, data, query)
            if updated != data:
                return self._forward(path, updated, query, kind="policy", workflow=policy.name, upstream=adapter)
            return self._forward(path, data, query)

        def _relay(self, path: str, data: bytes, query: str, *, kind="passthrough", workflow=None):
            started = time.perf_counter()
            usage = None
            status = "error"
            with carpooler._lock:
                carpooler.stats["requests"] += 1
                counter = {"policy": "policy_requests", "fallback": "fallbacks"}.get(kind, "passthrough")
                carpooler.stats[counter] += 1
            try:
                try:
                    response = carpooler.up.open_request(path, data, self.headers, query)
                except (OSError, http.client.HTTPException) as exc:
                    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
                    if isinstance(reason, TimeoutError):
                        return self._send(504, {"error": {"message": "carpool: upstream timed out"}})
                    return self._send(502, {"error": {"message": "carpool: could not reach upstream"}})
                with response:
                    usage = _ResponseUsage(response, path=path)
                    self._copy_response(response, usage)
                    status = "ok" if 200 <= response.status < 300 and not usage.error else "error"
            except (OSError, http.client.HTTPException):
                # The response may already have started. Close both connections without retrying.
                status = "interrupted"
                self.close_connection = True
            finally:
                model = usage.model if usage else ""
                if carpooler.log_path and not model and len(data) <= USAGE_LIMIT:
                    requested = (_json_object(data) or {}).get("model")
                    model = requested if isinstance(requested, str) else ""
                headers = dict(self.headers)
                if workflow is not None:
                    headers["x-carpool-workflow"] = workflow
                carpooler._log(kind, 1, usage.completion if usage else None, headers, model,
                               cost=usage.cost if usage else None, status=status, seconds=time.perf_counter() - started)

        def _copy_response(self, response, usage: _ResponseUsage):
            self.send_response_only(response.status, response.reason)
            source = response.file if isinstance(response, urllib.error.HTTPError) else response
            has_body = response.status >= 200 and response.status not in (204, 304)
            chunked = has_body and source.length is None and self.request_version == "HTTP/1.1"
            for name, value in _end_to_end_headers(response.headers):
                if name.lower() != "content-length":
                    self.send_header(name, value)
            if has_body:
                if source.length is not None:
                    self.send_header("content-length", str(source.length))
                elif chunked:
                    self.send_header("transfer-encoding", "chunked")
                else:
                    self.send_header("connection", "close")
                    self.close_connection = True
            self.end_headers()
            while chunk := response.read1(65536):
                if chunked:
                    chunk_prefix = f"{len(chunk):x}\r\n".encode("ascii")
                    self.wfile.write(chunk_prefix)
                self.wfile.write(chunk)
                if chunked:
                    self.wfile.write(b"\r\n")
                self.wfile.flush()
                usage.feed(chunk)
            if source.length:
                raise http.client.IncompleteRead(b"", source.length)
            if chunked:
                self.wfile.write(b"0\r\n\r\n")
            usage.finish()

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

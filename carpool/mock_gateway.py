"""A local OpenAI-compatible endpoint backed by the simulated model, for trying gateway integrations
without provider credentials or cost.

    carpool mock-gateway bench/suite/data/invoices/workload.json --port 4010 --log gateway-usage.jsonl

Serves POST /v1/chat/completions (and /chat/completions) for the models "mock-large" and "mock-small",
answering carpool extraction prompts from the workload's expected answers (see carpool/mockllm.py for what it
gets wrong on purpose). The system message is cached when it carries a `cache_control` block (explicit
caching, as Anthropic does), or always with `auto_cache=True` (automatic prefix caching, as OpenAI does). Responses carry OpenAI usage fields, `prompt_tokens_details.cached_tokens`, and an
`x-litellm-response-cost` header. Point LiteLLM (SDK or proxy) at it as an OpenAI-compatible `api_base`.

Every request is optionally appended to `--log` as a carpool usage line (hashes only), the way a gateway's
spend log would record it, so `carpool audit` can read it. Not for production: no auth, one process.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from .mockllm import MockLLM
from .types import CachedPrompt


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return ""


class MockGateway:
    def __init__(self, models: dict[str, MockLLM], host: str = "127.0.0.1", port: int = 0,
                 log_path: Optional[str] = None, auto_cache: bool = False):
        self.models, self.log_path, self.auto_cache = models, log_path, auto_cache
        self._lock = threading.Lock()
        self.requests = 0
        gw = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # quiet
                pass

            def _send(self, code: int, body: dict, headers: Optional[dict] = None):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.rstrip("/") in ("/health", "/v1/models", "/models"):
                    return self._send(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in gw.models]})
                self._send(404, {"error": {"message": "not found"}})

            def do_POST(self):
                if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
                    return self._send(404, {"error": {"message": "not found"}})
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
                except (ValueError, json.JSONDecodeError):
                    return self._send(400, {"error": {"message": "invalid JSON"}})
                code, out, headers = gw.handle(body, self.headers.get("x-carpool-workflow"))
                self._send(code, out, headers)

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.thread: Optional[threading.Thread] = None

    @property
    def url(self) -> str:
        h, p = self.server.server_address[:2]
        return f"http://{h}:{p}/v1"

    def handle(self, body: dict, workflow: Optional[str] = None) -> tuple[int, dict, dict]:
        name = str(body.get("model", "")).split("/")[-1]
        m = self.models.get(name)
        if m is None:
            return 404, {"error": {"message": f"unknown model {name!r}; have {sorted(self.models)}"}}, {}
        msgs = body.get("messages") or []
        system = "\n".join(_text(x.get("content")) for x in msgs if x.get("role") == "system")
        user = "\n".join(_text(x.get("content")) for x in msgs if x.get("role") != "system")
        marked = any(isinstance(x.get("content"), list) and any(isinstance(b, dict) and b.get("cache_control")
                                                               for b in x["content"])
                     for x in msgs if x.get("role") == "system")
        prompt = CachedPrompt(system, "\n" + user if not user.startswith("\n") else user) \
            if system and (marked or self.auto_cache) else (system + ("\n" if system else "") + user)
        t0 = time.time()
        c = m(prompt)
        with self._lock:
            self.requests += 1
        usage = {"prompt_tokens": c.input_tokens, "completion_tokens": c.output_tokens,
                 "total_tokens": c.input_tokens + c.output_tokens,
                 "prompt_tokens_details": {"cached_tokens": c.cached_input_tokens},
                 "cache_creation_input_tokens": c.cache_write_tokens,
                 "cost": round(c.cost_usd, 8)}  # as OpenRouter reports it; LiteLLM reads the header instead
        out = {"id": f"mock-{self.requests}", "object": "chat.completion", "created": int(t0), "model": name,
               "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": c.text}}],
               "usage": usage}
        if self.log_path:
            meta = body.get("metadata") or {}
            wf = workflow or meta.get("carpool_workflow") or body.get("user") or "(unlabelled)"
            line = {"ts": t0, "workflow": wf,
                    "model": name, "input_tokens": c.input_tokens, "cached_input_tokens": c.cached_input_tokens,
                    "cache_write_tokens": c.cache_write_tokens, "output_tokens": c.output_tokens,
                    "cost_usd": round(c.cost_usd, 8), "latency_ms": int(c.seconds * 1000), "status": "ok",
                    "prompt_hash": hashlib.sha256(f"{name}\x00{system}\x00{user}".encode()).hexdigest()[:20]}
            if system:
                line["prefix_hash"] = hashlib.sha256(system.encode()).hexdigest()[:20]
                line["prefix_tokens"] = max(1, len(system) // 4) + m.overhead
            with self._lock, open(self.log_path, "a") as f:
                f.write(json.dumps(line) + "\n")
        return 200, out, {"x-litellm-response-cost": f"{c.cost_usd:.8f}"}

    def start(self) -> "MockGateway":
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self) -> "MockGateway":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


def gateway_for_workload(workload, port: int = 0, log_path: Optional[str] = None, profile: Optional[dict] = None,
                         host: str = "127.0.0.1", auto_cache: bool = False) -> MockGateway:
    """A mock gateway serving mock-large and mock-small for a workload's records (same simulated models as
    `carpool replay --backend mock`)."""
    from .replay import mock_backends

    b = mock_backends(workload, profile)
    return MockGateway({"mock-large": b.primary(), "mock-small": b.cheap()}, host=host, port=port, log_path=log_path,
                       auto_cache=auto_cache)

"""LiteLLM integration: send carpool's requests through LiteLLM, and log LiteLLM traffic for `carpool audit`.

    from carpool.gateway import LiteLLMBackend, CarpoolUsageLogger
    import litellm

    litellm.callbacks = [CarpoolUsageLogger("usage.jsonl")]          # every LiteLLM call -> audit log
    backend = LiteLLMBackend("anthropic/claude-sonnet-5-5", workflow="invoice-extract")
    res = carpool.extract.extract(records, instructions, schema, backend)

`LiteLLMBackend` works with the LiteLLM SDK (any provider LiteLLM supports) and with a LiteLLM proxy
(`model="litellm_proxy/<name>"`, `api_base="http://localhost:4000"`). Both are optional: `pip install litellm`.
Nothing in carpool's core imports LiteLLM.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Optional

from .types import CachedPrompt, Completion


def _messages(prompt: str, cache_control: bool) -> list:
    if isinstance(prompt, CachedPrompt):
        if cache_control:  # explicit cache breakpoint (Anthropic, Bedrock, Vertex through LiteLLM)
            sys = {"role": "system", "content": [{"type": "text", "text": prompt.prefix,
                                                  "cache_control": {"type": "ephemeral"}}]}
        else:  # a separate system message: providers with automatic prefix caching reuse it
            sys = {"role": "system", "content": prompt.prefix}
        return [sys, {"role": "user", "content": prompt.suffix}]
    return [{"role": "user", "content": prompt}]


def _get(obj: Any, key: str, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def completion_from_litellm(resp: Any, model: str = "") -> Completion:
    """Map a LiteLLM ModelResponse (or its dict form) to a Completion with real usage and LiteLLM's cost."""
    choices = _get(resp, "choices") or []
    msg = _get(choices[0], "message") if choices else None
    text = _get(msg, "content") or ""
    u = _get(resp, "usage") or {}
    details = _get(u, "prompt_tokens_details") or {}
    cached = int(_get(details, "cached_tokens") or _get(u, "cache_read_input_tokens") or 0)
    write = int(_get(u, "cache_creation_input_tokens") or 0)
    hidden = _get(resp, "_hidden_params") or {}
    cost = _get(hidden, "response_cost")
    if cost is None:
        try:  # LiteLLM's own price map; absent for unknown models
            import litellm

            cost = litellm.completion_cost(completion_response=resp)
        except Exception:  # noqa: BLE001 - unknown model or no litellm: cost stays unknown (0 = not reported)
            cost = None
    return Completion(text=text, input_tokens=int(_get(u, "prompt_tokens") or 0), cached_input_tokens=cached,
                      cache_write_tokens=write, output_tokens=int(_get(u, "completion_tokens") or 0),
                      cost_usd=float(cost or 0.0), model=_get(resp, "model") or model)


class LiteLLMBackend:
    """A carpool backend that calls `litellm.completion`. `workflow` is attached as metadata
    (`carpool_workflow`), so gateway logs and `CarpoolUsageLogger` can group spend by workflow."""

    def __init__(self, model: str, *, workflow: Optional[str] = None, cache_control: bool = False,
                 completion: Optional[Callable] = None, metadata: Optional[dict] = None, **kwargs):
        if completion is None:
            import litellm  # optional dependency

            completion = litellm.completion
        self.model, self.workflow, self.cache_control = model, workflow, cache_control
        self.completion, self.metadata, self.kwargs = completion, dict(metadata or {}), kwargs

    def __call__(self, prompt: str) -> Completion:
        meta = dict(self.metadata)
        if self.workflow:
            meta["carpool_workflow"] = self.workflow
            meta.setdefault("tags", [self.workflow])
        kw = dict(self.kwargs)
        if meta:
            if self.model.startswith("litellm_proxy/"):
                # the proxy reads metadata from the request body (it becomes requester_metadata in its logs)
                body = dict(kw.get("extra_body") or {})
                body["metadata"] = {**body.get("metadata", {}), **meta}
                kw["extra_body"] = body
            else:
                kw["metadata"] = {**kw.get("metadata", {}), **meta}
        t0 = time.perf_counter()
        resp = self.completion(model=self.model, messages=_messages(prompt, self.cache_control), **kw)
        c = completion_from_litellm(resp, self.model)
        c.seconds = time.perf_counter() - t0
        return c


def make_litellm_backend(model: str) -> LiteLLMBackend:
    """For `--backend litellm:<model>`. CARPOOL_LITELLM_API_BASE / CARPOOL_LITELLM_API_KEY point it at a
    proxy or a compatible server; CARPOOL_WORKFLOW names the workflow."""
    kw: dict = {}
    if os.environ.get("CARPOOL_LITELLM_API_BASE"):
        kw["api_base"] = os.environ["CARPOOL_LITELLM_API_BASE"]
    if os.environ.get("CARPOOL_LITELLM_API_KEY"):
        kw["api_key"] = os.environ["CARPOOL_LITELLM_API_KEY"]
    return LiteLLMBackend(model, workflow=os.environ.get("CARPOOL_WORKFLOW"), **kw)


# ------------------------------------------------------------------- logging LiteLLM traffic for the audit
def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) if isinstance(b, dict) else str(b) for b in content)
    return "" if content is None else json.dumps(content, sort_keys=True)


def usage_line(payload: dict, keep_text: bool = False, call_meta: Optional[dict] = None) -> dict:
    """A carpool usage-log line from a LiteLLM StandardLoggingPayload. Without `keep_text`, prompts are
    reduced to hashes: `prompt_hash` (whole request) and `prefix_hash` + `prefix_tokens` (the system
    message), which is enough for the audit to find duplicates and repeated prefixes. `call_meta` is the
    SDK call's own `metadata=` (LiteLLM keeps it in kwargs["litellm_params"]["metadata"], not in the payload);
    on the proxy, the request's metadata arrives as `requester_metadata`."""
    meta = payload.get("metadata") or {}
    req_meta = {**(call_meta or {}), **(meta.get("requester_metadata") or {})}
    tags = [t for t in (payload.get("request_tags") or meta.get("tags") or [])
            if not str(t).startswith("User-Agent:")]  # the proxy adds client user-agent tags
    wf = (req_meta.get("carpool_workflow") or meta.get("carpool_workflow") or (tags[0] if tags else None)
          or meta.get("user_api_key_alias") or "(unlabelled)")
    msgs = payload.get("messages")
    msgs = msgs if isinstance(msgs, list) else []
    full = json.dumps([[m.get("role"), _text(m.get("content"))] for m in msgs if isinstance(m, dict)])
    system = "\n".join(_text(m.get("content")) for m in msgs if isinstance(m, dict) and m.get("role") == "system")
    start, end = payload.get("startTime"), payload.get("endTime")
    resp = payload.get("response") if isinstance(payload.get("response"), dict) else {}
    usage = resp.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    line = {
        "ts": start, "workflow": wf, "model": payload.get("model", ""),
        "input_tokens": payload.get("prompt_tokens"), "output_tokens": payload.get("completion_tokens"),
        "cached_input_tokens": int(details.get("cached_tokens") or usage.get("cache_read_input_tokens") or 0),
        "cache_write_tokens": int(usage.get("cache_creation_input_tokens") or 0),
        "cost_usd": payload.get("response_cost"),
        "latency_ms": int((end - start) * 1000) if isinstance(start, (int, float)) and isinstance(end, (int, float)) else None,
        "status": "ok" if payload.get("status") == "success" else "error",
        "trace_id": payload.get("trace_id"), "item_id": req_meta.get("carpool_item"),
        "attempt": req_meta.get("carpool_attempt", 1),
        "prompt_hash": hashlib.sha256(f"{payload.get('model', '')}\x00{full}".encode()).hexdigest()[:20],
    }
    if system:
        line["prefix_hash"] = hashlib.sha256(system.encode()).hexdigest()[:20]
        line["prefix_tokens"] = max(1, len(system) // 4)
    if keep_text:
        line["prompt"] = "\n".join(f"[{m.get('role')}]\n{_text(m.get('content'))}" for m in msgs if isinstance(m, dict))
        ch = resp.get("choices") or []
        if ch and isinstance(ch[0], dict):
            line["response"] = _text((ch[0].get("message") or {}).get("content"))
    return line


def CarpoolUsageLogger(path: str, keep_text: bool = False):  # noqa: N802 - reads like a class at call sites
    """A LiteLLM callback (`litellm.callbacks = [CarpoolUsageLogger("usage.jsonl")]`, or the proxy's
    `callbacks:` setting) that appends one carpool usage line per call. Hashes only unless `keep_text`."""
    from litellm.integrations.custom_logger import CustomLogger

    class _Logger(CustomLogger):
        def __init__(self):
            super().__init__()
            self.path = Path(path)

        def _write(self, kwargs):
            payload = kwargs.get("standard_logging_object")
            if not payload:
                return
            call_meta = (kwargs.get("litellm_params") or {}).get("metadata") or {}
            call_meta = {k: v for k, v in call_meta.items() if k.startswith("carpool_")}
            with self.path.open("a") as f:
                f.write(json.dumps(usage_line(payload, keep_text, call_meta), default=str) + "\n")

        def log_success_event(self, kwargs, response_obj, start_time, end_time):
            self._write(kwargs)

        def log_failure_event(self, kwargs, response_obj, start_time, end_time):
            self._write(kwargs)

        async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
            self._write(kwargs)

        async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
            self._write(kwargs)

    return _Logger()

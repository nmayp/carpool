"""Deploy workload plans on native generation endpoints."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from uuid import uuid4

from .anthropic_cache import CACHE_CONVERSATION, cache_conversation
from .compress import extractive, llmlingua
from .convo import Conversation, apply_levers
from .qualification import assessment, fingerprint
from .read_context import compact_tool_reads
from .replay import Plan, load_compiled_fn, parse_plan
from .rollout import bucket
from .types import CachedPrompt
from .workload import Workload, load_workload

CHAT = "/chat/completions"
MESSAGES = "/messages"
RESPONSES = "/responses"
GENERATION_PATHS = (CHAT, MESSAGES, RESPONSES)
CONVERSATION_LEVERS = {"model", "effort", "cache", "trim-system", "compress-context", "history", "tool-context"}
TEXT_LEVERS = {"trim-system", "compress-context", "history"}
ANSWER_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string", "minLength": 1}},
                 "required": ["answer"], "additionalProperties": False}
COMMON_RECORD_FIELDS = {"model", "stream", "temperature", "top_p", "max_tokens"}
RECORD_FIELDS = {
    CHAT: COMMON_RECORD_FIELDS | {"messages", "response_format", "max_completion_tokens", "seed", "stop", "n",
                                  "presence_penalty", "frequency_penalty", "reasoning_effort", "store"},
    MESSAGES: COMMON_RECORD_FIELDS | {"messages", "system", "output_config", "top_k", "stop_sequences"},
    RESPONSES: {"model", "input", "instructions", "text", "stream", "temperature", "top_p", "max_output_tokens",
                "reasoning", "store"},
}


@dataclass
class ProxyPolicy:
    name: str
    model: str
    plan: str
    kind: str = "conversation"
    rollout_pct: float = 100.0
    enabled: bool = True
    models: dict[str, str] = field(default_factory=dict)
    cache_key: Optional[str] = None
    context_tags: Optional[tuple[str, str]] = None
    records: Optional[Plan] = None
    workload: Optional[Workload] = None
    compiled: Optional[Callable] = None
    compressor: Optional[Callable] = None
    threshold: Optional[int] = None
    queue_size: int = 1


class ProxyPolicies:
    def __init__(self, path):
        path = Path(path)
        config = json.loads(path.read_text(encoding="utf-8"))
        self.default = config.get("default_workflow")
        self.trial = config.get("trial", False)
        if type(self.trial) is not bool:
            raise ValueError("trial must be a boolean")
        self.policies = {name: _load_policy(name, values, path.parent, trial=self.trial)
                         for name, values in config["policies"].items()}
        if self.default is not None and self.default not in self.policies:
            raise ValueError("default_workflow must name a configured policy")
        self.verified = {}
        self.status = {}
        for name, policy in self.policies.items():
            values = config["policies"][name]
            filename = values.get("evidence")
            reasons = ["trial enabled"] if self.trial else ["no qualifying live evidence"]
            if not self.trial and filename:
                try:
                    result = json.loads((path.parent / filename).read_text(encoding="utf-8"))
                    expected = fingerprint(name, policy.model, policy.plan, result["path"], result["upstream"])
                    standalone_file = policy.plan.partition(":")[0] == "tool-context" and "+" not in policy.plan
                    same_plan = (result.get("path") == MESSAGES and policy.kind == "conversation"
                                 and (standalone_file or policy.plan == CACHE_CONVERSATION))
                    expected_thinking = "adaptive" if policy.plan == CACHE_CONVERSATION else "disabled"
                    if (not same_plan or result.get("fingerprint") != expected
                            or result.get("thinking", "disabled") != expected_thinking):
                        reasons = ["evidence does not match the deployed policy"]
                    else:
                        passed, reasons, _ = assessment(result)
                        if passed:
                            self.verified[name] = (result["path"], result["upstream"].rstrip("/"))
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    reasons = ["evidence could not be verified"]
            self.status[name] = reasons or ["live evidence qualified"]

    def select(self, path: str, data: bytes, body: dict, headers: dict, upstream: Optional[str] = None) -> Optional[ProxyPolicy]:
        if path not in GENERATION_PATHS:
            return None
        policy = self.policies.get(headers.get("x-carpool-workflow", self.default))
        if policy is None or not policy.enabled or body.get("model") != policy.model:
            return None
        if not self.trial and self.verified.get(policy.name) != (path, (upstream or "").rstrip("/")):
            return None
        if not self.trial:
            output = body.get("output_config")
            thinking_type = "adaptive" if policy.plan == CACHE_CONVERSATION else "disabled"
            thinking = body.get("thinking")
            if (not isinstance(output, dict) or output.get("effort") != "medium"
                    or not isinstance(thinking, dict) or thinking.get("type") != thinking_type):
                return None
        key = headers.get("x-carpool-item-id") or hashlib.sha256(data).hexdigest()
        return policy if bucket(policy.name, key) < policy.rollout_pct else None


def _load_policy(name, values, directory, *, trial=True) -> ProxyPolicy:
    p = ProxyPolicy(name, values["model"], values["plan"], kind=values.get("kind", "conversation"),
                    rollout_pct=values.get("rollout_pct", 100), enabled=values.get("enabled", True),
                    models=values.get("models", {}), cache_key=values.get("cache_key"))
    if not isinstance(p.model, str) or not p.model or type(p.enabled) is not bool or not 0 <= p.rollout_pct <= 100:
        raise ValueError(f"{name}: expected a model and rollout_pct between 0 and 100")
    if not isinstance(p.models, dict) or not all(isinstance(m, str) and m for m in p.models.values()):
        raise ValueError(f"{name}: models must map aliases to upstream model names")
    if p.kind == "conversation":
        if p.plan == CACHE_CONVERSATION:
            return p
        parts = []
        for component in p.plan.split("+"):
            lever, _, arg = component.partition(":")
            if lever not in CONVERSATION_LEVERS and component != "baseline":
                raise ValueError(f"{name}: unsupported native conversation lever {lever!r}")
            if lever == "model" and (arg or "cheap") not in p.models:
                raise ValueError(f"{name}: model lever needs its target in models")
            if lever == "trim-system" and arg.startswith("file="):
                component = f"trim-system:file={directory / arg[5:]}"
            parts.append(component)
        p.plan = "+".join(parts)
        if "compress-context" in {part.partition(":")[0] for part in parts}:
            tags = values.get("context_tags")
            if not isinstance(tags, list) or len(tags) != 2 or not all(isinstance(t, str) and t for t in tags) or tags[0] == tags[1]:
                raise ValueError(f"{name}: compress-context needs opening and closing context_tags")
            p.context_tags = tuple(tags)
        # Validate arguments through the same command implementation used during replay.
        base, _ = _split_tool_policy(p.plan)
        apply_levers(base, Conversation("", [{"role": "user", "content": ""}], context=[""]))
        return p

    if p.kind != "records":
        raise ValueError(f"{name}: kind must be conversation or records")
    if not trial:
        return p  # No native record plan qualifies under the current developer-workflow report.
    p.records = parse_plan(p.plan)
    if p.records.batch:
        raise ValueError(f"{name}: provider Batch APIs use `carpool rollout run` with a batch backend")
    if p.records.base in ("plain", "direct-unchecked"):
        raise ValueError(f"{name}: serve requires a checked record plan")
    if p.records.k == "auto":
        p.records.k = values.get("calibrated_k")
        if type(p.records.k) is not int or p.records.k < 1:
            raise ValueError(f"{name}: set calibrated_k to the measured group size")
    p.workload = load_workload(directory / values["workload"])
    if p.workload.group_key is not None:
        raise ValueError(f"{name}: serve needs a workload whose only grouping key is its wire contract")
    if p.records.routed and "cheap" not in p.models:
        raise ValueError(f"{name}: routing needs a cheap model")
    p.threshold = values.get("threshold")
    if p.records.routed == "threshold" and (type(p.threshold) is not int or p.threshold < 1):
        raise ValueError(f"{name}: use the threshold from the replay report")
    for lever, arg in p.records.levers:
        if lever == "backend" and arg not in p.models:
            raise ValueError(f"{name}: backend:{arg} needs its target in models")
    if p.records.compiled:
        p.compiled = load_compiled_fn(directory / values["compiled"], memoize=False)
    if p.records.compress:
        ratio = values.get("compress_ratio", 0.5)
        compressor = values.get("compressor", "extractive")
        if compressor not in ("extractive", "llmlingua"):
            raise ValueError(f"{name}: invalid compressor")
        p.compressor = (extractive if compressor == "extractive" else llmlingua)(ratio)
    p.queue_size = values.get("queue_size", p.records.size if not p.records.dedup or p.records.size > 1 else 8)
    if type(p.queue_size) is not int or p.queue_size < 1 or p.records.size < 1:
        raise ValueError(f"{name}: queue and grouping sizes must be positive integers")
    return p


def _plain(value, types=("text", "input_text", "output_text")) -> Optional[str]:
    if isinstance(value, str):
        return value
    if (isinstance(value, list) and value and all(isinstance(b, dict) and set(b) == {"type", "text"}
                                                and b["type"] in types and isinstance(b["text"], str) for b in value)):
        return "\n".join(b["text"] for b in value)
    return None


def _plain_turns(path, body):
    """Return system text, plain turns, and their original wire messages."""
    if path == RESPONSES:
        system, turns = body.get("instructions", ""), body.get("input")
        if isinstance(turns, str):
            turns = [{"role": "user", "content": turns}]
    else:
        system, turns = body.get("system", "") if path == MESSAGES else "", body.get("messages")
    if not isinstance(turns, list) or not turns:
        return None
    original, leading, messages = [], [], []
    for turn in turns:
        if (not isinstance(turn, dict) or turn.keys() - {"type", "role", "content"}
                or turn.get("type", "message") != "message"):
            return None
        role, text = turn.get("role"), _plain(turn.get("content"))
        if text is None:
            return None
        if path == CHAT and role in ("system", "developer") and not messages:
            leading.append(turn)
        elif role in ("user", "assistant"):
            messages.append({"role": role, "content": text, "index": len(original)})
            original.append(turn)
        else:
            return None
    if not messages or messages[-1]["role"] != "user":
        return None
    system = _plain(system) if not leading else "\n".join(_plain(m["content"]) for m in leading)
    if system is None:
        return None
    return system, messages, original, leading


def _has_state(body):
    return bool(body.get("previous_response_id") or body.get("conversation") or body.get("container"))


def _wire_exchanges(path, body):
    """Split tool-capable native history at user turns, keeping each tool chain together."""
    turns = body.get("input" if path == RESPONSES else "messages")
    if not isinstance(turns, list) or not all(isinstance(turn, dict) for turn in turns):
        return None
    leading, exchanges = [], []
    for turn in turns:
        role = turn.get("role")
        content = turn.get("content")
        result = path == MESSAGES and isinstance(content, list) and any(
            isinstance(block, dict) and block.get("type") == "tool_result" for block in content)
        if role == "user" and not result:
            exchanges.append([])
        if exchanges:
            exchanges[-1].append(turn)
        elif role in ("system", "developer"):
            leading.append(turn)
        else:
            return None
    return (leading, exchanges) if exchanges else None


def _tool_links_closed(path, turns):
    seen = set()
    for turn in turns:
        if path == RESPONSES:
            kind = turn.get("type")
            if kind == "function_call":
                seen.add(turn.get("call_id"))
            elif kind == "function_call_output" and turn.get("call_id") not in seen:
                return False
            elif kind not in (None, "message", "reasoning", "function_call_output"):
                return False
        elif path == CHAT:
            seen.update(call.get("id") for call in turn.get("tool_calls") or [] if isinstance(call, dict))
            if turn.get("role") == "function" or turn.get("role") == "tool" and turn.get("tool_call_id") not in seen:
                return False
        elif isinstance(turn.get("content"), list):
            for block in turn["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    seen.add(block.get("id"))
                elif isinstance(block, dict) and block.get("type") == "tool_result" and block.get("tool_use_id") not in seen:
                    return False
                elif isinstance(block, dict) and (block.get("type") == "server_tool_use"
                                                 or str(block.get("type")).endswith("_tool_result")):
                    return False
    return True


def _split_tool_policy(plan):
    parts = []
    ratio = None
    for part in plan.split("+"):
        name, _, arg = part.partition(":")
        if name != "tool-context":
            parts.append(part)
            continue
        if ratio is not None:
            raise ValueError("a conversation plan can contain one tool-context lever")
        ratio = float(arg or 0.65)
        if not 0 < ratio < 1:
            raise ValueError("tool-context ratio must be between 0 and 1")
    return "+".join(parts) or "baseline", ratio


def transform_conversation(path, body, policy):
    """Apply an enabled conversation plan while retaining native wire format."""
    if policy.plan == "baseline" or _has_state(body):
        return body, False
    if policy.plan == CACHE_CONVERSATION:
        return (cache_conversation(body) if path == MESSAGES else body), False
    plan, tool_ratio = _split_tool_policy(policy.plan)
    names = {part.partition(":")[0] for part in plan.split("+")}
    system, messages, context = "", [{"role": "user", "content": ""}], []
    view, tagged, exchanges = None, None, None
    if names & TEXT_LEVERS:
        view = _plain_turns(path, body)
        if view is None:
            if names & TEXT_LEVERS != {"history"} or (exchanges := _wire_exchanges(path, body)) is None:
                return body, False
            # The replay history lever counts user/assistant exchanges. Keep the underlying wire items intact.
            messages = [{"role": role, "content": "", "index": i} for i in range(len(exchanges[1]))
                        for role in ("user", "assistant")][:-1]
        else:
            system, messages, _, leading = view
            if "trim-system" in names and len(leading) > 1:
                return body, False
        if "compress-context" in names:
            start, end = policy.context_tags
            before, opened, rest = messages[-1]["content"].partition(start)
            inside, closed, after = rest.partition(end)
            if not opened or not closed or start in rest or end in after:
                return body, False
            tagged = before, start, end, after
            context = [inside]
            messages[-1]["content"] = before + after
    ctx = apply_levers(plan, Conversation("", messages, system, context))
    out = dict(body)
    if ctx.backend != "primary":
        out["model"] = policy.models[ctx.backend]
    if ctx.effort is not None:
        if path == CHAT:
            out["reasoning_effort"] = ctx.effort
        else:
            field = "reasoning" if path == RESPONSES else "output_config"
            if body.get(field) is not None and not isinstance(body[field], dict):
                return body, False
            out[field] = {**(body.get(field) or {}), "effort": ctx.effort}
    if view:
        _, _, original, leading = view
        turns = [original[m["index"]] for m in ctx.conv.messages]
        if tagged and ctx.conv.context != context:
            before, start, end, after = tagged
            turns[-1] = {**turns[-1], "content": before + start + ctx.conv.context[0] + end + after}
        if ctx.conv.system != system:
            if path == CHAT:
                leading = [{**leading[0], "content": ctx.conv.system}] if leading else [
                    {"role": "system", "content": ctx.conv.system}]
            else:
                out["system" if path == MESSAGES else "instructions"] = ctx.conv.system
        if "history" in names or tagged and ctx.conv.context != context or path == CHAT and ctx.conv.system != system:
            field = "input" if path == RESPONSES else "messages"
            out[field] = turns[0]["content"] if path == RESPONSES and isinstance(body["input"], str) else leading + turns
    if exchanges:
        leading, raw = exchanges
        keep = dict.fromkeys(m["index"] for m in ctx.conv.messages)
        turns = leading + [turn for i in keep for turn in raw[i]]
        if not _tool_links_closed(path, turns):
            return body, False
        out["input" if path == RESPONSES else "messages"] = turns
    if ctx.cache and path != MESSAGES and policy.cache_key:
        out.setdefault("prompt_cache_key", policy.cache_key)
    if tool_ratio is not None:
        out = compact_tool_reads(path, out, tool_ratio)
    return out, ctx.cache and path == MESSAGES


def record_input(path, body, policy):
    """Match one independent, checked record request to the deployed workload."""
    if body.get("stream") or body.keys() - RECORD_FIELDS[path] or _has_state(body) or body.get("n", 1) != 1:
        return None
    if body.get("store") or path == RESPONSES and body.get("store") is not False:
        return None
    plain = _plain_turns(path, body)
    if plain is None or len(plain[1]) != 1 or plain[0] != policy.workload.instructions:
        return None
    field = {CHAT: "response_format", MESSAGES: "output_config", RESPONSES: "text"}[path]
    outer = body.get(field) or {}
    if not isinstance(outer, dict):
        return None
    fmt = (outer.get("json_schema") if outer.get("type") == "json_schema" else outer) if path == CHAT else outer.get("format")
    fmt = fmt or {}
    if not isinstance(fmt, dict):
        return None
    schema = fmt.get("schema")
    schema_type = outer.get("type") if path == CHAT else fmt.get("type")
    if schema_type == "json_schema" and schema is not None and schema == policy.workload.schema:
        return plain[1][0]["content"], False
    if schema is None and fmt.get("type") in (None, "text") and policy.workload.schema == ANSWER_SCHEMA:
        return plain[1][0]["content"], True
    return None


def record_request(path, body, prompt, model):
    """Use the caller's generation settings for the plan's text model calls."""
    wire = {k: v for k, v in body.items()
            if k not in {"messages", "input", "system", "instructions", "response_format", "stream", "text"}}
    wire["model"] = model
    system, text = (prompt.prefix, prompt.suffix) if isinstance(prompt, CachedPrompt) else ("", prompt)
    if path == RESPONSES:
        wire["input"] = text
        if system:
            wire["instructions"] = system
        options = dict(body.get("text") or {})
        options.pop("format", None)
        if options:
            wire["text"] = options
    elif path == MESSAGES:
        wire["messages"] = [{"role": "user", "content": text}]
        if system:
            wire["system"] = system
        options = dict(wire.pop("output_config", {}) or {})
        options.pop("format", None)
        if options:
            wire["output_config"] = options
    else:
        wire["messages"] = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": text}]
    return wire


def record_text(path, body):
    if path == RESPONSES:
        if body.get("status") != "completed":
            return None
        parts = [block for message in body.get("output", []) if message.get("type") == "message"
                 for block in message.get("content", [])]
        return _output_text(parts, "output_text")
    if path == MESSAGES:
        if body.get("stop_reason") in ("max_tokens", "refusal", "tool_use"):
            return None
        return _output_text(body.get("content"), "text")
    choice = (body.get("choices") or [{}])[0]
    if choice.get("finish_reason") not in (None, "stop"):
        return None
    return _plain((choice.get("message") or {}).get("content"))


def _output_text(parts, kind):
    text = [part["text"] for part in (parts or []) if part.get("type") == kind and isinstance(part.get("text"), str)]
    return "".join(text) if text else None


def native_record_response(path, model, text, inp, out):
    rid = uuid4().hex
    if path == MESSAGES:
        return {"id": "msg_" + rid, "type": "message", "role": "assistant", "model": model,
                "content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": inp, "output_tokens": out}}
    if path == RESPONSES:
        return {"id": "resp_" + rid, "object": "response", "status": "completed", "created_at": int(time.time()),
                "model": model, "output": [{"id": "msg_" + rid, "type": "message", "role": "assistant",
                                           "status": "completed", "content": [{"type": "output_text", "text": text,
                                                                               "annotations": []}]}],
                "usage": {"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out,
                          "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}}
    return {"id": "chatcmpl-carpool-" + rid, "object": "chat.completion", "created": int(time.time()), "model": model,
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": inp, "completion_tokens": out, "total_tokens": inp + out}}

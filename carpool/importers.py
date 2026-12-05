"""Read the traces teams already have, so `carpool audit` works on day one.

Each importer turns one exported record into a carpool usage line (the flat format in docs/guides/AUDIT.md).
`carpool audit` detects these formats by itself; `carpool import` writes them out as carpool usage JSONL.

Formats and the fields used (checked against each project's published schema, November 2026):

* OpenTelemetry GenAI spans, OTLP/JSON (`resourceSpans[].scopeSpans[].spans[]`, attributes as
  `{key, value: {stringValue|intValue|doubleValue|boolValue}}`): `gen_ai.request.model` /
  `gen_ai.response.model`, `gen_ai.usage.input_tokens` (includes cached), `gen_ai.usage.output_tokens`,
  `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_write.input_tokens`, `gen_ai.operation.name`,
  `gen_ai.provider.name`, `error.type`, opt-in `gen_ai.system_instructions` / `gen_ai.input.messages` /
  `gen_ai.output.messages`; `startTimeUnixNano` / `endTimeUnixNano`; status code 2 = error. Workflow: span
  attribute `carpool.workflow`, else resource `service.name`, else the span name. OTel has no cost field.
* Langfuse observations (`GET /api/public/v2/observations` → `{data: [...], meta}`, or a list): `model`,
  `usageDetails` (exclusive buckets: `input` excludes `cache_read_input_tokens` / `input_cached_tokens`),
  `costDetails` and `totalCost` (USD), `startTime`, `endTime`, `latency` (seconds), `level` (ERROR),
  `traceId`, `name`, `traceName`, `metadata`, `input`, `output`. Only `generation` / `embedding` observations.
* Helicone requests (`POST /v1/request/query-clickhouse` → `{data: [...]}`): `model` / `response_model`,
  `prompt_tokens`, `completion_tokens`, `prompt_cache_read_tokens`, `prompt_cache_write_tokens`, `cost`
  (Helicone does not state the unit; read as USD), `delay_ms`, `request_created_at`, `response_status`,
  `properties` (custom properties; `carpool-workflow`, `workflow` or `Helicone-Property-*`), `request_body`,
  `response_body`.
* LangSmith runs (list or JSONL of run objects): `run_type` `llm` only, `prompt_tokens`,
  `completion_tokens`, `total_cost`, `start_time`, `end_time`, `status` / `error`, `trace_id`, `name`,
  `tags`, `inputs` / `outputs`. LangSmith documents no model field; carpool reads
  `extra.metadata.ls_model_name` or `extra.invocation_params.model` when present (best effort), and no cache
  fields.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Iterable, Optional


def _ts(v: Any) -> Optional[float]:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        s = str(v).replace("Z", "+00:00")
        if " " in s and "T" not in s:
            s = s.replace(" ", "T", 1)
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def _msgs_text(v: Any) -> Optional[str]:
    """Prompt text from a messages list or an object holding one (for duplicate and prefix detection)."""
    from .audit import messages_text

    if isinstance(v, str):
        try:
            v = json.loads(v)
        except json.JSONDecodeError:
            return v
    if isinstance(v, dict):
        v = v.get("messages", v.get("input", v.get("prompt", v)))
        if isinstance(v, list) and v and isinstance(v[0], list):  # LangChain nests messages per prompt
            v = v[0]
    if isinstance(v, list):
        norm = []
        for m in v:
            if isinstance(m, dict):
                role = m.get("role") or m.get("type") or (m.get("kwargs") or {}).get("type") or "?"
                content = m.get("content", m.get("parts", (m.get("kwargs") or {}).get("content")))
                if isinstance(content, list):
                    content = "\n".join(str(p.get("content", p.get("text", ""))) if isinstance(p, dict) else str(p)
                                        for p in content)
                norm.append({"role": role, "content": content})
        return messages_text(None, norm) if norm else None
    return None if v is None else json.dumps(v, sort_keys=True)


def _out_text(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        ch = v.get("choices")
        if isinstance(ch, list) and ch and isinstance(ch[0], dict):
            return str((ch[0].get("message") or {}).get("content") or ch[0].get("text") or "")
        for k in ("content", "output", "text", "completion"):
            if isinstance(v.get(k), str):
                return v[k]
    return json.dumps(v, sort_keys=True)


# ------------------------------------------------------------------- OpenTelemetry
def _any(v: dict) -> Any:
    if not isinstance(v, dict):
        return v
    for k in ("stringValue", "boolValue", "doubleValue"):
        if k in v:
            return v[k]
    if "intValue" in v:
        return int(v["intValue"])  # int64 is a decimal string in OTLP/JSON
    if "arrayValue" in v:
        return [_any(x) for x in (v["arrayValue"].get("values") or [])]
    if "kvlistValue" in v:
        return {kv["key"]: _any(kv.get("value")) for kv in (v["kvlistValue"].get("values") or [])}
    return None


def _attrs(lst: Any) -> dict:
    return {kv.get("key"): _any(kv.get("value", {})) for kv in (lst or []) if isinstance(kv, dict)}


def from_otlp(doc: dict) -> list[dict]:
    """GenAI spans from an OTLP/JSON traces export. Spans without gen_ai usage or model are skipped."""
    out = []
    for rs in doc.get("resourceSpans") or []:
        res = _attrs((rs.get("resource") or {}).get("attributes"))
        for ss in rs.get("scopeSpans") or []:
            for sp in ss.get("spans") or []:
                a = _attrs(sp.get("attributes"))
                model = a.get("gen_ai.response.model") or a.get("gen_ai.request.model")
                if not model and "gen_ai.usage.input_tokens" not in a:
                    continue
                s_ns, e_ns = int(sp.get("startTimeUnixNano") or 0), int(sp.get("endTimeUnixNano") or 0)
                start = s_ns / 1e9 or None
                err = (sp.get("status") or {}).get("code") == 2 or bool(a.get("error.type"))
                system = a.get("gen_ai.system_instructions")
                inp = a.get("gen_ai.input.messages")
                prompt = None
                if inp is not None or system is not None:
                    sys_txt = _msgs_text(system) if not isinstance(system, str) else system
                    prompt = "\n".join(t for t in (("[system]\n" + sys_txt) if sys_txt else None, _msgs_text(inp)) if t)
                line = {"ts": start, "workflow": a.get("carpool.workflow") or res.get("service.name") or sp.get("name"),
                        "model": model or "", "input_tokens": a.get("gen_ai.usage.input_tokens"),
                        "output_tokens": a.get("gen_ai.usage.output_tokens"),
                        "cached_input_tokens": a.get("gen_ai.usage.cache_read.input_tokens") or 0,
                        "cache_write_tokens": a.get("gen_ai.usage.cache_write.input_tokens") or 0,
                        "latency_ms": round((e_ns - s_ns) / 1e6) if s_ns and e_ns else None,
                        "status": "error" if err else "ok", "trace_id": sp.get("traceId"),
                        "item_id": a.get("carpool.item"), "source_format": "otlp"}
                if prompt:
                    line["prompt"] = prompt
                if a.get("gen_ai.output.messages") is not None:
                    line["response"] = _msgs_text(a.get("gen_ai.output.messages"))
                out.append(line)
    return out


# ------------------------------------------------------------------- Langfuse
def from_langfuse(rows: Iterable[dict]) -> list[dict]:
    out = []
    for o in rows:
        if str(o.get("type", "GENERATION")).upper() not in ("GENERATION", "EMBEDDING"):
            continue
        u = o.get("usageDetails") or {}
        cached = int(u.get("cache_read_input_tokens") or u.get("input_cached_tokens") or 0)
        write = int(u.get("cache_creation_input_tokens") or u.get("input_cache_creation") or 0)
        base_in = u.get("input")
        inp = None if base_in is None else int(base_in) + cached + write  # Langfuse buckets are exclusive
        cost = o.get("totalCost")
        if cost is None and o.get("costDetails"):
            cd = o["costDetails"]
            cost = cd.get("total", sum(v for k, v in cd.items() if k != "total" and isinstance(v, (int, float))))
        meta = o.get("metadata") or {}
        meta = meta if isinstance(meta, dict) else {}
        start, end = _ts(o.get("startTime")), _ts(o.get("endTime"))
        lat = o.get("latency")
        line = {"ts": start, "workflow": meta.get("carpool_workflow") or o.get("traceName") or o.get("name"),
                "model": o.get("model") or "", "input_tokens": inp, "output_tokens": u.get("output"),
                "cached_input_tokens": cached, "cache_write_tokens": write, "cost_usd": cost,
                "latency_ms": int(lat * 1000) if isinstance(lat, (int, float)) else (
                    int((end - start) * 1000) if start and end else None),
                "status": "error" if o.get("level") == "ERROR" else "ok", "trace_id": o.get("traceId"),
                "item_id": meta.get("carpool_item"), "source_format": "langfuse"}
        p = _msgs_text(o.get("input"))
        if p:
            line["prompt"] = p
        r = _out_text(o.get("output"))
        if r:
            line["response"] = r
        out.append(line)
    return out


# ------------------------------------------------------------------- Helicone
def from_helicone(rows: Iterable[dict]) -> list[dict]:
    out = []
    for r in rows:
        props = {**(r.get("request_properties") or {}), **(r.get("properties") or {})}
        wf = (props.get("carpool-workflow") or props.get("workflow") or props.get("Helicone-Property-Workflow")
              or props.get("app") or props.get("appname"))
        status = r.get("response_status")
        line = {"ts": _ts(r.get("request_created_at")), "workflow": wf or "(unlabelled)",
                "model": r.get("response_model") or r.get("model") or r.get("request_model") or "",
                "input_tokens": r.get("prompt_tokens"), "output_tokens": r.get("completion_tokens"),
                "cached_input_tokens": int(r.get("prompt_cache_read_tokens") or 0),
                "cache_write_tokens": int(r.get("prompt_cache_write_tokens") or 0),
                "cost_usd": r.get("costUSD", r.get("cost")), "latency_ms": r.get("delay_ms"),
                "status": "ok" if status in (None, 200) else "error", "item_id": props.get("carpool-item"),
                "source_format": "helicone"}
        body = r.get("request_body")
        p = _msgs_text(body) if body is not None else _msgs_text((r.get("llmSchema") or {}).get("request"))
        if p:
            line["prompt"] = p
        resp = _out_text(r.get("response_body"))
        if resp:
            line["response"] = resp
        out.append(line)
    return out


# ------------------------------------------------------------------- LangSmith
def from_langsmith(rows: Iterable[dict]) -> list[dict]:
    out = []
    for r in rows:
        if r.get("run_type", "llm") != "llm":
            continue
        extra = r.get("extra") or {}
        meta = extra.get("metadata") or {}
        model = meta.get("ls_model_name") or (extra.get("invocation_params") or {}).get("model") or \
            (extra.get("invocation_params") or {}).get("model_name") or ""
        start, end = _ts(r.get("start_time")), _ts(r.get("end_time"))
        err = r.get("status") == "error" or bool(r.get("error"))
        line = {"ts": start, "workflow": meta.get("carpool_workflow") or (r.get("tags") or [None])[0] or r.get("name"),
                "model": model, "input_tokens": r.get("prompt_tokens"), "output_tokens": r.get("completion_tokens"),
                "cost_usd": r.get("total_cost"), "latency_ms": int((end - start) * 1000) if start and end else None,
                "status": "error" if err else "ok", "trace_id": r.get("trace_id"), "item_id": meta.get("carpool_item"),
                "source_format": "langsmith"}
        p = _msgs_text(r.get("inputs"))
        if p:
            line["prompt"] = p
        o = r.get("outputs")
        if isinstance(o, dict) and o.get("generations"):
            g = o["generations"]
            g = g[0] if isinstance(g, list) and g and isinstance(g[0], list) else g
            o = (g[0] or {}).get("text") if isinstance(g, list) and g and isinstance(g[0], dict) else o
        resp = _out_text(o)
        if resp:
            line["response"] = resp
        out.append(line)
    return out


# ------------------------------------------------------------------- detection
def detect(doc: Any) -> Optional[str]:
    """The format of a whole document (a JSON file) or of one row, or None."""
    if isinstance(doc, dict):
        if "resourceSpans" in doc:
            return "otlp"
        if isinstance(doc.get("data"), list) and doc["data"]:
            return detect(doc["data"][0])
        if "usageDetails" in doc or ("traceId" in doc and "startTime" in doc and "type" in doc):
            return "langfuse"
        if "request_created_at" in doc or "delay_ms" in doc or "prompt_cache_read_tokens" in doc:
            return "helicone"
        if "run_type" in doc and ("prompt_tokens" in doc or "inputs" in doc):
            return "langsmith"
    if isinstance(doc, list) and doc:
        return detect(doc[0])
    return None


PARSERS = {"langfuse": from_langfuse, "helicone": from_helicone, "langsmith": from_langsmith}


def convert(doc: Any) -> Optional[list[dict]]:
    """Carpool usage lines from a document in a known export format, or None if the format is not known."""
    fmt = detect(doc)
    if fmt is None:
        return None
    if fmt == "otlp":
        return from_otlp(doc)
    rows = doc["data"] if isinstance(doc, dict) and isinstance(doc.get("data"), list) else (
        doc if isinstance(doc, list) else [doc])
    return PARSERS[fmt](rows)

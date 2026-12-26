"""carpool audit: find where LLM spend goes and which savings are worth testing. Read-only, offline.

    carpool audit usage.jsonl [more.jsonl ...] [--prices prices.json] [--json audit.json]

Reads usage logs or traces, groups spend by workflow, flags patterns that waste money (exact duplicates,
repeated prefixes that are not cached, costly retries, one call per item), ranks candidate savings and says
what each estimate rests on. Costs the logs do not report and no price file covers are shown as unknown,
never guessed. Reports hold no prompts, responses or secrets unless you ask for snippets, and snippets are
redacted.

Input formats (detected per line; see docs/guides/AUDIT.md for every field):

* carpool usage log: {"workflow", "model", "input_tokens", "output_tokens", "cached_input_tokens",
  "cache_write_tokens", "cost_usd", "latency_ms" | "seconds", "status", "attempt", "retry_of", "trace_id",
  "item_id", "ts", "prompt" | "prompt_hash" (+ "prefix_hash", "prefix_tokens"), "response"}
* OpenAI-style: {"request": {"model", "messages", "metadata"}, "response": {"usage": {...}}, ...}
* Anthropic-style: {"request": {"model", "system", "messages"}, "response": {"usage": {...}}}
* LiteLLM StandardLoggingPayload (what a LiteLLM callback or the proxy's spend logs give you)
* OpenTelemetry GenAI spans (OTLP/JSON), Langfuse observations, Helicone requests, LangSmith runs
  (carpool/importers.py)
"""
from __future__ import annotations

from .jsonl import lines as _jsonl_lines

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .pricing import PriceTable
from .types import Completion

# ------------------------------------------------------------------- redaction
_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),                     # OpenAI / Anthropic style keys
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),              # AWS access keys
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),             # GitHub tokens
    re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}\b"),           # Slack tokens
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{12,}"),        # bearer tokens
    re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*\S+"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}\b"),  # JWTs
    re.compile(r"\b[A-Za-z0-9+/_\-]{40,}={0,2}\b"),            # long opaque strings
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),                   # email addresses
]


def redact(text: str) -> str:
    for p in _SECRET_PATTERNS:
        text = p.sub("[redacted]", text)
    return text


# ------------------------------------------------------------------- normalised calls
@dataclass
class Call:
    workflow: str
    model: str = ""
    input_tokens: Optional[int] = None
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: Optional[int] = None
    cost_usd: Optional[float] = None
    cost_basis: str = "unknown"  # "reported" | "price table" | "unknown"
    latency_s: Optional[float] = None
    ok: Optional[bool] = None
    attempt: int = 1
    retry: bool = False
    trace_id: Optional[str] = None
    item_id: Optional[str] = None
    ts: Optional[float] = None
    prompt_hash: Optional[str] = None
    prefix_hash: Optional[str] = None
    prefix_tokens: Optional[int] = None
    batch: bool = False
    source: str = ""
    # held in memory only, never written to a report
    _prompt: Optional[str] = field(default=None, repr=False)
    _response: Optional[str] = field(default=None, repr=False)


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def _ts(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v) / (1000.0 if v > 1e11 else 1.0)
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict):
                parts.append(str(b.get("text", b.get("content", ""))) if b.get("type", "text") == "text"
                             else json.dumps(b, sort_keys=True))
            else:
                parts.append(str(b))
        return "\n".join(parts)
    return "" if content is None else json.dumps(content, sort_keys=True)


def messages_text(system: Any, messages: Any) -> str:
    """One canonical string for a chat request, so prefixes and duplicates can be compared."""
    out = []
    if system:
        out.append("[system]\n" + _content_text(system))
    for m in messages or []:
        if isinstance(m, dict):
            out.append(f"[{m.get('role', '?')}]\n" + _content_text(m.get("content")))
    return "\n".join(out)


def _first(d: dict, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def _status_ok(v: Any) -> Optional[bool]:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = str(v).lower()
    if s in ("ok", "success", "succeeded", "200", "completed", "end_turn", "stop"):
        return True
    if s in ("error", "failed", "failure", "timeout", "rate_limited", "refusal") or s.startswith(("4", "5")):
        return False
    return None


def parse_line(d: dict, default_workflow: str = "(unlabelled)") -> Call:
    """Normalise one log line, whatever its format."""
    meta = d.get("metadata") or {}
    req, resp = d.get("request") or {}, d.get("response") or {}
    rmeta = req.get("metadata") or {} if isinstance(req, dict) else {}

    # LiteLLM StandardLoggingPayload
    if "response_cost" in d or ("prompt_tokens" in d and "call_type" in d):
        tags = (meta.get("tags") or d.get("request_tags") or [])
        wf = _first(meta, "carpool_workflow", "workflow") or _first(meta.get("requester_metadata") or {},
                                                                     "carpool_workflow", "workflow")
        wf = wf or (tags[0] if tags else None) or _first(meta, "user_api_key_alias") or default_workflow
        start, end = _ts(d.get("startTime")), _ts(d.get("endTime"))
        usage = (d.get("response") or {}).get("usage") if isinstance(d.get("response"), dict) else None
        details = (usage or {}).get("prompt_tokens_details") or {}
        msgs = d.get("messages")
        prompt = messages_text(None, msgs) if isinstance(msgs, list) else (msgs if isinstance(msgs, str) else None)
        c = Call(workflow=str(wf), model=str(d.get("model", "")), input_tokens=d.get("prompt_tokens"),
                 output_tokens=d.get("completion_tokens"),
                 cached_input_tokens=int(details.get("cached_tokens") or (usage or {}).get("cache_read_input_tokens") or 0),
                 cache_write_tokens=int((usage or {}).get("cache_creation_input_tokens") or 0),
                 latency_s=(end - start) if start and end else None, ok=_status_ok(d.get("status")),
                 trace_id=d.get("trace_id"), ts=start, source="litellm", _prompt=prompt,
                 item_id=_first(meta, "carpool_item", "item_id"))
        if d.get("response_cost") is not None:
            c.cost_usd, c.cost_basis = float(d["response_cost"]), "reported"
        c.attempt = int(_first(meta, "carpool_attempt", "attempt", default=1))
        c.retry = c.attempt > 1
        return c

    # OpenAI / Anthropic request-response pairs
    if isinstance(req, dict) and req and isinstance(resp, dict):
        u = resp.get("usage") or {}
        wf = (_first(d, "workflow") or _first(rmeta, "workflow", "carpool_workflow")
              or _first(meta, "workflow") or default_workflow)
        prompt = messages_text(req.get("system"), req.get("messages")) if "messages" in req else req.get("prompt")
        if "prompt_tokens" in u:  # OpenAI
            inp, out = u.get("prompt_tokens"), u.get("completion_tokens")
            cached = int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
            write, src = 0, "openai"
            text = ""
            ch = resp.get("choices") or []
            if ch and isinstance(ch[0], dict):
                text = _content_text((ch[0].get("message") or {}).get("content"))
        else:  # Anthropic
            read = int(u.get("cache_read_input_tokens") or 0)
            write = int(u.get("cache_creation_input_tokens") or 0)
            inp = (u.get("input_tokens") or 0) + read + write if u else None
            out, cached, src = u.get("output_tokens"), read, "anthropic"
            text = _content_text(resp.get("content"))
        c = Call(workflow=str(wf), model=str(req.get("model") or resp.get("model") or ""), input_tokens=inp,
                 output_tokens=out, cached_input_tokens=cached, cache_write_tokens=write,
                 latency_s=_first(d, "latency_s", "seconds") or (d["latency_ms"] / 1000 if d.get("latency_ms") else None),
                 ok=_status_ok(_first(d, "status")) if "status" in d else (False if d.get("error") else True),
                 trace_id=_first(d, "trace_id"), item_id=_first(d, "item_id"), ts=_ts(_first(d, "ts", "timestamp")),
                 source=src, _prompt=prompt, _response=text)
        if d.get("cost_usd") is not None:
            c.cost_usd, c.cost_basis = float(d["cost_usd"]), "reported"
        c.attempt = int(d.get("attempt") or 1)
        c.retry = c.attempt > 1 or bool(d.get("retry_of"))
        return c

    # carpool usage log (and anything flat with the same field names)
    lat = d.get("latency_ms")
    c = Call(workflow=str(_first(d, "workflow", "route", default=default_workflow)), model=str(d.get("model", "")),
             input_tokens=_first(d, "input_tokens", "prompt_tokens"),
             output_tokens=_first(d, "output_tokens", "completion_tokens"),
             cached_input_tokens=int(_first(d, "cached_input_tokens", "cache_read_input_tokens", default=0)),
             cache_write_tokens=int(_first(d, "cache_write_tokens", "cache_creation_input_tokens", default=0)),
             latency_s=(lat / 1000.0) if lat is not None else _first(d, "seconds", "latency_s"),
             ok=_status_ok(d.get("status")) if "status" in d else (False if d.get("error") else None),
             attempt=int(d.get("attempt") or 1), trace_id=_first(d, "trace_id", "run_id"),
             item_id=_first(d, "item_id", "record_id", "task_id"), ts=_ts(_first(d, "ts", "timestamp", "time")),
             prompt_hash=d.get("prompt_hash"), prefix_hash=d.get("prefix_hash"), prefix_tokens=d.get("prefix_tokens"),
             batch=bool(d.get("batch")), source="carpool", _prompt=d.get("prompt"), _response=d.get("response"))
    c.retry = c.attempt > 1 or bool(d.get("retry_of"))
    if d.get("cost_usd") is not None:
        c.cost_usd, c.cost_basis = float(d["cost_usd"]), "reported"
    return c


def load_calls(paths: Iterable[str]) -> tuple[list[Call], list[str]]:
    """Read JSONL (or a JSON list) files. Returns (calls, warnings). Lines that are not JSON objects are
    skipped and counted, not fatal."""
    calls, warnings = [], []
    for path in paths:
        from .importers import convert

        text = Path(path).read_text()
        rows: list = []
        if text.lstrip().startswith(("[", "{")):  # a whole JSON document: a list, or an export object
            try:
                doc = json.loads(text)
                conv = convert(doc)
                rows = conv if conv is not None else (doc if isinstance(doc, list) else [])
            except json.JSONDecodeError:
                rows = []
        if not rows:
            bad = 0
            for line in _jsonl_lines(text):
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    bad += 1
            if bad:
                warnings.append(f"{path}: skipped {bad} line(s) that are not JSON")
        for r in rows:
            if isinstance(r, dict):
                conv = convert(r)  # a JSONL line may itself be an export record (OTLP batch, LangSmith run...)
                for x in (conv if conv is not None else [r]):
                    calls.append(parse_line(x))
    for c in calls:
        if c._prompt is not None and c.prompt_hash is None:
            c.prompt_hash = _h(f"{c.model}\x00{c._prompt}")
    return calls, warnings


# ------------------------------------------------------------------- analysis
def _pct(xs: list[float], q: float) -> Optional[float]:
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def _lcp(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def shared_prefix(calls: list[Call], probe: int = 200) -> Optional[dict]:
    """The largest group of calls whose prompts start the same way, and how long that shared start is.
    Uses prompt text when present; otherwise `prefix_hash` + `prefix_tokens` from the log."""
    texts = [c for c in calls if c._prompt]
    if len(texts) >= 2:
        groups: dict[str, list[Call]] = defaultdict(list)
        for c in texts:
            groups[_h(c._prompt[:probe])].append(c)
        best = max(groups.values(), key=len)
        if len(best) < 2:
            return None
        lcp = len(best[0]._prompt)
        for c in best[1:]:
            lcp = min(lcp, _lcp(best[0]._prompt, c._prompt))
        # back off to the last line break so the prefix is a clean block
        cut = best[0]._prompt.rfind("\n", 0, lcp + 1)
        lcp = cut + 1 if cut > lcp * 0.5 else lcp
        ratios = [lcp / len(c._prompt) for c in best if c._prompt]
        toks = [c.input_tokens * r for c, r in zip(best, ratios) if c.input_tokens]
        prefix_tokens = int(sorted(toks)[len(toks) // 2]) if toks else lcp // 4
        return {"calls": len(best), "chars": lcp, "tokens": prefix_tokens, "basis": "prompt text",
                "_members": best, "_text": best[0]._prompt[:lcp]}
    hashed = [c for c in calls if c.prefix_hash and c.prefix_tokens]
    if len(hashed) >= 2:
        groups = defaultdict(list)
        for c in hashed:
            groups[c.prefix_hash].append(c)
        best = max(groups.values(), key=len)
        if len(best) >= 2:
            return {"calls": len(best), "chars": None, "tokens": int(best[0].prefix_tokens),
                    "basis": "prefix_hash in log", "_members": best, "_text": None}
    return None


@dataclass
class WorkflowStats:
    workflow: str
    calls: int
    models: dict
    input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    output_tokens: int
    tokens_unknown_calls: int
    cost_usd_known: float
    cost_unknown_calls: int
    cost_basis: dict
    latency_p50_s: Optional[float]
    latency_p95_s: Optional[float]
    latency_known_calls: int
    retries: int
    retry_cost_usd: float
    errors: int
    items: int
    duplicate_calls: int
    shared_prefix_tokens: Optional[int]
    shared_prefix_share: Optional[float]
    first_ts: Optional[str]
    last_ts: Optional[str]


@dataclass
class Candidate:
    workflow: str
    kind: str  # "exact duplicates" | "uncached repeated prefix" | "costly retries" | "per-item fan-out" | "model routing"
    usd: Optional[float]
    tokens: Optional[int]
    confidence: str
    basis: str
    assumptions: list[str]
    evidence: dict
    next_step: str
    rank: int = 0


def _iso(t: Optional[float]) -> Optional[str]:
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _price_calls(calls: list[Call], prices: Optional[PriceTable]) -> None:
    if prices is None:
        return
    for c in calls:
        if c.cost_usd is None and c.input_tokens is not None and c.output_tokens is not None:
            usd, basis = prices.cost(Completion("", c.input_tokens, c.cached_input_tokens, c.output_tokens,
                                                cache_write_tokens=c.cache_write_tokens, model=c.model,
                                                batch=c.batch))
            if usd is not None:
                c.cost_usd, c.cost_basis = usd, basis


def _input_price(c: Call, prices: Optional[PriceTable]) -> Optional[float]:
    """USD per input token for this call's model, from the price file only (never guessed)."""
    if prices is None:
        return None
    p = prices.get(c.model)
    return p.input / 1e6 if p else None


def audit(calls: list[Call], prices: Optional[PriceTable] = None, *, group_size: int = 10,
          burst_seconds: float = 120.0, min_prefix_tokens: int = 256) -> dict:
    """Analyse normalised calls. Returns a JSON-ready dict (no prompt text)."""
    _price_calls(calls, prices)
    by_wf: dict[str, list[Call]] = defaultdict(list)
    for c in calls:
        by_wf[c.workflow].append(c)
    stats: list[WorkflowStats] = []
    cands: list[Candidate] = []
    prefixes: dict[str, dict] = {}
    for wf, cs in sorted(by_wf.items()):
        known = [c for c in cs if c.cost_usd is not None]
        lat = [c.latency_s for c in cs if c.latency_s is not None]
        dup_groups = Counter(c.prompt_hash for c in cs if c.prompt_hash and not c.retry)  # retries counted apart
        dup_calls = sum(n - 1 for n in dup_groups.values() if n > 1)
        pre = shared_prefix(cs)
        if pre:
            prefixes[wf] = pre
        retries = [c for c in cs if c.retry]
        ts = [c.ts for c in cs if c.ts]
        stats.append(WorkflowStats(
            workflow=wf, calls=len(cs), models=dict(Counter(c.model or "(unknown)" for c in cs)),
            input_tokens=sum(c.input_tokens or 0 for c in cs),
            cached_input_tokens=sum(c.cached_input_tokens for c in cs),
            cache_write_tokens=sum(c.cache_write_tokens for c in cs),
            output_tokens=sum(c.output_tokens or 0 for c in cs),
            tokens_unknown_calls=sum(1 for c in cs if c.input_tokens is None),
            cost_usd_known=round(sum(c.cost_usd for c in known), 6), cost_unknown_calls=len(cs) - len(known),
            cost_basis=dict(Counter(c.cost_basis for c in cs)),
            latency_p50_s=_pct(lat, 0.5), latency_p95_s=_pct(lat, 0.95), latency_known_calls=len(lat),
            retries=len(retries), retry_cost_usd=round(sum(c.cost_usd or 0 for c in retries), 6),
            errors=sum(1 for c in cs if c.ok is False), items=len({c.item_id for c in cs if c.item_id}),
            duplicate_calls=dup_calls, shared_prefix_tokens=pre["tokens"] if pre else None,
            shared_prefix_share=round(pre["calls"] / len(cs), 3) if pre else None,
            first_ts=_iso(min(ts)) if ts else None, last_ts=_iso(max(ts)) if ts else None))
        cands += _candidates(wf, cs, pre, dup_groups, prices, group_size, burst_seconds, min_prefix_tokens)

    cands.sort(key=lambda c: (-(c.usd or 0), -(c.tokens or 0)))
    for i, c in enumerate(cands, 1):
        c.rank = i
    total_known = sum(c.cost_usd for c in calls if c.cost_usd is not None)
    return {
        "calls": len(calls), "workflows": len(by_wf),
        "cost_usd_known": round(total_known, 6),
        "cost_unknown_calls": sum(1 for c in calls if c.cost_usd is None),
        "cost_basis": dict(Counter(c.cost_basis for c in calls)),
        "price_source": prices.source if prices else None,
        "period": {"first": _iso(min([c.ts for c in calls if c.ts], default=None)),
                   "last": _iso(max([c.ts for c in calls if c.ts], default=None))},
        "by_workflow": [asdict(s) for s in sorted(stats, key=lambda s: -s.cost_usd_known)],
        "candidates": [asdict(c) for c in cands],
        "_prefixes": prefixes,
    }


def _candidates(wf, cs, pre, dup_groups, prices, k, burst_s, min_prefix) -> list[Candidate]:
    out: list[Candidate] = []
    n = len(cs)
    # exact duplicates
    dups = [c for h, m in dup_groups.items() if m > 1
            for c in [x for x in cs if x.prompt_hash == h and not x.retry][1:]]
    if dups:
        known = [c.cost_usd for c in dups if c.cost_usd is not None]
        out.append(Candidate(
            wf, "exact duplicates", round(sum(known), 6) if known else None,
            sum((c.input_tokens or 0) + (c.output_tokens or 0) for c in dups),
            "high" if len(known) == len(dups) else "medium",
            "cost of every repeat of an identical request (same model, same prompt) after the first",
            ["repeats are not intentional resampling (temperature > 0 for diversity)",
             "a cached response is acceptable for a repeat"] + ([f"{len(dups) - len(known)} repeat(s) have unknown cost"]
                                                              if len(known) < len(dups) else []),
            {"duplicate_calls": len(dups), "distinct_prompts_repeated": sum(1 for m in dup_groups.values() if m > 1)},
            "carpool replay <workload> --plans direct,dedup  (dedup=True in carpool.extract)"))
    # repeated prefix not cached
    if pre and pre["tokens"] >= min_prefix and pre["calls"] >= max(3, 0.3 * n):
        members = pre["_members"]
        uncached = [c for c in members if c.cached_input_tokens < 0.5 * pre["tokens"]]
        if len(uncached) >= 2:
            windows = len({int(c.ts // 300) for c in uncached if c.ts}) or 1
            reads = max(0, len(uncached) - windows)
            tok_saved = int(pre["tokens"] * (0.9 * reads - 0.25 * windows))
            usd = None
            prices_known = [_input_price(c, prices) for c in uncached]
            if tok_saved > 0 and all(p is not None for p in prices_known):
                mean_p = sum(prices_known) / len(prices_known)
                usd = round(tok_saved * mean_p, 6)
            if tok_saved > 0:
                out.append(Candidate(
                    wf, "uncached repeated prefix", usd, tok_saved, "medium",
                    f"{len(uncached)} calls send the same ~{pre['tokens']:,}-token prefix without a cache hit; "
                    f"cache reads cost 0.1x input, one 1.25x write per 5-minute window ({windows} window(s))",
                    ["the provider caches prefixes this long (minimum is model-dependent, 512-4096 tokens on Anthropic)",
                     "cache multipliers 0.1x read / 1.25x write, Anthropic's standard rates (Claude Opus and Sonnet 5.5"
                     " and 5.6 read at 0.05x and Fable and Mythos 5.1 and 5.2 at 0.025x, which saves more; other"
                     " providers differ)",
                     "USD needs a price file" if usd is None else "input price from the price file"],
                    {"calls_sharing_prefix": pre["calls"], "uncached_calls": len(uncached),
                     "prefix_tokens": pre["tokens"], "prefix_basis": pre["basis"]},
                    "carpool replay <workload> --plans direct,direct+cache  (cache=True in carpool.extract)"))
    # costly retries
    retries = [c for c in cs if c.retry]
    if retries and len(retries) >= max(2, 0.05 * n):
        known = [c.cost_usd for c in retries if c.cost_usd is not None]
        out.append(Candidate(
            wf, "costly retries", round(sum(known), 6) if known else None,
            sum((c.input_tokens or 0) + (c.output_tokens or 0) for c in retries), "low",
            "total cost of retry attempts: an upper bound, since some retries are needed",
            ["retries re-send the whole request; carpool.extract retries only failed records, with the reason"],
            {"retry_calls": len(retries), "share_of_calls": round(len(retries) / n, 3),
             "errors": sum(1 for c in cs if c.ok is False)},
            "carpool replay <workload> --plans direct,grouped  (compare retry_requests and cost per correct record)"))
    # per-item fan-out: many calls, one item each, same prefix, close together
    if pre and pre["calls"] >= max(8, 0.5 * n):
        members = pre["_members"]
        per_trace = Counter(c.trace_id for c in members if c.trace_id)
        ts = sorted(c.ts for c in members if c.ts)
        bursts = 0
        if ts:
            bursts = 1 + sum(1 for a, b in zip(ts, ts[1:]) if b - a > burst_s)
        burst_size = (len(ts) / bursts) if bursts else (max(per_trace.values()) if per_trace else len(members))
        kk = max(2, min(k, int(burst_size)))
        if burst_size >= 3:
            H = pre["tokens"]
            cached_share = sum(min(1.0, c.cached_input_tokens / H) for c in members) / len(members) if H else 0
            eff = H * (1 - 0.9 * cached_share)  # already-cached prefixes are worth less to share
            tok_saved = int(len(members) * eff * (1 - 1 / kk))
            prices_known = [_input_price(c, prices) for c in members]
            usd = round(tok_saved * sum(prices_known) / len(prices_known), 6) if all(
                p is not None for p in prices_known) else None
            E = [max(0, (c.input_tokens or 0) - H) for c in members if c.input_tokens]
            e_med = sorted(E)[len(E) // 2] if E else None
            known_costs = [c.cost_usd for c in members if c.cost_usd is not None]
            share = (usd / sum(known_costs)) if usd and known_costs and len(known_costs) == len(members) \
                and sum(known_costs) > 0 else None
            out.append(Candidate(
                wf, "per-item fan-out", usd, tok_saved, "medium" if bursts else "low",
                f"{len(members)} calls carry the same ~{H:,}-token prefix with one item each; grouping {kk} items per "
                f"request removes (1 - 1/{kk}) of it per item. Upper bound before retries and quality loss"
                + (f"; about {share:.0%} of this workflow's spend" if share is not None else "")
                + (" (small: the prefix is a minor part of each request, so expect grouping to matter little)"
                   if share is not None and share < 0.15 else ""),
                ["items are independent", "quality holds in groups of this size (replay to check)",
                 "overlaps with 'uncached repeated prefix' for the same workflow: both remove prefix tokens, do not add them",
                 f"group size {kk} (burst size observed: {burst_size:.1f})",
                 "USD needs a price file" if usd is None else "input price from the price file"],
                {"calls": len(members), "prefix_tokens": H, "median_item_tokens": e_med,
                 "share_of_workflow_spend": None if share is None else round(share, 3),
                 "bursts": bursts, "mean_burst_size": round(burst_size, 1), "already_cached_share": round(cached_share, 3)},
                "carpool replay <workload> --plans direct,grouped,grouped+cache"))
    # model routing suggestion: no estimate without a replay
    if n >= 20:
        outs = [c.output_tokens for c in cs if c.output_tokens is not None]
        if outs and sorted(outs)[len(outs) // 2] <= 200:
            out.append(Candidate(
                wf, "model routing", None, None, "low",
                "short outputs at volume are often handled by a smaller model; the saving depends on how many records "
                "the small model gets right, which only a replay measures",
                ["a cheaper model exists for this task", "failures can be detected and escalated (checks)"],
                {"calls": n, "median_output_tokens": sorted(outs)[len(outs) // 2],
                 "models": dict(Counter(c.model for c in cs))},
                "carpool replay <workload> --plans direct,grouped,routed"))
    return out


# ------------------------------------------------------------------- report
def _money(v: Optional[float]) -> str:
    return "unknown" if v is None else (f"${v:,.2f}" if v >= 1 else f"${v:,.4f}")


def render_text(rep: dict, top: int = 10, snippets: bool = False) -> str:
    L = []
    per = rep["period"]
    period = f" · {per['first']} to {per['last']}" if per["first"] else ""
    L.append(f"carpool audit · {rep['calls']:,} calls · {rep['workflows']} workflows{period}")
    basis = ", ".join(f"{k}: {v}" for k, v in sorted(rep["cost_basis"].items()))
    L.append(f"known spend {_money(rep['cost_usd_known'])} ({basis})"
             + (f" · price file: {rep['price_source']}" if rep.get("price_source") else ""))
    if rep["cost_unknown_calls"]:
        L.append(f"{rep['cost_unknown_calls']:,} calls have UNKNOWN cost: the log has no cost and no price file covers "
                 "the model. They are left out of every USD figure below.")
    L.append("")
    cols = ["workflow", "calls", "input tok", "cached", "output tok", "known cost", "unknown", "p50 s", "p95 s",
            "retries", "errors", "dupes", "prefix tok"]
    rows = []
    for s in rep["by_workflow"]:
        rows.append([s["workflow"], f"{s['calls']:,}", f"{s['input_tokens']:,}",
                     f"{(s['cached_input_tokens'] / s['input_tokens']) if s['input_tokens'] else 0:.0%}",
                     f"{s['output_tokens']:,}", _money(s["cost_usd_known"]), str(s["cost_unknown_calls"]),
                     "-" if s["latency_p50_s"] is None else f"{s['latency_p50_s']:.2f}",
                     "-" if s["latency_p95_s"] is None else f"{s['latency_p95_s']:.2f}",
                     str(s["retries"]), str(s["errors"]), str(s["duplicate_calls"]),
                     "-" if s["shared_prefix_tokens"] is None else f"{s['shared_prefix_tokens']:,} ({s['shared_prefix_share']:.0%})"])
    w = [max(len(c), *(len(r[i]) for r in rows)) for i, c in enumerate(cols)] if rows else [len(c) for c in cols]
    L.append("  ".join(c.ljust(w[i]) for i, c in enumerate(cols)))
    L.append("  ".join("-" * x for x in w))
    for r in rows:
        L.append("  ".join(v.ljust(w[i]) for i, v in enumerate(r)))
    L.append("")
    cands = rep["candidates"][:top]
    if not cands:
        L.append("No savings candidates found.")
    else:
        L.append("Candidate savings, ranked (estimates, not measurements: replay before rollout)")
    for c in cands:
        tok = "" if c["tokens"] is None else f" · ~{c['tokens']:,} tokens"
        L.append(f"{c['rank']}. {c['workflow']} · {c['kind']} · {_money(c['usd'])}{tok} · {c['confidence']} confidence")
        L.append(f"   basis: {c['basis']}")
        L.append("   assumes: " + "; ".join(c["assumptions"]))
        L.append("   evidence: " + ", ".join(f"{k}={v}" for k, v in c["evidence"].items()))
        L.append(f"   next: {c['next_step']}")
    if snippets:
        L.append("")
        L.append("Shared prefixes (first 120 characters, redacted):")
        for wf, p in rep.get("_prefixes", {}).items():
            if p.get("_text"):
                L.append(f"  {wf}: {redact(p['_text'])[:120]!r}")
    L.append("")
    L.append("Read-only: nothing was sent anywhere. Reports contain no prompts or responses unless --show-snippets.")
    return "\n".join(L)


def public(rep: dict, snippets: bool = False) -> dict:
    """The report without in-memory fields (prompt text, member lists)."""
    out = {k: v for k, v in rep.items() if not k.startswith("_")}
    if snippets:
        out["prefix_snippets"] = {wf: redact(p["_text"])[:120] for wf, p in rep.get("_prefixes", {}).items()
                                  if p.get("_text")}
    return out


# ------------------------------------------------------------------- export to a replay workload
def infer_schema(objs: list[dict]) -> dict:
    """A JSON Schema covering the logged JSON outputs: each key's observed types; keys present in every
    output are required."""
    props: dict[str, set] = defaultdict(set)
    tn = {bool: "boolean", int: "integer", float: "number", str: "string", type(None): "null",
          list: "array", dict: "object"}
    for o in objs:
        for k, v in o.items():
            props[k].add(tn.get(type(v), "string"))
    schema_props = {}
    for k, ts in props.items():
        if ts == {"integer", "number"} or ts == {"integer", "number", "null"}:
            ts = (ts - {"integer"})
        t = sorted(ts)
        schema_props[k] = {"type": t[0] if len(t) == 1 else t}
    req = [k for k in props if all(k in o for o in objs)]
    return {"type": "object", "properties": schema_props, "required": req}


def export_workload(calls: list[Call], workflow: str, out_dir: str) -> dict:
    """Turn one workflow's logged calls into a replayable workload: the shared prefix becomes the
    instructions, the rest of each prompt a record, and the logged JSON output its reference answer.
    Writes prompt text to disk: only for logs you are allowed to copy. Reference answers are what production
    returned, so a replay against them measures agreement with production, not accuracy."""
    cs = [c for c in calls if c.workflow == workflow and c._prompt]
    if not cs:
        raise ValueError(f"no logged prompts for workflow {workflow!r} (export needs prompt text)")
    pre = shared_prefix(cs)
    prefix = pre["_text"] if pre and pre.get("_text") else ""
    def parsed(c: Call) -> Optional[dict]:
        try:
            got = json.loads(c._response) if c._response else None
        except (json.JSONDecodeError, TypeError):
            return None
        return got if isinstance(got, dict) else None

    final: dict[str, dict] = {}  # item -> output of its last successful attempt
    for c in cs:
        got = parsed(c)
        if c.item_id and got is not None and c.ok is not False:
            final[str(c.item_id)] = got
    seen, rows, outs = set(), [], []
    for i, c in enumerate(cs):
        if c.retry:
            continue
        text = c._prompt[len(prefix):] if prefix and c._prompt.startswith(prefix) else c._prompt
        rid = str(c.item_id or f"call-{i:05d}")
        if rid in seen:
            rid = f"{rid}#{i}"
        seen.add(rid)
        row = {"id": rid, "text": text.strip()}
        got = final.get(str(c.item_id)) if c.item_id else parsed(c)
        if got is not None:
            row["expected"] = got
            outs.append(got)
        rows.append(row)
    od = Path(out_dir)
    od.mkdir(parents=True, exist_ok=True)
    (od / "records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
    spec = {
        "name": workflow,
        "instructions": prefix.strip() or f"(write the instructions for {workflow} here)",
        "schema": infer_schema(outs) if outs else {"type": "object"},
        "checks": [],
        "records": "records.jsonl",
        "provenance": {"source": "carpool audit --export-workload", "calls": len(cs), "records": len(rows),
                       "expected": "logged production outputs: replay measures agreement, not accuracy",
                       "with_expected": len(outs)},
    }
    (od / "workload.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    return spec

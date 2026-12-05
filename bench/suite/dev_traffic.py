"""Capture and compare native Anthropic SDK traffic. See docs/guides/DEV-TRAFFIC.md."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qsl

from carpool.cache_minimums import min_cache_tokens
from carpool.jsonl import read_lines
from carpool.pricing import PriceTable
from carpool.serve import AnthropicUpstream, CarpoolServer, _cache_system_prefix, _json_object
from carpool.types import Completion

UPSTREAM = "https://api.anthropic.com/v1"
REPLAY_HEADERS = ("anthropic-version", "anthropic-beta")
COUNT_FIELDS = ("model", "messages", "system", "tools", "tool_choice", "thinking", "output_config", "cache_control")
CHECKS = {"text", "json", "tool_calls"}


def private_file(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8")


class CaptureUpstream(AnthropicUpstream):
    def __init__(self, base_url, trace):
        super().__init__(base_url)
        self.trace = trace
        self.lock = threading.Lock()
        self.started = None

    def open_request(self, path, data, headers, query=""):
        if path == "/messages":
            body = _json_object(data)
            if body is not None:
                kept = {name.lower(): value for name, value in headers.items() if name.lower() in REPLAY_HEADERS}
                params = parse_qsl(query.removeprefix("?"), keep_blank_values=True)
                beta = {name: value for name, value in params if name == "beta" and value in ("true", "false")}
                with self.lock:
                    now = time.monotonic()
                    if self.started is None:
                        self.started = now
                    row = {"offset_ms": round(1000 * (now - self.started)), "body": body,
                           "headers": kept, "query": beta}
                    if len(params) != len(beta):
                        row["unsupported_query"] = True
                    self.trace.write(json.dumps(row, ensure_ascii=True) + "\n")
                    self.trace.flush()
        return super().open_request(path, data, headers, query)


def cache_ttl(value):
    if isinstance(value, dict):
        marker = value.get("cache_control")
        own = 300 if "cache_control" in value else 0
        if isinstance(marker, dict) and marker.get("ttl") == "1h":
            own = 3600
        return max(own, max(map(cache_ttl, value.values()), default=0))
    if isinstance(value, list):
        return max(map(cache_ttl, value), default=0)
    return 0


def load_trace(path):
    rows = []
    last_offset = -1
    for index, line in enumerate(read_lines(path), 1):
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("trace rows must be JSON objects")
            if row.get("unsupported_query"):
                raise ValueError("capture used request query parameters outside the supported beta flag")
            request = row["body"]
            offset = row["offset_ms"]
            headers, query, checks = (row.get(k, {}) for k in ("headers", "query", "expect"))
            if type(offset) is not int or offset < max(0, last_offset):
                raise ValueError("offset_ms must be a nondecreasing nonnegative integer")
            if (not isinstance(request["model"], str) or not request["model"]
                    or not isinstance(request["messages"], list) or not request["messages"]
                    or type(request["max_tokens"]) is not int or request["max_tokens"] <= 0):
                raise ValueError("body requires model, messages, and a positive max_tokens")
            if not isinstance(headers, dict) or any(k not in REPLAY_HEADERS or not isinstance(v, str)
                                                   for k, v in headers.items()):
                raise ValueError("headers can contain Anthropic version and beta strings")
            if not isinstance(query, dict) or any(k != "beta" or v not in ("true", "false") for k, v in query.items()):
                raise ValueError("query supports the Anthropic beta flag")
            if not isinstance(checks, dict) or checks.keys() - CHECKS:
                raise ValueError("expect supports text, json and tool_calls")
            if "text" in checks and not isinstance(checks["text"], str):
                raise ValueError("expect.text must be a string")
            if "tool_calls" in checks and not isinstance(checks["tool_calls"], list):
                raise ValueError("expect.tool_calls must be a list of name and input objects")
            if "tool_calls" in checks and any(not isinstance(tool, dict) or set(tool) != {"name", "input"}
                                               for tool in checks["tool_calls"]):
                raise ValueError("expect.tool_calls must be a list of name and input objects")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"trace row {index}: {exc}" if type(exc) is ValueError and not isinstance(exc, json.JSONDecodeError)
                             else f"trace row {index}: invalid request record") from None
        rows.append({"offset_ms": offset, "body": request, "headers": headers, "query": query, "expect": checks})
        last_offset = offset
    if not rows:
        raise ValueError("trace has no Messages requests")
    start = rows[0]["offset_ms"]
    for row in rows:
        row["offset_ms"] -= start
    return rows


def prefix_key(body):
    stable = [body["model"], body.get("tools"), body.get("system")]
    return hashlib.sha256(json.dumps(stable).encode()).digest()


def cache_cohort(body, repeated):
    if cache_ttl(body):
        return "existing_cache_policy"
    raw = json.dumps(body).encode()
    if _cache_system_prefix(raw) == raw:
        return "no_system_marker"
    return "repeated_prefix" if repeated else "one_off_prefix"


def workload(body):
    if body.get("tools"):
        return "tools"
    return "multi_turn" if len(body["messages"]) > 1 else "single_turn"


def input_length(body, count):
    minimum = min_cache_tokens(body["model"])
    if minimum is None:
        return "unknown_model_minimum"
    return "below_cache_minimum" if count < minimum else "at_or_above_cache_minimum"


def profile(rows):
    prefixes = Counter(prefix_key(row["body"]) for row in rows)
    slices = []
    for row in rows:
        body = row["body"]
        slices.append((workload(body), cache_cohort(body, prefixes[prefix_key(body)] > 1)))
    cooldown = max(300, *(cache_ttl(row["body"]) for row in rows)) + 5
    return {
        "requests": len(rows), "generation_calls_planned": 2 * len(rows), "elapsed_ms": rows[-1]["offset_ms"],
        "trace_sha256": hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest(),
        "models": dict(Counter(row["body"]["model"] for row in rows)),
        "streams": sum(row["body"].get("stream") is True for row in rows),
        "with_quality_checks": sum(bool(row["expect"]) for row in rows),
        "workloads": dict(Counter(kind for kind, _ in slices)),
        "cache_cohorts": dict(Counter(cohort for _, cohort in slices)),
        "cooldown_seconds_before_each_arm": cooldown,
    }, slices


def validate_live(rows, prices):
    for index, row in enumerate(rows, 1):
        body = row["body"]
        for tool in body.get("tools") or []:
            if not isinstance(tool, dict) or tool.get("type", "custom") != "custom" or "input_schema" not in tool:
                raise ValueError(f"trace row {index}: provider-executed tools need separate cost and side-effect checks")
        if body.get("mcp_servers") or body.get("container") or body.get("speed") == "fast":
            raise ValueError(f"trace row {index}: remote MCP, server containers, and fast mode need separate pricing")
        price = prices.get(body["model"])
        if price is None or any(v is not None and (not math.isfinite(v) or v < 0)
                                for v in (price.input, price.output, price.cache_write, price.cache_read)):
            raise ValueError(f"trace row {index}: supply valid list rates for its model")


def estimate(client, rows, prices):
    total = 0.0
    counts = []
    for row in rows:
        body = row["body"]
        fields = {k: body[k] for k in COUNT_FIELDS if k in body}
        count = client.messages.count_tokens(model=body["model"], messages=body["messages"], extra_body=fields,
                                             extra_headers=row["headers"], extra_query=row["query"]).input_tokens
        price = prices.get(body["model"])
        write = price.cache_write if price.cache_write is not None else price.input * 1.25
        read = price.cache_read if price.cache_read is not None else price.input * 0.1
        active_write = max(write, 2 * price.input) if cache_ttl(body) == 3600 else write
        # Count-token responses are estimates. Allow margin plus the caller's full max_tokens in each arm.
        total += 2 * (math.ceil(count * 1.1) * max(price.input, active_write, read)
                      + body["max_tokens"] * price.output) / 1e6
        counts.append(count)
    return total, counts


def check_answer(message, expect):
    if not expect:
        return None
    text = "".join(block.text for block in message.content if block.type == "text").strip()
    if "text" in expect and text != expect["text"].strip():
        return False
    if "json" in expect:
        try:
            if json.loads(text) != expect["json"]:
                return False
        except ValueError:
            return False
    if "tool_calls" in expect:
        tools = [{"name": block.name, "input": block.input} for block in message.content if block.type == "tool_use"]
        if tools != expect["tool_calls"]:
            return False
    return True


def answer_usage(message, price):
    usage = message.usage
    read = usage.cache_read_input_tokens or 0
    write = usage.cache_creation_input_tokens or 0
    one_hour = getattr(getattr(usage, "cache_creation", None), "ephemeral_1h_input_tokens", 0) or 0
    completion = Completion(text="", input_tokens=usage.input_tokens + read + write,
                            output_tokens=usage.output_tokens, cached_input_tokens=read, cache_write_tokens=write)
    write_price = price.cache_write if price.cache_write is not None else price.input * 1.25
    cost = price.cost(completion) + one_hour * (price.input * 2 - write_price) / 1e6
    return {"input_tokens": completion.input_tokens, "output_tokens": completion.output_tokens,
            "cache_reads": read, "cache_writes": write, "cost_usd": cost}


def cool_cache(seconds, arm):
    print(f"Cooling the cache for {seconds}s before the {arm} arm.", file=sys.stderr)
    time.sleep(seconds)


def replay_arm(client, rows, prices, workers, review=None, arm="direct"):
    from anthropic import APIError

    started = time.monotonic()
    review_lock = threading.Lock()

    def run(index, row):
        body = row["body"]
        kwargs = {"model": body["model"], "messages": body["messages"], "max_tokens": body["max_tokens"],
                  "extra_body": body, "extra_headers": row["headers"], "extra_query": row["query"]}
        before = time.monotonic()
        result = {"start_delay_ms": max(0, round(1000 * (before - started)) - row["offset_ms"])}
        message = None
        try:
            if body.get("stream"):
                with client.messages.stream(**kwargs) as stream:
                    message = stream.get_final_message()
            else:
                message = client.messages.create(**kwargs)
        except APIError as exc:
            result.update(error=type(exc).__name__, http_status=getattr(exc, "status_code", None),
                          quality=False if row["expect"] else None)
        result["latency_ms"] = round(1000 * (time.monotonic() - before))
        if message is not None:
            result.update(answer_usage(message, prices.get(body["model"])), quality=check_answer(message, row["expect"]))
            if review is not None:
                entry = {"row": index, "arm": arm, "content": [block.model_dump() for block in message.content]}
                with review_lock:
                    review.write(json.dumps(entry) + "\n")
                    review.flush()
        return result

    tasks = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, row in enumerate(rows, 1):
            remaining = started + row["offset_ms"] / 1000 - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            tasks.append(pool.submit(run, index, row))
        return [task.result() for task in tasks]


def totals(results):
    measured = [r for r in results if "cost_usd" in r]
    hits = sum(r["cache_reads"] > 0 for r in measured)
    return {"requests": len(results), "errors": len(results) - len(measured),
            "cost_usd": sum(r["cost_usd"] for r in measured) if len(measured) == len(results) else None,
            "cache_read_calls": hits, "cache_miss_calls": len(measured) - hits,
            "cache_write_calls": sum(r["cache_writes"] > 0 for r in measured),
            "cache_read_tokens": sum(r["cache_reads"] for r in measured),
            "cache_write_tokens": sum(r["cache_writes"] for r in measured),
            "quality_passed": sum(r["quality"] is True for r in results),
            "quality_checked": sum(r["quality"] is not None for r in results),
            "max_start_delay_ms": max(r["start_delay_ms"] for r in results),
            "p95_latency_ms": sorted(r["latency_ms"] for r in results)[math.ceil(len(results) * .95) - 1]}


def paired_summary(direct, cached, slices, lengths):
    def summarize(indices):
        ds, cs = [direct[i] for i in indices], [cached[i] for i in indices]
        d, c = totals(ds), totals(cs)
        regressions = sum(a["quality"] is True and b["quality"] is False for a, b in zip(ds, cs))
        return {"direct": d, "carpool": c,
                "savings_fraction": (1 - c["cost_usd"] / d["cost_usd"]
                                     if d["cost_usd"] and c["cost_usd"] is not None else None),
                "paired_quality_regressions": regressions if d["quality_checked"] else None}

    groups = defaultdict(list)
    for index, (kind, cohort) in enumerate(slices):
        groups[f"workload/{kind}"].append(index)
        groups[f"cache/{cohort}"].append(index)
        groups[f"input/{lengths[index]}"].append(index)
    return {"overall": summarize(range(len(direct))), "slices": {name: summarize(group) for name, group in groups.items()},
            "regressed_rows": [i for i, (a, b) in enumerate(zip(direct, cached), 1)
                               if a["quality"] is True and b["quality"] is False],
            "failed_rows": [i for i, (a, b) in enumerate(zip(direct, cached), 1) if "error" in a or "error" in b]}


def compare(rows, prices, args, cooldown):
    from anthropic import APIError, Anthropic

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ValueError("set ANTHROPIC_API_KEY for the test workspace")
    if args.yes and os.environ.get("CARPOOL_KILL_SWITCH", "") not in ("", "0"):
        raise ValueError("clear CARPOOL_KILL_SWITCH before testing the optimization")
    validate_live(rows, prices)
    with Anthropic(api_key=key, base_url=UPSTREAM.removesuffix("/v1"), max_retries=0) as direct:
        try:
            cap, input_counts = estimate(direct, rows, prices)
        except APIError as exc:
            raise ValueError(f"token-count preflight failed ({type(exc).__name__}, "
                             f"HTTP {getattr(exc, 'status_code', 'unavailable')})") from None
        print(f"{2 * len(rows)} model calls. Estimated upper cost at supplied rates: ${cap:.4f}.", file=sys.stderr)
        report = {"estimate_usd": cap, "input_tokens_estimate": sum(input_counts), "input_counts": input_counts}
        if not args.yes:
            return report
        if args.max_usd < cap:
            raise ValueError("estimated cost exceeds --max-usd")
        review = private_file(args.review) if args.review else None
        try:
            cool_cache(cooldown, "direct")
            baseline = replay_arm(direct, rows, prices, args.workers, review, "direct")
            cool_cache(cooldown, "Carpool")
            with CarpoolServer(AnthropicUpstream(UPSTREAM, cache_system=True)) as proxy:
                with Anthropic(api_key=key, base_url=proxy.url.removesuffix("/v1"), max_retries=0) as cached:
                    optimized = replay_arm(cached, rows, prices, args.workers, review, "carpool")
        finally:
            if review is not None:
                review.close()
    return dict(report, results=(baseline, optimized))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    capture = modes.add_parser("capture", help="capture local SDK requests during ordinary work")
    capture.add_argument("trace", type=Path, help="new private JSONL file")
    capture.add_argument("--port", type=int, default=4020)
    replay = modes.add_parser("replay", help="profile a trace or compare it on Anthropic")
    replay.add_argument("trace", type=Path)
    replay.add_argument("--prices", type=Path, help="price table for live requests")
    replay.add_argument("--workers", type=int, default=16)
    replay.add_argument("--estimate", action="store_true", help="send free token-count requests only")
    replay.add_argument("--yes", action="store_true", help="run both paid arms")
    replay.add_argument("--max-usd", type=float, help="maximum accepted cost estimate for both arms")
    replay.add_argument("--review", type=Path, help="new private file for paired responses")
    args = parser.parse_args(argv)
    try:
        if args.mode == "capture":
            with private_file(args.trace) as trace, CarpoolServer(CaptureUpstream(UPSTREAM, trace), port=args.port) as proxy:
                print(f"Capturing request bodies at {proxy.url.removesuffix('/v1')} to a private trace. Ctrl-C stops.", flush=True)
                threading.Event().wait()
            return 0
        if args.workers < 1:
            raise ValueError("--workers must be positive")
        if args.yes and (args.max_usd is None or not math.isfinite(args.max_usd) or args.max_usd <= 0):
            raise ValueError("--yes requires a positive --max-usd")
        rows = load_trace(args.trace)
        report, slices = profile(rows)
        report["mode"] = "plan"
        if args.estimate or args.yes:
            if args.prices is None:
                raise ValueError("--estimate and --yes require --prices")
            prices = PriceTable.load(args.prices)
            result = compare(rows, prices, args, report["cooldown_seconds_before_each_arm"])
            lengths = [input_length(row["body"], count) for row, count in zip(rows, result.pop("input_counts"))]
            report["input_length_cohorts"] = dict(Counter(lengths))
            if args.yes:
                report["comparison"] = paired_summary(*result.pop("results"), slices, lengths)
            report.update(result, mode="live" if args.yes else "estimate", price_source=prices.source)
        print(json.dumps(report, indent=2))
        return 0
    except KeyboardInterrupt:
        return 0 if args.mode == "capture" else 130
    except (OSError, ValueError) as exc:
        print(f"dev traffic: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

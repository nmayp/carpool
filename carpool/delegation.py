"""What helpers cost in your own Claude Code sessions: the main conversation and its subagents, priced apart.

Reads local Claude Code transcripts (`~/.claude/projects/<project>/<session>.jsonl`, with subagent transcripts in
`<session>/subagents/agent-*.jsonl`) and prints aggregates only: token counts, call counts and a bill split. It never
prints or stores prompt, reply, command or path text, and it makes no network call.

Every model call is counted once. A streamed response writes its message ID on several lines with growing counters,
so the largest value of each counter is kept; a call that appears in both the main transcript and a subagent
transcript is counted in the main one. Events marked as sidechain, and everything in a subagent transcript, belong
to the helpers.

The bill is in price-weighted input tokens: uncached input 1, a 5-minute cache write 1.25, a 1-hour cache write 2,
a cache read 0.05 and output 5. Those are the list multipliers of Claude Opus 5.5 and Sonnet 5.5; other models differ.
Give `prices` (a price file, see `carpool.pricing`) to get dollars per model instead; calls on a model missing from
the file are listed as unpriced and never guessed. Give `usd_per_mtok_input` to turn weighted tokens into dollars at one
rate for every model.

The report says what the helpers cost, not what they saved: whether a task would have been cheaper without them
cannot be read from one log. For a measured comparison, see `docs/guides/reproduce-public-test.md`.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Iterable, Optional

from .pricing import PriceTable

FORMAT = "carpool-delegation/1"
WEIGHTS = {"input": 1.0, "write_5m": 1.25, "write_1h": 2.0, "read": 0.05, "output": 5.0}
HELPER_TOOLS = ("Agent", "Task")
FIELDS = ("input", "write_5m", "write_1h", "read", "output")


def default_root() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home() / ".claude") / "projects"


def _usage(message: dict) -> Optional[dict]:
    u = message.get("usage")
    if not isinstance(u, dict) or message.get("model") == "<synthetic>":
        return None
    created = u.get("cache_creation_input_tokens", 0) or 0
    detail = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    one_hour = detail.get("ephemeral_1h_input_tokens", 0) or 0
    five_min = detail.get("ephemeral_5m_input_tokens")
    if five_min is None:
        five_min = max(created - one_hour, 0)
    counts = {"input": u.get("input_tokens", 0) or 0, "write_5m": five_min, "write_1h": one_hour,
              "read": u.get("cache_read_input_tokens", 0) or 0, "output": u.get("output_tokens", 0) or 0}
    if any(type(v) is not int or v < 0 for v in counts.values()):
        return None
    return counts


def _read(path: Path):
    """(calls by message ID, helper launches, sidechain IDs) of one transcript. Content is never kept."""
    calls: dict[str, dict] = {}
    sidechain: set[str] = set()
    launches = 0
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if '"usage"' not in line and '"tool_use"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get("type") != "assistant":
                continue
            message = event.get("message")
            if not isinstance(message, dict):
                continue
            side = bool(event.get("isSidechain"))
            if not side:
                launches += sum(1 for b in message.get("content") or []
                                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in HELPER_TOOLS)
            counts = _usage(message)
            ident = message.get("id") or event.get("requestId")
            if counts is None or not isinstance(ident, str) or not ident:
                continue
            model = message.get("model") if isinstance(message.get("model"), str) else ""
            previous = calls.get(ident)
            if previous is not None:  # one response, streamed: keep the largest counters
                counts = {k: max(counts[k], previous[k]) for k in FIELDS}
            calls[ident] = counts | {"model": model or (previous or {}).get("model", "")}
            if side:
                sidechain.add(ident)
    return calls, launches, sidechain


def _weighted(call: dict) -> float:
    return sum(WEIGHTS[k] * call[k] for k in FIELDS)


def read_session(main: Path) -> dict:
    """One session: the calls of the main conversation and of its helpers, each call once."""
    calls, launches, sidechain = _read(main)
    helper: dict[str, dict] = {c: calls.pop(c) for c in list(calls) if c in sidechain}
    transcripts = 0
    nested = main.with_suffix("") / "subagents"
    if not nested.is_symlink() and not nested.parent.is_symlink() and nested.is_dir():
        for log in sorted(nested.glob("agent-*.jsonl")):
            if log.is_symlink() or not log.is_file():
                continue
            transcripts += 1
            more, _, _ = _read(log)
            for ident, call in more.items():
                if ident not in calls and ident not in helper:
                    helper[ident] = call
    return {"main": list(calls.values()), "helpers": list(helper.values()), "launches": launches,
            "helper_transcripts": transcripts, "mtime": main.stat().st_mtime}


def _cost(call: dict, prices: Optional[PriceTable], rate: Optional[float]):
    """(amount, unit, priced). Weighted tokens, or dollars from a price file or one rate."""
    if prices is not None:
        p = prices.get(call["model"])
        if p is None:
            return 0.0, "usd", False
        read = p.cache_read if p.cache_read is not None else 0.1 * p.input
        w5 = p.cache_write if p.cache_write is not None else 1.25 * p.input
        w1 = 2.0 * p.input
        usd = (call["input"] * p.input + call["write_5m"] * w5 + call["write_1h"] * w1 + call["read"] * read
               + call["output"] * p.output) / 1e6
        return usd, "usd", True
    units = _weighted(call)
    if rate is not None:
        return units * rate / 1e6, "usd", True
    return units, "weighted input tokens", True


def sessions_under(root: Path, since_days: Optional[float] = None, now: Optional[float] = None) -> list[Path]:
    import time

    cutoff = None if since_days is None else (now if now is not None else time.time()) - since_days * 86400
    found = []
    if not root.is_dir() or root.is_symlink():
        return found
    for path in sorted(root.glob("*/*.jsonl")):
        if path.is_symlink() or not path.is_file():
            continue
        if cutoff is not None and path.stat().st_mtime < cutoff:
            continue
        found.append(path)
    return found


def report(paths: Iterable[Path], *, prices: Optional[PriceTable] = None, usd_per_mtok_input: Optional[float] = None,
           per_session: bool = False) -> dict:
    """Aggregates over sessions. No text from any transcript reaches the result."""
    unit = "usd" if (prices is not None or usd_per_mtok_input is not None) else "weighted input tokens"
    groups = {"with_helpers": {"sessions": 0, "main": 0.0, "helpers": 0.0},
              "without_helpers": {"sessions": 0, "main": 0.0, "helpers": 0.0}}
    models: set[str] = set()
    unpriced: dict[str, int] = {}
    launches = transcripts = read = empty = 0
    rows = []
    for path in paths:
        try:
            s = read_session(Path(path))
        except OSError:
            continue
        calls = s["main"] + s["helpers"]
        if not calls:
            empty += 1
            continue
        read += 1
        sums = {}
        for part in ("main", "helpers"):
            total = 0.0
            for call in s[part]:
                models.add(call["model"] or "unknown")
                amount, _, priced = _cost(call, prices, usd_per_mtok_input)
                if priced:
                    total += amount
                else:
                    unpriced[call["model"] or "unknown"] = unpriced.get(call["model"] or "unknown", 0) + 1
            sums[part] = total
        used = bool(s["helpers"]) or s["launches"] > 0
        group = groups["with_helpers" if used else "without_helpers"]
        group["sessions"] += 1
        group["main"] += sums["main"]
        group["helpers"] += sums["helpers"]
        launches += s["launches"]
        transcripts += s["helper_transcripts"]
        if per_session:
            whole = sums["main"] + sums["helpers"]
            rows.append({"session": hashlib.sha256(Path(path).stem.encode()).hexdigest()[:8], "main": sums["main"],
                         "helpers": sums["helpers"], "helper_share": (sums["helpers"] / whole) if whole else None,
                         "helper_launches": s["launches"]})
    with_h, without_h = groups["with_helpers"], groups["without_helpers"]
    whole_with = with_h["main"] + with_h["helpers"]
    out = {"format": FORMAT, "unit": unit, "weights": WEIGHTS if prices is None else None,
           "sessions_read": read, "sessions_without_usage": empty, "models": sorted(models),
           "helper_launches": launches, "helper_transcripts": transcripts,
           "with_helpers": with_h, "without_helpers": without_h,
           "helper_share_of_bill_with_helpers": (with_h["helpers"] / whole_with) if whole_with else None,
           "per_helper_launch": (with_h["helpers"] / launches) if launches else None,
           "per_session_without_helpers": (without_h["main"] / without_h["sessions"]) if without_h["sessions"] else None,
           "unpriced_calls_by_model": unpriced}
    if per_session:
        out["sessions"] = sorted(rows, key=lambda r: -(r["helpers"] or 0))
    return out


def _amount(value: Optional[float], unit: str) -> str:
    if value is None:
        return "-"
    if unit == "usd":
        return f"${value:,.2f}"
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if abs(value) >= limit:
            return f"{value / limit:.1f}{suffix}"
    return f"{value:.0f}"


def render(r: dict) -> str:
    unit = r["unit"]
    w, wo = r["with_helpers"], r["without_helpers"]
    lines = [f"Claude Code sessions read: {r['sessions_read']}; {w['sessions']} used helpers "
             f"({r['helper_launches']} launches, {r['helper_transcripts']} helper transcripts), {wo['sessions']} did not.",
             f"Bill in {unit}" + (" (uncached input 1, cache write 1.25 or 2, cache read 0.05, output 5; every call once)"
                                  if unit == "weighted input tokens" else "") + ":", ""]
    head = f"{'':26}{'sessions':>9}{'main conversation':>20}{'helpers':>12}{'helpers share':>15}"
    lines.append(head)
    for name, g in (("sessions with helpers", w), ("sessions without helpers", wo)):
        whole = g["main"] + g["helpers"]
        share = f"{g['helpers'] / whole * 100:.0f}%" if whole else "-"
        lines.append(f"{name:26}{g['sessions']:>9}{_amount(g['main'], unit):>20}{_amount(g['helpers'], unit):>12}{share:>15}")
    lines.append("")
    if r["per_helper_launch"] is not None:
        lines.append(f"Average bill per helper launch: {_amount(r['per_helper_launch'], unit)}.")
    if r["per_session_without_helpers"] is not None:
        lines.append(f"Average session without helpers: {_amount(r['per_session_without_helpers'], unit)}. "
                     "These are different tasks, so this is a scale, not a saving.")
    if r["unpriced_calls_by_model"]:
        lines.append("Not priced (model missing from the price file): "
                     + ", ".join(f"{m} ({n} calls)" for m, n in sorted(r["unpriced_calls_by_model"].items())) + ".")
    if unit == "weighted input tokens" and len(r["models"]) > 1:
        lines.append("Several models appear (" + ", ".join(r["models"]) + "). Weighted tokens treat them alike; "
                     "pass --prices for dollars per model.")
    lines += ["", "This is what helpers cost, not what they saved. In the public SWE-bench test, small fixes cost 1.5 to "
                  "3.3 times as much with helpers as without; measure your own tasks with "
                  "docs/guides/reproduce-public-test.md."]
    return "\n".join(lines)

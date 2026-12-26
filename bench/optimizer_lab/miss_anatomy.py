"""Anatomy of cache misses in saved traces: for each miss, where the request diverged from the cached prefix and what
happened between the two calls.

The provider caches at breakpoints. An ordinary hit reads exactly the previous call's cached part (its cache read plus its
cache write; the few uncached input tokens after the last breakpoint are not cached), and the share of hits that do is
reported as a sanity check. So a miss whose read equals an earlier call j's cached part matched up to j's last breakpoint
and diverged after it: "calls_back" = i - 1 - j (0: only what came after the previous call's breakpoint changed; -1: no
exact match, e.g. a read of only the system and tools prefix or of nothing).
For model switches (caches are per model) it records whether the new model was used earlier in the thread and whether its
cache would still be alive, or could be kept alive within the ski-rental ping cap. Only aggregates and per-miss numbers
(no text) are written.

    python -m bench.optimizer_lab.miss_anatomy TRANSCRIPT [TRANSCRIPT ...] --out results/miss-anatomy-x.json
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

try:
    from . import cache_breaks as cb
    from . import keepalive as ka
    from . import session_tokens as st
except ImportError:  # run as a script
    import cache_breaks as cb
    import keepalive as ka
    import session_tokens as st

MARKER_SUBTYPES = ("compact_boundary", "local_command", "model_refusal_fallback", "away_summary", "scheduled_task_fire")


def between(path, ids, main_only=True):
    """For each call id: client metadata of its first event and the markers seen since the previous call."""
    meta, pending, seen = {}, Counter(), set()
    for line in Path(path).read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not st.keep_event(event, main_only):
            continue
        kind, message = event.get("type"), event.get("message") or {}
        if kind == "assistant" and message.get("id") in ids and message.get("id") not in seen:
            seen.add(message["id"])
            meta[message["id"]] = {"version": event.get("version"), "cwd": event.get("cwd"), "branch": event.get("gitBranch"),
                                   "markers": dict(pending)}
            pending = Counter()
            continue
        if kind == "system" and event.get("subtype") in MARKER_SUBTYPES:
            pending[event["subtype"]] += 1
        if event.get("isCompactSummary"):
            pending["compact_summary"] += 1
        if event.get("isMeta"):
            pending["meta_message"] += 1
        if kind == "attachment":
            pending["attachment:" + str((event.get("attachment") or {}).get("type"))] += 1
        if kind in ("mode", "permission-mode"):
            pending[kind] += 1
        if kind == "assistant" and message.get("model") == st.SYNTHETIC_MODEL:
            pending["synthetic_message"] += 1
        if kind == "user" and isinstance(message.get("content"), list) and any(
                isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error") for b in message["content"]):
            pending["tool_error"] += 1
    return meta


def cached_part(row):
    return row["read"] + row["written"]


def cause(entry):
    """First matching cause, in this order; names what the trace shows, not a proven mechanism."""
    markers, read_share = entry["markers"], entry["read_share_of_previous_prompt"]
    if entry["class"] == "T":
        return "expiry"
    if "model_refusal_fallback" in markers or entry["class"] == "S":
        return "model_switch_or_refusal_fallback"
    if any(k.startswith("attachment:") and "effort" in k for k in markers):
        return "effort_change"
    if entry["class"] == "X":
        return "tool_or_permission_change"
    if entry["read_is_zero"]:
        return "nothing_read"
    if read_share < 0.1:
        return "only_system_and_tools_read"
    return "mid_history_divergence"


def lifetime_of(usage):
    kind = ka.write_kind(usage)
    return kind[0] if kind else None


def session(path):
    calls = cb.load(path)
    rows, _, _ = st.analyse(calls)
    labels = cb.classify(calls, rows)
    meta = between(path, {c["id"] for c in calls})
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    hits_total, hits_exact, misses = 0, 0, []
    last_use = {}  # model -> (index, time, lifetime of its last writes)
    for i, call in enumerate(calls):
        label = labels[i] if i < len(labels) else None
        if i > 0 and label is not None and not label[1]:
            hits_total += 1
            hits_exact += rows[i]["read"] == cached_part(rows[i - 1])
        if i > 0 and label is not None and label[1]:
            read = rows[i]["read"]
            match = [j for j in range(i) if cached_part(rows[j]) == read and read > 0]
            calls_back = (i - 1 - max(match)) if match else -1
            prev, now = calls[i - 1], call
            gap = (now["time"] - prev["time"]).total_seconds() if now["time"] and prev["time"] else None
            m_prev, m_now = meta.get(prev["id"], {}), meta.get(now["id"], {})
            entry = {"class": label[0], "tokens": label[2], "share_of_u": label[2] / uncached if uncached else 0.0,
                     "gap_seconds": gap, "read_share_of_previous_prompt": read / rows[i - 1]["total"] if rows[i - 1]["total"] else 0.0,
                     "read_is_zero": read == 0, "calls_back": calls_back,
                     "previous_lifetime": lifetime_of(prev["usage"]),
                     "version_change": m_prev.get("version") != m_now.get("version"),
                     "cwd_change": m_prev.get("cwd") != m_now.get("cwd"),
                     "branch_change": m_prev.get("branch") != m_now.get("branch"),
                     "markers": m_now.get("markers", {})}
            if label[0] == "S":
                earlier = last_use.get(now["model"])
                entry["switch"] = {"from": prev["model"], "to": now["model"], "to_used_earlier": earlier is not None}
                if earlier is not None and now["time"] and earlier[1]:
                    since = (now["time"] - earlier[1]).total_seconds()
                    life = earlier[2] or 300
                    needed = 0 if since <= life else math.ceil(since / (life - ka.MARGIN_SECONDS)) - 1
                    entry["switch"].update({"seconds_since_to_model_last_call": since, "to_model_lifetime": life,
                                            "alive_without_pings": since <= life, "pings_needed": needed,
                                            "to_model_prompt_total": rows[earlier[0]]["total"]})
            entry["cause"] = cause(entry)
            misses.append(entry)
        if call.get("model"):
            last_use[call["model"]] = (i, call["time"], lifetime_of(call["usage"]) or (last_use.get(call["model"], (0, 0, None))[2]))
    return {"uncached": uncached, "hits": hits_total, "hits_reading_exactly_previous_prompt": hits_exact, "misses": misses}


def summarise(misses, total_u):
    by = defaultdict(lambda: {"misses": 0, "tokens": 0, "calls_back": Counter(), "read_zero": 0, "markers": Counter(),
                              "version_change": 0, "cwd_change": 0, "branch_change": 0})
    for m in misses:
        b = by[m["class"]]
        b["misses"] += 1
        b["tokens"] += m["tokens"]
        b["calls_back"][str(m["calls_back"]) if m["calls_back"] < 3 else "3+"] += 1
        b["read_zero"] += m["read_is_zero"]
        b["version_change"] += m["version_change"]
        b["cwd_change"] += m["cwd_change"]
        b["branch_change"] += m["branch_change"]
        for k in m["markers"]:
            b["markers"][k] += 1
    out = {}
    for cls, b in sorted(by.items()):
        out[cls] = {**{k: v for k, v in b.items() if not isinstance(v, Counter)},
                    "share_of_u": round(b["tokens"] / total_u, 4) if total_u else 0.0,
                    "calls_back": dict(b["calls_back"]), "misses_with_marker": dict(b["markers"])}
    return out


def pool(sessions):
    total_u = sum(s["uncached"] for s in sessions)
    misses = [m for s in sessions for m in s["misses"]]
    hits = sum(s["hits"] for s in sessions)
    exact = sum(s["hits_reading_exactly_previous_prompt"] for s in sessions)
    switches = [m["switch"] for m in misses if "switch" in m]
    return {
        "sessions": len(sessions), "uncached": total_u, "hits": hits,
        "hits_reading_exactly_previous_prompt_share": round(exact / hits, 4) if hits else None,
        "misses": len(misses),
        "misses_with_exact_divergence_point_share": round(sum(m["calls_back"] >= 0 for m in misses) / len(misses), 4) if misses else None,
        "by_class": summarise(misses, total_u),
        "by_cause": {c: {"misses": sum(1 for m in misses if m["cause"] == c),
                         "share_of_u": round(sum(m["tokens"] for m in misses if m["cause"] == c) / total_u, 4) if total_u else 0.0}
                     for c in sorted({m["cause"] for m in misses})},
        "switches": [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in s.items()} for s in switches],
        "per_miss": [{"class": m["class"], "cause": m["cause"], "share_of_u": round(m["tokens"] / total_u, 4), "tokens": m["tokens"],
                      "gap_seconds": None if m["gap_seconds"] is None else round(m["gap_seconds"], 1),
                      "read_share": round(m["read_share_of_previous_prompt"], 3), "calls_back": m["calls_back"],
                      "previous_lifetime": m["previous_lifetime"], "markers": m["markers"],
                      "version_change": m["version_change"]} for m in sorted(misses, key=lambda m: -m["tokens"])][:40],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args()
    result = pool([session(p) for p in args.transcripts])
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("per_miss",)}, indent=1))


if __name__ == "__main__":
    main()

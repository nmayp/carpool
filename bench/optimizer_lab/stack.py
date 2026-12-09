"""Stacked replay of cache-hygiene mechanisms that leave the model's requests unchanged or equivalent.

Per session, from usage records (replay estimate, no request bodies):
  keep-alive   while idle, re-send the previous request with max_tokens 0 before its entry expires, at most K = floor(w / r)
               pings per gap (as keepalive.py); avoided misses are credited their whole rewrite.
  tail         put the last cache breakpoint after everything the request carries, so the uncached tail of call i-1 is
               written once and read at call i instead of being paid again; credited fresh(i-1) wherever call i read
               exactly call i-1's cached part, and not at a call whose miss keep-alive already avoided.
  effort       send an effort change as per-message effort (documented as cache-safe; takes effect at the same user turn)
               instead of a top-level change; credited the rewrite of misses that carry an effort attachment and are not
               expiries or model switches. Request-equivalent rather than byte-identical, so reported on its own line.
  previous-step thinking drop (capped miss-aware, thinking_drop.py), credited only for misses keep-alive does not avoid;
               input-changing.
  end-of-turn thinking drop
               a final assistant message with no tool call has its thinking left out of the next request (never written):
               credited its first write plus later misses (not avoided by keep-alive, before the next reset) that read at or
               before its position; input-changing.
Shares are of the set's uncached input plus output (U). A session-cluster bootstrap gives a 90% interval.

    python -m bench.optimizer_lab.stack TRANSCRIPT [TRANSCRIPT ...] --out results/stack-x.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

try:
    from . import cache_breaks as cb
    from . import keepalive as ka
    from . import session_tokens as st
    from . import thinking_drop as td
except ImportError:  # run as a script
    import cache_breaks as cb
    import keepalive as ka
    import session_tokens as st
    import thinking_drop as td

BOOTSTRAP = 2000


def session(path):
    calls = cb.load(path)
    rows, _, _ = st.analyse(calls)
    labels = cb.classify(calls, rows)
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    out = {"uncached": uncached, "by_read": {}}
    for name, r in ka.READ_MULTIPLIERS.items():
        avoided, keep, tail, effort, tail_events, effort_events = set(), 0, 0, 0, 0, 0
        lifetime, write_multiplier = 3600, 2.0
        for i in range(1, len(calls)):
            kind = ka.write_kind(calls[i - 1]["usage"])
            if kind:
                lifetime, write_multiplier = kind
            if rows[i]["reset"]:
                continue
            before, now = calls[i - 1]["time"], calls[i]["time"]
            gap = (now - before).total_seconds() if before and now else 0
            if gap > lifetime and rows[i]["rewrite"] > 0 and not rows[i].get("switch"):
                needed = math.ceil(gap / (lifetime - ka.MARGIN_SECONDS)) - 1
                if needed <= math.floor(write_multiplier / r):
                    avoided.add(i)
                    keep += rows[i]["rewrite"]
        for i in range(1, len(calls)):
            row, previous = rows[i], rows[i - 1]
            if row["reset"] or row.get("switch") or i in avoided:
                continue
            if row["read"] == previous["read"] + previous["written"] and previous["fresh"] > 0:
                tail += previous["fresh"]
                tail_events += previous["fresh"] > 2000
            label = labels[i]
            if label and label[1] and label[0] not in ("T", "S") and any("effort" in a for a in calls[i]["attachments"]):
                effort += row["rewrite"]
                effort_events += 1
        drop = td.session(path, frozenset(avoided))["miss_aware_capped_after_keepalive"]
        misses = [(k, rows[k]["read"]) for k in range(len(rows))
                  if not rows[k]["reset"] and (rows[k]["rewrite"] > 0 or rows[k].get("switch_write", 0) > 0) and k not in avoided]
        end_turn, end_turn_events = 0, 0
        for i in range(len(calls) - 1):
            nxt = i + 1
            if rows[nxt]["reset"] or not calls[nxt]["user_text"]:
                continue
            if any(b.get("type") == "tool_use" for b in calls[i]["blocks"]):
                continue
            thinking = st.call_output_parts(calls[i])[0]
            if thinking <= 0:
                continue
            end = next((k for k in range(nxt + 1, len(rows)) if rows[k]["reset"]), len(rows))
            later = sum(1 for k, read in misses if nxt < k < end and read <= rows[i]["total"])
            end_turn += thinking * (1 + later)
            end_turn_events += 1
        out["by_read"][name] = {"keepalive": keep, "tail": tail, "effort": effort,
                                "drop_previous_step": drop["saved"] - drop["cost"], "drop_end_of_turn": end_turn,
                                "keepalive_events": len(avoided), "tail_events_over_2000": tail_events,
                                "effort_events": effort_events, "drop_previous_step_events": drop["drops"],
                                "drop_end_of_turn_events": end_turn_events}
    return out


def shares(sessions, name):
    u = sum(s["uncached"] for s in sessions)
    get = lambda key: sum(s["by_read"][name][key] for s in sessions)
    keep, tail, effort = get("keepalive"), get("tail"), get("effort")
    prev_step, end_turn = get("drop_previous_step"), get("drop_end_of_turn")
    return {"keepalive": keep / u, "tail": tail / u, "effort": effort / u,
            "drop_previous_step": prev_step / u, "drop_end_of_turn": end_turn / u,
            "byte_identical": (keep + tail) / u, "with_request_equivalent": (keep + tail + effort) / u,
            "with_input_changing": (keep + tail + effort + prev_step + end_turn) / u} if u else {}


def pool(sessions, seed=0):
    rng = random.Random(seed)
    result = {"sessions": len(sessions), "uncached": sum(s["uncached"] for s in sessions), "by_read_multiplier": {}}
    for name in ka.READ_MULTIPLIERS:
        point = shares(sessions, name)
        samples = [shares([rng.choice(sessions) for _ in sessions], name) for _ in range(BOOTSTRAP)]
        draws = sorted(d["byte_identical"] for d in samples)
        full = sorted(d["with_input_changing"] for d in samples)
        result["by_read_multiplier"][name] = {
            **{k: round(v, 4) for k, v in point.items()},
            "byte_identical_90pct_interval": [round(draws[int(0.05 * BOOTSTRAP)], 4), round(draws[int(0.95 * BOOTSTRAP) - 1], 4)],
            "with_input_changing_90pct_interval": [round(full[int(0.05 * BOOTSTRAP)], 4), round(full[int(0.95 * BOOTSTRAP) - 1], 4)],
            "events": {k: sum(s["by_read"][name][k] for s in sessions)
                       for k in ("keepalive_events", "tail_events_over_2000", "effort_events", "drop_previous_step_events",
                                 "drop_end_of_turn_events")},
            "per_session_byte_identical": sorted((round((s["by_read"][name]["keepalive"] + s["by_read"][name]["tail"]) / s["uncached"], 4)
                                                  if s["uncached"] else 0.0) for s in sessions)[::-1],
        }
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args()
    result = pool([session(p) for p in args.transcripts])
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

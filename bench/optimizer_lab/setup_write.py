"""How much of a subagent's launch write is content every subagent shares? (diary 2026-12-09 setup-write)

Reads Claude Code subagent transcripts (JSONL) launched from one parent session. For each it takes the records logged before
the first model call (user messages and attachments, in order), hashes each one, and reads the first call's usage. A record
whose hash is the same at the same position in every transcript is "invariant"; the others are "per-agent". The bytes of the
per-agent records, converted with the measured tokens-per-byte of the warm launches (those that read the shared system prompt
and tools from cache), estimate F': the write a launch would still pay if the invariant records came before the per-agent
ones and another launch had written them within the cache lifetime. Replay estimate from saved data; aggregates only (no
content, paths or IDs in the output).

    python -m bench.optimizer_lab.setup_write T1.jsonl T2.jsonl ... --out results/setup-write.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def launch(path: Path):
    """The records before the first model call, and that call's usage."""
    records = []
    for line in Path(path).read_text().splitlines():
        e = json.loads(line)
        t, m = e.get("type"), e.get("message") or {}
        if t == "assistant" and m.get("usage"):
            return records, m["usage"]
        if t == "user":
            body, kind = json.dumps(m.get("content"), sort_keys=True), "user"
        elif t == "attachment":
            att = e.get("attachment") or {}
            body, kind = json.dumps(att, sort_keys=True), "attachment:" + str(att.get("type"))
        else:
            continue
        records.append({"kind": kind, "bytes": len(body.encode()), "sha": hashlib.sha1(body.encode()).hexdigest()})
    raise ValueError("no model call with usage in transcript")


def analyse(paths):
    agents = [launch(p) for p in paths]
    n = len(agents[0][0])
    if any(len(r) != n for r, _ in agents) or any([x["kind"] for x in r] != [x["kind"] for x in agents[0][0]] for r, _ in agents):
        raise ValueError("launches log different record layouts; positions cannot be compared")
    invariant = [len({r[i]["sha"] for r, _ in agents}) == 1 for i in range(n)]
    warm = [(r, u) for r, u in agents if (u.get("cache_read_input_tokens") or 0) > 0]
    if not warm:
        raise ValueError("no warm launch (every first call read nothing from cache)")
    tok_per_byte = sum(u["cache_creation_input_tokens"] for _, u in warm) / sum(sum(x["bytes"] for x in r) for r, _ in warm)
    per_agent_bytes = [sum(x["bytes"] for x, inv in zip(r, invariant) if not inv) for r, _ in agents]
    by_kind = {}
    for x, inv in zip(agents[0][0], invariant):
        k = by_kind.setdefault(x["kind"], {"records": 0, "bytes": 0, "invariant": True})
        k["records"] += 1
        k["bytes"] += x["bytes"]
        k["invariant"] = k["invariant"] and inv
    for k in by_kind.values():
        k["est_tokens"] = round(k["bytes"] * tok_per_byte)
    warm_writes = [u["cache_creation_input_tokens"] for _, u in warm]
    f_prime = [round(b * tok_per_byte) for b in per_agent_bytes]
    return {
        "label": "replay estimate from saved subagent transcripts (launch records before the first call)",
        "launches": len(agents), "warm_launches": len(warm),
        "cold_writes": [u["cache_creation_input_tokens"] for _, u in agents if not (u.get("cache_read_input_tokens") or 0)],
        "warm_write_mean": round(sum(warm_writes) / len(warm_writes)),
        "warm_read_mean": round(sum(u["cache_read_input_tokens"] for _, u in warm) / len(warm)),
        "records_per_launch": n, "invariant_records": sum(invariant),
        "per_agent_positions": [i for i, inv in enumerate(invariant) if not inv],
        "tokens_per_byte": round(tok_per_byte, 4),
        "invariant_share_of_warm_write": round(1 - sum(per_agent_bytes) / len(agents) * tok_per_byte / (sum(warm_writes) / len(warm_writes)), 4),
        "f_prime_mean": round(sum(f_prime) / len(f_prime)), "f_prime_max": max(f_prime),
        "by_kind": by_kind,
    }


def with_launch_write(per_task_default, per_task_arm, tasks, f):
    """Saving of an arm against default per accepted task when both pay launch write f once over the session."""
    a, b = f + tasks * per_task_default, f + tasks * per_task_arm
    return round(1 - b / a, 4)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("transcripts", nargs="+", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    out = analyse(args.transcripts)
    text = json.dumps(out, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

"""Split a Claude Code transcript into one file per conversation thread: the main thread and one per subagent.

Subagent (sidechain) events carry an agentId and belong to a different conversation with its own cache, so analyses that
compare consecutive calls must not interleave them. Each subagent file keeps its events unchanged except that the
sidechain flag is cleared, so the loaders (which drop sidechain events by default) read it as a thread of its own.
Writes derived copies; prints only counts.

    python -m bench.optimizer_lab.split_threads OUT_DIR TRANSCRIPT [TRANSCRIPT ...]
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path


def split(path):
    threads = defaultdict(list)
    for line in Path(path).read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("isSidechain"):
            key = "agent-" + str(event.get("agentId") or "unknown")
            event = dict(event, isSidechain=False)
        else:
            key = "main"
        threads[key].append(event)
    return threads


def main():
    out, paths = Path(sys.argv[1]), sys.argv[2:]
    out.mkdir(parents=True, exist_ok=True)
    for path in paths:
        stem = Path(path).stem
        for key, events in split(path).items():
            if not any(e.get("type") == "assistant" for e in events):
                continue
            target = out / f"{stem}.{key}.jsonl"
            target.write_text("\n".join(json.dumps(e) for e in events) + "\n")
            print(target.name, sum(1 for e in events if e.get("type") == "assistant"))


if __name__ == "__main__":
    main()

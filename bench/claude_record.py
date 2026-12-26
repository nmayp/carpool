"""Run one Claude Code invocation unchanged and append its usage, never its text, to a private log.

    python3 -I bench/claude_record.py LOG TIMEOUT -- claude -p ...

Used as `--claude` by the paired benchmark so both arms are recorded by the same code. Standard input, output and
the exit status pass through. The log holds counts, cost, models and the session ID; replies and prompts are not
stored. A timeout kills the client and is logged as an error with unknown cost.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

COUNTS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def result_event(stdout: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return event
    return {}


def summary(res: dict, code, seconds: float, cmd, prompt: bytes) -> dict:
    usage = res.get("usage") or {}
    writes = usage.get("cache_creation") or {}
    return {"exit": code, "seconds": round(seconds, 2), "resumed": "--resume" in cmd, "prompt_bytes": len(prompt),
            "is_error": bool(res.get("is_error")) if res else True, "subtype": res.get("subtype"),
            "num_turns": res.get("num_turns"), "total_cost_usd": res.get("total_cost_usd"),
            "session_id": res.get("session_id"), "result_chars": len(res.get("result") or ""),
            "models": sorted(res.get("modelUsage") or {}), **{k: usage.get(k) for k in COUNTS},
            "write_5m": writes.get("ephemeral_5m_input_tokens"), "write_1h": writes.get("ephemeral_1h_input_tokens"),
            "cost_basis": sorted({m.get("costBasis") for m in (res.get("modelUsage") or {}).values()
                                  if isinstance(m, dict) and m.get("costBasis")})}


def main(argv) -> int:
    log, timeout, cmd = argv[0], float(argv[1]), argv[3:]
    if argv[2] != "--" or not cmd:
        raise SystemExit("usage: claude_record.py LOG TIMEOUT -- COMMAND...")
    prompt = sys.stdin.buffer.read()
    start = time.monotonic()
    try:
        proc = subprocess.run(cmd, input=prompt, capture_output=True, timeout=timeout)
        out, err, code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        out, err, code = exc.stdout or b"", exc.stderr or b"", None
    seconds = time.monotonic() - start
    text = out.decode("utf-8", "replace")
    record = summary(result_event(text), code, seconds, cmd, prompt)
    fd = os.open(log, os.O_APPEND | os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        os.write(fd, (json.dumps(record) + "\n").encode())
    finally:
        os.close(fd)
    sys.stdout.buffer.write(out)
    sys.stderr.buffer.write(err)
    return 124 if code is None else code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

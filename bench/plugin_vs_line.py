"""Does the plugin keep Claude Code from starting one subagent per item more often than one line in CLAUDE.md does?

Results: docs/RESULTS.md, section 15. Starts real Claude Code sessions, which use the quota of the signed-in account: ask the
person who pays first.

    python -m bench.plugin_vs_line --seeds 400-403
    python -m bench.plugin_vs_line --seeds 404-407
    python -m bench.plugin_vs_line --seeds 410-413 --model opus --arms nothing
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import signal
import subprocess
import tarfile
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench.e2e_hook import REPO, TASK, make_workspace, score

RESULTS = REPO / "results" / "plugin-vs-line"
ARMS = ("nothing", "line", "plugin")
FAN_OUT = 3     # subagents
SETTLE = 8      # seconds without a new subagent before a session that started one is stopped
LONGEST = 900   # seconds


def guide_line() -> str:
    """The line as the guide gives it, so the test can't drift away from what people are told."""
    text = (REPO / "docs" / "guides" / "claude-code-subagent-cost.md").read_text(encoding="utf-8")
    return re.search(r"put this in `CLAUDE\.md`:\*\*\n\n```\n(.+?)\n```", text, re.S)[1]


def published_plugin(target: Path) -> Path:
    """The main branch, which is what an install gives today."""
    data = subprocess.run(["git", "archive", "origin/main"], cwd=REPO, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(target, filter="data")
    return target


def clean_env(data_dir: Path) -> dict:
    """Without the variables that would bring in plugins or settings of the session that runs this script."""
    env = {k: v for k, v in os.environ.items() if "PLUGIN" not in k and "CARPOOL" not in k and k != "CCR_SETTINGS_JSON_OVERLAY"}
    return {**env, "TMPDIR": str(data_dir)}


def hint_given(session_id: str, data_dir: Path) -> str | None:
    """What the plugin's hook decided in this session, from its own log."""
    for log in (*data_dir.rglob("prompt-hint.log"), *(Path.home() / ".claude" / "plugins").rglob("prompt-hint.log")):
        for line in log.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["session"] == session_id:
                return row["decision"]
    return None


def session(arm: str, seed: int, plugin: Path, model: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="review-") as tmp, tempfile.TemporaryDirectory(prefix="data-") as data:
        d = Path(tmp)
        key = make_workspace(d, seed, "large")
        argv = ["claude", "-p", "--model", model, "--output-format", "stream-json", "--verbose", "--no-session-persistence",
                "--strict-mcp-config", "--setting-sources", "project,local", "--max-budget-usd", "0.6" if model == "sonnet" else "1.2",
                "--allowedTools", "Read", "Write", "Edit", "Bash", "Glob", "Grep", "Agent", "Task", "Skill"]
        if arm == "line":
            (d / "CLAUDE.md").write_text(guide_line() + "\n", encoding="utf-8")
        elif arm == "plugin":
            argv += ["--plugin-dir", str(plugin)]
        start = time.monotonic()
        process = subprocess.Popen(argv, cwd=d, env=clean_env(Path(data)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        process.stdin.write(TASK)
        process.stdin.close()
        seen = dict(helpers=set(), last=None, result=None, stopped=False, id=None, plugins=[])

        def watch():
            while process.poll() is None:
                now = time.monotonic()
                if (seen["last"] and now - seen["last"] > SETTLE) or now - start > LONGEST:
                    seen["stopped"] = True
                    os.killpg(process.pid, signal.SIGTERM)
                    return
                time.sleep(0.5)
        threading.Thread(target=watch, daemon=True).start()
        for line in process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("subtype") == "init":
                seen["id"], seen["plugins"] = event["session_id"], [p["name"] for p in event.get("plugins", [])]
            elif event.get("type") == "assistant" and not event.get("parent_tool_use_id"):
                for block in event["message"].get("content", []):
                    if block.get("type") == "tool_use" and block.get("name") in ("Agent", "Task"):
                        seen["helpers"].add(block["id"])
                        seen["last"] = time.monotonic()
            elif event.get("type") == "result":
                seen["result"] = event
        process.wait()
        hint = hint_given(seen["id"], Path(data))
        result = seen["result"] or {}
        return dict(arm=arm, seed=seed, subagents=len(seen["helpers"]), fan_out=len(seen["helpers"]) >= FAN_OUT, stopped=seen["stopped"],
                    seconds=round(time.monotonic() - start), usd=result.get("total_cost_usd"), carpool_loaded="carpool" in seen["plugins"], hint=hint,
                    bugs_found=score(d, key) if not seen["stopped"] else None, ok=(bool(seen["helpers"]) if seen["stopped"] else result.get("subtype") == "success") and (hint == "permission") == (arm == "plugin"))


def summary(rows: list[dict]) -> str:
    lines = []
    for arm in ARMS:
        mine = [r for r in rows if r["arm"] == arm and r["ok"]]
        bugs = [r["bugs_found"] for r in mine if r["bugs_found"] is not None]
        lines.append(f"{arm:8} fans out in {sum(r['fan_out'] for r in mine)} of {len(mine)}, any subagent in {sum(r['subagents'] > 0 for r in mine)}; "
                     f"bugs found by the {len(bugs)} that did it themselves: {bugs}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", required=True, help="first-last, for example 400-403")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--at-once", type=int, default=6)
    a = ap.parse_args()
    first, last = map(int, a.seeds.split("-"))
    arms = a.arms.split(",")
    out = RESULTS / ("sessions.json" if a.model == "sonnet" else f"sessions-{a.model}.json")
    saved = json.loads(out.read_text()) if out.exists() else {"model": a.model, "claude_code": subprocess.run(
        ["claude", "--version"], capture_output=True, text=True).stdout.strip(), "sessions": []}
    have = {(r["arm"], r["seed"]) for r in saved["sessions"] if r["ok"]}
    jobs = [(arms[(k + n) % len(arms)], seed) for n, seed in enumerate(range(first, last + 1)) for k in range(len(arms))]
    lock = threading.Lock()
    with tempfile.TemporaryDirectory(prefix="plugin-") as tmp, ThreadPoolExecutor(a.at_once) as pool:
        plugin = published_plugin(Path(tmp))

        def go(job):
            row = session(*job, plugin, a.model)
            with lock:
                saved["sessions"].append(row)
                out.write_text(json.dumps(saved, indent=1) + "\n")
                print(json.dumps(row), flush=True)
        list(pool.map(go, [j for j in jobs if j not in have]))
    print(summary(saved["sessions"]))


if __name__ == "__main__":
    main()

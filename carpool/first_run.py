"""The plugin's first run: a starting plan, so that `/plugin install` alone makes new chats start smaller.

Without a plan the plugin only gives hints. `holdout_arm.py --first-run` starts this file when a machine has no plan yet. It
writes the plan of `carpool plan --start`: leave out four rarely used built-in tools, shorten long skill descriptions, and keep
MCP tools behind tool search. Whatever the last 30 days of chats used stays as it was. Every session gets the plan: nothing here
logs a comparison group. The prompt hook tells the person once what changed and how to undo it.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

if __name__ == "__main__":  # python3 -I puts neither the script's folder nor its parent on the path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carpool import holdout_arm, plan

RETRY = 3600  # seconds after which a run that never finished may be tried again


def run(env=None) -> bool:
    """Write the starting plan once. False when there is a plan already, or another session is writing it."""
    env = os.environ if env is None else env
    marker = holdout_arm.first_run_path(env)
    if holdout_arm.store_path(env).exists():
        return False
    marker.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if marker.exists() and time.time() - marker.stat().st_mtime > RETRY:
        marker.unlink()
    try:
        with open(marker, "x", encoding="utf-8") as f:
            json.dump({"told": True}, f)  # nothing to tell until the plan is there
    except FileExistsError:
        return False
    written = plan.start(env=env, holdout=0.0)
    marker.write_text(json.dumps({"told": not written}) + "\n", encoding="utf-8")
    return bool(written)


if __name__ == "__main__":
    run()

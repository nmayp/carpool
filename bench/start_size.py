"""How much does a new Claude Code chat carry before you ask anything, and how much with the plugin just installed?

One-word chats with an empty Carpool folder, so the plugin is as new as after `/plugin install`. Uses the quota of the
signed-in account, a few cents in all: ask the person who pays first.

    python -m bench.start_size --models sonnet,opus
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from bench.plugin_vs_line import REPO, clean_env


def chat(job: tuple[str, str]) -> dict:
    model, arm = job
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as data:
        argv = ["claude", "-p", "--model", model, "--output-format", "json", "--strict-mcp-config", "--setting-sources", "project,local",
                "--no-session-persistence", "--max-budget-usd", "0.3"] + (["--plugin-dir", str(REPO)] if arm == "plugin" else [])
        p = subprocess.run(argv, input="Say ok.", cwd=work, env={**clean_env(Path(data)), "CARPOOL_HOME": home}, capture_output=True, text=True,
                           timeout=120, check=True)
    r = json.loads(p.stdout)
    u = r["usage"]
    return {"model": model, "arm": arm, "usd": round(r["total_cost_usd"], 4), "requests": r["num_turns"],
            "tokens": u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", default="sonnet,opus")
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(chat, product(ap.parse_args().models.split(","), ("nothing", "plugin"))):
            print(json.dumps(row))


if __name__ == "__main__":
    main()

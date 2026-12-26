"""Run by path outside the checkout with a minimal wheel install and no real Claude executable."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

CLIENT = r'''
import json, os, sys
from pathlib import Path
from junyir import code
args = sys.argv[1:]
if "-p" not in args:
    assert os.environ["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    assert os.environ["ANTHROPIC_BASE_URL"] != "http://127.0.0.1:1"
    print("simulated interactive client")
    sys.exit(0)
assert os.environ[code.CACHE_5M] == "1"
first = "--session-id" in args
session = args[args.index("--session-id" if first else "--resume") + 1]
log = code.project_dir(Path.cwd()) / (session + ".jsonl")
assert log.exists() != first
log.parent.mkdir(exist_ok=True, parents=True)
with log.open("a") as out:
    print(json.dumps({"type":"user","message":{"content":sys.stdin.read()}}), file=out)
    print(json.dumps({"type":"assistant","message":{"model":"claude-sonnet-5-5","id":str(first),
        "usage":{"input_tokens":3,"cache_read_input_tokens":5000,"cache_creation_input_tokens":2000,
                 "output_tokens":30}}}), file=out)
print(json.dumps({"type":"result","total_cost_usd":0.1 if first else 0.2}))
'''


def smoke():
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)
        env = dict(os.environ, HOME=work, JUNYIR_HOME=str(path / "state"), CLAUDE_CONFIG_DIR=str(path / "config"),
                   ANTHROPIC_BASE_URL="http://127.0.0.1:1", FORCE_PROMPT_CACHING_5M="1")
        env.pop("PYTHONPATH", None)
        fake = path / "fake.py"
        fake.write_text(CLIENT, encoding="utf-8")
        command = shlex.join([sys.executable, str(fake)])

        def invoke(*args):
            return subprocess.check_output([sys.executable, "-I", "-m", "junyir.cli", *args],
                                           cwd=path, text=True, env=env, timeout=30)

        assert json.loads(invoke("savings", "--demo", "--json"))["demo"]
        assert "Junyir" in invoke("doctor")
        assert "active" in invoke("experiment", "start")
        assert "inconclusive" in invoke("experiment", "results")
        assert "2 tasks in one conversation" in invoke("code", "--claude", command, "first", "second")
        report = json.loads(invoke("savings", "--latest", "--json"))
        assert report["usage"]["write_unknown"] == 4000 and report["outcome"]["cli_usd"] == .2
        assert report["cache_scenario"] is None
        next((path / "config").rglob("*.jsonl")).unlink()
        assert "unavailable" in invoke("savings")
        assert "simulated interactive client" in invoke("code", "--no-resends", "--claude", command)
        print("Offline wheel smoke passed")


if __name__ == "__main__":
    smoke()

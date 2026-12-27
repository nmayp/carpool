"""The Claude Code plugin carries the same tool-output hook as `junyir code`, and stays out of its sessions."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from junyir import automatic, tool_output

ROOT = Path(__file__).resolve().parents[1]
EVENT = {"hook_event_name": "PostToolUse", "session_id": "0b7c1f2e-1111-4222-8333-944455556666", "tool_name": "Bash",
         "tool_input": {"command": "python3 -m pytest -v tests"},
         "tool_response": {"stdout": "tests/test_x.py::test_pass PASSED [ 50%]\n" * 80, "stderr": "", "interrupted": False}}


def run_hook(env):
    hook = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    cmd = hook.replace('"${CLAUDE_PLUGIN_ROOT}"', str(ROOT)).replace("python3", sys.executable, 1).split()
    return subprocess.run(cmd, input=json.dumps(EVENT), capture_output=True, text=True, env=env, timeout=30)


def test_manifest_matches_the_package_and_points_at_the_shipped_hook():
    version = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(), re.MULTILINE).group(1)
    assert json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["version"] == version
    post = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]["PostToolUse"][0]
    assert post["matcher"] == "Bash|Grep|Edit|Write"
    assert "/junyir/tool_output.py --plugin" in post["hooks"][0]["command"]
    assert (ROOT / "junyir/tool_output.py").is_file()


def test_the_listing_says_what_it_does():
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    entry = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())["plugins"][0]
    assert entry["description"] == plugin["description"] and len(plugin["description"]) <= 500
    assert "token usage" in plugin["displayName"] and "46.9%" in plugin["description"]
    assert "lean setup saves 1.4 to 4.4%" in plugin["description"]  # the low end stays beside the headline
    assert plugin["author"]["name"] and plugin["homepage"].startswith("https://") and plugin["repository"].startswith("https://")


def test_plugin_hook_groups_output_and_counts_per_session(tmp_path):
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "JUNYIR_HOME": str(tmp_path / "c")}
    done = run_hook(env)
    out = json.loads(done.stdout)["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
    assert "80 PASSED" in out and len(out) < len(EVENT["tool_response"]["stdout"])
    meter = tmp_path / "c/plugin" / (EVENT["session_id"] + ".plugin.meter")
    kind, before, after = map(int, meter.read_text().split())
    assert kind == 1 and before > after
    assert oct(meter.stat().st_mode & 0o777) == "0o600"
    env_c = {"JUNYIR_HOME": str(tmp_path / "c")}
    for note in (automatic.plugin_note(env=env_c), automatic.plugin_note(Path(f"/x/{EVENT['session_id']}.jsonl"), env_c)):
        assert "1/1 grouped" in note and "test_pass" not in note
    assert automatic.plugin_note(Path("/x/other.jsonl"), env_c) == ""


def test_plugin_hook_stays_out_of_junyir_sessions(tmp_path):
    for marker in ("JUNYIR_SESSION", "JUNYIR_CODE"):
        env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "JUNYIR_HOME": str(tmp_path / "c"), marker: "1"}
        done = run_hook(env)
        assert done.returncode == 0 and done.stdout == ""
    assert not (tmp_path / "c/plugin").exists()
    _, env, _ = automatic.launch([], None, env={"PATH": "/bin"})
    assert env["JUNYIR_SESSION"] == "1"


def test_plugin_meter_rejects_unsafe_session_ids(tmp_path):
    env = {"JUNYIR_HOME": str(tmp_path)}
    assert tool_output.plugin_meter({"session_id": "../x"}, env) is None
    assert tool_output.plugin_meter({}, env) is None
    assert tool_output.plugin_meter({"session_id": "abc-1"}, env) == str(tmp_path / "plugin" / "abc-1.plugin.meter")

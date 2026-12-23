"""The plugin's first run writes a starting plan by itself, keeps what the person uses, and tells them once."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from carpool import first_run, holdout_arm

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def env(tmp_path):
    return {"HOME": str(tmp_path), "CARPOOL_HOME": str(tmp_path / "carpool"), "PATH": os.environ["PATH"]}


def chat(env, *tools):
    path = Path(env["HOME"]) / ".claude" / "projects" / "-work" / "a.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps({"message": {"content": [{"type": "tool_use", "name": t, "input": {}}]}}) + "\n" for t in tools))


def start(env, *flags):
    """What hooks/register.tsx runs when a chat starts."""
    p = subprocess.run([sys.executable, "-I", str(ROOT / "carpool" / "holdout_arm.py"), "s1", "/work", *flags], env=env,
                       capture_output=True, text=True, timeout=30, check=True)
    return json.loads(p.stdout)


def prompt(env, **event):
    p = subprocess.run([sys.executable, str(ROOT / "hooks" / "prompt_hint.py")], input=json.dumps({"session_id": "s1", "prompt": "hi", **event}),
                       env={**env, "CLAUDE_PLUGIN_DATA": env["HOME"]}, capture_output=True, text=True, timeout=30, check=True)
    return json.loads(p.stdout) if p.stdout else {}


def test_the_first_chat_already_gets_the_plan(env):
    assert start(env)["deliver"] == {}  # asking for the status alone changes nothing
    assert start(env, "--first-run")["deliver"] == {
        "trim": {"tools": list(holdout_arm.TRIM_TOOLS), "skill_chars": 150}, "defer": {"keep": []}}


def test_tools_used_in_the_last_30_days_stay(env):
    chat(env, "Workflow", "Read", "mcp__docs__search")
    st = start(env, "--first-run")
    assert st["deliver"]["trim"]["tools"] == ["ScheduleWakeup", "ReportFindings", "ListAgents"]
    assert st["deliver"]["defer"]["keep"] == ["mcp__docs__search"]
    assert st["trim_tool_tokens"] == holdout_arm.TRIM_TOOL_TOKENS - holdout_arm.TRIM_TOOL_EACH["Workflow"]


def test_the_person_is_told_once_and_not_in_a_script(env):
    chat(env, "Workflow")
    assert prompt(env) == {}  # no plan yet: nothing to tell
    start(env, "--first-run")
    assert prompt({**env, "CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}) == {}
    assert prompt(env, agent_id="a1") == {}
    told = prompt(env)["systemMessage"]
    assert "ScheduleWakeup" in told and "Workflow" not in told and "stay as they were" in told and "/plugin" in told
    assert prompt(env) == {}


def test_a_plan_or_a_switch_of_the_person_is_left_alone(env):
    assert start({**env, "CARPOOL_KILL_SWITCH": "1"}, "--first-run")["deliver"] == {}
    assert not holdout_arm.store_path(env).exists()
    assert first_run.run(env) is True
    before = holdout_arm.store_path(env).read_bytes()
    assert first_run.run(env) is False
    assert holdout_arm.store_path(env).read_bytes() == before
    assert not holdout_arm.missing("s1", "/work", env) or holdout_arm.arm("s1", "/work", env) == "policy"


def test_two_chats_starting_together_write_one_plan(env):
    marker = holdout_arm.first_run_path(env)
    marker.parent.mkdir(parents=True)
    marker.write_text('{"told": true}')  # the other one is at it
    assert first_run.run(env) is False
    os.utime(marker, (0, 0))  # it never finished
    assert first_run.run(env) is True


def test_the_parts_add_up_to_the_measured_whole():
    assert sum(holdout_arm.TRIM_TOOL_EACH.values()) == holdout_arm.TRIM_TOOL_TOKENS
    assert tuple(holdout_arm.TRIM_TOOL_EACH) == holdout_arm.TRIM_TOOLS

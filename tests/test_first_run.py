"""The plugin's first run writes the first plan by itself (carpool.plan.first), keeps what the person uses, and tells
them once."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from carpool import holdout_arm, plan

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def env(tmp_path):
    return {"HOME": str(tmp_path), "CARPOOL_HOME": str(tmp_path / "carpool"), "PATH": os.environ["PATH"]}


def chat(env, *tools):
    path = Path(env["HOME"]) / ".claude" / "projects" / "-work" / "a.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps({"message": {"content": [{"type": "tool_use", "name": t, "input": {}}]}}) + "\n"
                            for t in tools))


def status(env):
    """What hooks/register.tsx reads at session start, in the plan's policy arm (the arm is a coin per session)."""
    p = subprocess.run([sys.executable, "-I", str(ROOT / "carpool" / "holdout_arm.py"), "s1", "/work"],
                       env={**env, "CARPOOL_ARM": "policy"}, capture_output=True, text=True, timeout=30, check=True)
    return json.loads(p.stdout)


def first(env):
    return plan.first(env, logs=[Path(env["HOME"]) / ".claude" / "projects"])


def prompt(env, **event):
    p = subprocess.run([sys.executable, str(ROOT / "hooks" / "prompt_hint.py")],
                       input=json.dumps({"session_id": "s1", "prompt": "hi", **event}),
                       env={**env, "CLAUDE_PLUGIN_DATA": env["HOME"]}, capture_output=True, text=True, timeout=30,
                       check=True)
    return json.loads(p.stdout) if p.stdout else {}


def test_the_first_chat_already_gets_the_plan(env):
    assert status(env)["deliver"] == {}  # asking for the status alone changes nothing
    assert first(env) == "started"
    d = status(env)["deliver"]
    assert d["trim"] == {"tools": list(holdout_arm.TRIM_TOOLS), "skill_chars": 150} and d["defer"] == {"keep": []}


def test_tools_used_in_the_last_30_days_stay(env):
    chat(env, "Workflow", "Read", "mcp__docs__search")
    assert first(env) in ("replayed", "started")
    st = status(env)
    assert st["deliver"]["trim"]["tools"] == ["ScheduleWakeup", "ReportFindings", "ListAgents"]
    assert st["deliver"]["defer"]["keep"] == ["mcp__docs__search"]
    assert st["trim_tool_tokens"] == holdout_arm.TRIM_TOOL_TOKENS - holdout_arm.TRIM_TOOL_EACH["Workflow"]


def test_the_person_is_told_once_and_not_in_a_script(env):
    chat(env, "Workflow")
    assert prompt(env) == {}  # no plan yet: nothing to tell
    first(env)
    assert prompt({**env, "CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}) == {}
    assert prompt(env, agent_id="a1") == {}
    told = prompt(env)["systemMessage"]
    assert "ScheduleWakeup" in told and "Workflow" not in told and "stay as they were" in told and "/plugin" in told
    assert prompt(env) == {}


def test_a_plan_or_a_switch_of_the_person_is_left_alone(env):
    assert plan.first({**env, "CARPOOL_KILL_SWITCH": "1"}) == "kept"
    assert plan.first({**env, "CARPOOL_ARM": "control"}) == "kept"  # a launcher or benchmark chose the arm
    assert not holdout_arm.store_path(env).exists()
    assert first(env) == "started"
    before = holdout_arm.store_path(env).read_bytes()
    assert first(env) == "kept"
    assert holdout_arm.store_path(env).read_bytes() == before


def test_two_chats_starting_together_write_one_plan(env):
    lock = holdout_arm.folder(env) / "plan-first.lock"
    lock.parent.mkdir(parents=True)
    lock.touch()  # the other one is at it
    assert first(env) == "busy"
    os.utime(lock, (0, 0))  # it never finished
    assert first(env) == "started"


def test_the_parts_add_up_to_the_measured_whole():
    assert sum(holdout_arm.TRIM_TOOL_EACH.values()) == holdout_arm.TRIM_TOOL_TOKENS
    assert tuple(holdout_arm.TRIM_TOOL_EACH) == holdout_arm.TRIM_TOOLS

"""The default launcher is one command, with the installed client as its only runtime dependency."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from carpool import automatic, code, code_pilot, tool_output
from carpool.cli import main
from scripts.build_launcher import build
from tests.test_code import box, calls


def log(path, seconds, *, writes=11000, bad=False):
    lines = []
    for i, minute in enumerate((0, seconds // 60)):
        usage = {"input_tokens": 1, "output_tokens": 40, "cache_read_input_tokens": 0,
                 "cache_creation_input_tokens": writes,
                 "cache_creation": {"ephemeral_5m_input_tokens": writes if not bad else 0}}
        message = {"id": str(i), "usage": usage, "model": "claude-sonnet-5-5"}
        lines.extend([json.dumps({"timestamp": f"2026-01-01T10:{minute:02}:00Z", "type": "assistant",
                                 "message": message})] * 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
    return path


def test_cache_pace_deduplicates_and_is_scoped_to_project(box, monkeypatch):
    for k in automatic.CACHE_KEYS:
        monkeypatch.delenv(k, raising=False)
    assert automatic.short_cache()
    path = box["project"] / "turns"
    assert automatic.cache_signal(log(path, 60)) == 2 * 75 * 11000
    automatic.learn(log(path, 540))
    assert not automatic.short_cache()
    assert len(json.loads(automatic.store_path().read_text())["scores"]) == 1
    assert automatic.cache_signal(log(path, 60, bad=True)) is None
    path.write_text("invalid")
    automatic.learn(path)
    assert not automatic.short_cache()
    monkeypatch.chdir(box["config"])
    assert not automatic.short_cache()  # a project with fewer than two scores follows all sessions
    automatic.learn(log(path, 60))
    automatic.learn(log(path, 60))
    assert automatic.short_cache()  # two quick sessions here: this project's own pace decides
    monkeypatch.setenv("CLAUDE_CODE_PROMPT_CACHE_TTL", "1h")
    assert not automatic.short_cache()


def test_direct_session_no_proxy_no_repeat_and_report_only_own_log(box, monkeypatch, capsys):
    for k in automatic.CACHE_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    calls = []

    def fake(cmd, env):
        assert env["ANTHROPIC_BASE_URL"] == "https://example.invalid"
        assert env[code.CACHE_5M] == "1"
        settings = json.loads(cmd[cmd.index("--settings") + 1])
        assert set(settings) == {"hooks"}
        if "--session-id" in cmd:
            sid = cmd[cmd.index("--session-id") + 1]
            log(code.project_dir(Path.cwd()) / f"{sid}.jsonl", 60)
        calls.append(cmd)
        return 0

    monkeypatch.setattr(automatic.subprocess, "call", fake)
    assert main(["code"]) == 0
    assert len(calls) == 1
    output = capsys.readouterr().err
    assert "Recorded · 2 calls" in output and "no idle requests" in output
    assert main(["code", "--", "--resume", "old"]) == 0
    assert "--session-id" not in calls[-1]
    assert "No isolated transcript" in capsys.readouterr().err


def test_grouping_and_syntax_counters_store_only_numbers(box):
    meter = box["state"].parent / "numbers"
    meter.touch()
    src = Path("secret-source.py")
    src.write_text("print('unfinished'\n")
    event = {"hook_event_name": "PostToolUse", "tool_name": "Edit", "tool_input": {"file_path": str(src)}}
    warning = tool_output.process(event, meter)
    assert "syntax error near line 1" in str(warning)
    assert "unfinished" not in str(warning) and "secret-source" not in str(warning)
    src.write_text("raise Exception('must never execute')\n")
    assert tool_output.process(event, meter) is None
    outside = box["state"].parent / "external.py"
    outside.write_text("broken(")
    assert tool_output.process({**event, "tool_input": {"file_path": str(outside)}}, meter) is None
    m = "\n".join(f"src/billing/accounts.py:{i}:  x = 'sensitive'" for i in range(90))
    assert tool_output.process({"tool_name": "Grep", "tool_input": {"output_mode": "content"},
                                "hook_event_name": "PostToolUse", "tool_response": {"mode": "content",
                                "content": m}}, meter)
    assert all(v.isdigit() for v in meter.read_text().split())
    note = automatic.usage_note(meter)
    assert "1/1 grouped" in note and "edits parsed 2" in note and "issues flagged 1" in note


def test_guard_for_workflows_and_literal_tasks(box):
    assert main(["code", "Schedule a new workflow", "--claude", box["claude"]]) == 0
    assert not code.last_run()["trim"] and code.last_run()["compact"]
    assert main(["code", "Give me verbatim output", "--claude", box["claude"]]) == 0
    assert not code.last_run()["compact"]
    assert main(["code", "--raw-output", "short", "--claude", box["claude"]]) == 0
    settings = json.loads(calls(box)[-1]["args"][-1])
    assert "hooks" not in settings


def test_packaged_single_command_isolated(tmp_path):
    app = tmp_path / "standalone.pyz"
    build(app)
    with zipfile.ZipFile(app) as z:
        assert not any(n.endswith((".md", ".pyc")) for n in z.namelist())
        assert "carpool/tool_output.py" in z.namelist()
    fake = tmp_path / "fake.py"
    fake.write_text('''import json, os, shlex, subprocess, sys
assert "-p" not in sys.argv and "--session-id" in sys.argv
settings = json.loads(sys.argv[sys.argv.index("--settings")+1])
hook = settings["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
response = {"tool_name":"Bash","hook_event_name":"PostToolUse","tool_input":{"command":"pytest -v"},
    "tool_response":{"stdout":"tests/test_long_example.py::test_pass PASSED [ 50%]\\n"*80,
                     "stderr":"","interrupted":False}}
out = subprocess.check_output(shlex.split(hook),text=True,input=json.dumps(response))
assert "80 PASSED" in out
print("simulated session")
''')
    env = dict(os.environ, HOME=str(tmp_path), CARPOOL_HOME=str(tmp_path / "state"))
    env.pop("PYTHONPATH", None)
    import shlex
    p = subprocess.run([sys.executable, "-I", "-S", app, "--claude", shlex.join([sys.executable, str(fake)])],
                       env=env, cwd=tmp_path, text=True, capture_output=True, timeout=20)
    assert p.returncode == 0, p.stderr
    assert "simulated session" in p.stdout and "1/1 grouped" in p.stderr


@pytest.mark.parametrize("family", code_pilot.FAMILIES)
def test_pilot_grade_rejects_unrelated_edits(tmp_path, family):
    spec = code_pilot.fixture("quota", 20, family)
    for name, text in spec[0].items():
        (tmp_path / name).write_text(text)
    assert not code_pilot.grade(tmp_path, spec)
    (tmp_path / spec[2]).write_text(spec[3] if isinstance(spec[3], str) else json.dumps(spec[3]))
    assert code_pilot.grade(tmp_path, spec)
    (tmp_path / "unexpected.json").write_text("null")
    assert not code_pilot.grade(tmp_path, spec)


def test_pilot_spending_and_regression_guards(monkeypatch, capsys):
    for k in automatic.CACHE_KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "1 (Claude Code)"))
    order = []

    def attempt(claude, arm, spec, cap, work):
        order.append(arm)
        return {"pass": len(order) != 2, "usd": cap, "models": ["same"]}

    monkeypatch.setattr(code_pilot, "attempt", attempt)
    assert main(["code", "--verify-usd", "8"]) == 1
    assert order[:4] == ["plain", "carpool", "carpool", "plain"] and len(order) == 32
    assert '"lost_passes": [\n' in capsys.readouterr().out
    with pytest.raises(SystemExit, match="on its own"):
        main(["code", "--verify-usd", "8", "a task"])
    with pytest.raises(SystemExit, match="target"):
        main(["code", "--verify-usd", "nan"])
    monkeypatch.setattr(code_pilot, "attempt", lambda *a: {"pass": True, "usd": 1.99, "models": ["m"]})
    with pytest.raises(SystemExit, match="insufficient remaining"):
        main(["code", "--verify-usd", "2"])
    assert "Incomplete pilot" in capsys.readouterr().out


def test_user_cache_controls_and_repricing(box, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_PROMPT_CACHE_TTL", "1h")
    monkeypatch.delenv(code.CACHE_5M, raising=False)
    assert main(["code", "one", "--claude", box["claude"]]) == 0
    assert calls(box)[0]["cache_5m"] is None
    data = automatic.savings.report(log(Path("test.jsonl"), 60))
    assert data["cache_scenario"]["modeled_reduction_pct"] == pytest.approx(
        100 * .75 * 11000 / (2 * 11000 + 1 + 5 * 40), abs=.005)
    assert "1h scenario" in automatic.savings.render(data)

"""`carpool install` puts Carpool into plain Claude Code sessions and takes back exactly what it added."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from carpool import automatic, claude_settings, code, session_end

ENTRIES = {"PostToolUse": {"matcher": "Bash", "hooks": [{"type": "command", "command": "out", "timeout": 3}]},
           "UserPromptSubmit": {"hooks": [{"type": "command", "command": "hint", "timeout": 10}]},
           "SessionEnd": {"hooks": [{"type": "command", "command": "end", "timeout": 10}]}}
MINE = {"theme": "dark", "env": {"MY_VAR": "x"}, "hooks": {"PostToolUse": [{"matcher": "Read", "hooks": []}]},
        "permissions": {"deny": ["Workflow"]}}


def test_add_then_remove_restores_the_users_settings():
    before = json.dumps(MINE).encode()
    after, record = claude_settings.add(before, trim=True, entries=ENTRIES)
    s = json.loads(after)
    assert s["env"] == {"MY_VAR": "x", "FORCE_PROMPT_CACHING_5M": "1"} and record["cache_managed"]
    assert len(s["hooks"]["PostToolUse"]) == 2 and "SessionEnd" in s["hooks"]
    assert s["permissions"]["deny"] == ["Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents"]
    assert record["deny"] == ["ScheduleWakeup", "ReportFindings", "ListAgents"]  # Workflow was already yours
    assert json.loads(claude_settings.remove(after, record)) == MINE
    again, second = claude_settings.add(after, trim=True, entries=ENTRIES)
    assert json.loads(again)["hooks"] == s["hooks"] and second["hooks"] == {}  # never added twice


def test_your_own_cache_choice_and_the_plugin_win():
    own = json.dumps({"env": {"CLAUDE_CODE_PROMPT_CACHE_TTL": "3600"}}).encode()
    after, record = claude_settings.add(own, entries=ENTRIES)
    assert "FORCE_PROMPT_CACHING_5M" not in json.loads(after)["env"] and not record["cache_managed"]
    _, record = claude_settings.add(None, entries=ENTRIES, environ={"DISABLE_PROMPT_CACHING": "1"})
    assert not record["cache_managed"]
    plugin = json.dumps({"enabledPlugins": {"carpool@carpool": True}}).encode()
    after, record = claude_settings.add(plugin, entries=ENTRIES)
    assert list(json.loads(after)["hooks"]) == ["SessionEnd"] and list(record["hooks"]) == ["SessionEnd"]


def test_cache_setting_follows_recent_sessions_and_only_carpools_entry():
    after, record = claude_settings.add(None, entries=ENTRIES)
    off, record_off = claude_settings.set_cache(after, record, short=False)
    assert "env" not in json.loads(off) and record_off["env"] is False
    on, record_on = claude_settings.set_cache(off, record_off, short=True)
    assert json.loads(on)["env"]["FORCE_PROMPT_CACHING_5M"] == "1" and record_on["env"]
    yours = json.dumps({**json.loads(off), "env": {"CLAUDE_CODE_PROMPT_CACHE_TTL": "300"}}).encode()
    kept, stopped = claude_settings.set_cache(yours, record_off, short=True)
    assert kept == yours and not stopped["cache_managed"]


def _transcript(path, gap_minutes):
    def msg(i, minute, cr, cw):
        usage = {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": cr,
                 "cache_creation_input_tokens": cw,
                 "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": cw}}
        return json.dumps({"type": "assistant", "timestamp": f"2026-12-18T10:{minute:02d}:00Z",
                           "message": {"id": f"m{i}", "model": "claude-opus-5-5", "usage": usage}})
    path.write_text(msg(1, 0, 0, 1000) + "\n" + msg(2, gap_minutes, 1000, 10) + "\n")


def test_session_end_turns_the_short_cache_off_after_long_pauses(tmp_path):
    env = {"HOME": str(tmp_path)}
    settings = tmp_path / "settings.json"
    after, record = claude_settings.add(None, entries=ENTRIES)
    settings.write_bytes(after)
    rec = claude_settings.record_path(env)
    rec.parent.mkdir(parents=True)
    rec.write_text(json.dumps({**record, "settings": str(settings)}))
    log = tmp_path / "s.jsonl"
    _transcript(log, 20)
    session_end.run({"transcript_path": str(log)}, {**env, "CARPOOL_SESSION": "1"})
    assert "env" in json.loads(settings.read_text())  # a carpool code session learns on its own
    session_end.run({"transcript_path": str(log)}, env)
    assert "env" not in json.loads(settings.read_text())
    hist = automatic.history(env=env)
    assert len(hist) == 1 and hist[0] < 0
    assert json.loads(rec.read_text())["env"] is False


def test_session_end_script_runs_isolated_and_never_fails(tmp_path):
    script = Path(session_end.__file__)
    done = subprocess.run([sys.executable, "-I", str(script)], input="not json", capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "HOME": str(tmp_path)}, timeout=30)
    assert done.returncode == 0 and done.stdout == "" and done.stderr == ""


def test_installed_hook_scripts_exist():
    for entry in claude_settings.hook_entries().values():
        command = entry["hooks"][0]["command"].split()
        assert Path(command[2] if command[1] == "-I" and command[2] != "-S" else command[3]).is_file()


def test_cloud_sessions_are_told_what_keeps_the_settings(monkeypatch):
    from carpool import setup

    assert setup.cloud_note({}) == ""
    monkeypatch.setattr(setup, "install_source", lambda: "git+https://example.invalid/carpool.git@abc")
    assert "pip install git+https://example.invalid/carpool.git@abc && carpool install" in setup.cloud_note(
        {"CLAUDE_CODE_REMOTE": "true"})
    monkeypatch.setattr(setup, "install_source", lambda: None)
    assert "local checkout" in setup.cloud_note({"CLAUDE_CODE_REMOTE": "true"})


def test_reinstall_replaces_only_a_carpool_skill(tmp_path):
    from carpool import setup

    agent = setup.Agent("claude", tmp_path / ".claude.json", tmp_path / "skills")
    old, new = b"---\nname: carpool\nold\n", b"---\nname: carpool\nnew\n"
    (tmp_path / "skills/carpool").mkdir(parents=True)
    (tmp_path / "skills/carpool/SKILL.md").write_bytes(old)
    setup.configure_agent("claude", agent, "carpool-mcp", new, False, False, upgrade=True)
    assert (tmp_path / "skills/carpool/SKILL.md").read_bytes() == new
    (tmp_path / "skills/carpool/SKILL.md").write_bytes(b"---\nname: mine\n")
    try:
        setup.configure_agent("claude", agent, "carpool-mcp", new, False, False, upgrade=True)
        raise AssertionError("someone else's skill was replaced")
    except ValueError:
        pass


def test_pin_cache_outranks_installed_settings_and_keeps_your_own():
    assert code.pin_cache(["-p"], None) == ["-p"]
    assert code.pin_cache(["-p"], "0") == ["-p", "--settings", '{"env":{"FORCE_PROMPT_CACHING_5M":"0"}}']
    merged = code.pin_cache(["--settings", '{"permissions":{"deny":["X"]}}'], "0")
    assert json.loads(merged[1]) == {"permissions": {"deny": ["X"]}, "env": {"FORCE_PROMPT_CACHING_5M": "0"}}
    mine = code.pin_cache(['--settings={"env":{"FORCE_PROMPT_CACHING_5M":"1"}}'], "0")
    assert json.loads(mine[0].split("=", 1)[1])["env"]["FORCE_PROMPT_CACHING_5M"] == "1"
    assert code.pin_cache(["--settings", "my-settings.json"], "0") == ["--settings", "my-settings.json"]


def test_long_cache_and_your_cache_variable_are_pinned_above_user_settings(tmp_path):
    sent = []
    runner = lambda cmd, prompt: (sent.append(cmd), subprocess.CompletedProcess(cmd, 0, '{"result":"ok"}', ""))[1]
    for kwargs, env, want in (({"long_cache": True}, {}, "0"),
                              ({}, {"CLAUDE_CODE_PROMPT_CACHE_TTL": "1h"}, "0"),
                              ({}, {}, None)):
        sent.clear()
        code.run(["t"], cwd=tmp_path, env={"HOME": str(tmp_path), **env}, out=open(os.devnull, "w"),
                 runner=runner, trim=False, **kwargs)
        settings = code.flag_value(sent[0], "--settings")
        got = json.loads(settings).get("env", {}).get("FORCE_PROMPT_CACHING_5M") if settings else None
        assert got == want, (kwargs, env)


def test_launcher_and_session_end_share_one_store(tmp_path, monkeypatch):
    env = {"HOME": str(tmp_path)}
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CARPOOL_HOME", raising=False)  # this test resolves the store from HOME
    old = automatic.store_path(env).parent
    old.mkdir(parents=True)
    (old / "claude-sessions.json").write_text("[-5, -7]")
    assert automatic.history(env=env) == [-5, -7]  # older files are read until the store exists
    automatic.record(9, automatic.project_key(tmp_path), env)
    assert automatic.history(env=env) == [-5, -7, 9]
    assert automatic.history(automatic.project_key(tmp_path), env) == [-5, -7, 9]  # one own score: all sessions
    automatic.record(4, automatic.project_key(tmp_path), env)
    assert automatic.history(automatic.project_key(tmp_path), env) == [9, 4]
    monkeypatch.chdir(tmp_path)
    args, run_env, _ = automatic.launch([], None, env={"HOME": str(tmp_path)}, compact=False)
    assert run_env["FORCE_PROMPT_CACHING_5M"] == "1" and "--settings" not in args
    automatic.record(-50, automatic.project_key(tmp_path), env)
    args, run_env, _ = automatic.launch([], None, env={"HOME": str(tmp_path)}, compact=False)
    assert "FORCE_PROMPT_CACHING_5M" not in run_env
    assert json.loads(code.flag_value(args, "--settings")) == {"env": {"FORCE_PROMPT_CACHING_5M": "0"}}


def test_the_plugins_session_end_hook_leaves_it_to_the_installed_one(tmp_path, monkeypatch):
    """The plugin brings the SessionEnd hook too; where `carpool install` added its own, the plugin's does nothing."""
    env = {"CARPOOL_HOME": str(tmp_path / "carpool"), "HOME": str(tmp_path)}
    log = tmp_path / "s.jsonl"
    log.write_text("{}\n")
    seen = []
    monkeypatch.setattr("carpool.plan.record_session", lambda *a: seen.append(a))
    monkeypatch.setattr("carpool.plan.auto", lambda *a, **k: [])
    session_end.run({"transcript_path": str(log)}, env, plugin=True)
    assert len(seen) == 1  # the plugin alone: it records the session
    rec = claude_settings.record_path(env)
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text(json.dumps({"hooks": {"SessionEnd": {}}}))
    session_end.run({"transcript_path": str(log)}, env, plugin=True)
    assert len(seen) == 1  # installed too: the installed hook records it

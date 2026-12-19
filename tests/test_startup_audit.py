"""carpool startup: attribution of the start-up block, history, the switch-off rules and an exact restore."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

from carpool import startup_audit as A
from carpool.cli import main

LISTS = """# Environment
 - Platform: linux

The following deferred tools are now available via ToolSearch. Their schemas are NOT loaded:
CronCreate
WebFetch
mcp__notes__search
mcp__notes__write

Available agent types for the Agent tool:
- general-purpose: General agent. (Tools: *)
- reviewer: Reviews code. (Tools: Read)
- acme:helper: A plugin agent. (Tools: *)

The following skills are available for use with the Skill tool:

- carpool: Cut agent token spend.
- dataviz: Charts and plots, a long description of when to use it.
- acme:deploy: Deploy the app.
- beta:draw: Draw diagrams with a fairly long description.
- session-start-hook (startup-hook-skill): Hooks.

# MCP Server Instructions

## notes
Use notes for everything you write down. """ + "x" * 400 + """

## carpool
Group tasks.
"""

BODY = {"system": [{"type": "text", "text": "You are Claude Code." * 50}],
        "tools": [{"name": n, "description": "d" * 300, "input_schema": {}} for n in
                  ("Bash", "Read", "Workflow", "ReportFindings", "mcp__carpool__carpool_prompt")],
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "Contents of /p/CLAUDE.md (project instructions):\n\nUse tabs.\n"},
            {"type": "text", "text": "hi"}]},
            {"role": "system", "content": LISTS}]}


def units():
    return {u.key(): u for u in A.attribute(BODY)}


def test_attribution_names_every_part():
    u = units()
    assert u[("tool", "Bash")].removable is False and u[("tool", "Workflow")].removable
    assert u[("mcp", "notes")].bytes > 450  # two deferred names and its instructions
    assert ("mcp", "carpool") in u and ("tool", "CronCreate") in u and ("tool", "WebFetch") in u
    assert not u[("tool", "WebFetch")].removable
    assert {("agent", "reviewer"), ("agent", "acme:helper"), ("skill", "acme:deploy"),
            ("skill", "session-start-hook"), ("skill", "dataviz")} <= set(u)
    assert not u[("agent", "general-purpose")].removable
    assert u[("memory", "/p/CLAUDE.md (project instructions)")].removable is False
    assert u[("system", "Claude Code system prompt")].bytes > 900
    total = sum(x.bytes for x in u.values())
    assert total == pytest.approx(len(json.dumps(BODY)), rel=0.25)


def log(path: Path, blocks):
    lines = [{"type": "assistant", "timestamp": "2026-01-01T10:00:00Z",
              "message": {"id": "m1", "content": blocks}},
             {"type": "user", "message": {"content": "<command-name>/dataviz</command-name>"}}]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(l) for l in lines))


def test_history_and_switch_off_rules(tmp_path):
    for i in range(A.MIN_SESSIONS):
        log(tmp_path / "p" / f"s{i}.jsonl", [
            {"type": "tool_use", "name": "mcp__notes__search", "input": {}},
            {"type": "tool_use", "name": "Agent", "input": {"subagent_type": "reviewer"}},
            {"type": "tool_use", "name": "Skill", "input": {"skill": "deploy"}}])
    old = tmp_path / "p" / "old.jsonl"
    log(old, [{"type": "tool_use", "name": "Workflow", "input": {}}])
    os.utime(old, (time.time() - 90 * 86400,) * 2)
    hist = A.history(tmp_path, days=30)
    assert hist["sessions"] == A.MIN_SESSIONS and ("tool", "Workflow") not in hist["used"]
    us = A.attribute(BODY)
    for u in us:
        u.used = A._used(u, hist["used"])
    plugins = {"acme": "acme@market", "beta": "beta@market"}
    off = {u.key() for u in A.candidates(us, hist["sessions"], plugins)}
    assert {("tool", "Workflow"), ("tool", "ReportFindings"), ("plugin", "beta@market")} <= off
    kept = {("mcp", "notes"), ("agent", "reviewer"), ("skill", "dataviz"), ("mcp", "carpool"), ("skill", "carpool"),
            ("tool", "Bash"), ("agent", "general-purpose"), ("plugin", "acme@market"),  # acme:deploy was used
            ("tool", "CronCreate"), ("skill", "beta:draw")}  # a few tokens; plugin skills go only with the plugin
    assert not off & kept
    assert ("plugin", "beta@market") not in {u.key() for u in A.candidates(us, hist["sessions"], {})}
    assert A.candidates(us, A.MIN_SESSIONS - 1) == []


def test_apply_and_restore_exactly(tmp_path):
    env = {"HOME": str(tmp_path)}
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"model": "opus", "permissions": {"deny": ["Bash(rm:*)"]},
                                    "enabledPlugins": {"beta@market": True}}))
    off = [u for u in A.attribute(BODY) if u.key() in {("tool", "Workflow"), ("mcp", "notes"), ("skill", "dataviz"),
                                                       ("agent", "reviewer")}] + [A.Unit("plugin", "beta@market")]
    added = A.apply(off, settings, env)
    data = json.loads(settings.read_text())
    assert set(data["permissions"]["deny"]) == {"Bash(rm:*)", "Workflow", "mcp__notes", "Agent(reviewer)"}
    assert data["skillOverrides"] == {"dataviz": "off"} and data["model"] == "opus"
    assert data["enabledPlugins"] == {"beta@market": False}
    assert sorted(added["deny"]) == ["Agent(reviewer)", "Workflow", "mcp__notes"]
    data["permissions"]["deny"].remove("Workflow")  # you took one back yourself
    settings.write_text(json.dumps(data))
    done = A.restore(env)
    assert done[0]["deny"] == ["mcp__notes", "Agent(reviewer)"]
    assert json.loads(settings.read_text()) == {"model": "opus", "permissions": {"deny": ["Bash(rm:*)"]},
                                                 "enabledPlugins": {"beta@market": True}}
    assert A.restore(env) == []


FAKE = r'''
import json, os, sys, urllib.request
body = json.dumps(%s).encode()
for path in ("/v1/messages?beta=true", "/v1/messages/count_tokens"):
    req = urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"] + path, data=body, method="POST",
                                 headers={"content-type": "application/json", "authorization": "Bearer secret"})
    with urllib.request.urlopen(req) as r:
        out = r.read()
assert b"input_tokens" in out
'''


def test_capture_and_cli_stay_local(tmp_path, monkeypatch, capsys):
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE % json.dumps(BODY))
    body, mode = A.capture([sys.executable, str(script)])
    assert body["tools"][0]["name"] == "Bash" and mode == "own"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CARPOOL_HOME", raising=False)
    assert main(["startup", "--json", "--claude", f"{sys.executable} {script}"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["conversations"] == 0 and rep["off"] == [] and rep["block_tokens"] > 500
    assert main(["startup", "--claude", f"{sys.executable} {script}"]) == 0
    assert "not enough history" in capsys.readouterr().out

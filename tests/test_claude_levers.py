"""The lever table, its generated page, and the rows that can be checked against the code."""
from __future__ import annotations

import inspect
import json
from pathlib import Path

from carpool import automatic, claude_levers, code
from carpool.cli import main

ROOT = Path(__file__).resolve().parents[1]


def row(name):
    return dict(zip(claude_levers.SETUPS, next(r[2] for r in claude_levers.LEVERS if r[0] == name)))


def test_generated_page_is_current(capsys):
    assert (ROOT / "docs/reference/CLAUDE-CODE-LEVERS.md").read_text() == claude_levers.document()
    assert main(["levers", "--claude", "--markdown"]) == 0
    assert capsys.readouterr().out == claude_levers.document()


def test_rows_match_the_defaults_in_code():
    assert inspect.signature(code.run).parameters["trim"].default is True
    assert inspect.signature(automatic.launch).parameters["trim"].default is False
    assert row("startup trim")["carpool code (chat)"].startswith("opt-in")
    hooks = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]
    plugin_commands = json.dumps(hooks)
    assert "tool_output.py" in plugin_commands and row("tool-output grouping and syntax check")["plugin"] == "on"
    assert "FORCE_PROMPT_CACHING_5M" not in plugin_commands and row("5-minute cache writes")["plugin"] == "-"
    # the plugin's SessionEnd logs the chat for the plan; it never sets the cache (only an installed hook does)
    assert "session_end.py --plugin" in json.dumps(hooks["SessionEnd"])
    assert not (ROOT / ".mcp.json").exists() and row("MCP grouping, verify and exact lookup")["plugin"] == "-"
    assert code.MAX_PER_CHAT == 12 and "12" in row("same-chat queue")["carpool code TASKS"]

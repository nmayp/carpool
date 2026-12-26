import json
import os
import sys
from pathlib import Path

import pytest
from PIL import Image

from junyir.cli import main
from junyir.setup import agents, tomllib

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "results/squad48-holdout-claude-lean.json"


def test_card_renders_logged_totals(tmp_path):
    output = tmp_path / "card.png"
    assert main(["stats", str(RESULT), "--card", str(output)]) == 0
    with Image.open(output) as image:
        assert image.size == (1200, 630)
        assert image.getpixel((100, 5)) == (24, 64, 255)
        assert image.getpixel((0, 100)) == (255, 255, 255)
        assert image.info["Description"].splitlines()[1:] == [
            "Model calls: 48 to 3",
            "Total cost: $0.8169 to $0.1954",
            "Accepted answers: 42/48 to 46/48",
            "Junyir fallbacks: 2",
            "github.com/nmayp/junyir",
        ]


@pytest.fixture
def temporary_agent_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    command_path = bin_dir / ("junyir-mcp.exe" if os.name == "nt" else "junyir-mcp")
    command_path.touch()
    monkeypatch.setattr(sys, "executable", str(bin_dir / "python"))
    monkeypatch.setenv("PATH", os.pathsep.join([str(bin_dir), os.defpath]))
    return agents(tmp_path), str(command_path)


@pytest.mark.parametrize("name", ["claude", "codex", "cursor", "gemini", "opencode"])
def test_setup_preserves_other_settings_and_is_repeatable(temporary_agent_home, name):
    clients, command = temporary_agent_home
    agent = clients[name]
    agent.config.parent.mkdir(parents=True, exist_ok=True)
    if name == "codex":
        before = b'model = "custom"\n# keep this comment\n[mcp_servers.other]\ncommand = "other"\n'
        load = lambda: tomllib.loads(agent.config.read_text())
        key = "mcp_servers"
    else:
        key = agent.mcp_key
        before = json.dumps({"setting": True, key: {"other": {"command": "other"}}}).encode()
        load = lambda: json.loads(agent.config.read_bytes())
    agent.config.write_bytes(before)
    backup = agent.config.with_name(agent.config.name + ".junyir.bak")
    skill = agent.skill / "junyir/SKILL.md"

    # The existing config detects the client without an explicit --agent.
    assert main(["setup"]) == 0
    expected = ({"type": "local", "command": [command], "enabled": True}
                if name == "opencode" else {"command": command})
    assert load()[key] == {"junyir": expected, "other": {"command": "other"}}
    assert backup.read_bytes() == before
    assert skill.read_bytes() == (ROOT / "skills/junyir/SKILL.md").read_bytes()
    configured = agent.config.read_bytes()
    time = agent.config.stat().st_mtime_ns
    assert main(["setup", "--agent", name]) == 0
    assert agent.config.read_bytes() == configured
    assert agent.config.stat().st_mtime_ns == time

    assert main(["setup", "--remove", "--agent", name]) == 0
    assert load()[key] == {"other": {"command": "other"}}
    assert backup.read_bytes() == before
    assert not skill.exists()
    if name == "codex":
        assert agent.config.read_bytes() == before


def test_setup_no_backup_and_conflicts(temporary_agent_home):
    clients, _ = temporary_agent_home
    config = clients["claude"].config
    config.write_text('{"someSetting": true}')
    assert main(["setup", "--agent", "claude", "--no-backup"]) == 0
    assert not config.with_name(config.name + ".junyir.bak").exists()
    custom = '{"mcpServers":{"junyir":{"command":"custom"}}}'
    config.write_text(custom)
    assert main(["setup", "--agent", "claude", "--remove"]) == 1
    assert config.read_text() == custom


def test_setup_no_skill_registers_the_tools_and_takes_back_only_our_own_skill(temporary_agent_home):
    clients, command = temporary_agent_home
    agent = clients["claude"]
    skill = agent.skill / "junyir/SKILL.md"
    assert main(["setup", "--agent", "claude"]) == 0 and skill.is_file()
    # Plugin users: the plugin lists the same skill, so the user-level copy is listed twice in every chat.
    assert main(["setup", "--agent", "claude", "--no-skill"]) == 0
    assert not skill.exists()
    assert json.loads(agent.config.read_text())["mcpServers"]["junyir"] == {"command": command}
    custom = b"my own notes\n"
    skill.write_bytes(custom)
    assert main(["setup", "--agent", "claude", "--no-skill"]) == 0
    assert skill.read_bytes() == custom
    assert main(["setup", "--agent", "claude", "--no-skill", "--remove"]) == 0
    assert "junyir" not in json.loads(agent.config.read_text()).get("mcpServers", {})
    assert skill.read_bytes() == custom


@pytest.mark.skipif(os.name == "nt", reason="automatic Claude status setup uses a POSIX shell")
def test_setup_claude_status_line_is_opt_in_and_preserves_settings(temporary_agent_home, monkeypatch, tmp_path):
    import shlex

    default_clients, command = temporary_agent_home
    settings = tmp_path / "custom claude" / "settings.json"
    settings.parent.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(settings.parent))
    before = b'{"theme": "dark"}\n'
    settings.write_bytes(before)

    args = ["setup", "--agent", "claude"]
    assert main(args) == 0
    profile_agent = agents(tmp_path)["claude"]
    assert profile_agent.config.parent == settings.parent
    assert json.loads(profile_agent.config.read_text())["mcpServers"]["junyir"]["command"] == command
    assert profile_agent.skill.joinpath("junyir", "SKILL.md").is_file()
    assert not default_clients["claude"].config.exists()
    assert not default_clients["claude"].skill.exists()
    assert settings.read_bytes() == before
    assert main(args + ["--status-line"]) == 0
    configured = settings.read_bytes()
    entry = json.loads(configured)
    assert entry["theme"] == "dark"
    assert shlex.split(entry["statusLine"]["command"]) == [
        sys.executable, "-m", "junyir.cli", "session", "status", "--claude-statusline",
    ]
    assert main(args + ["--status-line"]) == 0
    assert settings.read_bytes() == configured
    assert settings.with_name("settings.json.junyir.bak").read_bytes() == before
    assert main(args + ["--status-line", "--remove"]) == 0
    assert json.loads(settings.read_bytes()) == {"theme": "dark"}
    assert not profile_agent.skill.joinpath("junyir", "SKILL.md").exists()

    custom = b'{"statusLine": {"type": "command", "command": "custom-status"}}\n'
    settings.write_bytes(custom)
    assert main(args + ["--status-line"]) == 0
    assert "junyir" in json.loads(profile_agent.config.read_bytes())["mcpServers"]
    assert profile_agent.skill.joinpath("junyir", "SKILL.md").is_file()
    assert settings.read_bytes() == custom
    assert main(args + ["--status-line", "--remove"]) == 0
    assert settings.read_bytes() == custom

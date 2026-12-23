"""carpool/usage_split.py on made-up logs: the shares, what it counts once, and what it leaves out."""
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "carpool" / "usage_split.py"


def call(ident, read, written, out=0, days=1, model="claude-opus-5-5"):
    stamp = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return json.dumps({"timestamp": stamp, "message": {"id": ident, "model": model, "usage": {
        "input_tokens": 0, "cache_read_input_tokens": read, "cache_creation_input_tokens": written, "output_tokens": out}}})


def shares(home, files, *days):
    for name, lines in files.items():
        path = home / ".claude" / "projects" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(["not json", *lines]), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", str(SCRIPT), *days], capture_output=True, text=True, check=True, env={"HOME": str(home), "USERPROFILE": str(home)})
    return {line[6:].split("  ")[0]: int(line[:3]) for line in done.stdout.splitlines() if line[3:4] == "%"}


def test_each_part_of_a_chat(tmp_path):
    # In plain input tokens: 10,000 written at the start (12,500), read again (500); 2,000 new (2,500) and read again (100);
    # after a break all 12,000 written again (15,000); 1,000 tokens of replies (5,000).
    got = shares(tmp_path, {"p/a.jsonl": [call("1", 0, 10_000), call("2", 10_000, 2_000), call("2", 10_000, 2_000),
                                          call("3", 12_000, 0, out=1_000), call("4", 0, 12_000)]})
    total = 12_500 + 500 + 500 + 2_500 + 100 + 5_000 + 15_000
    want = {"start-up block: tools, skills, CLAUDE.md": 13_500, "earlier conversation, read again": 100, "sent again after a break": 15_000,
            "new files, tool output, messages": 2_500, "replies and thinking": 5_000, "subagents": 0}
    assert got == {name: round(100 * v / total) for name, v in want.items()}


def test_subagents_old_chats_and_unknown_models(tmp_path):
    got = shares(tmp_path, {"p/a.jsonl": [call("1", 0, 1_000), call("2", 0, 9_000, days=40), call("3", 0, 9_000, model="<synthetic>")],
                            "p/a/subagents/agent-1.jsonl": [call("4", 0, 1_000)]})
    assert got["subagents"] == 50 and got["start-up block: tools, skills, CLAUDE.md"] == 50


def test_nothing_to_read_and_nothing_sent(tmp_path):
    assert set(shares(tmp_path, {}).values()) == {0}
    source = SCRIPT.read_text(encoding="utf-8")
    assert [line for line in source.splitlines() if line.startswith(("import", "from"))] == [
        "import json, sys, time", "from datetime import datetime", "from pathlib import Path"]
    assert "write" not in source.replace("written", "").replace("writes nothing", "").lower().replace("write_5m", "").replace("write_1h", "")


def test_the_days_can_be_chosen(tmp_path):
    files = {"p/a.jsonl": [call("1", 0, 1_000, days=20)], "p/a/subagents/agent-1.jsonl": [call("2", 0, 1_000)]}
    assert shares(tmp_path, files)["subagents"] == 50 and shares(tmp_path, files, "7")["subagents"] == 100


def test_the_command_runs_the_same_program(tmp_path, monkeypatch, capsys):
    from carpool import cli

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    files = {"p/a.jsonl": [call("1", 0, 1_000, days=20)], "p/a/subagents/agent-1.jsonl": [call("2", 0, 1_000)]}
    shares(tmp_path, files)
    before = list(sys.argv)
    assert cli.main(["usage", "--days", "7"]) == 0 and sys.argv == before
    assert "100%  subagents" in capsys.readouterr().out


def test_the_usage_guide_names_every_line_of_the_output():
    guide = SCRIPT.parents[1] / "docs" / "guides" / "claude-code-token-usage-startup-subagents-long-chats.md"
    text, table = guide.read_text(encoding="utf-8"), guide.read_text(encoding="utf-8").split("## What each line counts")[1]
    rows = re.findall(r'^        \(+"\w+", "([^"]+)", "([^"]+)"\)', SCRIPT.read_text(encoding="utf-8"), re.M)
    assert len(rows) == 6
    for what, helps in rows:
        assert f"%  {what:42} {helps}" in text and f"| {what.split(':')[0]} |" in table
    assert "carpool usage" in text and "--days 7" in text


def test_the_pages_print_the_whole_program():
    guides = SCRIPT.parents[1] / "docs" / "guides"
    for name in ("claude-code-usage-limit", "claude-code-subagent-cost", "claude-code-one-session-or-fresh-sessions"):
        text = (guides / f"{name}.md").read_text(encoding="utf-8")
        assert "```python\n" + SCRIPT.read_text(encoding="utf-8").strip() + "\n```" in text, f"copy carpool/usage_split.py into {name}.md again"

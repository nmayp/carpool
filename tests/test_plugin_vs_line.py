"""bench/plugin_vs_line.py with a stand-in for `claude`: what counts as fanning out, and when a session is stopped."""
import sys

import pytest

from bench import plugin_vs_line as bench

FAKE = """#!{python}
import json, os, sys, time
sys.stdin.read()
say = lambda **e: print(json.dumps(e), flush=True)
say(type="system", subtype="init", session_id="s1", plugins=[dict(name="carpool")] if "--plugin-dir" in sys.argv else [])
if "--plugin-dir" in sys.argv:
    os.makedirs(os.environ["TMPDIR"] + "/carpool-hook")
    print(json.dumps(dict(t=1, session="s1", decision="permission")), file=open(os.environ["TMPDIR"] + "/carpool-hook/prompt-hint.log", "w"))
if os.path.exists("CLAUDE.md") or "--plugin-dir" in sys.argv:
    json.dump([dict(file=f, line=1) for f in os.listdir("src")], open("review.json", "w"))
    say(type="result", subtype="success", total_cost_usd=0.2)
else:
    for i in range(10):
        say(type="assistant", message=dict(content=[dict(type="tool_use", name="Agent", id=str(i))]))
    say(type="assistant", parent_tool_use_id="0", message=dict(content=[dict(type="tool_use", name="Agent", id="nested")]))
    time.sleep(60)
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    program = tmp_path / "bin" / "claude"
    program.parent.mkdir()
    program.write_text(FAKE.replace("{python}", sys.executable))
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(program.parent), prepend=":")
    monkeypatch.setattr(bench, "SETTLE", 0.5)
    return tmp_path


def test_a_session_that_starts_helpers_is_stopped_and_counted(fake):
    row = bench.session("nothing", 1, fake, "sonnet")
    assert (row["subagents"], row["fan_out"], row["stopped"], row["bugs_found"], row["ok"]) == (10, True, True, None, True)
    assert row["seconds"] < 20


@pytest.mark.parametrize("arm", ["line", "plugin"])
def test_a_session_that_does_the_work_itself_is_scored(fake, arm):
    row = bench.session(arm, 1, fake, "sonnet")
    assert (row["subagents"], row["fan_out"], row["stopped"], row["ok"]) == (0, False, False, True)
    assert row["bugs_found"] is not None and row["hint"] == ("permission" if arm == "plugin" else None)


def test_the_line_is_the_one_in_the_guide():
    assert bench.guide_line().startswith("Do small, separate tasks yourself")

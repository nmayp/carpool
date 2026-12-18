"""Offline checks for the opt-in Claude Code tool-result hook."""
import json
import shlex
import subprocess
from pathlib import Path

import pytest

from carpool import code, tool_output
from carpool.cli import main

PATH = "src/long_module_name/tests/test_accounting.py"
PASSES = [f"{PATH}::TestCosts::test_price[{i}] PASSED   [{i:3}%]" for i in range(50)]
MATCHES = [f"{PATH}:{i}:    item = 'π:{i}'" for i in range(50)]


def event(cmd="python -m pytest -v", lines=PASSES, **response):
    return {"tool_name": "Bash", "hook_event_name": "PostToolUse", "tool_input": {"command": cmd},
            "tool_response": {"stdout": "\n".join(lines), "stderr": "", "interrupted": False, **response}}


def replaced(e):
    return tool_output.replace(e)["hookSpecificOutput"]["updatedToolOutput"]


def test_pytest_diagnostics_and_test_identity():
    keep = ["WARNING: repeated fixture", "test_x.py::test_error FAILED", "Example skipped",
            "expected 9, got 4", "Traceback (most recent call last):", "  at tests/test_x.py:12"]
    e = event(lines=PASSES[:20] + keep + PASSES[20:] + [""], stderr="warning on stderr")
    r = replaced(e)
    assert r["stderr"] == "warning on stderr"
    expected = [f"TestCosts::test_price[{i}] {i}%" for i in range(50)]
    assert r["stdout"].split("\n") == [
        f"[carpool 20 PASSED in {PATH}]", *expected[:20], *keep,
        f"[carpool 30 PASSED in {PATH}]", *expected[20:], ""]
    assert "carpool" not in e["tool_response"]["stdout"]
    assert tool_output.replace({**e, "tool_response": r}) is None


def test_cargo_keeps_panics_and_ignored_tests():
    ok = [f"test crate::parser::very_long_module::case_{i} ... ok" for i in range(60)]
    rest = ["test example ... ignored", "test edge ... FAILED", "panic: empty value"]
    text = replaced(event("cargo test", ok + rest))["stdout"]
    assert text.splitlines() == ["[carpool 60 ok in crate::parser::very_long_module::]",
                                 *(f"case_{i}" for i in range(60)), *rest]


@pytest.mark.parametrize("cmd", ["grep -nH item src", "rg -n item", "git grep -n item"])
def test_numbered_matches_round_trip(cmd):
    e = event(cmd, MATCHES)
    result = replaced(e)["stdout"]
    header, *matches = result.splitlines()
    assert header == f"[carpool 50 line:match in {PATH}]"
    assert [PATH + ":" + row for row in matches] == MATCHES
    assert len(result.encode()) <= .8 * len(e["tool_response"]["stdout"].encode())


def test_native_grep_preserves_counts_and_other_fields():
    response = {"mode": "content", "numLines": 50, "filenames": [], "content": "\n".join(MATCHES)}
    e = {"tool_name": "Grep", "tool_input": {"output_mode": "content", "-n": True},
         "tool_response": response, "hook_event_name": "PostToolUse"}
    assert replaced(e) == dict(response, content=replaced(event("rg -n item", MATCHES))["stdout"])
    e["tool_input"]["-n"] = False
    assert tool_output.replace(e) is None


@pytest.mark.parametrize("cmd", [
    "cd src/app && python -m pytest -v", "python3 -m pytest -v tests 2>&1 | tail -40", "pytest -v 2>&1",
    "cd 'my project' && pytest -v | head -n 200", 'cd "a b" && pytest -v | tail -n 80', "cd ~/w && pytest -v | head -60",
])
def test_cd_prefix_and_line_limits_are_understood(cmd):
    assert replaced(event(cmd))["stdout"] == replaced(event())["stdout"]


@pytest.mark.parametrize("e", [
    None, {}, event("cat output"), event("pytest | head"), event("pytest && echo hello"),
    event("cd x && rm -rf y && pytest -v"), event("cd $HOME && pytest -v"), event("cd a && cd b && pytest -v"),
    event("pytest -v | tail -f"), event("pytest -v | grep PASSED"), event("cd x && pytest -v > out.txt"),
    event("pytest -v | tail -5; rm x"), event("pytest -v | tail -n +5"), event('cd "$(pwd)" && pytest -v'),
    event("CARPOOL_RAW=1 pytest"), event(lines=PASSES[:3]), event(interrupted=True),
    event(isImage=True), event(persistedOutputPath="out"), event(stdout={}),
    event(stdout="\x1b[0m" + "\n".join(PASSES)), event(stdout="x" * (tool_output.MAX_EVENT + 1)),
    event(lines=PASSES + ["long payload" * 2500]), event(lines=["unknown task" * 20] * 50),
    {**event(), "hook_event_name": "PostToolUseFailure"}, {**event(), "tool_name": "Read"},
])
def test_unrecognized_or_small_gain_never_replaces_output(e):
    assert tool_output.replace(e) is None


def test_installed_hook_is_isolated_and_fails_open(tmp_path):
    settings = json.loads(code.trim_args([], trim=False, compact=True)[1])
    assert set(settings) == {"hooks"}
    hook = settings["hooks"]["PostToolUse"][0]
    assert hook["matcher"] == "Bash|Grep"
    cmd = shlex.split(hook["hooks"][0]["command"])
    assert Path(cmd[-1]).is_absolute()
    (tmp_path / "json.py").write_text("raise RuntimeError('must never import from cwd')")
    for payload in ("{", "null", json.dumps(event()), json.dumps(event(lines=["ok"]))):
        p = subprocess.run(cmd, input=payload, text=True, capture_output=True, check=True, cwd=tmp_path)
        assert not p.stderr
        if payload == json.dumps(event()):
            assert json.loads(p.stdout) == tool_output.replace(event())
        else:
            assert not p.stdout


def test_flag_is_optional_and_explicit_settings_safe(monkeypatch):
    assert "hooks" not in json.loads(code.trim_args([])[1])
    assert not code.trim_args([], trim=False)
    assert "permissions" in json.loads(code.trim_args([], compact=True)[1])
    with pytest.raises(ValueError, match="custom --settings"):
        code.trim_args(["--settings=mine.json"], compact=True)
    from carpool import keepalive
    stub = []
    monkeypatch.setattr(keepalive, "run", lambda claude, extra, **kw: stub.append(extra) or 0)
    assert main(["code", "--compact-output", "--no-resends"]) == 0
    settings = json.loads(code.flag_value(stub[0], "--settings"))
    assert "hooks" in settings and "permissions" not in settings  # grouping kept, no trim
    with pytest.raises(SystemExit, match="custom --settings"):
        main(["code", "--compact-output", "--", "--settings", "mine.json"])

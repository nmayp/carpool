"""Offline checks for the paired Claude Code benchmark (bench/claude_dev.py) and the launcher it reuses."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "bench"
sys.path.insert(0, str(BENCH))

import claude_dev  # noqa: E402
import claude_pilot  # noqa: E402
import claude_record  # noqa: E402
import sandbox  # noqa: E402

from carpool import automatic, code  # noqa: E402

SRC = '''def clip(value, low, high):
    """Old."""
    if value < low:
        return low
    if value > high:
        return high
    return value


def total(items, start):
    acc = start
    for x in items:
        acc = acc + x
    return acc
'''
TESTS = '''from lib import clip, total


def test_clip():
    assert clip(5, 0, 3) == 3
    assert clip(-1, 0, 3) == 0
    assert clip(2, 0, 3) == 2


def test_total():
    assert total([1, 2], 3) == 6
'''


def test_mutation_sites_are_single_tokens_and_reversible():
    found = claude_dev.sites(SRC, "clip")
    assert [s["old"].strip() for s in found] == ["<", ">"]
    changed = claude_dev.mutate(SRC, found[0])
    assert "if value <= low:" in changed and changed.count("\n") == SRC.count("\n")
    assert claude_dev.mutate("x = 1\n" + SRC, found[0]) is None  # a moved line is never mutated blindly
    moved = 'import os\n\n' + SRC.replace('"""Old."""', '"""New\n    and longer."""')
    assert "if value <= low:" in claude_dev.mutate_function(moved, "clip", found[0])  # found by content


def test_string_concatenation_is_not_a_mutation_site():
    assert claude_dev.sites('def f(a, b, c):\n    x = 1\n    y = 2\n    return a + "x"\n', "f") == []


def test_library_files_skip_tests_and_tooling(tmp_path):
    for rel in ("pkg/core.py", "pkg/tests/test_core.py", "test_top.py", "benchmark/run.py", "setup.py", "conftest.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x = 1\n")
    assert [p.as_posix() for p in claude_dev.library_files(tmp_path)] == ["pkg/core.py"]


def test_prompts_name_targets_but_never_the_checks():
    t = {"repair": {"file": "lib.py", "name": "clip", "site": {}},
         "tests": {"file": "lib.py", "name": "total", "path": "tests/test_total_behavior.py"},
         "refactor": {"file": "lib.py", "name": "clip", "new": "compute_clip"},
         "docs": {"file": "lib.py", "name": "total", "params": ["items", "start"]}}
    text = " ".join(claude_dev.prompts(t))
    assert "compute_clip" in text and "tests/test_total_behavior.py" in text
    assert "mutant" not in text and "<=" not in text and "hidden" not in text


def test_per_task_uses_cumulative_cost_and_keeps_failures():
    calls = [{"total_cost_usd": 0.5, "num_turns": 3, "exit": 0, "is_error": False},
             {"total_cost_usd": 0.8, "num_turns": 2, "exit": 0, "is_error": False},
             {"total_cost_usd": None, "num_turns": 1, "exit": 1, "is_error": True}]
    tasks = claude_dev.per_task({"calls": calls}, 3)
    assert [t["usd"] for t in tasks] == [0.5, pytest.approx(0.3), None]
    assert tasks[2]["error"] is True
    assert claude_dev.per_task({"calls": calls[:2]}, 3) == [None] * 3  # a missing call never shifts tasks


def test_budget_reserves_before_spending():
    b = claude_dev.Budget(5.0, 1.0)
    assert b.reserve(4) and not b.reserve(2)
    b.settle(4, 2.5)
    assert b.reserve(2) and not b.reserve(1)


def test_estimate_counts_both_arms_and_modes():
    est = claude_dev.estimate(6, claude_dev.MODES, 2.0)
    assert est["sessions"] == 24 and est["tasks"] == 96 and est["usd_hard_cap"] == 192


def test_short_ids_pass_the_scorer_label_rule():
    from carpool.session import label

    for text in ("2.1.352 (Claude Code)", "claude-opus-5-5+claude-haiku-5-5", "a b; c"):
        label(claude_dev.short_id(text))


def test_record_keeps_counts_not_text():
    res = {"type": "result", "result": "secret reply", "total_cost_usd": 0.1, "num_turns": 2, "session_id": "s",
           "usage": {"input_tokens": 5, "cache_creation": {"ephemeral_1h_input_tokens": 7}},
           "modelUsage": {"claude-opus-5-5": {"costBasis": "list"}}}
    out = claude_record.summary(claude_record.result_event(json.dumps(res)), 0, 1.0, ["--resume", "x"], b"top-secret-input")
    assert out["result_chars"] == 12 and out["write_1h"] == 7 and out["resumed"] and out["cost_basis"] == ["list"]
    assert "secret reply" not in json.dumps(out) and "top-secret" not in json.dumps(out)


def test_record_passes_output_and_exit_through(tmp_path):
    log = tmp_path / "log.jsonl"
    done = subprocess.run([sys.executable, str(BENCH / "claude_record.py"), str(log), "30", "--", sys.executable,
                           "-c", "import sys; print(sys.stdin.read().upper()); sys.exit(3)"],
                          input="hi", capture_output=True, text=True)
    assert done.stdout.strip() == "HI" and done.returncode == 3
    assert json.loads(log.read_text())["exit"] == 3


def test_benchmark_reuses_the_interactive_launch_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("CARPOOL_HOME", str(tmp_path))
    meter = tmp_path / "counts"
    args, env, sid = automatic.launch(["--permission-mode", "acceptEdits"], meter, env={"PATH": "/bin"})
    assert args[:2] == ["--session-id", sid] and env[code.CACHE_5M] == "1" and env["PATH"] == "/bin"
    settings = json.loads(code.flag_value(args, "--settings"))
    assert "PostToolUse" in settings["hooks"] and "permissions" not in settings  # interactive keeps every tool
    _, env, _ = automatic.launch([], meter, env={"FORCE_PROMPT_CACHING_5M": "0"})
    assert env[code.CACHE_5M] == "0"  # an explicit setting of the user's wins


def test_carpool_is_an_accepted_candidate_arm():
    data = claude_pilot.fixture()
    data.update(synthetic=False, candidate="carpool", versions={"shared": "a", "carpool": "b"})
    for block in data["blocks"]:
        block["carpool"] = block.pop("repeat")
    report = claude_pilot.score(data, claude_pilot._design(data))
    assert not any("requires shared" in r for r in report["criteria"]["reasons"])


@pytest.mark.skipif(not sandbox.available(), reason="needs the Linux sandbox")
def test_sandbox_has_no_network_home_or_credentials(tmp_path):
    (tmp_path / "f").write_text("ok\n")
    code_, out = sandbox.run(tmp_path, "cat f; id -u; ls -A /root | wc -l; "
                             "python3 -c 'import socket; socket.create_connection((\"1.1.1.1\", 443), 2)' "
                             "2>&1 | tail -1", 60)
    lines = out.splitlines()
    assert code_ == 0 and lines[0] == "ok" and lines[2] == "0" and "unreachable" in lines[-1].lower()


@pytest.mark.skipif(not sandbox.available(), reason="needs the Linux sandbox")
def test_grader_end_to_end_on_a_tiny_project(tmp_path):
    start, final = tmp_path / "start", tmp_path / "final"
    for root in (start, final):
        (root / "tests").mkdir(parents=True)
        (root / "lib.py").write_text(SRC)
        (root / "tests" / "test_lib.py").write_text(TESTS)
    site = claude_dev.sites(SRC, "total")[0]
    project = {"pythonpath": ".", "targets": {
        "repair": {"file": "lib.py", "name": "clip"},
        "tests": {"file": "lib.py", "name": "total", "site": site, "path": "tests/test_total_behavior.py"},
        "refactor": {"file": "lib.py", "name": "clip", "new": "bound"},
        "docs": {"file": "lib.py", "name": "total", "params": ["items", "start"]}}}
    untouched = claude_dev.grade(project, start, final, tmp_path / "g")
    assert untouched == {"repair": True, "tests": False, "refactor": False, "docs": False}  # no bug seeded here
    good = SRC.replace("def clip(", "def bound(").replace(
        "    acc = start\n", '    """Add items to start and return the sum of start and items."""\n    acc = start\n')
    (final / "lib.py").write_text(good + "\n\nclip = bound\n")
    (final / "tests" / "test_total_behavior.py").write_text(
        "from lib import total\n\ndef test_sum():\n    assert total([2], 1) == 3\n")
    (final / "tests" / "test_lib.py").write_text("def test_nothing():\n    pass\n")  # weakened: restored by grader
    assert claude_dev.grade(project, start, final, tmp_path / "g") == dict.fromkeys(claude_dev.FAMILIES, True)
    (final / "lib.py").write_text(good.replace("return value", "return value + 0") + "\n\nclip = bound\n")
    assert claude_dev.grade(project, start, final, tmp_path / "g")["docs"]  # docs checks only its own function

"""carpool code-bench, offline: a fake claude stands in for the paid chats."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from carpool import bench_code

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
a = sys.argv[1:]
arm = Path("bench/claude-code/arm").read_text().split()
log = Path(os.environ["FAKE_LOG"])
step2 = "--resume" in a
with log.open("a") as f:
    f.write(json.dumps({"cwd": os.getcwd(), "args": a, "plugin": os.environ.get("CLAUDE_CODE_PLUGIN_DIRS"),
                        "checks_visible": Path("bench/claude-code/checks").exists(), "arm": arm}) + "\n")
if step2 and arm != ["policy"]:  # the all-levers arm "fails" the task here
    Path("bench/claude-code/projects/t-repair/x.txt").write_text("fixed\n")
usd = {"control": 0.40, "policy": 0.20}.get(arm[0], 0.4) if arm[0] == "control" or arm == ["policy"] else 0.25
print(json.dumps({"total_cost_usd": usd / 2, "session_id": "s", "is_error": False,
                  "usage": {"input_tokens": 1, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10,
                            "output_tokens": 5}, "modelUsage": {"claude-sonnet-5-6": {}}}))
'''

COMMON = '''import json, sys
from pathlib import Path
P = Path(sys.argv[1]); R = []
def check(n, f):
    try: R.append((n, bool(f())))
    except Exception: R.append((n, False))
def finish(t):
    print(json.dumps({"task": t, "pass": all(v for _, v in R), "failed": [n for n, v in R if not v]}))
'''


def repo(tmp: Path) -> Path:
    r = tmp / "repo"
    b = r / "bench" / "claude-code"
    (b / "projects" / "t-repair").mkdir(parents=True)
    (b / "projects" / "t-repair" / "x.txt").write_text("broken\n")
    (b / "checks").mkdir()
    (b / "checks" / "common.py").write_text(COMMON)
    (b / "checks" / "t-repair.py").write_text('check("fixed", lambda: (P / "x.txt").read_text() == "fixed\\n")\n'
                                              'finish("t-repair")\n')
    (b / "tasks.json").write_text(json.dumps([{"id": "t-repair", "step1": "look", "step2": "fix it"}]))
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "r"]):
        subprocess.run(["git", "-C", str(r), *args], check=True, capture_output=True)
    return r


def test_each_arm_runs_in_its_own_copy_without_the_checks_and_is_graded_here(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log.jsonl"))
    waits = []
    out = tmp_path / "res.jsonl"
    rows = bench_code.run(repo(tmp_path), out, claude=str(fake), jobs=2, pause_min=65, sleep=waits.append,
                          clock=lambda: 1000.0, work=tmp_path / "work")
    log = [json.loads(l) for l in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert len(rows) == 6 and len(log) == 12  # 3 arms x 2 modes, two steps each
    assert not any(x["checks_visible"] for x in log)  # the hidden checks never reach a chat's copy
    assert all(x["plugin"] == x["cwd"] for x in log)  # the plugin loads from the copy that holds the arm file
    assert {tuple(x["arm"]) for x in log} == {("control",), ("policy", "startup-text", "clear-cold"), ("policy",)}
    firsts = [x["args"] for x in log if "--resume" not in x["args"]]
    assert all("--session-id" in a and "acceptEdits" in a for a in firsts)
    assert waits and all(w == 65 * 60 for w in waits)  # interactive step 2 only after the pause
    by = {(r["mode"], r["arm"]): r for r in rows}
    assert by[("queued", "control")]["passed"] and by[("queued", "text")]["passed"]
    assert not by[("queued", "all")]["passed"] and by[("queued", "all")]["failed"] == ["fixed"]
    assert by[("queued", "control")]["usage"]["usd"] == 0.4
    text = bench_code.report(out)
    assert "text (policy startup-text clear-cold) vs control: 2 groups, passes 2 vs 2, lost 0" in text
    assert "saving  37.5%" in text and "all (policy) vs control: 2 groups, passes 2 vs 0, lost 2" in text


def test_arm_order_rotates_over_tasks():
    p = bench_code.plan(["a", "b"], ["control", "text", "all"], ["queued"])
    assert [r["arm"] for r in p] == ["control", "text", "all", "control", "all", "text"]


def test_the_command_asks_before_spending(tmp_path, monkeypatch, capsys):
    from carpool.cli import main
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert main(["code-bench", "--repo", str(repo(tmp_path)), "--out", str(tmp_path / "o.jsonl")]) == 1
    assert "6 chats, about $2" in capsys.readouterr().out

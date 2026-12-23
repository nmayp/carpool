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
    pins = {json.loads(a[a.index("--settings") + 1])["env"]["FORCE_PROMPT_CACHING_5M"] for a in (x["args"] for x in log)}
    assert pins == {"0"}  # every arm pins the 1-hour cache, whatever your own settings say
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


HIDDEN = '''import unittest
from two import double


class DoubleTest(unittest.TestCase):
    def test_one(self):
        self.assertEqual(double(1), 2)

    def test_zero(self):
        self.assertEqual(double(0), 0)

    def test_negative(self):
        self.assertEqual(double(-3), -6)
'''


def test_an_exercise_is_graded_on_its_full_tests_in_a_copy(tmp_path):
    root = Path(__file__).resolve().parent.parent
    proj, hidden = tmp_path / "proj", tmp_path / "hidden"
    proj.mkdir()
    hidden.mkdir()
    (hidden / "two_test.py").write_text(HIDDEN)
    (proj / "two_test.py").write_text(HIDDEN.split("    def test_negative")[0])  # the chat saw two of three
    (proj / "two.py").write_text("def double(n):\n    return n + n if n >= 0 else 0\n")  # passes what it saw
    run = [sys.executable, "-I", str(root / "bench/claude-code/checks/exercism_run.py"), str(proj), "ex-two",
           str(hidden)]
    out = json.loads(subprocess.run(run, capture_output=True, text=True).stdout)
    assert out == {"task": "ex-two", "pass": False, "failed": ["two_test.DoubleTest.test_negative"]}
    assert (proj / "two_test.py").read_text() != HIDDEN  # the project itself is left as it was
    (proj / "two.py").write_text("def double(n):\n    return 2 * n\n")
    assert json.loads(subprocess.run(run, capture_output=True, text=True).stdout)["pass"] is True


def test_tasks_pick_the_pilot_by_default():
    specs = [{"id": "ledger-repair"}, {"id": "ex-two", "kind": "exercism", "family": "easy"}]
    assert bench_code.pick(specs, ()) == ["ledger-repair"]
    assert bench_code.pick(specs, ["exercism"]) == ["ex-two"]
    assert bench_code.pick(specs, ["all"]) == ["ledger-repair", "ex-two"]
    assert [bench_code.family(s) for s in specs] == ["repair", "easy"]


def test_code_bench_grades_an_exercise_from_the_repos_hidden_tests(tmp_path):
    root = Path(__file__).resolve().parent.parent
    checks = tmp_path / "bench/claude-code/checks"
    (checks / "exercism/two").mkdir(parents=True)
    (checks / "exercism_run.py").write_text((root / "bench/claude-code/checks/exercism_run.py").read_text())
    (checks / "exercism/two/two_test.py").write_text(HIDDEN)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "two.py").write_text("def double(n):\n    return n\n")
    got = bench_code.grade(tmp_path, "ex-two", proj, "exercism")
    assert got["pass"] is False and set(got["failed"]) == {"two_test.DoubleTest.test_one",
                                                            "two_test.DoubleTest.test_negative"}


def test_a_frozen_plan_replays_its_own_chats_and_counts_exercises(tmp_path, monkeypatch):
    """A plan line names its pair, arm, mode and the exercises it is graded on; all5m alone writes 5-minute caches."""
    fake = tmp_path / "claude"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log.jsonl"))
    r = repo(tmp_path)
    b = r / "bench" / "claude-code"
    (b / "projects" / "t-other").mkdir()
    (b / "projects" / "t-other" / "x.txt").write_text("fine\n")
    (b / "checks" / "t-other.py").write_text('check("fine", lambda: (P / "x.txt").read_text() == "fine\\n")\n'
                                             'finish("t-other")\n')
    (b / "tasks.json").write_text(json.dumps([{"id": "t-repair", "step1": "look", "step2": "fix it"},
                                              {"id": "t-other", "step1": "-", "step2": "-"}]))
    for args in (["add", "-A"], ["-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "two"]):
        subprocess.run(["git", "-C", str(r), *args], check=True, capture_output=True)
    plan = tmp_path / "plan.jsonl"
    plan.write_text("".join(json.dumps({"pair": "chain-1", "family": "lean-long", "mode": "queued", "arm": arm,
                                        "tasks": ["t-repair", "t-other"], "step1": "both, one then the other",
                                        "step2": "check both"}) + "\n" for arm in ("lean", "all5m")))
    out = tmp_path / "res.jsonl"
    rows = bench_code.run(r, out, claude=str(fake), jobs=2, sleep=lambda s: None, clock=lambda: 1000.0,
                          work=tmp_path / "work", plan_rows=bench_code.load_plan(plan))
    log = [json.loads(l) for l in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert {x["args"][x["args"].index("-p") + 1] for x in log} == {"both, one then the other", "check both"}
    pin = {tuple(x["arm"]): json.loads(x["args"][x["args"].index("--settings") + 1])["env"] for x in log}
    assert pin == {("policy", "startup-audit", "startup-text"): {"FORCE_PROMPT_CACHING_5M": "0"},
                   ("policy",): {"FORCE_PROMPT_CACHING_5M": "1"}}
    by = {x["arm"]: x for x in rows}
    assert by["lean"]["grades"] == {"t-repair": True, "t-other": True} and by["lean"]["family"] == "lean-long"
    assert by["all5m"]["grades"] == {"t-repair": False, "t-other": True} and not by["all5m"]["passed"]
    text = bench_code.report(out)
    assert "all5m (policy, 5-minute cache) vs lean: 1 groups, passes 2 vs 1, lost 1" in text
    assert "vs control" not in text  # no control chats in this plan


def test_a_plan_with_an_unknown_arm_is_refused(tmp_path, capsys):
    from carpool.cli import main
    plan = tmp_path / "p.jsonl"
    plan.write_text(json.dumps({"pair": "a", "family": "f", "mode": "queued", "arm": "fast", "tasks": ["t-repair"],
                                "step1": "x", "step2": "y"}) + "\n")
    assert main(["code-bench", "--repo", str(repo(tmp_path)), "--plan", str(plan), "--yes"]) == 2
    assert "fast" in capsys.readouterr().err


OPEN = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
a = sys.argv[1:]
arm = Path("bench/claude-code/arm").read_text().split()
with Path(os.environ["FAKE_LOG"]).open("a") as f:
    f.write(json.dumps({"process": True, "args": a, "home": os.environ.get("CARPOOL_HOME")}) + "\n")
turns = 0
for line in sys.stdin:
    msg = json.loads(line)
    assert msg["type"] == "user" and msg["message"]["role"] == "user"
    turns += 1
    if turns == 1:
        Path("bench/claude-code/projects/t-repair/x.txt").write_text("fixed\n")
        if arm == ["policy"]:  # keep-warm refreshed once while the chat was idle
            with (Path(os.environ["CARPOOL_HOME"]) / "keep-warm-log.jsonl").open("a") as f:
                f.write(json.dumps({"at": "t", "n": 1, "read": 100000, "write": 0, "in": 50, "out": 10}) + "\n")
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}))
    # one process: each result's model usage is the whole chat's so far
    m = {"inputTokens": 0, "cacheReadInputTokens": 0, "cacheCreationEphemeral5mInputTokens": 0,
         "cacheCreationEphemeral1hInputTokens": 0, "cacheCreationInputTokens": 0, "outputTokens": 0,
         "costUSD": 0.1 * turns}
    if arm == ["policy"]:
        m.update(cacheCreationEphemeral5mInputTokens=40000 * turns, cacheCreationInputTokens=40000 * turns)
    else:
        m.update(cacheCreationEphemeral1hInputTokens=25000 * turns, cacheCreationInputTokens=25000 * turns)
    print(json.dumps({"type": "result", "total_cost_usd": 0.1 * turns, "is_error": False,
                      "usage": {"input_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 10,
                                "output_tokens": 5}, "modelUsage": {"claude-sonnet-5-6": m}}), flush=True)
"""


def test_an_open_chat_keeps_one_process_through_its_pause_and_counts_keep_warms_refreshes(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text(OPEN)
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log.jsonl"))
    waits, out = [], tmp_path / "res.jsonl"
    rows = bench_code.run(repo(tmp_path), out, arms=["lean", "all5m"], modes=["open"], claude=str(fake), jobs=2,
                          sleep=waits.append, clock=lambda: 1000.0, work=tmp_path / "work", open_min=30)
    log = [json.loads(l) for l in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert len(log) == 2 and all("stream-json" in x["args"] for x in log)  # one process a chat, both steps in it
    assert len({x["home"] for x in log}) == 2  # each chat its own keep-warm log
    assert waits == [30 * 60, 30 * 60]  # the pause runs with the process open
    by = {r["arm"]: r for r in rows}
    assert by["lean"]["refreshes"] == {"n": 0, "usd": 0.0} and by["lean"]["usage"]["usd"] == 0.2  # the last result's
    # one refresh, priced at the chat's own rate per input token: $0.2 for 100,000 units (80,000 5-minute writes)
    rate = 0.2 / (1.25 * 80000)
    assert by["all5m"]["refreshes"]["n"] == 1
    assert abs(by["all5m"]["refreshes"]["usd"] - rate * (50 + 10000 + 50)) < 1e-9
    assert abs(by["all5m"]["usage"]["usd"] - (0.2 + rate * 10100)) < 1e-6
    assert all(r["passed"] for r in rows)
    assert "all5m" in bench_code.report(out)


ROOT = Path(__file__).resolve().parents[1]


def test_every_published_frozen_plan_loads_with_its_pairs_and_commits():
    """The full run's plan names one task a line and no pair; v5's and v6's name a pair and its exercises."""
    for path, chats, pairs in (("results/claude-code-full/frozen/runplan.jsonl", 310, 155),
                               ("results/claude-code-universal/frozen/v5/runplan-univ.jsonl", 60, 30),
                               ("results/claude-code-universal/frozen/v6/runplan-v6.jsonl", 40, 20),
                               ("results/keep-warm/frozen/runplan-v7.jsonl", 20, 10)):
        rows = bench_code.load_plan(ROOT / path)
        assert len(rows) == chats and len({r["group"] for r in rows}) == pairs, path
        assert all(r["sha"] and r["tasks"] and r["step1"] and r["step2"] for r in rows), path
        assert all(sorted(r["arm"] for r in rows if r["group"] == g) != [] for g in {r["group"] for r in rows})
        assert {len({r["arm"] for r in rows if r["group"] == g}) for g in {r["group"] for r in rows}} == {2}, path


def test_published_code_copies_the_commit_a_plan_names(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log.jsonl"))
    r = repo(tmp_path)
    old = subprocess.run(["git", "-C", str(r), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    (r / "bench" / "claude-code" / "projects" / "t-repair" / "new.txt").write_text("only in the newer commit\n")
    for args in (["add", "-A"], ["-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "newer"]):
        subprocess.run(["git", "-C", str(r), *args], check=True, capture_output=True)
    plan = tmp_path / "plan.jsonl"
    plan.write_text("".join(json.dumps({"chat": i + 1, "task": "t-repair", "family": "project", "mode": "queued",
                                        "arm": arm, "sha": old, "step1": "look", "step2": "fix it"}) + "\n"
                            for i, arm in enumerate(("control", "all"))))
    chats = bench_code.load_plan(plan)
    rows = bench_code.run(r, tmp_path / "res.jsonl", claude=str(fake), jobs=2, sleep=lambda s: None,
                          clock=lambda: 1000.0, work=tmp_path / "work", plan_rows=chats, published_code=True)
    assert {x["arm"] for x in rows} == {"control", "all"} and {x["commit"] for x in rows} == {old}
    for x in chats:
        d = Path(x["dir"]) / "bench" / "claude-code"
        assert not (d / "projects" / "t-repair" / "new.txt").exists()  # the plan's commit, not HEAD
        assert not (d / "checks").exists()
    chats = bench_code.load_plan(plan)
    rows = bench_code.run(r, tmp_path / "res2.jsonl", claude=str(fake), jobs=2, sleep=lambda s: None,
                          clock=lambda: 1000.0, work=tmp_path / "work2", plan_rows=chats)
    assert all((Path(x["dir"]) / "bench/claude-code/projects/t-repair/new.txt").exists() for x in chats)  # HEAD
    assert all("commit" not in x for x in rows)


def test_published_code_needs_a_plan_that_names_commits(tmp_path, capsys):
    plan = tmp_path / "plan.jsonl"
    plan.write_text(json.dumps({"pair": "p", "family": "f", "mode": "queued", "arm": "lean", "tasks": ["t"],
                                "step1": "a", "step2": "b"}) + "\n")
    from carpool.cli import main
    assert main(["code-bench", "--plan", str(plan), "--published-code", "--out", str(tmp_path / "o.jsonl")]) == 2
    assert "names each chat's commit" in capsys.readouterr().err


def test_the_unbranched_arm_snapshots_have_the_tree_of_a_public_commit(tmp_path):
    """5adbf7d (control) and 9fae28c (all) are no branch's: a copy of c33f550 with their arm has their exact tree."""
    def have(c):
        return subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{c}^{{commit}}"],
                              capture_output=True).returncode == 0
    import pytest
    if not all(have(c) for c in [*bench_code.SAME_TREE, *bench_code.SAME_TREE.values()]):
        pytest.skip("this checkout lacks the published commits (a shallow clone)")
    for sha, base in bench_code.SAME_TREE.items():
        arm = subprocess.run(["git", "-C", str(ROOT), "show", f"{sha}:bench/claude-code/arm"], capture_output=True,
                             text=True, check=True).stdout.strip()
        name = {"control": "control", "policy": "all"}[arm]
        d = bench_code.copy(ROOT, name, tmp_path / name, base)
        tree = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD^{tree}"], capture_output=True, text=True).stdout
        want = subprocess.run(["git", "-C", str(ROOT), "rev-parse", f"{sha}^{{tree}}"], capture_output=True,
                              text=True).stdout
        assert tree == want, sha


def test_keep_warms_frozen_plan_replays_in_open_mode_with_the_5_minute_arm():
    rows = bench_code.load_plan(ROOT / "results/keep-warm/frozen/runplan-v7.jsonl")
    assert {r["mode"] for r in rows} == {"open"} and {r["arm"] for r in rows} == {"lean", "all5m"}
    assert {r["sha"][:7] for r in rows if r["arm"] == "all5m"} == {"fbc4f2c"}


def test_report_without_results_says_so(tmp_path, capsys):
    from carpool.cli import main
    assert main(["code-bench", "--report", "--out", str(tmp_path / "none.jsonl")]) == 1
    assert "run the bench" in capsys.readouterr().err

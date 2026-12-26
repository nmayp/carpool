"""`carpool code` and `carpool savings` without a path, offline: a fake `claude` writes logs the way Claude Code does."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from carpool import code
from carpool.cli import main

ROOT = Path(__file__).resolve().parents[1]

FAKE = r'''
import json, os, re, sys
from pathlib import Path
args = sys.argv[1:]
prompt = sys.stdin.read()
sid = args[args.index("--session-id") + 1] if "--session-id" in args else args[args.index("--resume") + 1]
config = Path(os.environ["CLAUDE_CONFIG_DIR"])
with open(config / "calls.jsonl", "a") as f:
    f.write(json.dumps({"args": args, "carpool_code": os.environ.get("CARPOOL_CODE"),
                        "cache_5m": os.environ.get("FORCE_PROMPT_CACHING_5M"), "redo": prompt.startswith("[carpool check]"),
                        "redo_ok": "Do not weaken, skip or delete the check" in prompt and "1 failed" in prompt}) + "\n")
if "CRASH" in prompt:
    sys.exit(1)
# a task with BREAK leaves the code broken, the redo fixes it; a task with STUBBORN stays broken
if "BREAK" in prompt or "STUBBORN" in prompt:
    Path("broken").touch()
if "STUBBORN" in prompt:
    Path("stubborn").touch()
if prompt.startswith("[carpool check]") and not Path("stubborn").exists():
    Path("broken").unlink(missing_ok=True)
log = config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()) / (sid + ".jsonl")
if "--resume" in args and not log.exists():
    print("No conversation found", file=sys.stderr); sys.exit(1)
if "--session-id" in args and log.exists():
    print("Session ID already in use", file=sys.stderr); sys.exit(1)
log.parent.mkdir(parents=True, exist_ok=True)
before = log.read_text().count('"assistant"') if log.exists() else 0
with open(log, "a") as f:
    f.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
    for k in range(3):
        n = before + k
        first = n == 0
        usage = {"input_tokens": 2, "cache_creation_input_tokens": 12000 if first else 1500,
                 "cache_read_input_tokens": 9000 if first else 21000 + 1500 * n, "output_tokens": 300}
        f.write(json.dumps({"type": "assistant", "message": {"id": f"{sid}-{n}", "model": "claude-opus-5-5",
                                                               "usage": usage, "content": []}}) + "\n")
failed = "FAIL" in prompt
# like Claude Code, the cost reported after a resumed task is the conversation's cost so far
cost = 0.05 + 0.02 * (before // 3)
print(json.dumps({"type": "result", "subtype": "error_during_execution" if failed else "success",
                  "is_error": failed, "result": "" if failed else "Changed one line.", "session_id": sid,
                  "total_cost_usd": cost}))
sys.exit(1 if failed else 0)
'''


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A project folder, a Claude config dir, a Carpool state dir and the fake claude."""
    project, config, state = tmp_path / "my project_1", tmp_path / "config", tmp_path / "state"
    for p in (project, config):
        p.mkdir()
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    monkeypatch.setenv("CARPOOL_HOME", str(state))
    monkeypatch.chdir(project)
    return {"project": project, "config": config, "state": state,
            "claude": f"{sys.executable} {fake}"}


CHECK = r'''
import os, sys
with open("checks.log", "a") as f:
    f.write("x")
if os.path.exists("broken"):
    print("SECRET-CHECK-OUTPUT\n" * 50 + "tests: 1 failed")
    sys.exit(3)
'''


def check_command(box):
    script = box["project"].parent / "check_script.py"
    script.write_text(CHECK)
    return f"{sys.executable} {script}"


def checks_run(box):
    log = box["project"] / "checks.log"
    return len(log.read_text()) if log.exists() else 0


def calls(box):
    return [json.loads(l) for l in (box["config"] / "calls.jsonl").read_text().splitlines()]


def session_of(args):
    return args[args.index("--session-id") + 1] if "--session-id" in args else args[args.index("--resume") + 1]


def test_tasks_run_one_after_another_in_one_conversation(box, capsys):
    assert main(["code", "fix a", "fix b", "fix c", "--claude", box["claude"]]) == 0
    out = capsys.readouterr().out
    c = calls(box)
    assert len(c) == 3 and "--session-id" in c[0]["args"] and all("--resume" in x["args"] for x in c[1:])
    assert len({session_of(x["args"]) for x in c}) == 1
    assert all(x["args"][x["args"].index("--permission-mode") + 1] == "acceptEdits" for x in c)
    assert all(x["args"][x["args"].index("--output-format") + 1] == "json" for x in c)
    assert all(x["carpool_code"] == "1" for x in c)
    assert "[1/3] fix a" in out and "Changed one line." in out
    assert [l.strip() for l in out.splitlines() if "at list price" in l] == [
        "done, $0.050 at list price", "done, $0.020 at list price", "done, $0.020 at list price"]
    assert "3 tasks: 3 done, 0 failed, in 1 conversation." in out
    assert "3 tasks in one conversation" in out and "Estimated grouping effect" in out and "% ± " in out
    assert out.rstrip().splitlines()[-1].startswith("Note: ")  # models other than the tested one get a note


def test_the_saved_run_holds_no_task_text_and_savings_reads_it(box, capsys):
    main(["code", "secret task one", "secret task two", "--claude", box["claude"]])
    first = capsys.readouterr().out
    state = (box["state"] / "last-code-run.json").read_text()
    assert "secret" not in state
    record = json.loads(state)
    assert record["format"] == "carpool-code/1" and record["chats"][0]["tasks"] == 2
    assert main(["savings"]) == 0
    again = capsys.readouterr().out
    assert again.strip() and again.strip() in first
    assert main(["savings", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d[0]["tasks"] == 2 and d[0]["result"]["format"] == "carpool-savings/1"


def test_latest_reads_the_newest_conversation_of_this_folder(box, capsys):
    main(["code", "x1", "x2", "--claude", box["claude"], "--no-savings"])
    main(["code", "y1", "y2", "y3", "--claude", box["claude"], "--no-savings"])
    capsys.readouterr()
    newest = code.transcript_path(session_of(calls(box)[-1]["args"]), box["project"])
    os.utime(newest, (2e9, 2e9))
    assert main(["savings", "--latest"]) == 0
    assert capsys.readouterr().out.startswith("3 tasks in one conversation")
    with pytest.raises(SystemExit, match="not both"):
        main(["savings", str(newest), "--latest"])


def test_one_task_can_change_settings_but_cannot_estimate_grouping(box, capsys):
    assert main(["code", "just one", "--claude", box["claude"]]) == 0
    out = capsys.readouterr().out
    assert len(calls(box)) == 1 and "One task. No conversation reuse to estimate." in out
    assert "Requested · startup trim on · cache 5m" in out and "unmeasured" in out


def test_a_new_conversation_every_max_per_chat_tasks(box, capsys):
    assert main(["code", *"abcde", "--max-per-chat", "2", "--claude", box["claude"]]) == 0
    out = capsys.readouterr().out
    ids = [session_of(x["args"]) for x in calls(box)]
    assert ids[0] == ids[1] != ids[2] == ids[3] != ids[4]
    assert "in 3 conversations" in out and "Conversation 3 of 3: One task" in out


def test_a_failed_task_is_reported_and_the_rest_continue_in_the_same_conversation(box, capsys):
    assert main(["code", "a", "b FAIL", "c", "--claude", box["claude"]]) == 1
    out = capsys.readouterr().out
    c = calls(box)
    assert len({session_of(x["args"]) for x in c}) == 1 and "failed (error_during_execution)" in out
    assert "3 tasks: 2 done, 1 failed" in out


def test_a_task_that_dies_before_its_conversation_is_saved_starts_the_next_one_afresh(box, capsys):
    assert main(["code", "CRASH", "b", "c", "--claude", box["claude"]]) == 1
    c = calls(box)
    assert "--session-id" in c[0]["args"] and "--session-id" in c[1]["args"] and "--resume" in c[2]["args"]
    assert session_of(c[0]["args"]) != session_of(c[1]["args"]) == session_of(c[2]["args"])
    out = capsys.readouterr().out
    assert "failed (exit 1)" in out and "Incomplete or changed run" in out


def test_options_after_double_dash_go_to_claude(box, capsys):
    assert main(["code", "a", "--claude", box["claude"], "--", "--permission-mode", "plan", "--model", "m"]) == 0
    args = calls(box)[0]["args"]
    assert args.count("--permission-mode") == 1 and args[args.index("--permission-mode") + 1] == "plan"
    assert args[args.index("--model") + 1] == "m" and args.index("--permission-mode") < args.index("--model")
    with pytest.raises(SystemExit, match="--resume is set by carpool code"):
        main(["code", "a", "--claude", box["claude"], "--", "--resume", "x"])
    with pytest.raises(SystemExit, match="--check only apply when tasks are given"):
        main(["code", "--claude", box["claude"], "--check", "true"])
    with pytest.raises(SystemExit, match="--trim and --keep-thinking only apply to the interactive chat"):
        main(["code", "a", "--claude", box["claude"], "--trim"])


def test_savings_with_no_run_yet_says_what_to_do(box):
    with pytest.raises(SystemExit, match="no `carpool code` run found"):
        main(["savings"])


def test_interrupt_keeps_what_ran(tmp_path):
    class Done:
        returncode, stdout = 0, json.dumps({"type": "result", "subtype": "success", "result": "ok"})

    seen = []

    def runner(cmd, prompt):
        seen.append(prompt)
        if len(seen) == 2:
            raise KeyboardInterrupt
        return Done()

    env = {"CLAUDE_CONFIG_DIR": str(tmp_path / "config"), "CARPOOL_HOME": str(tmp_path / "state")}
    record = code.run(["a", "b", "c"], runner=runner, env=env, out=open(os.devnull, "w"))
    assert record["interrupted"] and len(seen) == 2 and code.state_path(env).is_file()


def test_tasks_file_formats():
    assert code.read_tasks_file("fix a\n\n# a comment\nfix b\n") == ["fix a", "fix b"]
    assert code.read_tasks_file("fix a\nwith detail\n---\n# skip\nfix b\n---\n") == ["fix a\nwith detail", "fix b"]


def test_project_folder_name_matches_claude_code(tmp_path):
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path)}
    assert code.project_dir("/a/b_c.d e", env) == tmp_path / "projects" / "-a-b-c-d-e"


def test_prompt_hook_is_quiet_for_carpool_code_tasks(tmp_path):
    hook = ROOT / "hooks" / "prompt_hint.py"
    event = json.dumps({"prompt": "Fix each of the 5 failing tests in tests/.", "hook_event_name": "UserPromptSubmit"})
    base = {"PATH": os.environ["PATH"], "CLAUDE_PLUGIN_DATA": str(tmp_path), "HOME": str(tmp_path)}
    loud = subprocess.run([sys.executable, str(hook)], input=event, capture_output=True, text=True, env=base)
    quiet = subprocess.run([sys.executable, str(hook)], input=event, capture_output=True, text=True,
                           env={**base, "CARPOOL_CODE": "1"})
    assert "carpool:" in loud.stdout and quiet.stdout.strip() == ""


def test_the_prompt_cache_is_kept_for_five_minutes_unless_asked_for_the_hour(box, monkeypatch, capsys):
    main(["code", "a", "b", "--claude", box["claude"], "--no-savings"])
    assert [x["cache_5m"] for x in calls(box)] == ["1", "1"]
    assert json.loads((box["state"] / "last-code-run.json").read_text())["cache"] == "5m"
    monkeypatch.setenv("FORCE_PROMPT_CACHING_5M", "1")
    main(["code", "c", "--claude", box["claude"], "--no-savings", "--long-cache"])
    assert calls(box)[-1]["cache_5m"] is None
    assert json.loads((box["state"] / "last-code-run.json").read_text())["cache"] == "client default"


def test_a_passing_check_means_no_redo(box, capsys):
    assert main(["code", "a", "b", "--claude", box["claude"], "--check", check_command(box)]) == 0
    out = capsys.readouterr().out
    assert len(calls(box)) == 2 and checks_run(box) == 3 and out.count("check passed") == 2  # once before task 1
    assert "Check: 0 tasks fixed on a redo, 0 still failing." in out


def test_a_failing_check_gets_one_redo_in_the_same_conversation_and_counts_under_its_task(box, capsys):
    secret = check_command(box)
    assert main(["code", "a BREAK secret", "b", "--claude", box["claude"], "--check", secret]) == 0
    out = capsys.readouterr().out
    c = calls(box)
    assert [x["redo"] for x in c] == [False, True, False]
    assert c[1]["redo_ok"] and "--resume" in c[1]["args"] and len({session_of(x["args"]) for x in c}) == 1
    assert checks_run(box) == 4  # before any task, task a, a again after the redo, task b
    assert "check failed (exit 3)" in out and "redo done, $0.020 at list price" in out
    assert "check passed after the redo" in out and "2 tasks: 2 done, 0 failed" in out
    assert "Check: 1 task fixed on a redo, 0 still failing." in out
    state = (box["state"] / "last-code-run.json").read_text()
    assert "secret" not in state and "SECRET" not in state and "check_script" not in state
    chat = json.loads(state)["chats"][0]
    assert (chat["tasks"], chat["done"], chat["redone"], chat["check_failed"], chat["checks_passed"]) == (2, 2, 1, 0, 1)
    from carpool.savings import read_transcript
    per_task = read_transcript(chat["transcript"], merge_followups=False)["tasks"]  # as carpool code reads its own run
    assert [len(t) for t in per_task] == [6, 3]  # the redo's calls belong to task a
    assert "2 tasks in one conversation" in out


def test_a_check_that_still_fails_after_the_redo_fails_the_task_and_stops_the_run(box, capsys):
    assert main(["code", "a STUBBORN", "b", "c", "--claude", box["claude"], "--check", check_command(box)]) == 1
    out = capsys.readouterr().out
    assert [x["redo"] for x in calls(box)] == [False, True]  # one redo only, then nothing builds on broken code
    assert "check still fails; stopping" in out and "1 task: 0 done, 1 failed" in out
    assert "Check: 0 tasks fixed on a redo, 1 still failing. Stopped there: 2 tasks not sent." in out


def test_a_check_that_already_fails_is_refused_before_any_task(box, capsys):
    (box["project"] / "broken").touch()
    with pytest.raises(SystemExit, match="the check fails before any task ran"):
        main(["code", "a", "--claude", box["claude"], "--check", check_command(box)])
    assert not (box["config"] / "calls.jsonl").exists()


def test_a_failed_task_is_not_checked(box, capsys):
    assert main(["code", "a FAIL", "--claude", box["claude"], "--check", check_command(box)]) == 1
    assert checks_run(box) == 1 and len(calls(box)) == 1  # only the check before the task


def test_cheap_tries_low_effort_first_and_redoes_at_your_effort_or_the_default(box, capsys):
    main(["code", "a BREAK", "b", "--claude", box["claude"], "--check", check_command(box), "--cheap"])
    c = calls(box)
    effort = lambda x: [x["args"][i + 1] for i, f in enumerate(x["args"]) if f == "--effort"]
    assert [effort(x) for x in c] == [["low"], ["medium"], ["low"]]
    (box["project"] / "broken").unlink(missing_ok=True)
    main(["code", "a BREAK", "--claude", box["claude"], "--check", check_command(box), "--cheap",
          "--", "--effort", "high"])
    assert [effort(x) for x in calls(box)[3:]] == [["low"], ["high"]]
    assert json.loads((box["state"] / "last-code-run.json").read_text())["cheap"] is True


def test_first_model_tries_the_cheaper_model_first_and_redoes_on_yours(box, capsys):
    main(["code", "a BREAK", "--claude", box["claude"], "--check", check_command(box), "--first-model", "small",
          "--", "--model=big"])
    model = lambda x: [x["args"][i + 1] for i, f in enumerate(x["args"]) if f == "--model"] + [
        f.split("=", 1)[1] for f in x["args"] if f.startswith("--model=")]
    assert [model(x) for x in calls(box)] == [["small"], ["big"]]


def test_cheaper_first_tries_need_a_check_and_first_model_needs_your_model(box):
    with pytest.raises(SystemExit, match="need --check"):
        main(["code", "a", "--claude", box["claude"], "--cheap"])
    with pytest.raises(SystemExit, match="need --check"):
        main(["code", "a", "--claude", box["claude"], "--first-model", "small", "--", "--model", "big"])
    with pytest.raises(SystemExit, match="needs your normal model"):
        main(["code", "a", "--claude", box["claude"], "--check", "true", "--first-model", "small"])


def test_redo_message_keeps_the_end_of_the_output_and_says_not_to_weaken_the_check():
    output = "\n".join(f"line {i} " + "x" * 200 for i in range(100))
    message = code.redo_message("pytest -q", 1, output)
    assert message.startswith("[carpool check]") and "`pytest -q` failed (exit 1)" in message
    assert "line 99" in message and "line 59 " not in message and "line 99" in message
    assert len(message) < code.TAIL_CHARS + 400 and "Do not weaken, skip or delete the check" in message
    assert "no result within" in code.redo_message("slow", None, "")
    short = code.redo_message("check", 2, "\n".join(f"row {i}" for i in range(100)))
    assert "row 60" in short and "row 99" in short and "row 59\n" not in short


def test_a_check_that_runs_too_long_is_a_failure(tmp_path):
    slow = f"{sys.executable} -c \"import time; print('started', flush=True); time.sleep(10)\""
    code_, _ = code.run_check(slow, tmp_path, dict(os.environ), 0.5)
    assert code_ is None
    assert code.run_check(f"{sys.executable} -c \"print('ok')\"", tmp_path, dict(os.environ), 30) == (0, "ok\n")


def _settings(args):
    return [args[i + 1] for i, a in enumerate(args) if a == "--settings"]


def test_the_start_up_trim_is_passed_to_every_task_unless_turned_off_or_given_by_you(box, capsys):
    assert main(["code", "a", "b", "--claude", box["claude"]]) == 0
    c = calls(box)
    assert _settings(c[0]["args"]) == _settings(c[1]["args"])
    assert "PostToolUse" in json.loads(_settings(c[0]["args"])[0])["hooks"]
    trim = json.loads(_settings(c[0]["args"])[0])
    assert sorted(trim["permissions"]["deny"]) == ["ListAgents", "ReportFindings", "ScheduleWakeup", "Workflow"]
    assert trim["skillListingMaxDescChars"] == 150
    assert code.last_run()["trim"] is True and "Smaller start-up block: on." in capsys.readouterr().out
    (box["config"] / "calls.jsonl").unlink()
    assert main(["code", "a", "--no-trim", "--claude", box["claude"]]) == 0
    assert _settings(calls(box)[0]["args"]) == [] and code.last_run()["trim"] is False
    assert "Smaller start-up block" not in capsys.readouterr().out
    (box["config"] / "calls.jsonl").unlink()
    assert main(["code", "a", "--claude", box["claude"], "--", "--settings", "mine.json"]) == 0
    assert _settings(calls(box)[0]["args"]) == ["mine.json"] and code.last_run()["trim"] is False


def test_trim_args_keeps_your_own_settings():
    assert code.trim_args(["--settings=x.json"]) == ["--settings=x.json"]
    assert code.trim_args([])[0] == "--settings" and json.loads(code.trim_args([])[1]) == code.TRIM_SETTINGS


def test_compact_output_is_explicit_and_never_blends_into_trial(box):
    from carpool import experiment
    experiment.start(30)
    assert main(["code", "--compact-output", "--no-trim", "--claude", box["claude"], "task"]) == 0
    call = json.loads((box["config"] / "calls.jsonl").read_text())
    settings = json.loads(call["args"][call["args"].index("--settings") + 1])
    assert list(settings) == ["hooks"]
    assert code.last_run()["compact"] and not code.last_run()["trim"]
    # Exercise the otherwise eligible path with the standard executable name.
    def runner(cmd, prompt):
        assert json.loads(cmd[cmd.index("--settings") + 1])["hooks"]
        return subprocess.CompletedProcess(cmd, 0, '{"type":"result","total_cost_usd":0.1}')

    record = code.run(["test"], runner=runner, compact=True, enroll=True)
    assert "unmeasured" in code.summary(record)
    assert not experiment.snapshot()["sessions"]


def test_a_permission_mode_set_in_claude_codes_settings_stays_the_persons(tmp_path):
    from carpool.code import claude_args
    home, cwd = tmp_path / "home", tmp_path / "proj"
    assert claude_args([], cwd, home)[:2] == ["--permission-mode", "acceptEdits"]  # none set: a headless run can edit
    assert claude_args(["--permission-mode", "plan"], cwd, home) == ["--permission-mode", "plan"]
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text('{"permissions": {"defaultMode": "default"}}')
    assert "--permission-mode" not in claude_args([], cwd, home)  # Claude Code applies the person's own mode
    (cwd / ".claude").mkdir(parents=True)
    (cwd / ".claude" / "settings.local.json").write_text("not json")
    assert "--permission-mode" not in claude_args([], cwd, home)

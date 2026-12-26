"""`carpool code`: several coding tasks in one Claude Code conversation, one after another, then the saving.

    carpool code "fix the login bug" "add a dark mode toggle" "update the README"
    carpool code --file tasks.txt -- --allowedTools Bash
    carpool code                      # no tasks: interactive Claude Code with a local usage report

Each task is sent only after the previous one has finished, as its own message in the same conversation
(`claude -p --session-id ID` for the first, `claude -p --resume ID` for the rest), so later tasks reuse what the
earlier ones read. Even a single task gets the chosen startup and cache settings. A new conversation starts every 12 tasks, the most that
`carpool savings` was tested on. Anything after `--` goes to `claude` unchanged.

Claude Code is asked to keep its prompt cache for 5 minutes instead of 1 hour (`FORCE_PROMPT_CACHING_5M=1`): a
5-minute cache write is listed at 1.25x the input price, a 1-hour one at 2x, and tasks sent one after another do
usually finish within five minutes. `--long-cache` leaves the duration to Claude Code, for
runs where Claude may wait more than 5 minutes between steps.

Each task's chat also starts smaller (`--no-trim` turns this off): four tools that coding tasks do not use
(Workflow, ScheduleWakeup, ReportFindings, ListAgents) are left out of the tool list, and the skills list shows each
skill's description cut to 150 characters. Claude Code reads that start-up block again on every model call. It is
passed as `--settings`, so your own settings files are not touched; if you pass `--settings` yourself, the trim is
left out.

With no tasks, `carpool code` starts Claude Code directly. Startup tools remain available. Interactive
`--keepalive` enables the optional relay with paid idle resends. Normal runs never schedule resends.

`--check CMD` runs CMD (your tests, say) after each task. If it fails, Claude is asked once, in the same
conversation and at normal settings, to fix the cause. `--cheap` (low effort) and `--first-model MODEL` make each
task's first try cheaper; they need `--check`, so a task the cheaper try gets wrong is redone the normal way.

The saving is against one new conversation per task, from the conversation's own log (`carpool.savings`). It is
not a saving against typing every task into one chat yourself: that already gets it.

Where the logs are (never the task text) is kept in ~/.carpool/last-code-run.json, or $CARPOOL_HOME, so that
`carpool savings` with no argument reads the last run.
"""
from __future__ import annotations

import json
import math
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Callable, Optional, Sequence

from . import holdout_arm
from .savings import CHECK_MARK

FORMAT = "carpool-code/1"
MAX_PER_CHAT = 12
CACHE_5M = "FORCE_PROMPT_CACHING_5M"  # Claude Code's own setting: write the prompt cache for 5 minutes, not 1 hour
REDO_EFFORT = "medium"  # Claude Code's default effort for Claude Opus 5.5 (output_config.effort in its logs)
CHECK_TIMEOUT = 1800
TAIL_LINES, TAIL_CHARS = 40, 4000
# carpool code picks the mode, the session and the output format itself.
OWN_FLAGS = ("-p", "--print", "--resume", "-r", "--continue", "-c", "--session-id", "--output-format",
             "--input-format", "--fork-session", "--no-session-persistence")
# Without one of these, edits would be refused in a headless run; acceptEdits allows file edits and nothing else.
PERMISSION_FLAGS = ("--permission-mode", "--dangerously-skip-permissions")
# The start-up trim: tools coding tasks do not use, and a shorter skills list (Claude Code's own settings).
TRIM_DENY = holdout_arm.TRIM_TOOLS  # one list: the launcher's settings and the plugin's hooks hide the same tools
TRIM_SETTINGS = {"permissions": {"deny": list(TRIM_DENY)}, "skillListingMaxDescChars": holdout_arm.SKILL_CHARS}


# --- where Claude Code keeps its logs ------------------------------------------------------------------------------
def config_dir(env=None) -> Path:
    env = os.environ if env is None else env
    given = env.get("CLAUDE_CONFIG_DIR")
    return Path(given).expanduser() if given else Path(env.get("HOME") or Path.home()) / ".claude"


def project_dir(cwd: Path | str, env=None) -> Path:
    """Claude Code keeps a folder's conversations under projects/<the folder's path, every other character a dash>."""
    return config_dir(env) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(Path(cwd).resolve()))


def transcript_path(session_id: str, cwd: Path | str, env=None) -> Optional[Path]:
    path = project_dir(cwd, env) / f"{session_id}.jsonl"
    if path.is_file():
        return path
    found = sorted((config_dir(env) / "projects").glob(f"*/{session_id}.jsonl"))
    return found[0] if found else None


def latest_transcript(cwd: Path | str, env=None) -> Path:
    """The most recently written conversation of this folder (subagent logs not included)."""
    logs = [p for p in project_dir(cwd, env).glob("*.jsonl") if p.is_file()]
    if not logs:
        raise ValueError(f"no Claude Code conversation found for {Path(cwd).resolve()}")
    return max(logs, key=lambda p: p.stat().st_mtime)


def state_path(env=None) -> Path:
    env = os.environ if env is None else env
    home = env.get("CARPOOL_HOME")
    return (Path(home).expanduser() if home else Path(env.get("HOME") or Path.home()) / ".carpool") / "last-code-run.json"


def last_run(env=None) -> dict:
    path = state_path(env)
    if not path.is_file():
        raise ValueError("no `carpool code` run found yet; give a log path or use --latest")
    return json.loads(path.read_text(encoding="utf-8"))


# --- tasks ---------------------------------------------------------------------------------------------------------
def read_tasks_file(text: str) -> list[str]:
    """Tasks separated by lines that hold only `---`; with no such line, one task per line. Blank lines and lines
    starting with # are skipped."""
    lines = [l for l in text.splitlines() if not l.lstrip().startswith("#")]
    if any(l.strip() == "---" for l in lines):
        chunks, cur = [], []
        for l in lines:
            if l.strip() == "---":
                chunks.append("\n".join(cur))
                cur = []
            else:
                cur.append(l)
        chunks.append("\n".join(cur))
        return [c.strip() for c in chunks if c.strip()]
    return [l.strip() for l in lines if l.strip()]


def chats(tasks: Sequence[str], per_chat: int = MAX_PER_CHAT) -> list[list[str]]:
    if per_chat < 1:
        raise ValueError("--max-per-chat must be at least 1")
    return [list(tasks[i:i + per_chat]) for i in range(0, len(tasks), per_chat)]


def own_mode(cwd: Optional[Path] = None, home: Optional[Path] = None) -> Optional[str]:
    """The permission mode the person set in Claude Code's own settings (user, project, local), if any."""
    cwd, home = Path.cwd() if cwd is None else cwd, Path.home() if home is None else home
    mode = None
    for f in (home / ".claude" / "settings.json", cwd / ".claude" / "settings.json",
              cwd / ".claude" / "settings.local.json"):  # later files win, as in Claude Code
        try:
            m = (json.loads(f.read_text(encoding="utf-8")).get("permissions") or {}).get("defaultMode")
        except (OSError, ValueError, AttributeError):
            continue
        mode = m if isinstance(m, str) and m else mode
    return mode


def claude_args(extra: Sequence[str], cwd: Optional[Path] = None, home: Optional[Path] = None) -> list[str]:
    for flag in extra:
        name = flag.split("=", 1)[0]
        if name in OWN_FLAGS:
            raise ValueError(f"{name} is set by carpool code itself; leave it out")
    # a mode the person chose, by flag or in their settings, stays theirs; with none, a headless run could not edit
    if not any(flag.split("=", 1)[0] in PERMISSION_FLAGS for flag in extra) and not own_mode(cwd, home):
        extra = ["--permission-mode", "acceptEdits", *extra]
    return list(extra)


def trim_args(extra: Sequence[str], *, trim: bool = True, compact: bool = False,
              meter: Optional[Path] = None) -> list[str]:
    """Add per-session settings without modifying user files or overriding user-supplied settings."""
    if flag_value(extra, "--settings") is not None:
        if compact:
            raise ValueError("--compact-output cannot be combined with a custom --settings")
        return list(extra)
    settings = dict(TRIM_SETTINGS) if trim else {}
    if compact:
        # Use the installed file, never import from the project being edited.
        script = Path(__file__).resolve().with_name("tool_output.py")
        command = shlex.join([sys.executable, "-I", "-S", str(script), *([str(meter)] if meter else [])])
        matcher = "Bash|Grep|Edit|Write" if meter else "Bash|Grep"
        settings["hooks"] = {"PostToolUse": [{"matcher": matcher, "hooks": [
            {"type": "command", "command": command, "timeout": 3}]}]}
    if not settings:
        return list(extra)
    return [*extra, "--settings", json.dumps(settings, separators=(",", ":"))]


def pin_cache(extra: Sequence[str], value: Optional[str]) -> list[str]:
    """Set FORCE_PROMPT_CACHING_5M for this session through --settings, which outranks user settings (where
    `carpool install` may have written it) and the process environment. Inline JSON you pass keeps any value it
    already has; a settings file you pass is left alone."""
    extra = list(extra)
    if value is None:
        return extra
    for i, arg in enumerate(extra):
        name, eq, inline = arg.partition("=")
        if name != "--settings":
            continue
        at, raw = (i, inline) if eq else (i + 1, extra[i + 1] if i + 1 < len(extra) else "")
        try:
            settings = json.loads(raw)
        except ValueError:
            return extra  # a file path: yours to decide
        if not isinstance(settings, dict) or not isinstance(settings.setdefault("env", {}), dict):
            return extra
        settings["env"].setdefault(CACHE_5M, value)
        dumped = json.dumps(settings, separators=(",", ":"))
        extra[at] = f"--settings={dumped}" if eq else dumped
        return extra
    return [*extra, "--settings", json.dumps({"env": {CACHE_5M: value}}, separators=(",", ":"))]


def task_command(claude: Sequence[str], session_id: str, first: bool, extra: Sequence[str]) -> list[str]:
    return [*claude, "-p", "--output-format", "json", "--session-id" if first else "--resume", session_id, *extra]


def flag_value(extra: Sequence[str], name: str) -> Optional[str]:
    """The value given to `name` in `extra` (`--name value` or `--name=value`), or None."""
    for i, flag in enumerate(extra):
        if flag == name and i + 1 < len(extra):
            return extra[i + 1]
        if flag.startswith(name + "="):
            return flag.split("=", 1)[1]
    return None


def without_flag(extra: Sequence[str], name: str) -> list[str]:
    out, skip = [], False
    for flag in extra:
        if skip:
            skip = False
        elif flag == name:
            skip = True
        elif not flag.startswith(name + "="):
            out.append(flag)
    return out


def try_args(extra: Sequence[str], *, cheap: bool = False, first_model: Optional[str] = None,
             redo: bool = False) -> list[str]:
    """Options for one try of a task. The first try is the cheaper one; a redo uses the options you gave after `--`
    (with --cheap and no --effort of yours, Claude Code's default effort for Opus 5.5)."""
    args = list(extra)
    if redo:
        if cheap and flag_value(args, "--effort") is None:
            args += ["--effort", REDO_EFFORT]
        return args
    if cheap:
        args = without_flag(args, "--effort") + ["--effort", "low"]
    if first_model:
        args = without_flag(args, "--model") + ["--model", first_model]
    return args


def redo_message(check: str, code: Optional[int], output: str) -> str:
    lines = (output or "").strip().splitlines()[-TAIL_LINES:]
    tail = "\n".join(lines)[-TAIL_CHARS:]
    why = f"exit {code}" if code is not None else f"no result within {CHECK_TIMEOUT} seconds"
    return (f"{CHECK_MARK} After this task the check `{check}` failed ({why}). The end of its output:\n\n```\n{tail}\n```\n\n"
            "Fix the cause so the check passes. Do not weaken, skip or delete the check or its tests.")


def run_check(check: str, cwd: Path, env: dict, timeout: float) -> tuple[Optional[int], str]:
    """Run the check command in the project folder. Returns (exit code or None on timeout, its output)."""
    try:
        done = subprocess.run(check, shell=True, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        out = e.stdout or ""
        return None, (out.decode(errors="replace") if isinstance(out, bytes) else out)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def _result(stdout: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return event
    return {}


def _short(task: str, width: int = 72) -> str:
    one = " ".join(task.split())
    return one if len(one) <= width else one[:width - 1] + "…"


# --- a run ---------------------------------------------------------------------------------------------------------
def run(tasks: Sequence[str], *, claude: Sequence[str] = ("claude",), extra: Sequence[str] = (),
        per_chat: int = MAX_PER_CHAT, cwd: Path | str = ".", env=None, out=None,
        runner: Optional[Callable] = None, new_id: Callable[[], str] = lambda: str(uuid.uuid4()),
        check: Optional[str] = None, cheap: bool = False, first_model: Optional[str] = None,
        long_cache: bool = False, check_timeout: float = CHECK_TIMEOUT,
        check_runner: Optional[Callable] = None, trim: bool = True, enroll: bool = False,
        compact: bool = False, auto_meter: Optional[Path] = None) -> dict:
    """Send the tasks, one at a time, a new conversation every `per_chat` tasks. Returns the run record (no text)."""
    if not tasks:
        raise ValueError("no tasks given")
    if (cheap or first_model) and not check:
        raise ValueError("--cheap and --first-model need --check, so a task the cheaper try gets wrong is redone")
    defaults = (enroll and not compact and env is None and Path(cwd).resolve() == Path.cwd().resolve()
                and not extra and list(claude) == ["claude"] and trim and not long_cache
                and not cheap and not first_model)
    eligible = defaults and len(tasks) <= min(MAX_PER_CHAT, per_chat)
    extra = claude_args(extra)
    if first_model and flag_value(extra, "--model") is None:
        raise ValueError("--first-model needs your normal model after --, for the redo (e.g. -- --model opus)")
    trimmed = trim and flag_value(extra, "--settings") is None
    plain = extra
    extra = trim_args(plain, trim=trimmed, compact=compact, meter=auto_meter)
    out = out or sys.stdout
    env = dict(os.environ if env is None else env)
    env["CARPOOL_CODE"] = "1"  # Carpool's prompt hook stays quiet: the tasks are already split
    if long_cache:
        env.pop(CACHE_5M, None)
    elif "CLAUDE_CODE_PROMPT_CACHE_TTL" not in env and "DISABLE_PROMPT_CACHING" not in env:
        env.setdefault(CACHE_5M, "1")
    cwd = Path(cwd).resolve()
    runner = runner or (lambda cmd, prompt: subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                                           cwd=cwd, env=env))
    check_runner = check_runner or (lambda: run_check(check, cwd, env, check_timeout))
    cache = "client default" if long_cache else "5m" if env.get(CACHE_5M) == "1" else "environment override"
    record = {"format": FORMAT, "cwd": str(cwd), "cache": cache, "trim": trimmed, "compact": compact,
              "check": bool(check), "cheap": bool(cheap), "first_model": bool(first_model), "chats": []}
    n, total = 0, len(tasks)

    def send(chat, prompt, first, args):
        proc = runner(task_command(claude, chat["session_id"], first, args), prompt)
        res = _result(proc.stdout or "")
        ok = proc.returncode == 0 and bool(res) and not res.get("is_error")
        cost, spent = res.get("total_cost_usd"), None
        if type(cost) in (int, float) and math.isfinite(cost) and cost >= 0:
            # Claude Code reports the conversation's cost so far, so a resumed task costs the difference.
            if cost < chat["cli_usd"]:
                chat["cost_missing"] = True  # the client stopped reporting a cumulative cost
            spent = cost - chat["cli_usd"] if cost >= chat["cli_usd"] else None
            chat["cli_usd"] = cost
        else:
            chat["cost_missing"] = True
        status = "done" if ok else f"failed ({res.get('subtype') or 'exit ' + str(proc.returncode)})"
        return ok, res, status, spent

    def say(text):
        print(text, file=out, flush=True)

    def cost_note(spent):
        return f", ${spent:.3f} at list price" if spent is not None else ""

    if check:
        code_, _ = check_runner()
        if code_ != 0:
            why = f"exit {code_}" if code_ is not None else "timed out"
            raise ValueError(f"the check fails before any task ran ({why}). --check needs a check that passes now "
                             "and should still pass after every task, such as the test suite")
    ticket = None
    if eligible:
        from . import experiment

        ticket = experiment.reserve(total)
        if ticket:
            if ticket[2] == "control":
                extra = claude_args([])
                env.pop(CACHE_5M, None)
                record.update(trim=False, cache="client default")
            say(f"Local experiment · session {ticket[1] + 1} · {ticket[2]} · same task schedule")
    arm, plan_levers = ("policy" if ticket[2] == "carpool" else "control", None) if ticket else ("none", None)
    if defaults and not ticket:  # `carpool plan --apply` wrote a queue plan for this project: follow it
        from . import holdout_arm

        arm, plan_levers = holdout_arm.levers(new_id(), cwd, env, "queue")
        if arm == "control":  # the plan's holdout: plain Claude Code, same task schedule
            extra, trimmed = claude_args([]), False
            env.pop(CACHE_5M, None)
            record.update(trim=False, cache="client default")
        elif arm == "policy":
            if not {"cache-5m", "keep-warm"} & set(plan_levers) and not any(k in os.environ for k in (CACHE_5M,
                                                                                    "CLAUDE_CODE_PROMPT_CACHE_TTL")):
                env.pop(CACHE_5M, None)
                record.update(cache="client default")
            if "trim" not in plan_levers:
                extra, trimmed = trim_args(plain, trim=False, compact=compact, meter=auto_meter), False
                record.update(trim=False)
        if arm != "none":
            say(f"Carpool plan · {'queue plan' if arm == 'policy' else 'plain holdout run'}")
    record["arm"] = arm
    group_output = arm != "control" and (plan_levers is None or arm != "policy" or "group-output" in plan_levers)
    if (auto_meter is not None and not ticket and not compact and group_output
            and flag_value(plain, "--settings") is None):
        from .automatic import FULL_TOOLS, LITERAL

        compact = not any(LITERAL.search(t) for t in tasks)
        trimmed = trimmed and not any(FULL_TOOLS.search(t) for t in tasks)
        extra = trim_args(plain, trim=trimmed, compact=compact, meter=auto_meter)
        record.update(trim=trimmed, compact=compact)
    # User settings (where `carpool install` may keep the 5-minute setting) outrank the environment: pin this
    # run's choice, so --long-cache, the experiment's control arm and your own cache variables really apply.
    extra = pin_cache(extra, None if env.get(CACHE_5M) == "1" else env.get(CACHE_5M, "0"))
    started = time.monotonic()
    stop = False
    try:
        for group in chats(tasks, per_chat):
            if stop:
                break
            chat = {"session_id": new_id(), "transcript": None, "tasks": 0, "done": 0, "failed": 0, "cli_usd": 0.0,
                    "checks_passed": 0, "redone": 0, "check_failed": 0, "retries": 0}
            record["chats"].append(chat)
            for task in group:
                if stop:
                    break
                n += 1
                first = chat["transcript"] is None
                say(f"[{n}/{total}] {_short(task)}")
                ok, res, status, spent = send(chat, task, first, try_args(extra, cheap=cheap, first_model=first_model))
                found = transcript_path(chat["session_id"], cwd, env)
                if found is None and first:
                    # The conversation was never saved (it failed before its first reply): start the next task afresh.
                    chat["session_id"] = new_id()
                    if n < total:
                        chat["cost_missing"] = True
                else:
                    chat["transcript"] = str(found) if found else chat["transcript"]
                    chat["tasks"] += 1
                say(f"      {status}{cost_note(spent)}")
                reply = (res.get("result") or "").strip()
                if reply:
                    say("\n".join("      " + l for l in reply.splitlines()))
                if ok and check:
                    code_, output = check_runner()
                    if code_ == 0:
                        chat["checks_passed"] += 1
                        say("      check passed")
                    elif not chat["transcript"]:
                        say("      check failed and no conversation is available for repair")
                        chat["check_failed"] += 1
                        ok, stop = False, n < total
                    else:
                        why = f"exit {code_}" if code_ is not None else "timed out"
                        say(f"      check failed ({why}); asking Claude to fix it at normal settings")
                        chat["retries"] += 1
                        ok, res, status, spent = send(chat, redo_message(check, code_, output), False,
                                                      try_args(extra, cheap=cheap, first_model=first_model, redo=True))
                        say(f"      redo {status}{cost_note(spent)}")
                        code_, _ = check_runner() if ok else (1, "")
                        if code_ == 0:
                            chat["redone"] += 1
                            say("      check passed after the redo")
                        else:
                            chat["check_failed"] += 1
                            ok = False
                            stop = n < total
                            say("      check still fails" + ("; stopping, so the next tasks do not build on it"
                                                             if stop else ""))
                chat["done" if ok else "failed"] += 1
        if stop:
            record["not_sent"] = total - n
    except KeyboardInterrupt:
        record["interrupted"] = True
        print("\nStopped.", file=out)
    save(record, env)
    if ticket:
        experiment.finish(ticket, record, time.monotonic() - started)
    if arm in ("policy", "control"):  # experiment and plan runs alike feed `carpool plan --status` and its guard
        try:
            from . import plan

            plan.record_run(record, arm, cwd, env, version="experiment" if ticket else "")
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return record


def save(record: dict, env=None) -> Path:
    path = state_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return path


def sent_tasks(transcript) -> Optional[int]:
    """How many tasks the last `carpool code` run sent to this transcript, or None if that run did not write it."""
    try:
        record = last_run()
    except (OSError, ValueError):
        return None
    for chat in record.get("chats", []):
        if chat.get("transcript") and Path(chat["transcript"]).resolve() == Path(transcript).resolve():
            return chat["tasks"]
    return None


def log_report(path: Path) -> dict:
    """Keep the CLI and MCP consistent when the user asks for the last run by path."""
    from . import savings

    try:
        record = last_run()
    except (OSError, ValueError):
        record = {}
    for chat in record.get("chats", []):
        if chat.get("transcript") and Path(chat["transcript"]).resolve() == path.resolve():
            return _chat_report(record, chat)
    return savings.report(path)


def _chat_report(record: dict, chat: dict) -> dict:
    from . import savings

    try:
        if not chat["transcript"]:
            raise ValueError("Transcript unavailable.")
        result = savings.report(chat["transcript"], sent_tasks=chat["tasks"])
    except (ValueError, OSError):
        result = {"format": savings.FORMAT, "tasks": chat["done"] + chat["failed"], "judged_tasks": 0,
                  "usage": None, "notes": [], "plan": None, "dollars": None, "cache_scenario": None,
                  "reason": "Transcript or usage unavailable. No estimate."}
    result["requested"] = {"trim": record.get("trim"), "cache": record.get("cache"),
                           "compact": record.get("compact", False)}
    result["outcome"] = {"completed": chat["done"], "failed": chat["failed"],
                         "verified": chat["checks_passed"] + chat["redone"] if record.get("check") else None,
                         "repairs": chat.get("retries", chat["redone"]),
                         "cli_usd": None if chat.get("cost_missing") or record.get("interrupted") else chat.get("cli_usd")}
    if chat["failed"] or record.get("interrupted") or result["tasks"] != chat["tasks"]:
        result.update(dollars=None, plan=None, judged_tasks=0, notes=[],
                      reason="Incomplete or changed run. No grouping estimate.")
        if result["usage"] and result["tasks"] != chat["tasks"]:
            result["outcome"]["cli_usd"] = None
    return result


def chat_estimates(record: dict) -> list[dict]:
    """For each conversation of a run: its `carpool savings` result, or why there is none."""
    return [{"tasks": chat["tasks"], "result": _chat_report(record, chat)} for chat in record["chats"]]


def savings_report(record: dict) -> str:
    """The saving of each conversation of a run, as `carpool savings` prints it."""
    return render_chats(chat_estimates(record))


def render_chats(found):
    from . import savings

    parts = []
    for k, e in enumerate(found, 1):
        head = f"Conversation {k} of {len(found)}: " if len(found) > 1 else ""
        parts.append(head + (savings.render(e["result"]) if e["result"] else e["reason"]))
    return "\n\n".join(parts)


def summary(record: dict) -> str:
    done = sum(c["done"] for c in record["chats"])
    failed = sum(c["failed"] for c in record["chats"])
    convs = len(record["chats"])
    line = (f"{done + failed} task{'s' if done + failed != 1 else ''}: {done} done, {failed} failed, in {convs} conversation"
            f"{'s' if convs != 1 else ''}.")
    if record.get("check"):
        redone = sum(c.get("redone", 0) for c in record["chats"])
        still = sum(c.get("check_failed", 0) for c in record["chats"])
        line += f" Check: {redone} task{'s' if redone != 1 else ''} fixed on a redo, {still} still failing."
    if record.get("not_sent"):
        left = record["not_sent"]
        line += f" Stopped there: {left} task{'s' if left != 1 else ''} not sent."
    if record.get("trim"):
        line += " Smaller start-up block: on."
    if record.get("compact"):
        line += " Tool grouping requested. Its dollar effect is unmeasured."
    return line

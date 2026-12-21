"""Claude Code SessionEnd hook, from the plugin (`--plugin`) or added by `carpool install`.

Under `carpool plan --apply` it first logs the session's outcome (cost, tasks, whether its last test run passed) for
the plan's holdout, and the plan's cache choice wins over the learned pace below.

From the finished conversation's own log it scores whether a 5-minute prompt cache would have cost less than the
1-hour one (pauses of 5 to 60 minutes count against it). Scores, numbers only, go to the one store that
`carpool code` also learns into (`automatic.record`), and the last six of all sessions turn
FORCE_PROMPT_CACHING_5M on or off in Claude Code's settings for the next sessions. A session cannot change its own
cache lifetime, so the effect starts at the next one. Sessions started by `carpool code` learn on their own.
Never writes text from the conversation; any failure leaves everything as it was.
"""
import json
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the installed package, never the project's files

MAX_EVENT = 1024 * 1024


def _write(path, data):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex)
    with tmp.open("xb") as f:
        os.chmod(f.fileno(), 0o600)
        f.write(data)
    tmp.replace(path)


def run(event, env, plugin=False):
    from carpool import automatic, claude_settings, plan, setup

    if env.get("CARPOOL_SESSION") or env.get("CARPOOL_CODE") or not isinstance(event, dict):
        return
    if plugin and _installed_hook(claude_settings.record_path(env)):
        return  # `carpool install` added this hook to the settings too: that one runs it, once
    log = event.get("transcript_path")
    if not isinstance(log, str) or not log.endswith(".jsonl") or not Path(log).is_file():
        return
    try:  # a session under `carpool plan --apply`: log its outcome, then guard, drift and certify; re-plan daily
        plan.record_session(Path(log), event.get("session_id"), event.get("cwd"), env)
        plan.auto(env)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    record_file = claude_settings.record_path(env)
    if not record_file.is_file():
        return
    record = json.loads(record_file.read_text(encoding="utf-8"))
    if not record.get("cache_managed"):
        return
    score = automatic.cache_signal(Path(log))
    if score is not None:
        cwd = event.get("cwd")
        automatic.record(score, automatic.project_key(cwd) if isinstance(cwd, str) and cwd else "", env)
    planned = plan.install_cache(env)  # the all-projects plan decides when there is one; else the learned pace
    short = planned if planned is not None else sum(automatic.history(env=env)) >= 0
    settings = Path(record["settings"])
    before = setup.read_config(settings)
    after, new = claude_settings.set_cache(before, record, short)
    if after != before:
        setup.change_file(settings, before, after, backup=False)
    if new != record:
        _write(record_file, json.dumps(new, indent=1).encode())


def _installed_hook(record_file):
    try:
        return "SessionEnd" in json.loads(record_file.read_text(encoding="utf-8")).get("hooks", {})
    except (OSError, ValueError, AttributeError):
        return False


def main():
    try:
        data = sys.stdin.buffer.read(MAX_EVENT + 1)
        if len(data) <= MAX_EVENT:
            run(json.loads(data), os.environ, plugin="--plugin" in sys.argv[1:])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, ImportError):
        pass


if __name__ == "__main__":
    main()

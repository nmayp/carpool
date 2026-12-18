"""Claude Code SessionEnd hook added by `carpool install`.

From the finished conversation's own log it scores whether a 5-minute prompt cache would have cost less than the
1-hour one (pauses of 5 to 60 minutes count against it). It keeps the last six scores, numbers only, and turns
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


def history_path(env):
    from carpool import code

    return code.state_path(env).parent / "cache-policy" / "claude-sessions.json"


def _write(path, data):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex)
    with tmp.open("xb") as f:
        os.chmod(f.fileno(), 0o600)
        f.write(data)
    tmp.replace(path)


def run(event, env):
    from carpool import automatic, claude_settings, setup

    if env.get("CARPOOL_SESSION") or env.get("CARPOOL_CODE") or not isinstance(event, dict):
        return
    log = event.get("transcript_path")
    if not isinstance(log, str) or not log.endswith(".jsonl") or not Path(log).is_file():
        return
    record_file = claude_settings.record_path(env)
    record = json.loads(record_file.read_text(encoding="utf-8"))
    if not record.get("cache_managed"):
        return
    score = automatic.cache_signal(Path(log))
    hist_file = history_path(env)
    try:
        hist = json.loads(hist_file.read_text(encoding="utf-8"))
        hist = [v for v in hist if type(v) is int and abs(v) < 10**13][-6:]
    except (OSError, ValueError):
        hist = []
    if score is not None:
        hist = (hist + [score])[-6:]
        _write(hist_file, json.dumps(hist).encode())
    settings = Path(record["settings"])
    before = setup.read_config(settings)
    after, new = claude_settings.set_cache(before, record, sum(hist) >= 0)
    if after != before:
        setup.change_file(settings, before, after, backup=False)
    if new != record:
        _write(record_file, json.dumps(new, indent=1).encode())


def main():
    try:
        data = sys.stdin.buffer.read(MAX_EVENT + 1)
        if len(data) <= MAX_EVENT:
            run(json.loads(data), os.environ)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, ImportError):
        pass


if __name__ == "__main__":
    main()

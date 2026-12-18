"""Claude Code PostToolUse hook. Factor out repeated labels before the first cache write.

Run directly with isolated Python. No tool execution, model calls or history rewriting. Optional counters contain no source text.
Unrecognized shapes, small gains and failures leave the original result in place.
"""
from __future__ import annotations

import itertools
import json
import re
import sys

MAX_EVENT = 1024 * 1024
MIN_OUTPUT = 800
# Match complete lines only. Keep the opaque part (test ID or numbered match) in its original order.
_PATH = r"[A-Za-z0-9_./@+\-]+"
_PYTEST = re.compile(rf"({_PATH}\.py)::(.+?) PASSED +\[ *(\d{{1,3}}%)\]")
_SEARCH = re.compile(rf"({_PATH}):([0-9]+:.*)")
_RUST = re.compile(r"test ([A-Za-z0-9_:]+::)([A-Za-z0-9_]+) \.\.\. ok")
_PREFIX = "[carpool "
_CD = r"cd (?:[A-Za-z0-9_./~@+\-]+|'[^'\n\r]*'|\"[^\"\n\r$`\\]*\") && "
_LIMIT = r"(?: 2>&1)?(?: \| (?:tail|head) (?:-n ?[0-9]{1,6}|-[0-9]{1,6}))?"
_SHAPE = re.compile(rf"(?:{_CD})?(?P<core>.*?){_LIMIT}")


def _format(event):
    args = event.get("tool_input")
    if not isinstance(args, dict):
        return None
    if event.get("tool_name") == "Grep":
        if args.get("output_mode") == "content" and args.get("-n", True) is True:
            return _SEARCH, "content", "line:match"
        return None
    cmd = args.get("command")
    if event.get("tool_name") != "Bash" or not isinstance(cmd, str) or args.get("run_in_background"):
        return None
    # Two everyday shapes are understood: a leading `cd DIR && ` and a trailing `2>&1` and/or `| tail -N` or
    # `| head -N`, which only choose which lines come back. Any other wrapper, pipeline, command substitution,
    # redirection or leading assignment opts out.
    shape = _SHAPE.fullmatch(cmd)
    core = shape["core"] if shape else cmd
    if any(c in core for c in "\n\r|&;<>$`"):
        return None
    words = core.split()
    if words[:1] == ["pytest"] or words[:3] in (["python", "-m", "pytest"], ["python3", "-m", "pytest"]):
        return _PYTEST, "stdout", "PASSED"
    if words[:2] == ["cargo", "test"]:
        return _RUST, "stdout", "ok"
    if words[:1] in (["rg"], ["grep"]) or words[:2] == ["git", "grep"]:
        return _SEARCH, "stdout", "line:match"
    return None


def _group(text, pattern, label):
    def rows():
        for line in text.split("\n"):
            match = pattern.fullmatch(line)
            yield (match[1] if match else None, line, match)

    out = []
    for path, group in itertools.groupby(rows(), key=lambda row: row[0]):
        items = list(group)
        if path is None or len(items) < 4:
            out.extend(line for _, line, _ in items)
            continue
        out.append(f"{_PREFIX}{len(items)} {label} in {path}]")
        for _, _, match in items:
            out.append(match[2] + (" " + match[3] if pattern is _PYTEST else ""))
    return "\n".join(out)


def replace(event):
    if not isinstance(event, dict) or event.get("hook_event_name") != "PostToolUse":
        return None
    spec, result = _format(event), event.get("tool_response")
    if not spec or not isinstance(result, dict):
        return None
    pattern, key, label = spec
    if key == "stdout":
        if (result.get("interrupted") is not False or not isinstance(result.get("stderr"), str)
                or result.get("isImage") or result.get("backgroundTaskId") or result.get("persistedOutputPath")):
            return None
    elif result.get("mode") != "content":
        return None
    text = result.get(key)
    if not isinstance(text, str) or not MIN_OUTPUT <= len(text) <= MAX_EVENT:
        return None
    if any(c in text for c in ("\r", "\x00", "\x1b", _PREFIX, "<persisted-output>")):
        return None
    shorter = _group(text, pattern, label)
    if 5 * len(shorter.encode()) > 4 * len(text.encode()):
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": {**result, key: shorter}}}


def _syntax(event):
    """Parse only small, local files just written through Claude Code. Never execute the code."""
    import ast
    from pathlib import Path

    name = (event.get("tool_input") or {}).get("file_path")
    if not isinstance(name, str) or not name.endswith((".py", ".json")):
        return None
    root = Path.cwd().resolve()
    path = Path(name)
    if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
        return None
    with path.open("rb") as f:
        raw = f.read(MAX_EVENT + 1)
    if len(raw) > MAX_EVENT:
        return None
    try:
        if path.suffix == ".py":
            ast.parse(raw.decode("utf-8-sig"))
        else:
            json.loads(raw)
    except (SyntaxError, json.JSONDecodeError) as exc:
        # Never pass source, paths or non-sanitized parser errors into the conversation.
        line = exc.lineno or 1
        return f"The file just edited has a {path.suffix[1:]} syntax error near line {line}. Check it before finishing."
    return ""


def _count(path, kind, before, after):
    import os

    create = os.O_CREAT if str(path).endswith(".plugin.meter") else 0
    try:
        fd = os.open(path, os.O_APPEND | os.O_WRONLY | create | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.write(fd, f"{kind} {before} {after}\n".encode("ascii"))
        finally:
            os.close(fd)
    except OSError:
        pass


def process(event, meter):
    if not isinstance(event, dict) or event.get("hook_event_name") != "PostToolUse":
        return None
    if meter and event.get("tool_name") in ("Edit", "Write"):
        issue = _syntax(event)
        if issue is not None:
            _count(meter, 2, 1, int(bool(issue)))
        if issue:
            return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": issue}}
        return None
    answer = replace(event)
    if meter and event.get("tool_name") in ("Grep", "Bash"):
        key = "stdout" if event["tool_name"] == "Bash" else "content"
        before = (event.get("tool_response") or {}).get(key)
        if isinstance(before, str):
            after = answer["hookSpecificOutput"]["updatedToolOutput"][key] if answer else before
            _count(meter, 1, len(before.encode()), len(after.encode()))
    return answer


def plugin_meter(event, environ):
    """Counter file for a session the plugin's hook serves, or False when the hook must stay out: sessions started
    by `carpool code` run this hook through their own settings (or chose not to)."""
    import os

    if environ.get("CARPOOL_SESSION") or environ.get("CARPOOL_CODE"):
        return False
    sid = event.get("session_id") if isinstance(event, dict) else None
    if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,64}", sid):
        return None
    if _arm(sid, event.get("cwd"), environ) == "control":
        return False  # the plan's holdout: this session runs plain Claude Code
    home = environ.get("CARPOOL_HOME") or os.path.join(os.path.expanduser("~"), ".carpool")
    folder = os.path.join(home, "plugin")
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
    except OSError:
        return None
    return os.path.join(folder, sid + ".plugin.meter")


def _arm(sid, cwd, environ):
    """The session's holdout arm (carpool/holdout_arm.py, loaded by path: this hook runs isolated)."""
    import importlib.util
    import os

    try:
        spec = importlib.util.spec_from_file_location("_carpool_arm", os.path.join(os.path.dirname(__file__),
                                                                                    "holdout_arm.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.arm(sid, cwd, environ)
    except (OSError, ImportError, AttributeError, ValueError):
        return "none"


def main():
    import os

    try:
        data = sys.stdin.buffer.read(MAX_EVENT + 1)
        if len(data) <= MAX_EVENT:
            event = json.loads(data)
            meter = sys.argv[1] if len(sys.argv) == 2 else None
            if os.environ.get("CARPOOL_ARM") == "control":
                return
            if meter == "--plugin":
                meter = plugin_meter(event, os.environ)
                if meter is False:
                    return
            answer = process(event, meter)
            if answer is not None:
                print(json.dumps(answer, allow_nan=False, separators=(",", ":")))
    except (ValueError, RecursionError, OSError, TypeError, AttributeError, RuntimeError):
        pass  # An empty successful hook response keeps the original output.


if __name__ == "__main__":
    main()

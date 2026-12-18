"""What `carpool install` adds to Claude Code's own settings file, so plain `claude` sessions get Carpool.

Claude Code reads its user settings at every start, so these reach ordinary sessions and their subagents:

- hooks: tool-output grouping and the syntax check after edits, the prompt and fan-out hints, and a hook at the end
  of each session that learns whether its pauses suit a 5-minute prompt cache;
- `env`: FORCE_PROMPT_CACHING_5M for the next sessions while recent sessions suggest it saves (never when you set a
  cache variable yourself);
- with `--trim` only: the shorter startup tool list of `carpool code` (it removes tools you may use).

Everything added is written down in ~/.carpool/claude-setup.json, and `carpool uninstall` removes exactly those
entries and leaves everything else as it was. Entries the Claude Code plugin already brings are not added twice.
"""
from __future__ import annotations

import json
import shlex
import sys
from importlib.resources import files
from pathlib import Path

from . import code

CACHE_KEYS = (code.CACHE_5M, "CLAUDE_CODE_PROMPT_CACHE_TTL", "DISABLE_PROMPT_CACHING")
PLUGIN_EVENTS = ("PostToolUse", "UserPromptSubmit", "PreToolUse")  # the plugin's hooks.json has these


def record_path(env=None) -> Path:
    return code.state_path(env).parent / "claude-setup.json"


def _hook_script(name):
    found = files("carpool._hooks").joinpath(name) if _has_hooks_package() else None
    if found is not None and found.is_file():
        return Path(str(found))
    return Path(__file__).resolve().parents[1] / "hooks" / name  # editable install: the plugin's own folder


def _has_hooks_package():
    try:
        files("carpool._hooks")
        return True
    except ModuleNotFoundError:
        return False


def hook_entries():
    here = Path(__file__).resolve().parent
    standalone = lambda p, *a: shlex.join([sys.executable, "-I", "-S", str(p), *a])  # noqa: E731
    command = lambda c, t: {"type": "command", "command": c, "timeout": t}  # noqa: E731
    return {
        "PostToolUse": {"matcher": "Bash|Grep|Edit|Write",
                        "hooks": [command(standalone(here / "tool_output.py", "--plugin"), 3)]},
        "UserPromptSubmit": {"hooks": [command(standalone(_hook_script("prompt_hint.py")), 10)]},
        "PreToolUse": {"matcher": "Agent|Task", "hooks": [command(standalone(_hook_script("fanout_hint.py")), 10)]},
        "SessionEnd": {"hooks": [command(shlex.join([sys.executable, "-I", str(here / "session_end.py")]), 10)]},
    }


def plugin_enabled(settings) -> bool:
    enabled = settings.get("enabledPlugins")
    return isinstance(enabled, dict) and any(k.split("@")[0] == "carpool" and v for k, v in enabled.items())


def _load(before):
    settings = json.loads(before) if before is not None else {}
    if not isinstance(settings, dict):
        raise ValueError("expected a JSON object in Claude Code settings")
    return settings


def _dump(settings):
    return (json.dumps(settings, ensure_ascii=False, indent=2) + "\n").encode()


def add(before, *, trim=False, cache=True, environ=None, entries=None):
    """(settings bytes after, record of what was added)."""
    settings = _load(before)
    environ = {} if environ is None else environ
    entries = hook_entries() if entries is None else entries
    record = {"hooks": {}, "env": False, "cache_managed": False, "deny": [], "skill_chars": False}
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks must be a JSON object in Claude Code settings")
    plugin = plugin_enabled(settings)
    for event, entry in entries.items():
        if plugin and event in PLUGIN_EVENTS:
            continue
        current = hooks.setdefault(event, [])
        if not isinstance(current, list):
            raise ValueError(f"hooks.{event} must be a list in Claude Code settings")
        if entry not in current:
            current.append(entry)
            record["hooks"][event] = entry
    env = settings.setdefault("env", {})
    if not isinstance(env, dict):
        raise ValueError("env must be a JSON object in Claude Code settings")
    own_choice = any(k in env for k in CACHE_KEYS) or any(k in environ for k in CACHE_KEYS)
    if cache and not own_choice:
        record["cache_managed"] = True
        env[code.CACHE_5M] = "1"
        record["env"] = True
    if trim:
        perms = settings.setdefault("permissions", {})
        deny = perms.setdefault("deny", []) if isinstance(perms, dict) else None
        if not isinstance(deny, list):
            raise ValueError("permissions.deny must be a list in Claude Code settings")
        record["deny"] = [t for t in code.TRIM_DENY if t not in deny]
        deny.extend(record["deny"])
        if "skillListingMaxDescChars" not in settings:
            settings["skillListingMaxDescChars"] = code.TRIM_SETTINGS["skillListingMaxDescChars"]
            record["skill_chars"] = True
    for key in ("hooks", "env"):
        if not settings[key]:
            del settings[key]
    return _dump(settings), record


def remove(before, record):
    """Take back exactly what `add` recorded; anything changed since is left alone."""
    if before is None or not record:
        return before
    settings = _load(before)
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    for event, entry in (record.get("hooks") or {}).items():
        if isinstance(hooks.get(event), list) and entry in hooks[event]:
            hooks[event].remove(entry)
            if not hooks[event]:
                del hooks[event]
    if "hooks" in settings and not settings["hooks"]:
        del settings["hooks"]
    env = settings.get("env")
    if record.get("env") and isinstance(env, dict) and env.get(code.CACHE_5M) == "1":
        del env[code.CACHE_5M]
        if not env:
            del settings["env"]
    perms = settings.get("permissions")
    if isinstance(perms, dict) and isinstance(perms.get("deny"), list):
        perms["deny"] = [t for t in perms["deny"] if t not in (record.get("deny") or [])]
        if not perms["deny"]:
            del perms["deny"]
        if not perms:
            del settings["permissions"]
    if record.get("skill_chars") and settings.get("skillListingMaxDescChars") == 150:
        del settings["skillListingMaxDescChars"]
    return _dump(settings)


def set_cache(before, record, short):
    """After a session: keep or drop the 5-minute cache for the next ones. Only an entry Carpool wrote is touched."""
    if not record.get("cache_managed"):
        return before, record
    settings = _load(before)
    env = settings.get("env") if isinstance(settings.get("env"), dict) else None
    if short and not record.get("env"):
        if env is not None and any(k in env for k in CACHE_KEYS):
            return before, {**record, "cache_managed": False}  # you chose a cache setting since: Carpool stops
        settings.setdefault("env", {})[code.CACHE_5M] = "1"
        return _dump(settings), {**record, "env": True}
    if not short and record.get("env"):
        if env is not None and env.get(code.CACHE_5M) == "1":
            del env[code.CACHE_5M]
            if not env:
                del settings["env"]
        return _dump(settings), {**record, "env": False}
    return before, record

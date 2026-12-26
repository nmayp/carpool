"""Session-scoped defaults for the one-command launcher. No installation or background jobs."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

from . import code, holdout_arm, savings

CACHE_KEYS = (code.CACHE_5M, "CLAUDE_CODE_PROMPT_CACHE_TTL", "DISABLE_PROMPT_CACHING")
RELAY = "CARPOOL_RELAY"  # set by launch when the plan delivers keep-warm resends or the thinking drop
# Prefer the full tool list when a queued request may need the tools omitted by startup trim.
FULL_TOOLS = re.compile(r"\b(workflows?|schedule\w*|wakeup|timers?|remind\w*|loop|reportfindings|"
                        r"report findings|listagents|list agents|list sessions|skills?)\b", re.I)
LITERAL = re.compile(r"\b(verbatim|raw output|exact output|byte.for.byte|unfiltered|unaltered|literal output)\b", re.I)


def project_key(cwd=None):
    return hashlib.sha256(str(Path(cwd or Path.cwd()).resolve()).encode()).hexdigest()


def store_path(env=None):
    """The one cache-pace store, shared by `carpool code` and the SessionEnd hook of `carpool install`."""
    return code.state_path(env).parent / "cache-policy" / "history.json"


def _scores(env=None):
    """[(project key, score), ...], oldest first. Older per-project files are read once if the store is new."""
    folder = code.state_path(env).parent / "cache-policy"
    try:
        data = json.loads(store_path(env).read_text(encoding="utf-8"))
        rows = data.get("scores") if isinstance(data, dict) else None
        return [(k, v) for k, v in rows if isinstance(k, str) and type(v) is int and abs(v) < 10**13]
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    rows = []
    for old in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        name = "" if old.stem == "claude-sessions" else old.stem
        try:
            values = json.loads(old.read_text(encoding="utf-8"))
            rows += [(name, v) for v in values if type(v) is int and abs(v) < 10**13][-6:]
        except (OSError, ValueError, TypeError, RecursionError):
            continue
    return rows


def history(project=None, env=None):
    """The last six scores of this project when it has at least two, else the last six of every session."""
    rows = _scores(env)
    own = [v for k, v in rows if project and k == project]
    return own[-6:] if len(own) >= 2 else [v for _, v in rows][-6:]


def record(score, project, env=None):
    rows = (_scores(env) + [(project or "", score)])[-60:]
    dest = store_path(env)
    dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = dest.with_name(dest.name + "." + uuid.uuid4().hex)
    with tmp.open("x", encoding="utf-8") as f:
        os.chmod(f.fileno(), 0o600)
        json.dump({"v": 1, "scores": rows}, f)
    tmp.replace(dest)


def short_cache(env=None):
    """A slow project can revert to client defaults. Explicit environment settings always win."""
    env = os.environ if env is None else env
    return not any(k in env for k in CACHE_KEYS) and sum(history(project_key())) >= 0


def cache_pin(env, short):
    """The FORCE_PROMPT_CACHING_5M value to pass through --settings, or None. `carpool install` may have written
    the 5-minute setting into your user settings, which outrank the process environment; this keeps a choice to
    use the client default, and any cache variable you set yourself, in force for this session."""
    if code.CACHE_5M in env:
        return env[code.CACHE_5M]
    return None if short else "0"


def cache_signal(log):
    """Estimate 5m headroom from observed writes and 5–60 minute pauses, never as billed savings.

    In hundredths of an input token, a shorter write saves 75 and rewriting a hit costs 120.
    Conservatively debit the overlapping prefix at every risky gap. Bound reloads by the actual
    new context. Record each streamed reply once. Partial or ambiguous logs give no signal.
    """
    seen = set()
    last, previous, score = None, 0, 0
    with log.open(encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            e = json.loads(line)
            if not isinstance(e, dict) or e.get("type") != "assistant" or e.get("isSidechain"):
                continue
            msg = e.get("message") or {}
            ident = msg.get("id")
            if not ident or ident in seen or msg.get("model") == savings.SYNTHETIC:
                continue
            seen.add(ident)
            stamp = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00"))
            u = savings._usage(msg["usage"])
            if u["cw"] != u["cw1h"] + u["cw5m"]:
                return None
            score += 75 * u["cw"]
            if last:
                gap = (stamp - last).total_seconds()
                if gap < 0:
                    return None
                if 300 <= gap < 3600:
                    lost = min(previous, u["cr"] + u["cw"])
                    score -= 120 * lost + 75 * min(lost, u["cw5m"])
            last, previous = stamp, u["cw"] + u["cr"]
    return score if len(seen) > 1 else None


def learn(log):
    """Keep only signed, aggregate scores in a private file, never the chat or its ID."""
    try:
        score = cache_signal(log)
        if score is not None:
            record(score, project_key())
    except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError, RecursionError):
        pass


def usage_note(path):
    """Aggregate only counters written by the per-session hook."""
    seen = compacted = before = after = checked = invalid = 0
    try:
        with path.open(encoding="ascii") as f:
            for line in f:
                kind, a, b = map(int, line.split())
                if kind == 1 and 0 <= b <= a <= 4 * 1024**2:
                    seen += 1
                    compacted += a > b
                    before += a
                    after += b
                if kind == 2 and a == 1 and b in (0, 1):
                    checked += 1
                    invalid += b
    except (ValueError, OSError):
        return ""
    lines = []
    if seen:
        lines.append(f"Tool output · {compacted}/{seen} grouped · {before - after:,} fewer bytes in hook results "
                     "(before client processing, no dollar estimate)")
    if checked:
        lines.append(f"Syntax · edits parsed {checked} · issues flagged {invalid}. "
                     "Behavior still needs tests.")
    return "\n".join(lines)


def plugin_note(transcript=None, env=None):
    """Counters the plugin's tool-output hook kept for one conversation (by its log), or for the newest one."""
    folder = code.state_path(env).parent / "plugin"
    if transcript is not None:
        meters = [folder / f"{Path(transcript).stem}.plugin.meter"]
    else:
        meters = sorted(folder.glob("*.plugin.meter"), key=lambda p: p.stat().st_mtime)[-1:] if folder.is_dir() else []
    note = usage_note(meters[0]) if meters and meters[0].is_file() else ""
    return f"Carpool hook\n{note}" if note else ""


def launch(extra, meter, *, compact=True, trim=False, use_short=True, env=None, relay=None):
    """The exact arguments and environment of an interactive session. Benchmarks reuse this, so they measure
    the settings users get rather than a copy. Returns (args, env, session ID or None)."""
    flags = {arg.split("=", 1)[0] for arg in extra}
    existing = {"--resume", "-r", "--continue", "-c", "--session-id", "--fork-session",
                "--no-session-persistence", "--from-pr", "--remote", "--teleport", "--worktree", "-w"}
    sid = None if flags & existing else str(uuid.uuid4())
    env = dict(os.environ if env is None else env)
    short = use_short and short_cache(env)
    arm, levers = holdout_arm.levers(sid, Path.cwd(), env) if sid else ("none", ())
    if arm == "policy":  # `carpool plan --apply`: this session gets the project's plan
        short = short_cache(env) if code.CACHE_5M in env else bool({"cache-5m", "keep-warm"} & set(levers))
        trim = trim or "trim" in levers
        if "keepalive" in levers:  # through the relay: idle resends keep the 1-hour cache through breaks
            env[RELAY], short = "keepalive", False
        elif "thinking" in levers:  # through the relay without resends: old thinking dropped after a cold cache
            env[RELAY] = "no-resends"
    elif arm == "control":  # the plan's holdout: plain Claude Code, Carpool's hooks silent
        short = trim = compact = False
    if relay and arm != "control":  # asked for (--keepalive / --no-resends): the same lever a plan can turn on
        env[RELAY] = relay
    if env.get(RELAY) == "keepalive":
        short = False  # resends keep the 1-hour cache; a 5-minute write would defeat them
    if arm != "none":
        env["CARPOOL_ARM"] = arm
    pin = cache_pin(env, short)
    env["CARPOOL_SESSION"] = "1"  # the plugin's tool-output hook stays out: this session has its own settings
    if short:
        env[code.CACHE_5M] = "1"
    args = code.pin_cache(code.trim_args(extra, trim=trim, compact=compact, meter=meter), pin)
    if sid:
        args = ["--session-id", sid, *args]
    return args, env, sid


def interactive(claude, extra, meter, *, compact=True, trim=False, show=True, use_short=True, relay=None,
                drop_thinking=True):
    """Run the actual TTY directly. Give a new session its own ID so another chat is never reported. `relay`
    ("keepalive" or "no-resends") runs it through the local relay, as the plan's keep-warm or thinking lever does."""
    args, env, sid = launch(extra, meter, compact=compact, trim=trim, use_short=use_short, relay=relay)
    relay = env.pop(RELAY, None)
    if relay:  # the keep-warm or thinking lever, asked for or from the plan
        from . import keepalive

        status = keepalive.run(claude, args, keep_ttl=relay == "no-resends", env=env, drop_thinking=drop_thinking,
                               stop_after_s=0 if relay == "no-resends" else keepalive.STOP_AFTER_S)
    else:
        print("Carpool · direct Claude Code · no idle requests · cache " +
              ("5m requested" if env.get(code.CACHE_5M) == "1" else "client or environment"), file=sys.stderr)
        try:
            status = subprocess.call([*claude, *args], env=env)
        except KeyboardInterrupt:
            status = 130
    if show:
        note = usage_note(meter)
        if note:
            print(note, file=sys.stderr)
        path = code.transcript_path(sid, Path.cwd()) if sid else None
        if path is not None:
            learn(path)
            try:
                from . import plan

                plan.record_session(path, sid, Path.cwd(), env)
            except (OSError, ValueError, KeyError, TypeError):
                pass
            try:
                report = savings.report(path)
                if status:
                    report.update(dollars=None, plan=None, reason="Interrupted or failed session. Usage only.")
                print(savings.render(report), file=sys.stderr)
            except (ValueError, OSError):
                print("Session usage unavailable.", file=sys.stderr)
        else:
            print("No isolated transcript for this run. No savings estimate.", file=sys.stderr)
    return status

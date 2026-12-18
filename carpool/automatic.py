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

from . import code, savings

CACHE_KEYS = (code.CACHE_5M, "CLAUDE_CODE_PROMPT_CACHE_TTL", "DISABLE_PROMPT_CACHING")
# Prefer the full tool list when a queued request may need the tools omitted by startup trim.
FULL_TOOLS = re.compile(r"\b(workflows?|schedule\w*|wakeup|timers?|remind\w*|loop|reportfindings|"
                        r"report findings|listagents|list agents|list sessions|skills?)\b", re.I)
LITERAL = re.compile(r"\b(verbatim|raw output|exact output|byte.for.byte|unfiltered|unaltered|literal output)\b", re.I)


def policy_file():
    project = hashlib.sha256(str(Path.cwd().resolve()).encode()).hexdigest()
    return code.state_path().parent / "cache-policy" / (project + ".json")


def _history():
    try:
        data = json.loads(policy_file().read_text(encoding="utf-8"))
        if isinstance(data, list) and all(type(v) is int and abs(v) < 10**13 for v in data):
            return data[-6:]
    except (OSError, ValueError, RecursionError):
        pass
    return []


def short_cache():
    """A slow project can revert to client defaults. Explicit environment settings always win."""
    return not any(k in os.environ for k in CACHE_KEYS) and sum(_history()) >= 0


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
    """Keep only six signed, aggregate scores in a private file, never the chat or its ID."""
    try:
        score = cache_signal(log)
        if score is None:
            return
        dest = policy_file()
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        tmp = dest.with_suffix("." + uuid.uuid4().hex)
        with tmp.open("x", encoding="utf-8") as f:
            json.dump((_history() + [score])[-6:], f)
        tmp.replace(dest)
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


def launch(extra, meter, *, compact=True, trim=False, use_short=True, env=None):
    """The exact arguments and environment of an interactive session. Benchmarks reuse this, so they measure
    the settings users get rather than a copy. Returns (args, env, session ID or None)."""
    flags = {arg.split("=", 1)[0] for arg in extra}
    existing = {"--resume", "-r", "--continue", "-c", "--session-id", "--fork-session",
                "--no-session-persistence", "--from-pr", "--remote", "--teleport", "--worktree", "-w"}
    sid = None if flags & existing else str(uuid.uuid4())
    short = short_cache() if env is None else not any(k in env for k in CACHE_KEYS) and sum(_history()) >= 0
    env = dict(os.environ if env is None else env)
    env["CARPOOL_SESSION"] = "1"  # the plugin's tool-output hook stays out: this session has its own settings
    if use_short and short:
        env[code.CACHE_5M] = "1"
    args = code.trim_args(extra, trim=trim, compact=compact, meter=meter)
    if sid:
        args = ["--session-id", sid, *args]
    return args, env, sid


def interactive(claude, extra, meter, *, compact=True, trim=False, show=True, use_short=True):
    """Run the actual TTY directly. Give a new session its own ID so another chat is never reported."""
    args, env, sid = launch(extra, meter, compact=compact, trim=trim, use_short=use_short)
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
                report = savings.report(path)
                if status:
                    report.update(dollars=None, plan=None, reason="Interrupted or failed session. Usage only.")
                print(savings.render(report), file=sys.stderr)
            except (ValueError, OSError):
                print("Session usage unavailable.", file=sys.stderr)
        else:
            print("No isolated transcript for this run. No savings estimate.", file=sys.stderr)
    return status

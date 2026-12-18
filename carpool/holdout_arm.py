"""Which arm of the plan's holdout a Claude Code session is in. Standard library only: the hooks import it.

`carpool plan --apply` writes the plan as rollout policies (`plan-policies.json`, one per project and one, `*`, for
every project) and a local salt. Each session is placed by a coin of (salt, session id), so a session keeps its arm
for its whole life and nobody chooses it: "policy" sessions get the plan's levers, "control" sessions run plain
Claude Code (Carpool's hooks stay silent), and "none" means there is no active plan. CARPOOL_ARM, set by
`carpool code`, wins; CARPOOL_KILL_SWITCH=1 sends every session to plain Claude Code.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Optional

ARMS = ("policy", "control", "none")
ALL = "*"
MEASURED_MIN = 10  # sessions per arm before /carpool:status shows the measured saving (plan.MIN_ARM_SESSIONS)


def folder(env=None) -> Path:
    env = os.environ if env is None else env
    home = env.get("CARPOOL_HOME")
    return Path(home).expanduser() if home else Path(env.get("HOME") or Path.home()) / ".carpool"


def store_path(env=None) -> Path:
    return folder(env) / "plan-policies.json"


def replay_path(env=None) -> Path:
    return folder(env) / "plan-replay.json"


def estimate(wf, version, env=None) -> Optional[dict]:
    """The saving of this workflow's plan with its 90% range: measured on both arms once each has
    MEASURED_MIN sessions (carpool plan --status, the same numbers), else the replay on past conversations."""
    try:
        from carpool import plan as _plan  # the full package, when installed; this file also runs on its own

        d = _plan.status(env)["workflows"].get(wf) or {}
        m = d.get("saving")
        if m and min(m["sessions"].values()) >= MEASURED_MIN:
            return {"saving": m["saving_pct"] / 100, "range": [m["low_pct"] / 100, m["high_pct"] / 100],
                    "source": "measured", "n": m["sessions"]["carpool"] + m["sessions"]["solo"]}
    except Exception:  # noqa: BLE001 - the replay below still answers
        pass
    try:
        r = json.loads(replay_path(env).read_text(encoding="utf-8")).get(wf)
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(r, dict) or r.get("version") != version:
        return None
    return {"saving": r.get("saving"), "range": r.get("range"), "source": "replay", "n": r.get("conversations")}


def salt_path(env=None) -> Path:
    return folder(env) / "plan-salt"


def workflow(project: str, shape: str = "") -> str:
    """`claude-code:<project>` for sessions, `claude-code:<project>/queue` for `carpool code TASKS` runs."""
    return f"claude-code:{project}" + (f"/{shape}" if shape else "")


def project_of(cwd) -> str:
    return Path(cwd).name or "(root)" if cwd else "(unknown)"


def coin(salt: str, key: str, share: float) -> bool:
    """saving_holdout.assign, repeated here so the hooks need nothing but the standard library."""
    if share >= 1.0:
        return True
    if share <= 0.0:
        return False
    h = hashlib.sha256(f"{salt}:{key}".encode()).digest()
    return int.from_bytes(h[:8], "big") / 2.0 ** 64 < share


def policy_for(cwd, env=None, shape: str = "") -> tuple:
    """(workflow name, policy dict) that applies to a session in `cwd` (a queued run with shape="queue"), or
    (None, None)."""
    try:
        pols = json.loads(store_path(env).read_text(encoding="utf-8")).get("policies", {})
    except (OSError, ValueError, AttributeError):
        return None, None
    for wf in (workflow(project_of(cwd), shape), workflow(ALL, shape)):
        p = pols.get(wf)
        if isinstance(p, dict) and str(p.get("plan", "")).startswith("session:"):
            return wf, p
    return None, None


def arm(session_id, cwd, env=None, shape: str = "") -> str:
    env = os.environ if env is None else env
    if env.get("CARPOOL_ARM") in ARMS:
        return env["CARPOOL_ARM"]
    wf, pol = policy_for(cwd, env, shape)
    if pol is None or not pol.get("enabled", True):
        return "none"
    if env.get("CARPOOL_KILL_SWITCH") == "1":
        return "control"
    try:
        salt = salt_path(env).read_text(encoding="utf-8").strip()
    except OSError:
        return "none"
    share = float(pol.get("rollout_pct", 100.0)) / 100.0
    return "policy" if coin(salt, str(session_id or ""), share) else "control"


def levers(session_id, cwd, env=None, shape: str = "") -> tuple:
    """(arm, the plan's lever names for this session: empty unless the session is in the policy arm)."""
    a = arm(session_id, cwd, env, shape)
    if a != "policy":
        return a, ()
    _, pol = policy_for(cwd, env, shape)
    names = str((pol or {}).get("plan", "session:"))[len("session:"):]
    return a, tuple(n for n in names.split("+") if n)


# Levers a session started without Carpool's launcher still gets from carpool install or the plugin: hooks, MCP and
# skill (the "carpool install" column of `carpool levers`), and the shorter tool list after `carpool install --trim`.
# The rest, cache-5m included (install sets it for every session, both arms), only `carpool code` applies per session.
WITHOUT_LAUNCHER = ("group-output", "fanout", "mcp", "helper")


def missing(session_id, cwd, env=None, shape: str = "") -> list:
    """The plan's levers that cannot reach this session: none when Carpool's launcher started it (CARPOOL_ARM is
    set), else those that need the launcher. A session missing any is neither arm's evidence, and /carpool:status
    claims no saving for it."""
    env = os.environ if env is None else env
    if env.get("CARPOOL_ARM") in ARMS:
        return []
    _, pol = policy_for(cwd, env, shape)
    names = [n for n in str((pol or {}).get("plan", "session:"))[len("session:"):].split("+") if n]
    have = set(WITHOUT_LAUNCHER)
    try:
        record = json.loads((folder(env) / "claude-setup.json").read_text(encoding="utf-8"))
        if record.get("deny"):
            have.add("trim")
    except (OSError, ValueError, AttributeError):
        pass
    return [n for n in names if n not in have]


def status(session_id, cwd, env=None) -> dict:
    """What the Claude Code band shows (hooks/register.tsx): this session's arm and the plan's levers, and the realized
    arms of the plan's current version from `plan-realized.jsonl`. Counts and dollars only."""
    wf, pol = policy_for(cwd, env)
    a, names = levers(session_id, cwd, env)
    out = {"format": "carpool-band/1", "project": project_of(cwd), "arm": a, "workflow": wf,
           "levers": list(names), "plan": [], "trial": [], "enabled": False, "share_pct": None, "reason": "",
           "arms": {}, "saving": None, "kill_switch": (os.environ if env is None else env).get("CARPOOL_KILL_SWITCH") == "1"}
    if pol is None:
        return out
    out.update(plan=[n for n in str(pol.get("plan", ""))[len("session:"):].split("+") if n],
               trial=[n for n in str(pol.get("trial", "")).split("+") if n], enabled=bool(pol.get("enabled", True)),
               share_pct=pol.get("rollout_pct"), reason=str(pol.get("disabled_reason", "")))
    arms = {k: {"sessions": 0, "tasks": 0, "checked": 0, "passed": 0, "usd": 0.0} for k in ("policy", "control")}
    try:
        lines = (folder(env) / "plan-realized.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("workflow") != wf or r.get("policy_version") != pol.get("version"):
            continue
        x = arms.get(r.get("arm"))
        if x is None:
            continue
        x["sessions"] += int(r.get("sessions", 1))
        x["tasks"] += int(r.get("tasks", 1))
        x["checked"] += int(r.get("checked", 0))
        x["passed"] += int(r.get("checks_passed", 0))
        x["usd"] += float(r.get("cost_usd") or 0.0)
    out["arms"] = arms
    out["missing"] = missing(session_id, cwd, env)
    out["estimate"] = estimate(wf, pol.get("version"), env)
    p, c = arms["policy"], arms["control"]
    if p["sessions"] >= 2 and c["sessions"] >= 2 and c["usd"] > 0:  # a point estimate; the range is in plan --status
        out["saving"] = round(1 - (p["usd"] / p["tasks"]) / (c["usd"] / c["tasks"]), 4)
    return out


if __name__ == "__main__":  # python3 -I holdout_arm.py SESSION_ID CWD: the band's data as JSON
    import sys

    print(json.dumps(status(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2] if len(sys.argv) > 2 else "")))

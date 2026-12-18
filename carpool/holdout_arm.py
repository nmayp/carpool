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

ARMS = ("policy", "control", "none")
ALL = "*"


def folder(env=None) -> Path:
    env = os.environ if env is None else env
    home = env.get("CARPOOL_HOME")
    return Path(home).expanduser() if home else Path(env.get("HOME") or Path.home()) / ".carpool"


def store_path(env=None) -> Path:
    return folder(env) / "plan-policies.json"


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

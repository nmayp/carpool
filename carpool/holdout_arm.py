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
import re
from pathlib import Path
from typing import Optional

ARMS = ("policy", "control", "none")
ALL = "*"
MEASURED_MIN = 10  # sessions per arm before /carpool:status shows the measured saving (plan.MIN_ARM_SESSIONS)
TRIM_TOOLS = ("Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents")  # trim: rarely used tools left out
SKILL_CHARS = 150  # trim: skill descriptions cut to this many characters
# trim: the tokens TRIM_TOOLS' definitions add to every request. Measured on real Claude Code 2.1.352 requests, the
# same "say ok" with and without trim: 6,383 tokens more without, for 15,050 characters of tool definitions and 3,882
# of skill descriptions, 2.97 characters a token (not 4); the band counts them on each request it saves
TRIM_TOOL_TOKENS = 5070
# Each tool's part of it, from one-word sessions with one tool left out at a time (Claude Code 2.1.357, 23 December 2026)
TRIM_TOOL_EACH = {"Workflow": 1996, "ScheduleWakeup": 1546, "ReportFindings": 906, "ListAgents": 622}
CHARS_PER_TOKEN = 2.97
# Levers the plugin's hooks module applies itself, per session and arm, in any Claude Code session (one the app
# started too): trim hides TRIM_TOOLS and cuts skill descriptions; startup-audit moves the MCP tools your recent
# history never called behind ToolSearch, where they stay reachable; startup-text cuts the start-up text of
# connectors and skills it never used (carpool/start_text.py).
MOD = ("trim", "startup-audit", "startup-text", "clear-cold", "keep-warm")
CLEAR_COLD_AT, CLEAR_COLD_KEEP = 60_000, 3  # clear-cold: clear when a cold context passes this size; keep this many results
WARM_MAX, WARM_LEAD_S = 12, 30  # keep-warm: refreshes in one pause at most; how long before the 5-minute expiry each goes
TEXT_SKILL_CHARS = 60  # startup-text: an unused skill's description cut to this many characters


def folder(env=None) -> Path:
    env = os.environ if env is None else env
    home = env.get("CARPOOL_HOME")
    return Path(home).expanduser() if home else Path(env.get("HOME") or Path.home()) / ".carpool"


def store_path(env=None) -> Path:
    return folder(env) / "plan-policies.json"


def replay_path(env=None) -> Path:
    return folder(env) / "plan-replay.json"


def start_path(env=None) -> Path:
    """The starting estimate (`carpool plan --start --estimate`): the replay on other chats, kept for as long as this
    machine has too few chats of its own to replay."""
    return folder(env) / "plan-start.json"


def used_path(env=None) -> Path:
    """The MCP tools your last 30 days of conversations called (`carpool plan --apply` writes it); in a paired
    benchmark session, the benchmark's own usage profile (CARPOOL_BENCH_USED), the same in both arms."""
    bench = (os.environ if env is None else env).get("CARPOOL_BENCH_USED")
    return Path(bench) if bench else folder(env) / "startup-used.json"


def first_run_path(env=None) -> Path:
    """Written when the plugin made the first plan by itself (carpool.plan.first): whether the person was told."""
    return folder(env) / "first-run.json"


def trimmed(env=None) -> list:
    """The tools trim leaves out here: not those your last 30 days used."""
    u = _json(used_path(env))
    used = u.get("tools") if isinstance(u, dict) and isinstance(u.get("tools"), list) else []
    return [t for t in TRIM_TOOLS if t not in used]


def app_path(env=None) -> Path:
    """What the plugin measured of the app's start-up: the MCP tool tokens sent with every call, and how many of them
    are tools your history never called (what startup-audit moves behind ToolSearch)."""
    return folder(env) / "app-startup.json"


def delivered_path(session_id, env=None) -> Path:
    """The levers the plugin applied to one session, and whether from its start (hooks/register.tsx writes it)."""
    return folder(env) / "mod-sessions" / (re.sub(r"[^A-Za-z0-9_.-]", "_", str(session_id or "")) + ".json")


def _json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def delivered(session_id, env=None) -> list:
    """The levers the plugin applied to this session from its start: a session that got them part-way is no arm's
    evidence, so it counts none."""
    d = _json(delivered_path(session_id, env))
    if not isinstance(d, dict) or d.get("from_start") is not True:
        return []
    return [n for n in d.get("levers") or [] if n in MOD]


def used_tools(env=None) -> Optional[list]:
    u = _json(used_path(env))
    return [str(x) for x in u["mcp_tools"]] if isinstance(u, dict) and isinstance(u.get("mcp_tools"), list) else None


def used_text(env=None) -> Optional[dict]:
    """The MCP servers and skills your last 30 days used, when `carpool plan --apply` recorded them."""
    u = _json(used_path(env))
    if not isinstance(u, dict) or not isinstance(u.get("mcp_servers"), list) or not isinstance(u.get("skills"), list):
        return None
    return {"servers": [str(x) for x in u["mcp_servers"]], "skills": [str(x) for x in u["skills"]]}


def deliver(names, env=None) -> dict:
    """What the plugin applies for the plan's levers `names` (empty outside the policy arm)."""
    out = {}
    if "trim" in names:
        out["trim"] = {"tools": trimmed(env), "skill_chars": SKILL_CHARS}
    keep = used_tools(env) if "startup-audit" in names else None
    if keep is not None:
        out["defer"] = {"keep": keep}
    text = used_text(env) if "startup-text" in names else None
    if text is not None:
        out["text"] = {**text, "skill_chars": TEXT_SKILL_CHARS}
    if "clear-cold" in names:  # the plugin runs this file as a script: no import from the package here
        out["clear_cold"] = {"at": CLEAR_COLD_AT, "keep": CLEAR_COLD_KEEP}
    if "keep-warm" in names:  # inert on the 1-hour cache: the plugin refreshes only a 5-minute one
        out["keep_warm"] = {"max": WARM_MAX, "lead_s": WARM_LEAD_S}
    return out


def _replay(wf, version, env=None) -> Optional[dict]:
    try:
        r = json.loads(replay_path(env).read_text(encoding="utf-8")).get(wf)
    except (OSError, ValueError, AttributeError):
        return None
    return r if isinstance(r, dict) and r.get("version") == version else None


APPLIED, NOT_APPLIED, OFF, UNMEASURED = ("applied here", "not applied here, so not saved",
                                          "off: here they cost more or save almost nothing", "not measured on your history")
COSTS_MORE = {"cache-5m": "your pauses outlast 5 minutes, so the cache is written again",
              "fanout": "tasks merged into one helper carry each other's context",
              "clear": "cleared results are needed again and paid again"}
UNMEASURED_WHY = {"startup-audit": "the plugin measures it in a session without it; then carpool plan --apply",
                  "startup-text": "your chats' logs carry no connector notes, tool list or skill listing to size it by",
                  "queue": "only for queued tasks: carpool code TASKS", "checked": "only for queued tasks: carpool code TASKS",
                  "thinking": "no offline replay: your logs keep no thinking text to size it by",
                  "helper": "no offline replay yet", "mcp": "no lookups or record work in your history"}


def view(st: dict) -> list:
    """Every lever of the replay for /carpool:status, grouped (applied, not applied, off, not measured), each with its
    share of your spend, its 90% range and why, and what the app adds at start-up: why the saving here is what it is."""
    groups = {APPLIED: [], NOT_APPLIED: [], OFF: [], UNMEASURED: []}
    e = st.get("estimate") or {}
    live = bool(st.get("plan") and st.get("enabled") and not st.get("kill_switch"))
    for lv in e.get("levers") or []:
        item = {"title": lv["title"], "saving": lv.get("saving"), "range": lv.get("range")}
        state, name = lv.get("state", ""), lv["lever"]
        if live and name in st.get("plan", []):
            if st.get("arm") != "policy":
                groups[NOT_APPLIED].append({**item, "why": "this session ran plain, as the comparison"})
            elif name in st.get("missing", []):
                why = ("the plugin applies it from a session's start; this one began before, or its cache was warm"
                       if name in MOD else "needs carpool code to start the session")
                groups[NOT_APPLIED].append({**item, "why": why})
            else:
                groups[APPLIED].append({**item, "why": "in the plan"})
        elif state == "not deliverable in Claude Code":
            groups[NOT_APPLIED].append({**item, "why": "Claude Code has no setting for it"})
        elif state.startswith("off: this work used"):
            groups[OFF].append({**item, "why": "your work used a tool it removes"})
        elif state.startswith("off: not yet tested"):
            groups[NOT_APPLIED].append({**item, "why": state[len("off: "):]})
        elif state == "trial" and name not in st.get("trial", []):
            groups[NOT_APPLIED].append({**item, "why": "not yet tested in paired chats: carpool plan --apply --trial "
                                                       "runs it in half of sessions until its pass rate is certified"})
        elif state.startswith("off") or state in ("on", "trial"):
            costs = (lv.get("saving") or 0) < 0
            groups[OFF].append({**item, "why": COSTS_MORE.get(name, "costs more here") if costs else "saves almost nothing here"})
        else:
            groups[UNMEASURED].append({**item, "why": UNMEASURED_WHY.get(name, state)})
    app = e.get("app_startup")
    if app:
        title = (f"start-up the app adds ({app['tokens'] // 1000}k tokens per call)" if app.get("tokens")
                 else "start-up the app adds")
        why = ("at most; start-up audit moves unused connector tools behind ToolSearch, your connector settings "
               "shrink the rest" if app.get("tokens")
               else "run carpool startup to measure it")
        groups[NOT_APPLIED if app.get("tokens") else UNMEASURED].append(
            {"title": title, "saving": app.get("saving"), "range": app.get("range"), "why": why})
    return [{"heading": h, "items": items} for h, items in groups.items() if items]


def estimate(wf, version, env=None) -> Optional[dict]:
    """The saving of this workflow's plan with its 90% range: measured on both arms once each has
    MEASURED_MIN sessions (carpool plan --status, the same numbers), else the replay on past conversations."""
    try:
        from carpool import plan as _plan  # the full package, when installed; this file also runs on its own

        d = _plan.status(env)["workflows"].get(wf) or {}
        m = d.get("saving")
        if m and min(m["sessions"].values()) >= MEASURED_MIN:
            return {"saving": m["saving_pct"] / 100, "range": [m["low_pct"] / 100, m["high_pct"] / 100],
                    "source": "measured", "n": m["sessions"]["carpool"] + m["sessions"]["solo"],
                    "levers": (_replay(wf, version, env) or {}).get("levers") or [],
                    "app_startup": (_replay(wf, version, env) or {}).get("app_startup")}
    except Exception:  # noqa: BLE001 - the replay below still answers
        pass
    r = _replay(wf, version, env)
    if r is None:
        return None
    return {"saving": r.get("saving"), "range": r.get("range"), "source": r.get("source") or "replay", "n": r.get("conversations"),
            "plan_saving": r.get("plan_saving"), "plan_range": r.get("plan_range"),
            "levers": r.get("levers") or [], "app_startup": r.get("app_startup")}


def plan_weights() -> list:
    """The plan meter's weights for a cache read and an output token (input and 5-minute writes count 1), fit from plan-meter
    readings (results/savings/README.md): the band counts this session's tokens with them."""
    cal = _json(Path(__file__).parent / "data" / "savings_calibration.json") or {}
    return list(cal.get("plan_point") or [0.03, 4])


def plan_write_1h() -> list:
    """The plan meter's weight for a 1-hour cache write (input and 5-minute writes count 1): [point, low, high], fit
    from paired plan-meter readings (results/plan-meter/README.md)."""
    cal = _json(Path(__file__).parent / "data" / "savings_calibration.json") or {}
    return list(cal.get("plan_write_1h") or [1.86, 0.57, 2.29])


def plan_weight_set() -> list:
    """Every (cache read, output) weight pair the plan-meter readings fit: the band's range over how the plan counts."""
    cal = _json(Path(__file__).parent / "data" / "savings_calibration.json") or {}
    return [list(w) for w in cal.get("plan_weights") or [[0.03, 4]]]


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
    bench = (os.environ if env is None else env).get("CARPOOL_BENCH")
    if bench:  # a paired benchmark: the levers it names ("startup-text+clear-cold"), every plugin lever for "1"
        return a, MOD if bench == "1" else tuple(n for n in MOD if n in bench.split("+"))
    _, pol = policy_for(cwd, env, shape)
    names = str((pol or {}).get("plan", "session:"))[len("session:"):]
    return a, tuple(n for n in names.split("+") if n)


# Levers a session started without Carpool's launcher still gets in one arm only: the hooks of carpool install or the
# plugin, which stay silent in the holdout. Settings (the shorter tool list of `carpool install --trim`, the cache),
# the MCP tools and the skill reach every session, both arms alike, so only `carpool code` applies those per session.
WITHOUT_LAUNCHER = ("group-output", "fanout")


def missing(session_id, cwd, env=None, shape: str = "") -> list:
    """The plan's levers that cannot reach this session: none when Carpool's launcher started it (CARPOOL_ARM is
    set), else those that need the launcher and that the plugin did not apply from the session's start. A session
    missing any is neither arm's evidence, and /carpool:status claims no saving for it."""
    env = os.environ if env is None else env
    if env.get("CARPOOL_ARM") in ARMS:
        return []
    _, pol = policy_for(cwd, env, shape)
    names = [n for n in str((pol or {}).get("plan", "session:"))[len("session:"):].split("+") if n]
    applied = delivered(session_id, env)
    return [n for n in names if n not in WITHOUT_LAUNCHER and n not in applied]


def status(session_id, cwd, env=None) -> dict:
    """What the Claude Code band shows (hooks/register.tsx): this session's arm and the plan's levers, and the realized
    arms of the plan's current version from `plan-realized.jsonl`. Counts and dollars only."""
    wf, pol = policy_for(cwd, env)
    a, names = levers(session_id, cwd, env)
    out = {"format": "carpool-band/1", "project": project_of(cwd), "arm": a, "workflow": wf,
           "levers": list(names), "plan": [], "trial": [], "enabled": False, "share_pct": None, "reason": "",
           "arms": {}, "saving": None, "kill_switch": (os.environ if env is None else env).get("CARPOOL_KILL_SWITCH") == "1",
           "deliver": deliver(names, env), "startup_used": used_tools(env),
           "text_used": used_text(env), "plan_weights": plan_weights(),
           "plan_weight_set": plan_weight_set(), "plan_write_1h": plan_write_1h(),
           "trim_tool_tokens": sum(TRIM_TOOL_EACH[t] for t in trimmed(env)), "trim_tool_each": TRIM_TOOL_EACH,
           "chars_per_token": CHARS_PER_TOKEN,
           "files": {"delivered": str(delivered_path(session_id, env)), "app": str(app_path(env))}}
    if out["deliver"]:  # the plugin records what it applied here; $.fs cannot make the folder
        delivered_path(session_id, env).parent.mkdir(parents=True, exist_ok=True)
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
    out["view"] = view(out)
    p, c = arms["policy"], arms["control"]
    if p["sessions"] >= 2 and c["sessions"] >= 2 and c["usd"] > 0:  # a point estimate; the range is in plan --status
        out["saving"] = round(1 - (p["usd"] / p["tasks"]) / (c["usd"] / c["tasks"]), 4)
    return out


if __name__ == "__main__":  # python3 -I holdout_arm.py SESSION_ID CWD: the band's data as JSON
    import sys

    print(json.dumps(status(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2] if len(sys.argv) > 2 else "")))

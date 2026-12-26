"""One private randomized trial per project. No prompt, response, path or session ID in the data."""
from __future__ import annotations

import hashlib
import json
import math
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from statistics import mean

from . import code, saving_holdout

FORMAT = "junyir-experiment/1"
POLICY = ("50/50 per eligible queue in this folder. Both arms share one conversation. "
          "Control keeps Claude's tools and cache defaults. Junyir requests trim and 5m. "
          "Only default queues of 1–12 tasks without overrides qualify. Explicit profiles opt out.")
MIN_ARM = 10


def _path():
    project = hashlib.sha256(str(Path.cwd().resolve()).encode()).hexdigest()
    return code.state_path().parent / "experiments" / (project + ".sqlite3")


@contextmanager
def _store(create=False):
    """Serialize reservations, never hold the lock during a model call."""
    path = _path()
    if not create and not path.exists():
        yield {}
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS trial (id INTEGER PRIMARY KEY, data TEXT)")
            row = db.execute("SELECT data FROM trial WHERE id=1").fetchone()
            state = json.loads(row[0]) if row else {}
            yield state
            if not state:
                db.execute("DELETE FROM trial")
            elif not row or row[0] != json.dumps(state):
                db.execute("INSERT OR REPLACE INTO trial VALUES(1, ?)", (json.dumps(state),))
    except sqlite3.Error as exc:
        raise ValueError(f"cannot access local trial database ({exc})") from exc


def start(target):
    if not 4 <= target <= 500:
        raise ValueError("choose 4 to 500 sessions")
    with _store(create=True) as state:
        if state:
            raise ValueError("trial already exists. Review results and delete it before starting another")
        state.update(format=FORMAT, salt=secrets.token_hex(24), target=target, stopped=False, sessions=[])


def stop(delete=False):
    with _store() as state:
        if not state:
            raise ValueError("no trial in this folder")
        if delete:
            state.clear()
        else:
            state["stopped"] = True


def snapshot():
    with _store() as state:
        return {k: state[k] for k in ("format", "target", "stopped", "sessions")} if state else None


def status():
    data = snapshot()
    if not data:
        return "No experiment in this folder."
    n = len(data["sessions"])
    pending = sum(r["outcome"] is None for r in data["sessions"])
    phase = "stopped" if data["stopped"] else "active" if n < data["target"] else "enrollment closed"
    return f"Experiment {phase} · {n}/{data['target']} assigned · {pending} unfinished.\n{POLICY}"


def reserve(tasks):
    """Persist assignment first. Crashes remain visible and cannot turn into free successes."""
    with _store() as state:
        if not state or state["stopped"] or len(state["sessions"]) >= state["target"]:
            return None
        index = len(state["sessions"])
        arm = "junyir" if saving_holdout.assign(state["salt"], str(index)) else "control"
        state["sessions"].append({"arm": arm, "tasks": tasks, "outcome": None})
        return state["salt"], index, arm


def finish(ticket, record, seconds):
    salt, index, _ = ticket
    chat = record["chats"][0]
    with _store() as state:
        if state.get("salt") != salt:  # deleted or replaced while this session ran
            return
        row = state["sessions"][index]
        complete = (not record.get("interrupted") and chat["tasks"] == row["tasks"]
                    and chat["done"] + chat["failed"] == row["tasks"])
        row["outcome"] = {
            "usd": None if chat.get("cost_missing") or record.get("interrupted") else chat["cli_usd"],
            "completed": chat["done"], "attempted": chat["done"] + chat["failed"],
            "accepted": chat["checks_passed"] + chat["redone"] if record["check"] else None,
            "retries": chat["retries"], "seconds": round(seconds, 3), "complete": complete,
        }


def _count(v, limit):
    return type(v) is int and 0 <= v <= limit


def _number(v):
    return type(v) in (float, int) and 0 <= v < 1e12 and math.isfinite(v)


def validate(data):
    """Accept only the counts schema. Never echo arbitrary text from an imported file."""
    if not (isinstance(data, dict) and set(data) == {"format", "sessions", "target", "stopped"}
            and data["format"] == FORMAT and type(data["stopped"]) is bool
            and _count(data["target"], 500) and data["target"] >= 4
            and isinstance(data["sessions"], list) and len(data["sessions"]) <= data["target"]):
        raise ValueError("invalid experiment export")
    for row in data["sessions"]:
        if not (isinstance(row, dict) and set(row) == {"tasks", "arm", "outcome"}
                and row["arm"] in ("junyir", "control") and _count(row["tasks"], 12) and row["tasks"]):
            raise ValueError("invalid session counts")
        o = row["outcome"]
        if o is None:
            continue
        if not (isinstance(o, dict) and set(o) == {"usd", "seconds", "attempted", "completed",
                                                  "accepted", "retries", "complete"}
                and _number(o["seconds"]) and (o["usd"] is None or _number(o["usd"]))
                and _count(o["attempted"], row["tasks"]) and _count(o["completed"], o["attempted"])
                and _count(o["retries"], row["tasks"]) and type(o["complete"]) is bool
                and (not o["complete"] or o["attempted"] == row["tasks"])
                and (o["accepted"] is None or _count(o["accepted"], o["completed"]))):
            raise ValueError("invalid session outcome")


def _arm(rows):
    known = [r["outcome"] for r in rows if r["outcome"] is not None]
    tasks = sum(r["tasks"] for r in rows)
    incomplete = len(rows) - sum(o["complete"] for o in known)
    missing = len(rows) - sum(o["usd"] is not None for o in known)
    priced = bool(rows) and not missing and not incomplete
    checked = bool(rows) and not incomplete and all(o["accepted"] is not None for o in known)
    accepted = sum(o["accepted"] for o in known) if checked else None
    done = sum(o["completed"] for o in known)
    usd = sum(o["usd"] for o in known) if not missing and rows else None
    return {"sessions": len(rows), "tasks": tasks, "incomplete": incomplete, "missing_cost": missing,
            "attempted": sum(o["attempted"] for o in known), "completed": done, "accepted": accepted,
            "completion_rate": done / tasks if tasks and not incomplete else None,
            "acceptance_rate": accepted / tasks if checked else None,
            "retries": sum(o["retries"] for o in known), "usd": usd,
            "usd_per_task": mean(o["usd"] / r["tasks"] for o, r in zip(known, rows)) if priced else None,
            "usd_per_accepted": usd / accepted if priced and accepted else None,
            "seconds_per_task": sum(o["seconds"] for o in known) / tasks if tasks and not incomplete else None}


def results(data):
    if data is None:
        raise ValueError("no trial in this folder")
    validate(data)
    rows = data["sessions"]
    arms = {arm: _arm([r for r in rows if r["arm"] == arm]) for arm in ("control", "junyir")}
    out = {"policy": POLICY, "target": data["target"], "arms": arms, "estimate": None,
           "cost_result": "inconclusive"}
    if len(rows) < data["target"]:
        out["reason"] = "Enrollment stopped early." if data["stopped"] else "Still collecting sessions."
    elif any(a["incomplete"] or a["missing_cost"] for a in arms.values()):
        out["reason"] = "Unfinished sessions, changed task schedules or missing costs."
    elif any(a["sessions"] < MIN_ARM for a in arms.values()):
        out["reason"] = f"Fewer than {MIN_ARM} sessions in an arm."
    elif not arms["control"]["usd"]:
        out["reason"] = "No positive control cost."
    else:
        entries = [saving_holdout.record("solo" if r["arm"] == "control" else "junyir", r["tasks"],
                                         usd=r["outcome"]["usd"]) for r in rows]
        try:
            estimate = saving_holdout.estimate_saving(entries, currency="usd", level=0.95)
        except ImportError:
            out["reason"] = "Install the experiment extra for the statistical range."
            return out
        estimate["sessions"]["control"] = estimate["sessions"].pop("solo")
        out["estimate"] = estimate
        if estimate["low_pct"] <= -399.999 or estimate["high_pct"] >= 97.999:
            out["reason"] = "Range reaches the limits of the estimator."
        elif estimate["low_pct"] <= 0 <= estimate["high_pct"]:
            out["reason"] = "The range includes zero."
        else:
            out["cost_result"] = "lower cost" if estimate["low_pct"] > 0 else "higher cost"
    return out


def render(report):
    def fmt(x, spec=".4f"):
        return "unknown" if x is None else format(x, spec)

    lines = [report["policy"], f"Target · {report['target']} sessions"]
    for arm, a in report["arms"].items():
        lines.extend([
            f"{arm.title()} · {a['sessions']} sessions · {a['tasks']} planned tasks · {a['incomplete']} incomplete sessions",
            f"  Attempted {a['attempted']} · completed {a['completed']} ({fmt(a['completion_rate'], '.1%')})"
            f" · check pass rate {fmt(a['acceptance_rate'], '.1%')} · retries {a['retries']}",
            f"  List USD {fmt(a['usd'])} · mean per task {fmt(a['usd_per_task'])}"
            f" · per accepted task {fmt(a['usd_per_accepted'])} · seconds/task {fmt(a['seconds_per_task'], '.2f')}",
        ])
    if report["estimate"]:
        e = report["estimate"]
        lines.append(f"Estimated savings {e['saving_pct']:+.1f}% · 95% randomization range "
                     f"[{e['low_pct']:+.1f}%, {e['high_pct']:+.1f}%] assuming a constant proportional effect.")
    lines.append(f"Cost result · {report['cost_result']}. " + report.get("reason", ""))
    lines.append("Sessions weigh equally for cost per task. Check outcomes and time are descriptive. "
                 "Quality equivalence and quota effects remain untested.")
    return "\n".join(lines)

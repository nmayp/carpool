"""How much one carpool session saved, read from that session's own log. No second run, no model call.

A grouped session runs several tasks one after another in one conversation, so later tasks reuse what earlier ones
read. `estimate` gives the share of cost saved on tasks 2..n against running each of those tasks in a fresh
conversation (one helper per task), with a 90% range, in two currencies. It is not a saving against doing the tasks
in the main conversation yourself, which the public SWE-bench check found cheaper than any way of delegating
(bench/optimizer_lab/results/public-own-arm.json).

- dollars: API list price with Anthropic's current ratios (cache write 1.25x input, cache read 0.05x, output 5x;
  Claude Opus 5.5 and Sonnet 5.5). The first task costs the same either way and is not counted.
- plan: subscription usage, weighted input + cache write + r * cache read + o * output. The weights (r, o) were fit
  after the fact from plan-meter readings; the range is the union over the 90% set of weights.

Method: replay each task's calls as if in a fresh conversation (carried context removed from every cache read, the
fresh first-call cache write put back), then scale by a factor calibrated on 22 recorded sessions in 11 Python
packages, where every task was also run alone twice. The range is split-conformal by package: half-width = the
largest package error in the calibration set. Numbers and checks: results/savings/README.md.

Tested only on Claude Code subagent sessions (Sonnet 5.5) doing 6 to 12 small bug fixes in one conversation. In 8
held-out sessions on 4 packages the calibration never saw, the range held 8 of 8 times, ±5.5 points for dollars and
±10.4 for plan. Eight sessions cannot prove 90%; elsewhere, treat the range as a rough guide.
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path
from typing import Iterable, Optional

FORMAT = "carpool-savings/1"
CALIBRATION = Path(__file__).parent / "data" / "savings_calibration.json"
TESTED_MODELS = ("claude-sonnet-5-5",)
TESTED_TASKS = (6, 12)
# Dollars in units of the input price: input and 5-minute cache write 1.25, cache read 0.05, output 5.
USD = {"input": 1.25, "cache_write": 1.25, "cache_read": 0.05, "output": 5.0}
SYNTHETIC = "<synthetic>"
_NOT_TASKS = ("<command-", "<local-command", "<bash-", "[Request interrupted", "Caveat: ")


# --- reading a log -------------------------------------------------------------------------------------------------
def _usage(u: dict) -> dict:
    return {"inp": int(u.get("input_tokens") or 0), "cw": int(u.get("cache_creation_input_tokens") or 0),
            "cr": int(u.get("cache_read_input_tokens") or 0), "out": int(u.get("output_tokens") or 0)}


def _text_of(content) -> Optional[str]:
    """The prompt text of a user event, or None for tool results and other non-prompt events."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        texts = [b.get("text") or "" for b in content if isinstance(b, dict) and b.get("type") == "text"]
        return "\n".join(texts) if texts else None
    return None


def _starts_task(event: dict) -> bool:
    """A task starts at a prompt: one the user typed, or a message delivered to a subagent by the agent that runs it."""
    if event.get("type") != "user" or event.get("isCompactSummary"):
        return False
    origin = event.get("origin")
    delivered = isinstance(origin, dict) and origin.get("kind") in ("coordinator", "agent", "user")
    if event.get("isMeta") and not delivered:
        return False
    text = _text_of((event.get("message") or {}).get("content"))
    return bool(text and text.strip()) and not text.lstrip().startswith(_NOT_TASKS)


def tasks_from_transcript(path: Path | str) -> tuple[list[list[dict]], set[str]]:
    """Calls per task from a Claude Code transcript (JSONL), and the models seen. A call belongs to the task whose
    prompt came last before it. Streamed copies of one response (same message ID) count once, with the largest
    output count. Only usage numbers are kept."""
    tasks: list[list[dict]] = []
    seen: dict[str, dict] = {}
    models: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if _starts_task(event):
            if not tasks or tasks[-1]:
                tasks.append([])
            continue
        message = event.get("message") if isinstance(event.get("message"), dict) else {}
        if event.get("type") != "assistant" or not message.get("usage") or message.get("model") == SYNTHETIC:
            continue
        ident = message.get("id") or event.get("requestId")
        usage = _usage(message["usage"])
        if ident in seen:
            if usage["out"] >= seen[ident]["out"]:
                seen[ident].update(usage)
            continue
        if not tasks:
            tasks.append([])
        tasks[-1].append(usage)
        if ident:
            seen[ident] = usage
        if message.get("model"):
            models.add(str(message["model"]))
    return [t for t in tasks if t], models


def task_rows(tasks: Iterable[list[dict]]) -> list[dict]:
    """Per-task totals. Each call is a dict with inp, cw, cr, out (as `tasks_from_transcript` gives) or with
    Anthropic usage field names (input_tokens, cache_creation_input_tokens, ...)."""
    rows = []
    for calls in tasks:
        calls = [c if "inp" in c else _usage(c) for c in calls]
        if not calls:
            continue
        first = calls[0]
        rows.append({"k": len(calls), **{f: sum(c[f] for c in calls) for f in ("inp", "cw", "cr", "out")},
                     "ctx1": first["inp"] + first["cw"] + first["cr"], "cw1": first["inp"] + first["cw"]})
    return rows


# --- the estimate --------------------------------------------------------------------------------------------------
def load_calibration(path: Path | str = CALIBRATION) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _cost(r: dict, cur: str) -> float:
    if cur == "usd":
        return USD["input"] * r["inp"] + USD["cache_write"] * r["cw"] + USD["cache_read"] * r["cr"] + USD["output"] * r["out"]
    rho_r, rho_o = _weights(cur)
    return r["inp"] + r["cw"] + rho_r * r["cr"] + rho_o * r["out"]


def _replay(r: dict, cur: str, c0: float, w0: float) -> float:
    """The task's own calls priced as in a fresh conversation: context carried above c0 comes off every call's cache
    read, and the fresh first call's uncached input w0 is written instead of the task's own first write."""
    read, write = (USD["cache_read"], USD["cache_write"] - USD["cache_read"]) if cur == "usd" else \
                  (_weights(cur)[0], 1 - _weights(cur)[0])
    return _cost(r, cur) - read * r["k"] * (r["ctx1"] - c0) + write * (w0 - r["cw1"])


def _weights(cur: str) -> tuple[float, float]:
    r, o = cur.split("@", 1)[1].split(",")
    return float(r), float(o)


def plan_name(w) -> str:
    return "plan@%g,%g" % tuple(w)


def constants(first: dict, kappa: float) -> tuple[float, float, bool]:
    """(c0, w0, cold): a fresh conversation's first-call context and uncached input, from the session's first task.
    If that first call read nothing from cache (a cold start), w0 is kappa * c0, kappa from the calibration."""
    cold = first["ctx1"] - first["cw1"] <= 0
    return first["ctx1"], (kappa * first["ctx1"] if cold else first["cw1"]), cold


def calibration_factor(cal: dict, cur: str, exclude_package: Optional[str] = None) -> tuple[float, float, int]:
    """(L, q, packages): L = mean log(solo / replay) over the calibration sessions; q = the largest package error,
    a package's error being its sessions' largest |o - mean o of the other packages|."""
    pool = [s for s in cal["sessions"] if s["package"] != exclude_package]
    by_pkg: dict[str, list[float]] = {}
    for s in pool:
        by_pkg.setdefault(s["package"], []).append(s["o"][cur])
    errors = []
    for pkg, values in by_pkg.items():
        rest = statistics.mean(s["o"][cur] for s in pool if s["package"] != pkg)
        errors.append(max(abs(v - rest) for v in values))
    return statistics.mean(s["o"][cur] for s in pool), max(errors), len(by_pkg)


def _range(G: float, R: float, L: float, q: float) -> dict:
    return {"saving": 1 - G / (R * math.exp(L)), "low": 1 - G / (R * math.exp(L - q)), "high": 1 - G / (R * math.exp(L + q))}


def estimate(rows: list[dict], cal: Optional[dict] = None, *, models: Iterable[str] = (),
             exclude_package: Optional[str] = None) -> dict:
    """Savings of one grouped session from its per-task rows (`task_rows`), in order. Shares are fractions (0.58 = 58%)."""
    if len(rows) < 2:
        raise ValueError("found fewer than two tasks. The estimate needs the tasks sent as separate messages to one "
                         "conversation; a helper given every task in one launch prompt cannot be split into tasks yet")
    cal = cal or load_calibration()
    c0, w0, cold = constants(rows[0], cal["kappa"])
    judged = rows[1:]

    def one(cur: str) -> dict:
        R = sum(_replay(r, cur, c0, w0) for r in judged)
        G = sum(_cost(r, cur) for r in judged)
        if R <= 0 or G <= 0:
            raise ValueError("this log has no usable token counts")
        L, q, m = calibration_factor(cal, cur, exclude_package)
        return {**_range(G, R, L, q), "packages": m}

    dollars = one("usd")
    plans = {plan_name(w): one(plan_name(w)) for w in cal["plan_weights"]}
    point = plans[plan_name(cal["plan_point"])]
    models = sorted(set(models))
    notes = []
    if not TESTED_TASKS[0] <= len(rows) <= TESTED_TASKS[1]:
        notes.append(f"{len(rows)} tasks: tested on {TESTED_TASKS[0]} to {TESTED_TASKS[1]}, so the range may be off")
    if models and not set(models) <= set(TESTED_MODELS):
        notes.append("models " + ", ".join(models) + ": tested on " + ", ".join(TESTED_MODELS) + " only")
    if cold:
        notes.append("the first task started with an empty cache, so the fresh first-call write is estimated")
    return {"format": FORMAT, "tasks": len(rows), "judged_tasks": len(judged), "models": models,
            "baseline": "each task in its own fresh conversation (one helper per task)",
            "dollars": dollars,
            "plan": {"saving": point["saving"], "low": min(p["low"] for p in plans.values()),
                     "high": max(p["high"] for p in plans.values()), "packages": point["packages"],
                     "weights": "fit after the fact (R52 plan-meter readings)"},
            "tested_on": "Claude Code subagent sessions (Sonnet 5.5), 6 to 12 small bug fixes in one conversation",
            "notes": notes}


def estimate_transcript(path: Path | str, cal: Optional[dict] = None) -> dict:
    tasks, models = tasks_from_transcript(path)
    return estimate(task_rows(tasks), cal, models=models)


def render(result: dict) -> str:
    pct = lambda x: f"{100 * x:.0f}%"
    d, p = result["dollars"], result["plan"]
    lines = [f"{result['tasks']} tasks in one conversation, against one fresh conversation per task.",
             f"The first task costs the same either way, so {result['judged_tasks']} are counted.",
             f"API dollars:  saved {pct(d['saving'])}  (90% range {pct(d['low'])} to {pct(d['high'])})",
             f"Plan usage:   saved {pct(p['saving'])}  (90% range {pct(p['low'])} to {pct(p['high'])}; plan weights fit after the fact)",
             f"Tested on {result['tested_on']}."]
    lines += [f"Note: {n}." for n in result["notes"]]
    return "\n".join(lines)

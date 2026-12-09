"""Live effort pilot with Claude Code subagents: the small bug-fix fixtures solved by fresh subagents at two effort levels.
Live measurement on nmayp's subscription (not replay, not a local open model).

Each run gets its own copy of one fixture task outside the repository and the same prompt in every arm. Acceptance is
checked afterwards against a fresh copy of the task's test file. Usage per run comes from the subagent's own transcript
(Claude Code writes one; every model call carries input, cache-write, cache-read, output and thinking token counts).
Only aggregates and public fixture ids go into the results file; the run map (which names transcripts) stays local.

    python -m bench.optimizer_lab.live_pilot setup --root WORKSPACE --arms default low
    python -m bench.optimizer_lab.live_pilot check --root WORKSPACE --task median --arm low
    python -m bench.optimizer_lab.live_pilot report --runs RUNS.json --out bench/optimizer_lab/results/live-effort-pilot.json
RUNS.json: [{"task", "arm", "transcript", "continues"}, ...] (acceptance is re-checked by `report`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from bench.optimizer_lab import session_tokens as st

FIXTURE = Path(__file__).parent / "fixtures" / "bugfix"
PROMPT = ("Bug report: {issue}\nThe project in {workdir} has solution.py and test_solution.py. Fix solution.py so that the "
          "tests pass. Run the tests with: python {runner} {workdir}\nThis task is unrelated to the repository in your "
          "working directory: work only inside {workdir}, do not read or change anything outside it, and do not use git. "
          "When you are done, reply with one short line.")
CONTINUE = "The tests in test_solution.py still fail. Continue until they pass."


def tasks(fixture=FIXTURE):
    return json.loads((fixture / "tasks.json").read_text())


def folder(task, arm):
    """A neutral folder name for a run, so the prompt carries no arm label."""
    return f"{task}-{hashlib.sha256(f'{task}:{arm}'.encode()).hexdigest()[:6]}"


def prompt(root: Path, task, arm, fixture=FIXTURE):
    workdir = root / folder(task, arm)
    spec = tasks(fixture)[task]
    text = PROMPT.format(issue=spec["issue"], workdir=workdir, runner=root / "run_tests.py")
    if spec.get("kind") == "implement":  # the same prompt, worded for a task that adds code rather than fixing it
        text = text.replace("Bug report: ", "Task: ", 1).replace("Fix solution.py so that", "Complete solution.py so that", 1)
    return text


def setup(root: Path, arms, fixture=FIXTURE, only=None):
    """One fresh copy of every task (or of `only`) per arm, plus the test runner; returns {task-arm: {task, arm, dir, prompt}}."""
    root.mkdir(parents=True, exist_ok=True)
    shutil.copy(fixture / "run_tests.py", root / "run_tests.py")
    runs = {}
    for task in sorted(only or tasks(fixture)):
        for arm in arms:
            d = root / folder(task, arm)
            if d.exists():
                shutil.rmtree(d)
            shutil.copytree(fixture / task, d)
            runs[f"{task}-{arm}"] = {"task": task, "arm": arm, "dir": str(d), "prompt": prompt(root, task, arm, fixture)}
    (root / "prompts.json").write_text(json.dumps(runs, indent=1) + "\n")
    return runs


def check(root: Path, task, arm, fixture=FIXTURE):
    """(accepted, summary line): the run's solution.py against a fresh copy of the task's tests."""
    d = root / folder(task, arm)
    shutil.copy(fixture / task / "test_solution.py", d / "test_solution.py")
    done = subprocess.run([sys.executable, str(fixture / "run_tests.py"), str(d)], capture_output=True, text=True, timeout=60)
    lines = done.stdout.strip().splitlines()
    return done.returncode == 0, (lines[-1] if lines else done.stderr.strip()[-200:])


def usage(transcript):
    """Summed usage of one subagent transcript (all its model calls, deduplicated by message id)."""
    calls = st.load(transcript, main_only=False)
    total = {"calls": len(calls), "input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "thinking": 0}
    models = set()
    for c in calls:
        u = c["usage"]
        total["input"] += u.get("input_tokens", 0)
        total["cache_write"] += u.get("cache_creation_input_tokens", 0)
        total["cache_read"] += u.get("cache_read_input_tokens", 0)
        total["output"] += u.get("output_tokens", 0)
        total["thinking"] += (u.get("output_tokens_details") or {}).get("thinking_tokens", 0)
        models.add(c.get("model"))
    total["U"] = total["input"] + total["cache_write"] + total["output"]
    total["models"] = sorted(m for m in models if m)
    return total


def segments(transcript, markers, launch=False):
    """Usage per task for one subagent that was given several tasks in turn. `markers`: [(task, text that only that task's
    prompt contains)], in the order given. A call belongs to the task whose prompt came last before it; the first task's
    prompt opens the transcript. The first call's cache write (the subagent's own context) is reported apart. With `launch`,
    the transcript opens with a launch text that is no task: the calls before the first task's prompt are reported apart, as
    the launch turn (its first-call write still under `first_call_cache_write`)."""
    calls = st.load(transcript, main_only=False)
    zero = {"calls": 0, "input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "thinking": 0}
    out = {task: dict(zero) for task, _ in markers}
    launch_row = dict(zero)
    current = None if launch else markers[0][0]
    fixed = 0
    for k, c in enumerate(calls):
        u, row = c["usage"], (out[current] if current else launch_row)
        row["calls"] += 1
        row["input"] += u.get("input_tokens", 0)
        write = u.get("cache_creation_input_tokens", 0)
        if k == 0:
            fixed = write
        else:
            row["cache_write"] += write
        row["cache_read"] += u.get("cache_read_input_tokens", 0)
        row["output"] += u.get("output_tokens", 0)
        row["thinking"] += (u.get("output_tokens_details") or {}).get("thinking_tokens", 0)
        for block in c["after"]:
            text = block.get("text") if isinstance(block, dict) else None
            for task, mark in markers:
                if text and mark in text:
                    current = task
    for row in [*out.values(), launch_row]:
        row["U"] = row["input"] + row["cache_write"] + row["output"]
    return {"first_call_cache_write": fixed, "tasks": out} | ({"launch": launch_row} if launch else {})


def report(runs, root: Path, fixture=FIXTURE):
    rows = []
    for r in runs:
        accepted, summary = check(root, r["task"], r["arm"], fixture)
        rows.append({"task": r["task"], "arm": r["arm"], "accepted": accepted, "tests": summary,
                     "continues": r.get("continues", 0)} | usage(r["transcript"]))
    arms = sorted({r["arm"] for r in rows})
    out = {"label": "live measurement (Claude Code subagents on nmayp's subscription), not replay, not a local open model",
           "fixture": "bugfix", "arms": arms, "per_arm": {}, "per_task": rows}
    for arm in arms:
        rs = [r for r in rows if r["arm"] == arm]
        acc = [r for r in rs if r["accepted"]]
        out["per_arm"][arm] = {"runs": len(rs), "accepted": len(acc), "continues": sum(r["continues"] for r in rs),
                               "models": sorted({m for r in rs for m in r["models"]})} | {
            f"{k}_per_run": round(sum(r[k] for r in rs) / len(rs), 1) for k in ("U", "output", "thinking", "cache_write",
                                                                                 "input", "cache_read", "calls")} | {
            "U_per_accepted": round(sum(r["U"] for r in rs) / len(acc), 1) if acc else None}
    if "default" in arms:
        base = {r["task"]: r for r in rows if r["arm"] == "default"}
        for arm in arms:
            if arm == "default":
                continue
            pairs = [(base[r["task"]], r) for r in rows if r["arm"] == arm and r["task"] in base]
            a = out["per_arm"]["default"]
            b = out["per_arm"][arm]
            out[f"{arm}_vs_default"] = {
                "pairs": len(pairs),
                "regressions": sorted(x["task"] for d, x in pairs if d["accepted"] and not x["accepted"]),
                "improvements": sorted(x["task"] for d, x in pairs if x["accepted"] and not d["accepted"]),
                "thinking_cut": round(1 - b["thinking_per_run"] / a["thinking_per_run"], 4) if a["thinking_per_run"] else None,
                "output_cut": round(1 - b["output_per_run"] / a["output_per_run"], 4) if a["output_per_run"] else None,
                "U_saving_per_accepted": (round(1 - b["U_per_accepted"] / a["U_per_accepted"], 4)
                                          if a["U_per_accepted"] and b["U_per_accepted"] else None),
                "calls_ratio": round(b["calls_per_run"] / a["calls_per_run"], 4) if a["calls_per_run"] else None}
    return out


def seq_report(runs, root: Path, order, fixture=FIXTURE, launch=False):
    """One subagent per arm, given the tasks in `order` as successive user turns. `runs`: {arm: {"transcript", "continues":
    {task: n}}}. Per task: acceptance (re-checked on fresh tests) and the usage of the calls that followed its prompt; the
    subagent's first cache write (its own context) is reported apart, as `fixed_write`. With `launch` (every arm opened with
    the same launch text, tasks sent later), the launch turn's other usage is reported as `launch_U` and counted in the
    totals with the fixed write."""
    out = {"label": "live measurement (Claude Code subagents on nmayp's subscription), not replay, not a local open model",
           "fixture": fixture.name, "order": list(order), "per_arm": {}, "per_task": []}
    for arm, r in runs.items():
        seg = segments(r["transcript"], [(t, str(root / folder(t, arm))) for t in order], launch)
        lu = seg["launch"]["U"] if launch else 0
        rows = []
        for t in order:
            accepted, summary = check(root, t, arm, fixture)
            rows.append({"task": t, "arm": arm, "accepted": accepted, "tests": summary,
                         "continues": r.get("continues", {}).get(t, 0)} | seg["tasks"][t])
        out["per_task"] += rows
        n = len(rows)
        tot = {k: sum(x[k] for x in rows) for k in ("U", "output", "thinking", "cache_read", "calls")}
        acc = sum(x["accepted"] for x in rows)
        out["per_arm"][arm] = {"tasks": n, "accepted": acc, "continues": sum(x["continues"] for x in rows),
                               "fixed_write": seg["first_call_cache_write"]} | ({"launch_U": lu} if launch else {}) | {
            f"{k}_per_task": round(v / n, 1) for k, v in tot.items()} | {
            "U_total": seg["first_call_cache_write"] + lu + tot["U"],
            "U_per_accepted_with_fixed": round((seg["first_call_cache_write"] + lu + tot["U"]) / acc, 1) if acc else None,
            "thinking_share_of_task_U": round(tot["thinking"] / tot["U"], 4) if tot["U"] else None}
    if "default" in out["per_arm"]:
        base = {x["task"]: x for x in out["per_task"] if x["arm"] == "default"}
        a = out["per_arm"]["default"]
        for arm, b in out["per_arm"].items():
            if arm == "default":
                continue
            mine = [x for x in out["per_task"] if x["arm"] == arm]
            out[f"{arm}_vs_default"] = {
                "pairs": len(mine),
                "regressions": sorted(x["task"] for x in mine if base[x["task"]]["accepted"] and not x["accepted"]),
                "thinking_cut": round(1 - b["thinking_per_task"] / a["thinking_per_task"], 4) if a["thinking_per_task"] else None,
                "output_cut": round(1 - b["output_per_task"] / a["output_per_task"], 4) if a["output_per_task"] else None,
                "task_U_saving": round(1 - b["U_per_task"] / a["U_per_task"], 4) if a["U_per_task"] else None,
                "U_saving_with_fixed": round(1 - b["U_total"] / a["U_total"], 4) if a["U_total"] else None,
                "tasks_with_lower_U": sum(x["U"] < base[x["task"]]["U"] for x in mine),
                "calls_ratio": round(b["calls_per_task"] / a["calls_per_task"], 4) if a["calls_per_task"] else None}
    return out


def session_report(runs, root: Path, fixture=FIXTURE, arms=("default", "low"), boot=4000, seed=0):
    """One task per session. `runs`: [{"task", "arm", "session", "transcript", "continues"}], where `session` is the label
    the run's folder was made with (folder(task, session)). Every session opens with the same launch text and then gets its
    one task. Per run: acceptance (re-checked on fresh tests), the first-call write, the launch turn's other usage and the
    task's usage. Per arm: U per accepted task with all of that included. Against the first arm: the pooled saving, the
    regressions (tasks on which the arm accepts fewer runs than the first arm) and a one-sided 90% lower bound of the saving
    by bootstrap, resampling the sessions within each (task, arm)."""
    import random

    rows = []
    for r in runs:
        seg = segments(r["transcript"], [(r["task"], str(root / folder(r["task"], r["session"])))], launch=True)
        accepted, summary = check(root, r["task"], r["session"], fixture)
        t, la = seg["tasks"][r["task"]], seg["launch"]
        rows.append({"task": r["task"], "arm": r["arm"], "accepted": accepted, "tests": summary,
                     "continues": r.get("continues", 0), "fixed_write": seg["first_call_cache_write"], "launch_U": la["U"],
                     "task_U": t["U"], "U": seg["first_call_cache_write"] + la["U"] + t["U"],
                     "output": t["output"] + la["output"], "thinking": t["thinking"] + la["thinking"],
                     "calls": t["calls"] + la["calls"], "cache_read": t["cache_read"] + la["cache_read"]})

    def per_acc(rs):
        acc = sum(x["accepted"] for x in rs)
        return sum(x["U"] for x in rs) / acc if acc else None

    out = {"label": "live measurement (Claude Code subagents on nmayp's subscription), not replay, not a local open model",
           "fixture": fixture.name, "design": "one task per session, shared launch text", "arms": list(arms), "per_arm": {},
           "per_run": rows}
    for arm in arms:
        rs = [x for x in rows if x["arm"] == arm]
        n = len(rs)
        out["per_arm"][arm] = {"runs": n, "accepted": sum(x["accepted"] for x in rs),
                               "continues": sum(x["continues"] for x in rs)} | {
            f"{k}_per_run": round(sum(x[k] for x in rs) / n, 1) for k in
            ("fixed_write", "launch_U", "task_U", "U", "output", "thinking", "calls", "cache_read")} | {
            "U_per_accepted": round(per_acc(rs), 1) if per_acc(rs) else None}
    base = arms[0]
    groups = {}
    for x in rows:
        groups.setdefault((x["task"], x["arm"]), []).append(x)
    rng = random.Random(seed)
    for arm in arms[1:]:
        a, b = out["per_arm"][base]["U_per_accepted"], out["per_arm"][arm]["U_per_accepted"]
        draws = []
        for _ in range(boot):
            sample = {k: [rng.choice(v) for _ in v] for k, v in groups.items()}
            ua = per_acc([x for (t, m), v in sample.items() if m == base for x in v])
            ub = per_acc([x for (t, m), v in sample.items() if m == arm for x in v])
            if ua and ub:
                draws.append(1 - ub / ua)
        draws.sort()
        tasks = sorted({x["task"] for x in rows})
        out[f"{arm}_vs_{base}"] = {
            "saving": round(1 - b / a, 4) if a and b else None,
            "saving_lower_90": round(draws[int(0.10 * len(draws))], 4) if draws else None,
            "regressions": [t for t in tasks if sum(x["accepted"] for x in groups.get((t, arm), []))
                            < sum(x["accepted"] for x in groups.get((t, base), []))],
            "tasks_with_lower_mean_U": sum(
                sum(x["U"] for x in groups[(t, arm)]) / len(groups[(t, arm)])
                < sum(x["U"] for x in groups[(t, base)]) / len(groups[(t, base)]) for t in tasks
                if (t, arm) in groups and (t, base) in groups),
            "bootstrap_draws": len(draws)}
    return out


def _units_compare(base, other, boot=4000, seed=0):
    """Saving of `other` against `base` in U per accepted task, with a one-sided 90% bootstrap lower bound. Each side is a
    list of units {"U", "accepted": {task: [accepted flags]}, "stratum"}; a unit is one session (or one run), resampled
    whole within its stratum. Regressions: tasks whose acceptance rate is lower in `other` than in `base`."""
    import random

    def per_acc(units):
        acc = sum(sum(f) for u in units for f in u["accepted"].values())
        return sum(u["U"] for u in units) / acc if acc else None

    def rate(units, task):
        flags = [f for u in units for f in u["accepted"].get(task, [])]
        return sum(flags) / len(flags) if flags else None

    def strata(units):
        groups = {}
        for u in units:
            groups.setdefault(u["stratum"], []).append(u)
        return list(groups.values())

    rng = random.Random(seed)
    sb, so = strata(base), strata(other)
    draws = []
    for _ in range(boot):
        ub = per_acc([rng.choice(g) for g in sb for _ in g])
        uo = per_acc([rng.choice(g) for g in so for _ in g])
        if ub and uo:
            draws.append(1 - uo / ub)
    draws.sort()
    a, b = per_acc(base), per_acc(other)
    tasks = sorted({t for u in base + other for t in u["accepted"]})
    return {"saving": round(1 - b / a, 4) if a and b else None,
            "saving_lower_90": round(draws[int(0.10 * len(draws))], 4) if draws else None,
            "regressions": [t for t in tasks if rate(other, t) is not None and rate(base, t) is not None
                            and rate(other, t) < rate(base, t)],
            "bootstrap_draws": len(draws)}


def multi_session_report(runs, root: Path, fixture=FIXTURE, arms=("default", "low"), baseline=None, baseline_arm="default",
                         boot=4000, seed=0):
    """Several tasks per session. `runs`: [{"arm", "session", "transcript", "tasks": [in the order sent], "continues":
    {task: n}}]; each task's folder is folder(task, session). Every session opens with the same launch text. Per session:
    launch turn + each task's usage (the first-call write, the cache prefix a priming session writes, is reported apart);
    acceptance re-checked on fresh tests. Per arm: U per accepted task,
    and mean task U at the first position of a session and at later positions. Against the first arm, and against
    `baseline` (a `session_report` result: one task per session) if given: saving, regressions and a one-sided 90% lower
    bound from resampling whole sessions within each arm (and baseline runs within each task)."""
    sessions, rows = [], []
    for r in runs:
        seg = segments(r["transcript"], [(t, str(root / folder(t, r["session"]))) for t in r["tasks"]], launch=True)
        acc = {}
        for pos, t in enumerate(r["tasks"]):
            accepted, summary = check(root, t, r["session"], fixture)
            acc[t] = [accepted]
            rows.append({"arm": r["arm"], "session": r["session"], "task": t, "position": pos, "accepted": accepted,
                         "tests": summary, "continues": r.get("continues", {}).get(t, 0)} | seg["tasks"][t])
        # the first-call write is the prefix write of whichever session primes the cache: reported apart, not in U
        total = seg["launch"]["U"] + sum(seg["tasks"][t]["U"] for t in r["tasks"])
        sessions.append({"arm": r["arm"], "session": r["session"], "U": total, "fixed_write": seg["first_call_cache_write"],
                         "launch_U": seg["launch"]["U"], "accepted": acc, "stratum": r["arm"]})
    out = {"label": "live measurement (Claude Code subagents on nmayp's subscription), not replay, not a local open model",
           "fixture": fixture.name, "design": "several tasks per session, shared launch text", "arms": list(arms),
           "per_arm": {}, "per_task_run": rows}
    for arm in arms:
        ss = [s for s in sessions if s["arm"] == arm]
        rs = [x for x in rows if x["arm"] == arm]
        acc = sum(x["accepted"] for x in rs)
        first, later = [x["U"] for x in rs if x["position"] == 0], [x["U"] for x in rs if x["position"] > 0]
        out["per_arm"][arm] = {
            "sessions": len(ss), "task_runs": len(rs), "accepted": acc, "continues": sum(x["continues"] for x in rs),
            "fixed_write_per_session": round(sum(s["fixed_write"] for s in ss) / len(ss), 1) if ss else None,
            "launch_U_per_session": round(sum(s["launch_U"] for s in ss) / len(ss), 1) if ss else None,
            "first_task_U": round(sum(first) / len(first), 1) if first else None,
            "later_task_U": round(sum(later) / len(later), 1) if later else None,
            "output_per_task": round(sum(x["output"] for x in rs) / len(rs), 1) if rs else None,
            "U_per_accepted": round(sum(s["U"] for s in ss) / acc, 1) if acc else None}
    for arm in arms[1:]:
        out[f"{arm}_vs_{arms[0]}"] = _units_compare([s for s in sessions if s["arm"] == arms[0]],
                                                    [s for s in sessions if s["arm"] == arm], boot, seed)
    if baseline:
        units = [{"U": x["U"], "accepted": {x["task"]: [x["accepted"]]}, "stratum": x["task"]}
                 for x in baseline["per_run"] if x["arm"] == baseline_arm]
        for arm in arms:
            out[f"{arm}_vs_one_task_{baseline_arm}"] = _units_compare(units, [s for s in sessions if s["arm"] == arm],
                                                                      boot, seed)
    return out


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--root", type=Path, required=True), s.add_argument("--arms", nargs="+", default=["default", "low"])
    s.add_argument("--fixture", type=Path, default=FIXTURE)
    c = sub.add_parser("check")
    c.add_argument("--root", type=Path, required=True), c.add_argument("--task", required=True), c.add_argument("--arm", required=True)
    r = sub.add_parser("report")
    r.add_argument("--runs", type=Path, required=True), r.add_argument("--root", type=Path, required=True)
    r.add_argument("--out", type=Path)
    q = sub.add_parser("seq-report")
    q.add_argument("--runs", type=Path, required=True), q.add_argument("--root", type=Path, required=True)
    q.add_argument("--fixture", type=Path, default=FIXTURE), q.add_argument("--order", nargs="+", required=True)
    q.add_argument("--out", type=Path), q.add_argument("--launch", action="store_true")
    o = sub.add_parser("session-report")
    o.add_argument("--runs", type=Path, required=True), o.add_argument("--root", type=Path, required=True)
    o.add_argument("--fixture", type=Path, default=FIXTURE), o.add_argument("--arms", nargs="+", default=["default", "low"])
    o.add_argument("--out", type=Path)
    m = sub.add_parser("multi-session-report")
    m.add_argument("--runs", type=Path, required=True), m.add_argument("--root", type=Path, required=True)
    m.add_argument("--fixture", type=Path, default=FIXTURE), m.add_argument("--arms", nargs="+", default=["default", "low"])
    m.add_argument("--baseline", type=Path, help="session-report result (one task per session) to compare against")
    m.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.cmd == "multi-session-report":
        result = multi_session_report(json.loads(args.runs.read_text()), args.root, args.fixture, tuple(args.arms),
                                      json.loads(args.baseline.read_text()) if args.baseline else None)
        if args.out:
            args.out.write_text(json.dumps(result, indent=1) + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "per_task_run"}, indent=1))
        return
    if args.cmd == "session-report":
        result = session_report(json.loads(args.runs.read_text()), args.root, args.fixture, tuple(args.arms))
        if args.out:
            args.out.write_text(json.dumps(result, indent=1) + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "per_run"}, indent=1))
        return
    if args.cmd == "seq-report":
        result = seq_report(json.loads(args.runs.read_text()), args.root, args.order, args.fixture, args.launch)
        if args.out:
            args.out.write_text(json.dumps(result, indent=1) + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "per_task"}, indent=1))
        return
    if args.cmd == "setup":
        print(json.dumps(setup(args.root, args.arms, args.fixture), indent=1))
    elif args.cmd == "check":
        print(json.dumps(check(args.root, args.task, args.arm)))
    else:
        result = report(json.loads(args.runs.read_text()), args.root)
        text = json.dumps(result, indent=1)
        if args.out:
            args.out.write_text(text + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "per_task"}, indent=1))


if __name__ == "__main__":
    main()

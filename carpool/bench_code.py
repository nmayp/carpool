"""`carpool code-bench`: the paired benchmark of the Claude Code plugin, run on your own machine.

Each task in bench/claude-code (tasks.json, projects/, checks/) runs once per arm, in a throwaway copy of the
repository that holds that arm's bench/claude-code/arm file and no checks. Claude Code loads the plugin from that
copy (CLAUDE_CODE_PLUGIN_DIRS), so the arm applies from the session's start, as a plan does. Step 1 and step 2 are
two `claude -p` calls on one session; in interactive mode step 2 comes after a pause past the 1-hour cache. In open
mode both steps go through one Claude Code process kept open through a pause (30 minutes by default), as a
terminal would be, so keep-warm's refreshes run in it; their cost, from the chat's own keep-warm log, is added to the
chat's. The hidden checks then run here, outside the chat. Cost is Claude Code's own list price (total_cost_usd) of the two
steps. Every chat of a task gets the same prompts, tools and permission flags; the arms differ only in the file and
in the prompt cache's lifetime, which every arm pins (`all5m` writes it for 5 minutes, the others for 1 hour) so
your own settings cannot tip a comparison. `--plan` replays a frozen plan instead (bench/claude-code/plans, or a results folder's frozen/ plan): one line
a chat, with its own prompts, arm, mode and the exercises it is graded on. With `--published-code` each chat of a
frozen plan runs on the commit the plan names for it, as published, instead of this checkout's code.
"""
from __future__ import annotations

import concurrent.futures as cf
import itertools
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from . import claude_prices

ARMS = {"control": "control", "text": "policy startup-text clear-cold", "all": "policy",
        "lean": "policy startup-audit startup-text", "all5m": "policy"}
CACHE_5M = {"all5m": "1"}  # FORCE_PROMPT_CACHING_5M for the arm's chats; "0" (1 hour) for every other arm
# what each arm is measured against: every arm against control, and all and all5m (Carpool as it ships) against lean (a
# setup with nothing unused to cut, emulated)
BASES = {"text": "control", "all": ("control", "lean"), "lean": "control", "all5m": ("control", "lean")}
DEFAULT_ARMS = ("control", "text", "all")
MODES = ("queued", "interactive", "open")
# names a published frozen plan uses for what the bench calls otherwise: keep-warm's v7 (results/keep-warm/frozen) held
# each chat open 30 minutes ("pause30": the open mode at its default --open-pause), and its "warm" arm is every lever
# with a 5-minute cache ("all5m"); only its commit, which --published-code takes, held the idle refreshes
PLAN_NAMES = {"pause30": "open", "warm": "all5m"}
DEFAULT_MODES = ("queued", "interactive")
BENCH = Path("bench") / "claude-code"
# the chats' tools: editing, reading, and running the project's own Python and read-only git; nothing else
TOOLS = ["Read", "Edit", "Write", "Glob", "Grep", "Bash(python3:*)", "Bash(git status:*)", "Bash(git diff:*)",
         "Bash(ls:*)", "Bash(cat:*)"]
LIST_USD_PER_CHAT = 0.35  # a control chat of these tasks on Sonnet 5.6, measured; the levers cost less


def tasks(repo: Path) -> list:
    return json.loads((repo / BENCH / "tasks.json").read_text(encoding="utf-8"))


# Two arm commits of the published runs (results/claude-code-full, v5 in results/claude-code-universal) are snapshots
# that main does not hold: each is this public commit with its arm file written and the checks taken out, which is what
# copy() does, so a copy made from it has the same tree (0933ec7 control, 545b94b all; tests/test_bench_code.py).
SAME_TREE = {"5adbf7de4c50ec0c1b05188d80fb1cd0bb60073f": "c33f550f5bcccb6ed0269522f8340f69f743d172",
             "9fae28c34baeac5edfb7ec116cc0fb7d31d4660d": "c33f550f5bcccb6ed0269522f8340f69f743d172"}


def published(repo: Path, sha: str) -> str:
    """The commit to copy for a plan's sha: itself, or the public commit with the same tree; fetched if missing."""
    def have(c):
        return subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{c}^{{commit}}"],
                              capture_output=True).returncode == 0
    for c in (sha, SAME_TREE.get(sha)):
        if c and (have(c) or subprocess.run(["git", "-C", str(repo), "fetch", "-q", "--depth", "1", "origin", c],
                                            capture_output=True).returncode == 0 and have(c)):
            return c
    raise ValueError(f"commit {sha[:12]} is not in this checkout and could not be fetched from origin")


def copy(repo: Path, arm: str, dest: Path, commit: str = "HEAD") -> Path:
    """The repository's committed files, the arm file written, the checks taken out, committed as one snapshot."""
    archive = subprocess.run(["git", "-C", str(repo), "archive", commit], capture_output=True, check=True).stdout
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)
    shutil.rmtree(dest / BENCH / "checks", ignore_errors=True)
    (dest / BENCH / "arm").write_text(ARMS[arm] + "\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=bench", "-c", "user.email=bench@localhost",
                                                 "commit", "-qm", "benchmark snapshot"]):
        subprocess.run(["git", "-C", str(dest), *args], check=True, capture_output=True)
    return dest


def ask(claude: str, cwd: Path, prompt: str, session: str, resume: bool, model: Optional[str] = None,
        arm: str = "control") -> dict:
    """One `claude -p` turn; its JSON result (cost, usage, session). --settings outranks your own settings."""
    cache = json.dumps({"env": {"FORCE_PROMPT_CACHING_5M": CACHE_5M.get(arm, "0")}}, separators=(",", ":"))
    cmd = [claude, "-p", prompt, "--output-format", "json", "--permission-mode", "acceptEdits",
           "--allowedTools", *TOOLS, *(["--resume", session] if resume else ["--session-id", session]),
           *(["--model", model] if model else []), "--settings", cache]
    env = {**os.environ, "CLAUDE_CODE_PLUGIN_DIRS": str(cwd)}
    out = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=3600)
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"is_error": True, "result": (out.stderr or out.stdout)[-500:]}


def project(spec: dict) -> Path:
    return BENCH / spec.get("project", f"projects/{spec['id']}")


def family(spec: dict) -> str:
    return spec.get("family") or spec["id"].rsplit("-", 1)[-1]


def pick(specs: list, only) -> list:
    """Task ids for --tasks: "pilot" (the two projects), "exercism", "all", or ids."""
    if not only or list(only) == ["pilot"]:
        return [t["id"] for t in specs if t.get("kind") != "exercism"]
    if list(only) == ["exercism"]:
        return [t["id"] for t in specs if t.get("kind") == "exercism"]
    if list(only) == ["all"]:
        return [t["id"] for t in specs]
    return [t["id"] for t in specs if t["id"] in only]


def grade(repo: Path, task: str, project: Path, kind: str = "") -> dict:
    """The hidden check, run here on the chat's finished project."""
    checks = repo / BENCH / "checks"
    if kind == "exercism":
        out = subprocess.run([sys.executable, "-I", str(checks / "exercism_run.py"), str(project), task,
                              str(checks / "exercism" / task[3:])], capture_output=True, text=True, timeout=900)
        try:
            return json.loads(out.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"task": task, "pass": False, "failed": ["check did not run"], "error": out.stderr[-300:]}
    src = (checks / "common.py").read_text(encoding="utf-8") + "\n" + (checks / f"{task}.py").read_text(encoding="utf-8")
    out = subprocess.run([sys.executable, "-I", "-", str(project)], input=src, capture_output=True, text=True,
                         timeout=900)
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"task": task, "pass": False, "failed": ["check did not run"], "error": out.stderr[-300:]}


def usage(results: list) -> dict:
    """Tokens and list cost of the steps, from Claude Code's own results."""
    tot = {"usd": 0.0, "in": 0, "read": 0, "write": 0, "out": 0}
    for r in results:
        u = r.get("usage") or {}
        tot["usd"] += float(r.get("total_cost_usd") or 0)
        tot["in"] += u.get("input_tokens", 0)
        tot["read"] += u.get("cache_read_input_tokens", 0)
        tot["write"] += u.get("cache_creation_input_tokens", 0)
        tot["out"] += u.get("output_tokens", 0)
    tot["usd"] = round(tot["usd"], 6)
    return tot


def load_plan(path: Path) -> list:
    """A frozen plan: one chat a line (pair, family, mode, arm, tasks, step1, step2, and the commit it ran on, sha, if
    the plan names one); a pair's chats share a group. A line of the full run's plan names one task and no pair."""
    rows, groups = [], {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            pair = r.get("pair", r.get("task"))
            g = groups.setdefault(pair, len(groups) + 1)
            rows.append({"mode": PLAN_NAMES.get(r["mode"], r["mode"]), "task": pair, "arm": PLAN_NAMES.get(r["arm"], r["arm"]),
                         "group": g, "family": r["family"],
                         "tasks": r.get("tasks", [r.get("task")]), "step1": r["step1"], "step2": r["step2"],
                         **({"sha": r["sha"]} if r.get("sha") else {})})
    bad = sorted({r["arm"] for r in rows} - set(ARMS)) + sorted({r["mode"] for r in rows} - set(MODES))
    if bad:
        raise ValueError(f"unknown arm or mode in {path}: {', '.join(bad)}")
    return rows


def plan(task_ids: list, arms: list, modes: list) -> list:
    """Every (mode, task, arm), the arms' order rotating over their permutations from one task to the next."""
    orders = list(itertools.permutations(arms))
    out, k = [], 0
    for mode in modes:
        for tid in task_ids:
            for arm in orders[k % len(orders)]:
                out.append({"mode": mode, "task": tid, "arm": arm, "group": k + 1})
            k += 1
    return out


def converse(claude: str, cwd: Path, prompts: list, session: str, home: Path, between: Callable[[], None],
             model: Optional[str] = None, arm: str = "control") -> list:
    """Every step through one Claude Code process (stream-json in and out), kept open between them, as a terminal
    would be: `between()` runs after each step but the last. Its own CARPOOL_HOME keeps its keep-warm log apart from
    other chats'. Each step's result event, as `ask` returns it."""
    cache = json.dumps({"env": {"FORCE_PROMPT_CACHING_5M": CACHE_5M.get(arm, "0")}}, separators=(",", ":"))
    cmd = [claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits", "--allowedTools", *TOOLS, "--session-id", session,
           *(["--model", model] if model else []), "--settings", cache]
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "CLAUDE_CODE_PLUGIN_DIRS": str(cwd), "CARPOOL_HOME": str(home)}
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    results = []
    try:
        for k, prompt in enumerate(prompts):
            if k:
                between()
            proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
            proc.stdin.flush()
            res = None
            for line in proc.stdout:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("type") == "result":
                    res = e
                    break
            results.append(res or {"is_error": True, "result": "the process ended without a result"})
            if res is None:
                break
    finally:
        try:
            proc.stdin.close()
            proc.wait(timeout=600)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
    return results


def refreshes(home: Path, results: list, arm: str) -> dict:
    """keep-warm's refreshes in an open chat, from its own log (Claude Code's results leave them out), priced at the
    list prices of the chat's main model (the one that cost most; carpool/claude_prices.py). A model that table does not
    name is priced at the input price its own results imply, with the standard ratios (cache read 0.1, 5-minute write
    1.25, 1-hour write 2, output 5)."""
    main = (-1.0, "", 0.0, claude_prices.STANDARD_READ)  # (cost, model, units, read ratio)
    for name, m in (results[-1].get("modelUsage") or {}).items() if results else ():
        rr = claude_prices.read_ratio(name)
        w = m.get("cacheCreationInputTokens", 0)
        w5, w1 = m.get("cacheCreationEphemeral5mInputTokens"), m.get("cacheCreationEphemeral1hInputTokens")
        if w5 is None and w1 is None:
            w5, w1 = (w, 0) if arm in CACHE_5M else (0, w)
        cost = float(m.get("costUSD") or 0)
        units = (m.get("inputTokens", 0) + rr * m.get("cacheReadInputTokens", 0) + 1.25 * (w5 or 0) + 2 * (w1 or 0)
                 + 5 * m.get("outputTokens", 0))
        if cost > main[0]:
            main = (cost, name, units, rr)
    cost, name, units, rr = main
    price = claude_prices.input_usd(name) or (cost / units if units else 0.0)
    n, usd = 0, 0.0
    log = home / "keep-warm-log.jsonl"
    for line in log.read_text(encoding="utf-8").splitlines() if log.exists() else ():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and "read" in e:
            n += 1
            usd += price * (e.get("in", 0) + rr * e["read"] + 1.25 * e.get("write", 0) + 5 * e.get("out", 0))
    return {"n": n, "usd": round(usd, 6)}


def run(repo: Path, out: Path, *, arms=DEFAULT_ARMS, modes=DEFAULT_MODES, only=(), pause_min: float = 65, jobs: int = 6,
        claude: str = "claude", model: Optional[str] = None, sleep: Callable = time.sleep,
        clock: Callable = time.time, work: Optional[Path] = None, plan_rows: Optional[list] = None,
        open_min: float = 30, published_code: bool = False) -> list:
    repo = repo.resolve()
    spec = {t["id"]: t for t in tasks(repo)}
    rows = plan_rows if plan_rows is not None else plan(pick(list(spec.values()), only), list(arms), list(modes))
    if published_code:
        if any(not r.get("sha") for r in rows):
            raise ValueError("--published-code needs a plan that names each chat's commit (a results folder's frozen plan)")
        at = {sha: published(repo, sha) for sha in {r["sha"] for r in rows}}
        for r in rows:
            r["commit"] = at[r["sha"]]
    for r in rows:  # a task's own prompts, unless a plan gives the chat its own
        r.setdefault("tasks", [r["task"]])
        for k in ("step1", "step2"):
            if k not in r:
                r[k] = spec[r["task"]][k]
    work = Path(tempfile.mkdtemp(prefix="carpool-code-bench-")) if work is None else work
    lock = threading.Lock()

    def step1(r):
        r["dir"] = str(copy(repo, r["arm"], work / f"{r['group']:02}-{r['arm']}", r.get("commit", "HEAD")))
        r["session"] = str(uuid.uuid4())
        r["results"] = [ask(claude, Path(r["dir"]), r["step1"], r["session"], False, model, r["arm"])]
        r["t1"] = clock()
        return r

    def step2(r):
        if r["mode"] == "interactive":
            sleep(max(0.0, r["t1"] + pause_min * 60 - clock()))
        r["results"].append(ask(claude, Path(r["dir"]), r["step2"], r["session"], True, model, r["arm"]))
        return finish(r, usage(r["results"]))

    def opened(r):  # both steps in one process, open through the pause, as a terminal would be
        r["dir"] = str(copy(repo, r["arm"], work / f"{r['group']:02}-{r['arm']}", r.get("commit", "HEAD")))
        home = work / f"{r['group']:02}-{r['arm']}-home"

        def between():
            r["t1"] = clock()
            sleep(open_min * 60)

        r["results"] = converse(claude, Path(r["dir"]), [r["step1"], r["step2"]], str(uuid.uuid4()), home, between,
                                model, r["arm"])
        u = usage(r["results"])
        last = r["results"][-1].get("modelUsage") or {}
        if last:  # one process: its last result's model usage is the whole chat's
            u["usd"] = round(sum(float(m.get("costUSD") or 0) for m in last.values()), 6)
        extra = refreshes(home, r["results"], r["arm"])
        u["usd"] = round(u["usd"] + extra["usd"], 6)
        return finish(r, u, refreshes=extra)

    def finish(r, u, **more):
        grades = {t: grade(repo, t, Path(r["dir"]) / project(spec[t]), spec[t].get("kind", "")) for t in r["tasks"]}
        row = {k: r[k] for k in ("group", "mode", "task", "arm")}
        row["family"] = r["family"] if "family" in r else family(spec[r["task"]])
        if "commit" in r:  # --published-code: the commit the chat ran on
            row["commit"] = r["commit"]
        row.update(more)
        row.update(usage=u, passed=all(bool(g.get("pass")) for g in grades.values()),
                   grades={t: bool(g.get("pass")) for t, g in grades.items()},
                   failed=[f for g in grades.values() for f in g.get("failed") or []],
                   errors=sum(bool(x.get("is_error")) for x in r["results"]),
                   models=sorted({m for x in r["results"] for m in (x.get("modelUsage") or {})}))
        with lock, out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        return row

    def whole(r):  # a queued chat's step 2 follows its step 1 at once; an interactive one waits for its pause
        if r["mode"] == "open":
            return opened(r)
        step1(r)
        return step2(r) if r["mode"] == "queued" else None

    # chats with a pause start first, so their pauses run while the queued chats work
    rows.sort(key=lambda r: r["mode"] == "queued")
    with cf.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        done = [x for x in pool.map(whole, rows) if x]
        done += list(pool.map(step2, [r for r in rows if r["mode"] == "interactive"]))
    return done


def low95(pairs, f, draws=10000, seed=7):
    rng, vals = random.Random(seed), []
    for _ in range(draws):
        v = f([pairs[rng.randrange(len(pairs))] for _ in pairs])
        if v is not None:
            vals.append(v)
    vals.sort()
    return vals[int(0.05 * (len(vals) - 1))] if vals else None


def report(path: Path) -> str:
    """Each arm against its base (BASES), group by group: list saving, cost per pass, lost passes, bounds. Passes
    and losses count exercises, so a chat graded on five counts five."""
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    by: dict = {}
    for r in rows:
        by.setdefault((r["group"], r["task"], r["mode"]), {})[r["arm"]] = r
    lines = [f"{len(rows)} chats in {len(by)} groups; list price from Claude Code's own results"]

    def saving(pick):
        c = sum(p[0] for p in pick)
        return 1 - sum(p[1] for p in pick) / c if c else None

    def per_pass(pick):
        pc, pp = sum(p[2] for p in pick), sum(p[3] for p in pick)
        if not pc or not pp:
            return None
        return 1 - (sum(p[1] for p in pick) / pp) / (sum(p[0] for p in pick) / pc)

    def label(arm):
        return ARMS[arm] + (", 5-minute cache" if arm in CACHE_5M else "")

    def grades(r):  # one pass or fail an exercise; a row from before grades were kept is one exercise
        return r.get("grades") or {r["task"]: bool(r["passed"])}

    for arm, bases in BASES.items():
        for base in (bases,) if isinstance(bases, str) else bases:
            pairs = []
            for k, v in sorted(by.items()):
                if base in v and arm in v:
                    gb, ga = grades(v[base]), grades(v[arm])
                    pairs.append((v[base]["usage"]["usd"], v[arm]["usage"]["usd"], sum(gb.values()),
                                  sum(ga.get(t, False) for t in gb), k,
                                  v[base].get("family") or k[1].rsplit("-", 1)[-1],
                                  [(k, t) for t, ok in gb.items() if ok and not ga.get(t)], len(gb)))
            if not pairs:
                continue
            lost = [x for p in pairs for x in p[6]]
            lines.append(f"\n{arm} ({label(arm)}) vs {base}: {len(pairs)} groups, passes {sum(p[2] for p in pairs)} "
                         f"vs {sum(p[3] for p in pairs)}, lost {len(lost)}")
            groups = {"overall": pairs}
            for p in pairs:
                groups.setdefault(p[4][2], []).append(p)
                groups.setdefault(p[5], []).append(p)
            for g, ps in groups.items():
                lo = low95(ps, saving) if len(ps) > 2 else None
                cp = per_pass(ps)
                lines.append(f"  {g:<12} n={len(ps):<3} saving {saving(ps):6.1%}"
                             + (f"  low95 {lo:6.1%}" if lo is not None else "")
                             + (f"  cost/pass {cp:6.1%}" if cp is not None else ""))
            if not lost:
                n = sum(p[7] for p in pairs)
                lines.append(f"  any-loss upper bound (0 lost in {n} exercises): {1 - 0.05 ** (1 / n):.1%}")
    return "\n".join(lines)

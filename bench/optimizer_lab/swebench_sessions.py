"""Run the public plugin test (`PLAN-public-plugin-test.md`): Claude Code sessions with and without the Carpool plugin on
the SWE-bench Verified batches, then grade them and price them.

    python -m bench.optimizer_lab.swebench_sessions run --work WORK --batch sympy --index 1 [--tasks 3] [--budget 8]
    python -m bench.optimizer_lab.swebench_sessions grade --work WORK
    python -m bench.optimizer_lab.swebench_sessions report --work WORK [--out FILE]

`run` prepares one session per arm (`--arms`, by default "off" and "on") for one batch and index and runs them at the
same time; `--plugin-rev on2=REV` gives a plugin arm the plugin of another commit, so two plugin texts can be compared. Each session gets a
folder with one clean checkout per issue (`issue1` ...), the same prompt, and its own empty `CLAUDE_CONFIG_DIR`. The
arms differ only by `--plugin-dir`, which points at a copy of the plugin parts of this checkout (manifest, skills, hooks,
commands), so the session cannot see this project's fixtures or results. `grade` takes each folder's diff and grades it
with `swebench_grade` on a fresh checkout. `report` sums every model call of every transcript (main session and
helpers), prices it at Opus 5.5 list rates with each cache write at the rate of its lifetime (Claude Code writes 1-hour
entries, listed at 2x input), and applies the plan's gate. The price with every write at the 5-minute rate is reported too. Transcripts and diffs stay under `WORK`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import time
from pathlib import Path

from bench.optimizer_lab import session_tokens as st
from bench.optimizer_lab import swebench_grade as sg
from bench.optimizer_lab.price_weighted import OPUS_5_5, cost

ROOT = Path(__file__).resolve().parents[2]
PLUGIN_PARTS = (".claude-plugin", "skills", "hooks", "commands")
BATCHES = {"sympy": ("sympy/sympy", "1.5"), "django": ("django/django", "3.0"),
           # held-out issues of the helper-v2 test (`swebench_select --heldout`)
           "django30b": ("django/django", "3.0"), "django31": ("django/django", "3.1")}
FIXTURE_OF = {"django30b": sg.HELDOUT, "django31": sg.HELDOUT}
PROJECT = {"sympy/sympy": "SymPy", "django/django": "Django"}
TEST_HINT = {"sympy/sympy": "python bin/test <test file>",
             "django/django": "PYTHONPATH=. python tests/runtests.py <test module>"}
MODEL = "claude-opus-5-5"
ALLOWED = ("Bash,Read,Edit,Write,Glob,Grep,Agent,Task,SendMessage,TodoWrite,Skill,NotebookEdit,ToolSearch,"
           "TaskCreate,TaskUpdate,TaskList,TaskGet")
DENIED = "WebFetch,WebSearch"
USD_PER_INPUT_TOKEN = 4e-6  # Opus 5.5 list price, $4 per million input tokens; the weights are multiples of it
WRITE_1H = 2.0  # a 1-hour cache write is listed at 2x input ($8 per million on Opus 5.5); Claude Code's writes are 1-hour
KEEP_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR", "USER", "SHELL")
KEEP_ENV_PREFIX = ("ANTHROPIC_", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
                   "NODE_EXTRA_CA_CERTS", "SSL_CERT", "REQUESTS_CA_BUNDLE", "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST")


PERMISSION = "You may use subagents if that helps."
FAN_OUT = "Give each issue to its own subagent, one subagent per issue, and check each result."
HELPER_COMMAND = "/carpool:helper"
NO_PLUGIN = ("off", "own")  # arms that run without the plugin


def prompt_text(repo, rows, permissive=False):
    """The one prompt both arms get. The neutral prompt names no subagents, no effort and no Carpool. The permissive one
    adds a single sentence that allows subagents without asking for them (the case the plugin's prompt hook treats as
    permission, and still adds its note to)."""
    folders = ", ".join(f"issue{k}" for k in range(1, len(rows) + 1))
    head = (f"This folder holds {len(rows)} clean checkouts of the {PROJECT[repo]} repository, one per open issue: "
            f"{folders}. Each issue is described below. Fix each issue in its own folder by changing the source code. "
            f"Do not change or add tests. {PERMISSION + ' ' if permissive else ''}"
            f"You can run the project's tests inside a folder with `{TEST_HINT[repo]}`. "
            f"When all are done, reply with one line per issue: the folder and what you changed.")
    parts = [head] + [f"## issue{k}\n\n{r['problem_statement'].strip()}" for k, r in enumerate(rows, 1)]
    return "\n\n".join(parts) + "\n"


def arm_prompt(design, arm, repo, rows, permissive=False):
    """The prompt of one arm. Design "plugin" gives both arms the same prompt. Design "helper" compares the two ways a
    user can hand related coding tasks to helpers: without the plugin, asking for one subagent per issue (the off arm);
    with it, passing the same issues to `/carpool:helper` (the on arm). The issue text is the same in both. The "own" arm
    is the fair reference for both: no plugin and no request for helpers, so Claude Code fixes the issues itself, in the
    main conversation (the plugin test's neutral prompt)."""
    text = prompt_text(repo, rows, permissive=permissive)
    if design == "plugin":
        return text
    if design != "helper" or permissive:
        raise ValueError(f"design {design!r} with permissive={permissive}")
    if arm == "off":
        return text.replace("Do not change or add tests. ", f"Do not change or add tests. {FAN_OUT} ", 1)
    if arm == "own":
        return text
    return f"{HELPER_COMMAND} {text}"  # every plugin arm (on, on2) gets the same prompt; only the plugin text differs


def plugin_copy(dest: Path, src: Path = ROOT, rev: str | None = None) -> Path:
    """The plugin parts of the working tree, or of commit `rev` (so two arms can carry two versions of the plugin)."""
    if dest.exists():
        shutil.rmtree(dest)
    if rev is None:
        for part in PLUGIN_PARTS:
            shutil.copytree(src / part, dest / part, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return dest
    dest.mkdir(parents=True)
    archive = subprocess.run(["git", "archive", "--format=tar", rev, *PLUGIN_PARTS], cwd=src, check=True,
                             capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)
    return dest


def plugin_digest(plugin: Path) -> str:
    """sha256 over the plugin's files (path and bytes), so a session row names the plugin text it ran with."""
    h = hashlib.sha256()
    for f in sorted(x for x in plugin.rglob("*") if x.is_file() and "__pycache__" not in x.parts):
        h.update(f.relative_to(plugin).as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def child_env(config: Path, venv_bin: Path | None, base=None):
    """Only what the CLI needs to reach the API, plus the version's Python first on PATH. Nothing of this session."""
    base = os.environ if base is None else base
    env = {k: v for k, v in base.items() if k in KEEP_ENV or k.startswith(KEEP_ENV_PREFIX)}
    env["CLAUDE_CONFIG_DIR"] = str(config)
    if venv_bin:
        env["PATH"] = f"{venv_bin}{os.pathsep}{env.get('PATH', '')}"
    return env


def command(claude, arm, plugin_dir, budget):
    cmd = [*claude, "-p", "--model", MODEL, "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits", "--allowedTools", ALLOWED, "--disallowedTools", DENIED,
           "--strict-mcp-config", "--mcp-config", '{"mcpServers": {}}', "--max-budget-usd", str(budget)]
    return cmd + (["--plugin-dir", str(plugin_dir)] if arm not in NO_PLUGIN else [])


def session_paths(work: Path, batch, arm, index):
    name = f"{arm}-{index}"
    return work / "sessions" / batch / name, work / "runs" / batch / name


def prepare(work: Path, batch, arm, index, rows, mirror: Path):
    cwd, run = session_paths(work, batch, arm, index)
    for p in (cwd, run):
        if p.exists():
            shutil.rmtree(p)
    run.mkdir(parents=True)
    for k, r in enumerate(rows, 1):
        sg.fresh_tree(mirror, r["base_commit"], cwd / f"issue{k}")
    (run / "config").mkdir()
    (run / "tasks.json").write_text(json.dumps([r["instance_id"] for r in rows]) + "\n")
    return cwd, run


def launch(cwd, run, cmd, prompt, env, timeout):
    (run / "prompt.txt").write_text(prompt)
    (run / "command.json").write_text(json.dumps(cmd[:-1] if cmd[-2] == "--plugin-dir" else cmd) + "\n")
    out, err = open(run / "events.jsonl", "w"), open(run / "stderr.txt", "w")
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=out, stderr=err, text=True)
    proc.stdin.write(prompt)
    proc.stdin.close()
    return {"proc": proc, "files": (out, err), "start": time.time(), "timeout": timeout, "run": run}


def wait(job):
    try:
        code = job["proc"].wait(timeout=max(1, job["timeout"] - (time.time() - job["start"])))
    except subprocess.TimeoutExpired:
        job["proc"].kill()
        code = "timeout"
    for f in job["files"]:
        f.close()
    meta = {"exit": code, "seconds": round(time.time() - job["start"], 1)}
    (job["run"] / "meta.json").write_text(json.dumps(meta) + "\n")
    return meta


# ------------------------------------------------------------------------------------------------- transcripts, usage

def result_event(run: Path):
    for line in reversed((run / "events.jsonl").read_text().splitlines()):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "result":
            return e
    return None


def init_event(run: Path):
    for line in (run / "events.jsonl").read_text().splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            return e
    return None


def transcripts(run: Path):
    """(main transcript, other transcripts) under the session's own config dir."""
    files = sorted((run / "config" / "projects").rglob("*.jsonl"))
    res = result_event(run) or {}
    sid = res.get("session_id")
    main = [f for f in files if f.stem == sid and f.parent.parent.name == "projects"] if sid else []
    return (main[0] if main else None), [f for f in files if f not in main]


def usage(paths):
    """Every model call in the given transcripts, each counted once by message id."""
    seen, total, models, versions = set(), dict.fromkeys(
        ("calls", "input", "cache_write", "cache_write_1h", "cache_read", "output"), 0), set(), set()
    for path in paths:
        for c in st.load(path, main_only=False):
            if c["id"] in seen:
                continue
            seen.add(c["id"])
            u = c["usage"]
            total["calls"] += 1
            total["input"] += u.get("input_tokens", 0)
            total["cache_write"] += u.get("cache_creation_input_tokens", 0)
            total["cache_write_1h"] += (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
            total["cache_read"] += u.get("cache_read_input_tokens", 0)
            total["output"] += u.get("output_tokens", 0)
            models.add(c.get("model"))
        for line in Path(path).read_text().splitlines():
            try:
                v = json.loads(line).get("version")
            except (ValueError, AttributeError):
                continue
            if v:
                versions.add(v)
    total["U"] = total["input"] + total["cache_write"] + total["output"]
    return total | {"models": sorted(m for m in models if m), "versions": sorted(versions)}


def split(main: Path | None, others, w=OPUS_5_5):
    """The bill of the main conversation and of the helpers, apart (each call once, the main transcript first)."""
    if main is None:
        return None
    main_calls = {c["id"] for c in st.load(main, main_only=False)}

    def bill(paths, skip=()):
        total = dict.fromkeys(("input", "cache_write", "cache_write_1h", "cache_read", "output"), 0)
        seen = set(skip)
        for path in paths:
            for c in st.load(path, main_only=False):
                if c["id"] in seen:
                    continue
                seen.add(c["id"])
                u = c["usage"]
                total["input"] += u.get("input_tokens", 0)
                total["cache_write"] += u.get("cache_creation_input_tokens", 0)
                total["cache_write_1h"] += (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
                total["cache_read"] += u.get("cache_read_input_tokens", 0)
                total["output"] += u.get("output_tokens", 0)
        return cost(total, w) + (WRITE_1H - w["cache_write"]) * total["cache_write_1h"]

    return {"main": bill([main]), "helpers": bill(others, skip=main_calls)}


def behaviour(main: Path | None):
    """What the main session did: helpers launched, messages sent to helpers, skills used, Carpool notes it received."""
    out = {"helpers": 0, "messages": 0, "skills": [], "carpool_notes": 0}
    if main is None:
        return out
    for c in st.load(main, main_only=True):
        for b in c["blocks"]:
            if not isinstance(b, dict) or b.get("type") != "tool_use":
                continue
            if b.get("name") in ("Agent", "Task"):
                out["helpers"] += 1
            elif b.get("name") == "SendMessage":
                out["messages"] += 1
            elif b.get("name") == "Skill":
                out["skills"].append(str((b.get("input") or {}).get("skill")))
    out["carpool_notes"] = main.read_text().count("carpool: ")
    return out


# --------------------------------------------------------------------------------------------------------- grading

def folder_diff(folder: Path) -> str:
    sg.git("add", "-A", cwd=folder)
    return sg.git("diff", "--cached", "--binary", "HEAD", cwd=folder).stdout


def grade_session(cwd: Path, run: Path, rows, grader):
    out = []
    for k, r in enumerate(rows, 1):
        diff = folder_diff(cwd / f"issue{k}")
        (run / f"issue{k}.diff").write_text(diff)
        g = grader(r, diff)
        out.append({"instance_id": r["instance_id"], "resolved": bool(g["resolved"]), "applied": g.get("applied"),
                    "empty": not diff.strip(), "seconds": g.get("seconds")})
    (run / "grades.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


# ---------------------------------------------------------------------------------------------------------- report

def session_row(run: Path, w=OPUS_5_5):
    main, others = transcripts(run)
    res, init = result_event(run) or {}, init_event(run) or {}
    u = usage([p for p in [main, *others] if p])
    grades = json.loads((run / "grades.json").read_text()) if (run / "grades.json").exists() else None
    all_5m = cost(u, w)
    priced = all_5m + (WRITE_1H - w["cache_write"]) * u["cache_write_1h"]
    return {"batch": run.parent.name, "arm": run.name.split("-")[0], "index": int(run.name.split("-")[1]),
            "tasks": json.loads((run / "tasks.json").read_text()),
            "resolved": {g["instance_id"]: g["resolved"] for g in grades} if grades is not None else None,
            "usage": u, "cost": priced, "cost_5m": all_5m, "cost_usd": round(priced * USD_PER_INPUT_TOKEN, 4),
            "cost_usd_all_writes_5m": round(all_5m * USD_PER_INPUT_TOKEN, 4),
            "cli_cost_usd": res.get("total_cost_usd"), "subtype": res.get("subtype"),
            **({"api_error": res["api_error"]} if res.get("api_error") else {}),
            "permission_denials": len(res.get("permission_denials") or []),
            "plugins": [p.get("name") for p in init.get("plugins") or []],
            "transcripts": 1 + len(others) if main else len(others), "split": split(main, others, w),
            "plugin_sha256": (run / "plugin.txt").read_text().strip() if (run / "plugin.txt").exists() else None,
            **behaviour(main)}


def compare(rows, boot=4000, seed=0, key="cost", base="off", treat="on"):
    """Saving of the `treat` arm against the `base` arm in `key` per resolved issue, with a one-sided 90% bootstrap lower
    bound (sessions resampled whole within their batch), and the plan's quality checks. In the result, "off" is the base
    arm and "on" the treated one."""
    rows = [r for r in rows if r["resolved"] is not None and not r.get("api_error")]  # an API error is no attempt
    arms = {"off": [r for r in rows if r["arm"] == base], "on": [r for r in rows if r["arm"] == treat]}

    def per_resolved(rs):
        # fsum is exactly rounded, so the result is the same on every Python version (plain sum() of floats is not).
        n = sum(sum(r["resolved"].values()) for r in rs)
        return math.fsum(r[key] for r in rs) / n if n else None

    def strata(rs):
        g = {}
        for r in rs:
            g.setdefault(r["batch"], []).append(r)
        return list(g.values())

    rng, draws = random.Random(seed), []
    s_off, s_on = strata(arms["off"]), strata(arms["on"])
    for _ in range(boot):
        a = per_resolved([rng.choice(g) for g in s_off for _ in g])
        b = per_resolved([rng.choice(g) for g in s_on for _ in g])
        if a and b:
            draws.append(1 - b / a)
    draws.sort()
    a, b = per_resolved(arms["off"]), per_resolved(arms["on"])
    resolved = {k: sum(sum(r["resolved"].values()) for r in v) for k, v in arms.items()}
    attempts = {k: sum(len(r["resolved"]) for r in v) for k, v in arms.items()}

    def rate(arm, task):
        flags = [r["resolved"][task] for r in arms[arm] if task in r["resolved"]]
        return sum(flags), len(flags)

    tasks = sorted({t for r in rows if r["resolved"] for t in r["resolved"]})
    lost = []
    for t in tasks:
        (off_k, off_n), (on_k, on_n) = rate("off", t), rate("on", t)
        if off_n and on_n and off_k >= 0.75 * off_n and on_k <= 0.25 * on_n:
            lost.append(t)
    saving = 1 - b / a if a and b else None
    lower = draws[int(0.10 * len(draws))] if draws else None
    upper = draws[int(0.90 * len(draws))] if draws else None
    gate = {"1_resolved_within_2": resolved["on"] >= resolved["off"] - 2,
            "2_no_issue_lost": not lost,
            "3_saving_at_least_25": saving is not None and saving >= 0.25,
            "4_lower_bound_at_least_25": lower is not None and lower >= 0.25}
    return {"key": key, "sessions": {k: len(v) for k, v in arms.items()}, "attempts": attempts, "resolved": resolved,
            "per_resolved": {"off": a, "on": b}, "saving": round(saving, 4) if saving is not None else None,
            "saving_lower_90": round(lower, 4) if lower is not None else None,
            "saving_upper_90": round(upper, 4) if upper is not None else None, "bootstrap_draws": len(draws),
            "issues_lost": lost, "gate": gate, "gate_passed": all(gate.values()),
            **({} if (base, treat) == ("off", "on") else {"arms": {"off": base, "on": treat}})}


def report(work: Path, boot=4000, seed=0):
    rows = [session_row(run) for run in sorted((work / "runs").glob("*/*-*")) if (run / "events.jsonl").exists()]
    for r in rows:
        r["U_total"] = r["usage"]["U"]
    out = {"label": "live measurement: Claude Code sessions with and without the Carpool plugin on SWE-bench Verified "
                    "issues, graded in venvs (not the official Docker harness)",
           "weights": OPUS_5_5, "usd_per_input_token": USD_PER_INPUT_TOKEN, "sessions": rows}
    incomplete = [f"{r['batch']}/{r['arm']}-{r['index']}: {r['api_error']}" for r in rows if r.get("api_error")]
    if incomplete:  # e.g. a usage limit; these sessions are left out of every comparison and must be run again
        out["incomplete"] = incomplete
    if any(r["resolved"] is not None for r in rows):
        out["compare"] = compare(rows, boot, seed, "cost")
        out["compare_all_writes_5m"] = compare(rows, boot, seed, "cost_5m")
        out["compare_U"] = compare(rows, boot, seed, "U_total")
        arms = {r["arm"] for r in rows}
        if "on2" in arms or "own" in arms:  # helper-v2: v2 against no plugin (the gate), v1 against no plugin, v2 against
            # v1; with an "own" arm, each of them against Claude Code doing the issues itself
            pairs = [(b, t) for b, t in (("off", "on2"), ("off", "on"), ("on", "on2"), ("own", "on2"), ("own", "on"),
                                         ("own", "off")) if {b, t} <= arms]
            out["comparisons"] = {f"{t}_vs_{b}": {k: compare(rows, boot, seed, k, b, t)
                                                  for k in ("cost", "cost_5m", "U_total")} for b, t in pairs}
    return out


# ------------------------------------------------------------------------------------------------------------- main

def rows_for(batch, ntasks, parquet, work):
    repo, version = BATCHES[batch]
    fixture = FIXTURE_OF.get(batch, sg.FIXTURE)
    rows = sg.load_rows(sg.parquet_path(work, parquet), fixture)
    ordered = [rows[t["instance_id"]] for t in sg.fixture_tasks(fixture).values()
               if (t["repo"], t["version"]) == (repo, version)]
    return ordered[:ntasks] if ntasks else ordered


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["run", "grade", "report"])
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--parquet")
    p.add_argument("--batch", choices=sorted(BATCHES))
    p.add_argument("--index", type=int)
    p.add_argument("--tasks", type=int, default=0, help="only the first N issues of the batch (the pilot uses 3)")
    p.add_argument("--arms", nargs="+", default=["off", "on"])
    p.add_argument("--budget", type=float, default=20.0, help="--max-budget-usd per session")
    p.add_argument("--timeout", type=float, default=5400)
    p.add_argument("--claude", default="claude")
    p.add_argument("--prompt", choices=["neutral", "permissive"], default="neutral")
    p.add_argument("--design", choices=["plugin", "helper"], default="plugin",
                   help="plugin: same prompt, plugin off or on; helper: one subagent per issue (no plugin) against "
                        "/carpool:helper (plugin)")
    p.add_argument("--out", type=Path)
    p.add_argument("--plugin-rev", nargs="*", default=[], metavar="ARM=REV",
                   help="give a plugin arm the plugin of a commit instead of the working tree (e.g. on2=helper-v2)")
    a = p.parse_args()
    if a.command == "run":
        rows = rows_for(a.batch, a.tasks, a.parquet, a.work)
        repo, version = BATCHES[a.batch]
        mirror = sg.ensure_mirror(a.work, repo, [r["base_commit"] for r in rows])
        venv_bin = sg.ensure_venv(a.work, repo, version).parent
        revs = dict(x.split("=", 1) for x in a.plugin_rev)
        jobs = []
        for arm in a.arms:
            prompt = arm_prompt(a.design, arm, repo, rows, permissive=a.prompt == "permissive")
            cwd, run = prepare(a.work, a.batch, arm, a.index, rows, mirror)
            plugin = None
            if arm not in NO_PLUGIN:
                plugin = plugin_copy(a.work / ("plugin" if arm == "on" else f"plugin-{arm}"), rev=revs.get(arm))
                (run / "plugin.txt").write_text(plugin_digest(plugin) + "\n")
            env = child_env(run / "config", venv_bin)
            jobs.append(launch(cwd, run, command(a.claude.split(), arm, plugin, a.budget), prompt, env, a.timeout))
        for job in jobs:
            print(job["run"].name, wait(job), flush=True)
    elif a.command == "grade":
        parquet = sg.parquet_path(a.work, a.parquet)
        rows = {**sg.load_rows(parquet), **sg.load_rows(parquet, sg.HELDOUT)}
        for run in sorted((a.work / "runs").glob("*/*-*")):
            if (run / "grades.json").exists() or not (run / "meta.json").exists():
                continue
            batch, (arm, index) = run.parent.name, run.name.split("-")
            cwd, _ = session_paths(a.work, batch, arm, index)
            tasks = [rows[i] for i in json.loads((run / "tasks.json").read_text())]
            g = grade_session(cwd, run, tasks, lambda r, d: sg.grade(a.work, r, d))
            print(run.parent.name, run.name, sum(x["resolved"] for x in g), "/", len(g), flush=True)
    else:
        out = report(a.work)
        if a.out:
            a.out.write_text(json.dumps(out, indent=1) + "\n")
        print(json.dumps({k: out.get(k) for k in ("compare", "compare_all_writes_5m", "compare_U")}, indent=1))

if __name__ == "__main__":
    main()

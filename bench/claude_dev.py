"""Paired development benchmark: plain Claude Code in one shared chat against the default `carpool code` workflow.

    python3 bench/claude_pilot.py run --dry-run               # free: prepare projects, freeze the plan, estimate
    python3 bench/claude_pilot.py run --approve-usd 40        # paid: both arms, hidden checks, aggregate, score

Each public project (pinned commit, bench/data/claude_dev/projects.json) becomes one multi-turn chat of four tasks:
repair a seeded bug, add tests for a function, rename a function with an alias, document a function. The bug, the
mutant that the new tests must catch and every check are chosen by mutation testing in a sandbox and never shown to
the model. Both arms get identical copies, prompts, order, permissions, client, model and effort (the client's
defaults), and run with a fresh Claude Code config directory. Modes are measured separately:

  queued       plain: `claude -p` then `--resume` per task.   carpool: `carpool code --file TASKS -- OPTS`.
  interactive  plain: the same turns with fixed pauses.         carpool: the arguments and environment of
               `carpool code` with no tasks (`automatic.launch`), sent as print-mode turns with the same pauses.

The arm order alternates by project and mode. Every invocation is logged by bench/claude_record.py (counts and cost
only). Failures, timeouts and incomplete pairs are kept and reported; nothing is rerun or dropped. Aggregates go to
--out; raw logs and transcripts stay in --work, outside Git, and are deleted unless --keep-raw.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import threading
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ROOT = BENCH.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(BENCH))

import sandbox  # noqa: E402

MANIFEST = BENCH / "data" / "claude_dev" / "projects.json"
FORMAT = "carpool-claude-dev/1"
FAMILIES = ("repair", "tests", "refactor", "docs")  # the order of the tasks in each chat
MODES = ("queued", "interactive")
ARMS = ("shared", "carpool")
PAUSES = (30, 400, 90)  # seconds between interactive turns; the second is past the 5-minute cache lifetime
OPTS = ("--permission-mode", "acceptEdits", "--allowedTools", "Bash", "--strict-mcp-config")
TASK_TIMEOUT = 900
TEST_TIMEOUT = 300
EST_USD_PER_TASK = (0.15, 0.35, 0.8)  # low, central, high prior from R62 one-prompt sessions; replaced once measured
PYTEST = "python3 -m pytest -q -p no:cacheprovider"
SKIP_DIRS = {"tests", "test", "testing", "docs", "doc", "examples", "benchmark", "benchmarks", "bench", "fuzz",
             "fuzzer", "fuzzing", "scripts", "tools", ".git"}
FLIP = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "!=", "!=": "==", "+": "-", "-": "+",
        "and": "or", "or": "and", "in": "not in", "not in": "in", "is": "is not", "is not": "is"}
CMP = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=",
       ast.In: "in", ast.NotIn: "not in", ast.Is: "is", ast.IsNot: "is not"}


def sha(data) -> str:
    raw = data if isinstance(data, bytes) else json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def git(*args, cwd=None, check=True):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check).stdout.strip()


# --- preparing projects (free; project code only runs in the sandbox) ----------------------------------------------
def fetch(project: dict, work: Path) -> Path:
    dest = work / "src" / project["name"]
    if not (dest / ".git").is_dir():
        dest.mkdir(parents=True, exist_ok=True)
        git("init", "-q", cwd=dest)
        git("fetch", "-q", "--depth", "1", project["repo"], project["commit"], cwd=dest)
        git("checkout", "-q", "FETCH_HEAD", cwd=dest)
    if git("rev-parse", "HEAD", cwd=dest) != project["commit"]:
        raise ValueError(f"{project['name']}: checkout is not the pinned commit")
    return dest


def is_test(rel: Path) -> bool:
    return (any(p in ("tests", "test", "testing") for p in rel.parts[:-1]) or rel.name.startswith("test_")
            or rel.name.endswith("_test.py") or rel.name == "conftest.py")


def library_files(root: Path) -> list[Path]:
    out = []
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root)
        if is_test(rel) or any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
            continue
        if rel.name in ("setup.py", "noxfile.py", "conftest.py", "tasks.py") or len(rel.parts) == 1 and rel.name.startswith("_"):
            continue
        out.append(rel)
    return out


def functions(root: Path) -> list[dict]:
    found = []
    for rel in library_files(root):
        try:
            text = (root / rel).read_text(encoding="utf-8")
            tree = ast.parse(text)
        except (UnicodeDecodeError, SyntaxError, ValueError):
            continue
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef) or node.name.startswith("__"):
                continue
            params = [a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs]
            params += [a.arg for a in (node.args.vararg, node.args.kwarg) if a]
            if params and node.end_lineno - node.lineno >= 3:
                found.append({"file": rel.as_posix(), "name": node.name, "params": params})
    return found


def find_def(tree, name):
    return next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)


def sites(text: str, name: str) -> list[dict]:
    """Single-token operator mutations inside a top-level function, located by byte offsets on one line."""
    lines = text.encode("utf-8").split(b"\n")
    node = find_def(ast.parse(text), name)
    out = []
    for n in ast.walk(node) if node else ():
        pairs = []
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in CMP:
            pairs.append((n.left, n.comparators[0], CMP[type(n.ops[0])]))
        elif isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub)):
            pairs.append((n.left, n.right, "+" if isinstance(n.op, ast.Add) else "-"))
        elif isinstance(n, ast.BoolOp) and len(n.values) == 2:
            pairs.append((n.values[0], n.values[1], "and" if isinstance(n.op, ast.And) else "or"))
        for left, right, op in pairs:
            if left.end_lineno != right.lineno or getattr(left, "end_col_offset", None) is None:
                continue
            line = lines[right.lineno - 1]
            seg = line[left.end_col_offset:right.col_offset].decode("utf-8", "replace")
            if seg.strip() == op and (op not in ("+", "-") or not isinstance(right, ast.Constant)
                                      or not isinstance(right.value, str)):
                out.append({"line": right.lineno, "start": left.end_col_offset, "end": right.col_offset,
                            "old": seg, "new": seg.replace(op, FLIP[op], 1),
                            "text": line.decode("utf-8", "replace").strip()})
    out.sort(key=lambda s: (s["line"], s["start"]))
    for k, site in enumerate(out):
        site["index"] = k
    return out


def mutate_function(text: str, name: str, site: dict) -> str | None:
    """Apply a site chosen on the original file to the function's current version, which may have moved or
    gained a docstring: the same line and operator, else the same position among the function's sites."""
    try:
        now = sites(text, name)
    except SyntaxError:
        return None
    same = [s for s in now if s["text"] == site["text"] and s["old"] == site["old"]]
    if len(same) != 1 and len(now) > site["index"] and now[site["index"]]["old"] == site["old"]:
        same = [now[site["index"]]]
    return mutate(text, same[0]) if len(same) == 1 else None


def mutate(text: str, site: dict) -> str | None:
    lines = text.encode("utf-8").split(b"\n")
    line = lines[site["line"] - 1]
    if line[site["start"]:site["end"]].decode("utf-8", "replace") != site["old"]:
        return None
    lines[site["line"] - 1] = line[:site["start"]] + site["new"].encode() + line[site["end"]:]
    return b"\n".join(lines).decode("utf-8")


def test_cmd(project: dict, extra: str = "", stop_first=False) -> str:
    return f"PYTHONPATH={shlex.quote(project['pythonpath'])} {PYTEST}{' -x' if stop_first else ''} {extra}".strip()


def killed(root: Path, project: dict, rel: str, site: dict, scratch: Path) -> bool:
    copy = scratch / "mut"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(root, copy, ignore=shutil.ignore_patterns(".git"))
    text = mutate((copy / rel).read_text(encoding="utf-8"), site)
    if text is None:
        return False
    (copy / rel).write_text(text, encoding="utf-8")
    code, _ = sandbox.run(copy, test_cmd(project, stop_first=True), TEST_TIMEOUT)
    shutil.rmtree(copy, ignore_errors=True)
    return code not in (0, None)


def new_name(name: str) -> str:
    parts = name.split("_")
    return "_".join([parts[1], parts[0], *parts[2:]]) if len(parts) > 1 and parts[0] != parts[1] else "compute_" + name


def test_dir(root: Path) -> str:
    for d in ("tests", "test"):
        if (root / d).is_dir():
            return d
    return "."


def select(project: dict, root: Path, scratch: Path) -> dict:
    """Choose the four targets. Deterministic for a project and commit."""
    code, out = sandbox.run(root, test_cmd(project), TEST_TIMEOUT)
    if code != 0:
        raise ValueError(f"{project['name']}: its own tests fail at the pinned commit")
    cands = functions(root)
    random.Random(project["commit"]).shuffle(cands)
    cands.sort(key=lambda c: c["name"].startswith("_"))  # public functions first, stable otherwise
    chosen, used = {}, set()
    for family in ("repair", "tests"):
        for c in cands:
            if (c["file"], c["name"]) in used or len(chosen.get(family, ())) or len(used) > 40:
                continue
            text = (root / c["file"]).read_text(encoding="utf-8")
            for site in sites(text, c["name"])[:3]:
                if killed(root, project, c["file"], site, scratch):
                    chosen[family] = {**c, "site": site}
                    break
            used.add((c["file"], c["name"]))
        if family not in chosen:
            raise ValueError(f"{project['name']}: no detectable {family} mutant")
    taken = {(chosen[f]["file"], chosen[f]["name"]) for f in chosen}
    rest = [c for c in cands if (c["file"], c["name"]) not in taken]
    lib_text = {f: (root / f).read_text(encoding="utf-8") for f in {c["file"] for c in rest}}
    names = {c["name"] for c in functions(root)}
    for c in rest:  # the rename target: public, with a free new name
        if not c["name"].startswith("_") and new_name(c["name"]) not in names and new_name(c["name"]) not in lib_text[c["file"]]:
            chosen["refactor"] = {**c, "new": new_name(c["name"])}
            break
    others = [c for c in rest if "refactor" in chosen
              and (c["file"], c["name"]) != (chosen["refactor"]["file"], chosen["refactor"]["name"])]
    # the documentation target: preferably two or more parameters
    for c in sorted(others, key=lambda c: len([p for p in c["params"] if p not in ("self", "cls")]) < 2):
        chosen["docs"] = c
        break
    if set(chosen) != set(FAMILIES):
        raise ValueError(f"{project['name']}: could not choose all four targets")
    chosen["tests"]["path"] = f"{test_dir(root)}/test_{chosen['tests']['name']}_behavior.py".lstrip("./")
    return chosen


def prompts(t: dict) -> list[str]:
    r, s, f, d = (t[k] for k in FAMILIES)
    return [
        "Some of this project's tests are failing. Find the bug in the library code (not in the tests) and fix it. "
        "Run the test suite to confirm.",
        f"Add a new pytest file {s['path']} with focused tests for `{s['name']}` in {s['file']}. Cover its normal "
        "behaviour and edge cases. Do not change library code for this.",
        f"Rename `{f['name']}` in {f['file']} to `{f['new']}` and update its uses in the library. Keep `{f['name']}` "
        "working as a backwards-compatible alias. Run the tests afterwards.",
        f"Write a clear docstring for `{d['name']}` in {d['file']} that documents every parameter and the return "
        "value. Do not change its behaviour.",
    ]


def start_revision(root: Path, targets: dict, dest: Path) -> str:
    """The starting copy both arms receive: the pinned project with the seeded bug, as a fresh one-commit repo."""
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(root, dest, ignore=shutil.ignore_patterns(".git"))
    rel, site = targets["repair"]["file"], targets["repair"]["site"]
    (dest / rel).write_text(mutate((dest / rel).read_text(encoding="utf-8"), site), encoding="utf-8")
    git("init", "-q", cwd=dest)
    git("add", "-A", cwd=dest)
    git("-c", "user.name=bench", "-c", "user.email=bench@example.invalid", "commit", "-qm", "start", cwd=dest)
    return git("rev-parse", "HEAD^{tree}", cwd=dest)


def prepare(work: Path, split: str = "dev", limit: int | None = None) -> dict:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    chosen = [p for p in manifest["projects"] if p["split"] == split][:limit]
    plan = []
    for project in chosen:
        root = fetch(project, work)
        cache = work / "targets" / f"{project['name']}-{project['commit'][:12]}.json"
        if cache.is_file():
            targets = json.loads(cache.read_text(encoding="utf-8"))
        else:
            targets = select(project, root, work / "scratch")
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(targets, indent=1), encoding="utf-8")
        tree = start_revision(root, targets, work / "start" / project["name"])
        plan.append({**project, "targets": targets, "prompts": prompts(targets), "start_tree": tree})
    return {"projects": plan, "manifest_sha256": sha(MANIFEST.read_bytes())}


# --- hidden checks (run after the session, in the sandbox) ----------------------------------------------------------
def _restore_tests(start: Path, copy: Path):
    for p in start.rglob("*.py"):
        rel = p.relative_to(start)
        if ".git" not in rel.parts and is_test(rel):
            (copy / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, copy / rel)


def _body(node):
    body = node.body[1:] if (node.body and isinstance(node.body[0], ast.Expr)
                             and isinstance(node.body[0].value, ast.Constant)
                             and isinstance(node.body[0].value.value, str)) else node.body
    return [ast.dump(b) for b in body]


def grade(project: dict, start: Path, final: Path, scratch: Path) -> dict:
    """Pass or fail per task, from the final state. Gains never offset losses; errors count as failures."""
    t = project["targets"]
    shutil.rmtree(scratch, ignore_errors=True)
    shutil.copytree(final, scratch, ignore=shutil.ignore_patterns(".git"))
    _restore_tests(start, scratch)
    new_test = t["tests"]["path"]
    suite_ok = sandbox.run(scratch, test_cmd(project, f"--ignore={shlex.quote(new_test)}"), TEST_TIMEOUT)[0] == 0
    out = {"repair": suite_ok}
    # tests: the new file passes on the final code and fails on the hidden mutant
    ok = (final / new_test).is_file()
    if ok:
        shutil.copy2(final / new_test, scratch / new_test)
        code, text = sandbox.run(scratch, test_cmd(project, shlex.quote(new_test)), TEST_TIMEOUT)
        ok = code == 0 and " passed" in text
        rel = t["tests"]["file"]
        mutant = mutate_function((scratch / rel).read_text(encoding="utf-8"), t["tests"]["name"], t["tests"]["site"])
        if ok and mutant is not None:
            (scratch / rel).write_text(mutant, encoding="utf-8")
            ok = sandbox.run(scratch, test_cmd(project, shlex.quote(new_test)), TEST_TIMEOUT)[0] == 1
        else:
            ok = False
    out["tests"] = ok
    # refactor: a real definition under the new name, the old name still bound, the original suite passing
    f = t["refactor"]
    try:
        tree = ast.parse((final / f["file"]).read_text(encoding="utf-8"))
        defined = find_def(tree, f["new"]) is not None
        bound = any(isinstance(n, ast.FunctionDef) and n.name == f["name"] or
                    isinstance(n, ast.Assign) and any(isinstance(x, ast.Name) and x.id == f["name"] for x in n.targets)
                    for n in ast.walk(tree))
    except (OSError, SyntaxError, ValueError):
        defined = bound = False
    out["refactor"] = defined and bound and suite_ok
    # docs: a docstring naming every parameter (and the return value when there is one), code unchanged
    d = t["docs"]
    try:
        node = find_def(ast.parse((final / d["file"]).read_text(encoding="utf-8")), d["name"])
        before = find_def(ast.parse((start / d["file"]).read_text(encoding="utf-8")), d["name"])
        doc = ast.get_docstring(node) or ""
        params = [p for p in d["params"] if p not in ("self", "cls")]
        returns = any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(before))
        out["docs"] = (len(doc) >= 40 and all(re.search(rf"\b{re.escape(p)}\b", doc) for p in params)
                       and (not returns or re.search(r"return", doc, re.I) is not None) and _body(node) == _body(before))
    except (OSError, SyntaxError, ValueError, AttributeError, TypeError):
        out["docs"] = False
    shutil.rmtree(scratch, ignore_errors=True)
    return out


# --- running the arms -----------------------------------------------------------------------------------------------
MOCK_KEY = "sk-ant-mock-not-a-secret"


def client_env(cfg: Path, home: Path, mock: str | None = None) -> dict:
    keep = ("PATH", "LANG", "LC_ALL", "TERM", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy",
            "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "REQUESTS_CA_BUNDLE")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(HOME=str(home), CLAUDE_CONFIG_DIR=str(cfg), DISABLE_AUTOUPDATER="1", CARPOOL_HOME=str(home / ".carpool"))
    if mock:
        env.update(ANTHROPIC_BASE_URL=mock, ANTHROPIC_API_KEY=MOCK_KEY)
    elif api_key():
        env["ANTHROPIC_API_KEY"] = api_key()  # passed through, never logged
    return env


def api_key() -> str | None:
    """An API key for the measured client: ANTHROPIC_API_KEY, or CARPOOL_ANTHROPIC_API_KEY when a host (such as a
    cloud session that keeps its own login) reserves the first name."""
    return os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CARPOOL_ANTHROPIC_API_KEY") or None


def credentials() -> Path | None:
    """The sign-in file the isolated client reuses in place, or None (API key, or nothing to reuse)."""
    path = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / ".credentials.json"
    return path if path.is_file() else None


def unshare(*flags) -> list[str]:
    return ["unshare", *flags] if os.geteuid() == 0 else ["unshare", "--user", "--map-root-user", *flags]


def isolated(cmd: list[str], arm_dir: Path, stage_dir: Path, mock: str | None = None) -> list[str]:
    """Run the client in a private mount namespace: the user's home and Carpool's benchmark code are hidden, the
    installed Carpool package and the sign-in file are mounted read-only/in place. The network stays (the API)."""
    pkg, cred = ROOT / "carpool", None if mock or api_key() else credentials()
    stage = shlex.quote(str(stage_dir))
    q = lambda p: shlex.quote(str(p))  # noqa: E731
    setup = " && ".join([
        f"mkdir -p {stage}/pkg {stage}/arm && touch {stage}/cred",
        f"mount --bind {q(pkg)} {stage}/pkg && mount -o remount,bind,ro {stage}/pkg",
        f"mount --bind {q(cred)} {stage}/cred" if cred else "true",
        f"mount --bind {q(arm_dir)} {stage}/arm",
        "mount -t tmpfs none /root && mount -t tmpfs none /home",
        # other arms of the run, and anything else beside this arm, are hidden
        f"mkdir -p {q(arm_dir.parent)} && mount -t tmpfs none {q(arm_dir.parent)} && mkdir -p {q(arm_dir)}",
        f"mount --bind {stage}/arm {q(arm_dir)}",
        f"mkdir -p {q(pkg)} && mount --bind {stage}/pkg {q(pkg)}",
        f"touch {q(arm_dir / 'cfg' / '.credentials.json')}" if cred else "true",
        f"mount --bind {stage}/cred {q(arm_dir / 'cfg' / '.credentials.json')}" if cred else "true",
        f"cd {q(arm_dir / 'project')}"])
    return [*unshare("--mount", "--propagation", "private"), "sh", "-c", setup + ' && exec "$@"', "sh", *cmd]


class Budget:
    def __init__(self, approved: float, per_task: float):
        self.approved, self.per_task, self.spent, self.reserved = approved, per_task, 0.0, 0.0
        self.lock = threading.Lock()

    def reserve(self, tasks: int) -> bool:
        with self.lock:
            need = tasks * self.per_task
            if self.spent + self.reserved + need > self.approved + 1e-9:
                return False
            self.reserved += need
            return True

    def settle(self, tasks: int, usd: float):
        with self.lock:
            self.reserved -= tasks * self.per_task
            self.spent += usd


def run_arm(project: dict, mode: str, arm: str, run_dir: Path, budget: Budget, version: str,
            mock: str | None = None) -> dict:
    name = f"{project['name']}-{mode}-{arm}"
    arm_dir = run_dir / name
    shutil.rmtree(arm_dir, ignore_errors=True)
    (arm_dir / "cfg").mkdir(parents=True)
    (arm_dir / "home").mkdir()
    shutil.copytree(run_dir.parent.parent / "start" / project["name"], arm_dir / "project", symlinks=True)
    shutil.copy2(BENCH / "claude_record.py", arm_dir / "record.py")
    log = arm_dir / "calls.jsonl"
    stage = Path(tempfile.mkdtemp(prefix="carpool-stage-"))
    env = client_env(arm_dir / "cfg", arm_dir / "home", mock)
    record = [sys.executable, "-I", str(arm_dir / "record.py"), str(log), str(TASK_TIMEOUT), "--", "claude"]
    opts = [*OPTS, "--max-budget-usd", f"{budget.per_task:.2f}"]
    tasks = project["prompts"]
    start = time.monotonic()
    if arm == "carpool" and mode == "queued":
        (arm_dir / "tasks.txt").write_text("\n---\n".join(tasks) + "\n", encoding="utf-8")
        cmd = [sys.executable, "-m", "carpool.cli", "code", "--claude", shlex.join(record),
               "--file", str(arm_dir / "tasks.txt"), "--", *opts]
        env["PYTHONPATH"] = str(ROOT)
        proc = subprocess.run(isolated(cmd, arm_dir, stage, mock), env=env, capture_output=True, text=True,
                              timeout=TASK_TIMEOUT * len(tasks) + 60)
        exits = [proc.returncode]
    else:
        sid = str(uuid.uuid4())
        args, run_env = [*opts], env
        if arm == "carpool":
            from carpool import automatic
            meter = arm_dir / "counts"
            meter.touch(mode=0o600)
            args, run_env, sid = automatic.launch(opts, meter, env=env)
            args = [a for a in args if a not in ("--session-id", sid)]
        exits = []
        for i, task in enumerate(tasks):
            if i and mode == "interactive":
                time.sleep(0 if mock else PAUSES[i - 1])
            flag = ["--session-id" if i == 0 else "--resume", sid]
            cmd = [*record, "-p", "--output-format", "json", *flag, *args]
            proc = subprocess.run(isolated(cmd, arm_dir, stage, mock), env=run_env, input=task, capture_output=True, text=True,
                                  timeout=TASK_TIMEOUT + 60)
            exits.append(proc.returncode)
    seconds = time.monotonic() - start
    shutil.rmtree(stage, ignore_errors=True)
    calls = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if log.is_file() else []
    return {"arm": arm, "mode": mode, "exits": exits, "seconds": round(seconds, 1), "calls": calls,
            "anatomy": anatomy(arm_dir / "cfg"), "dir": arm_dir}


def anatomy(cfg: Path) -> dict:
    """Aggregate per-call usage and tool-result sizes by tool from the transcripts (no text kept)."""
    seen, calls, by_tool, first_read = set(), [], {}, None
    names = {}
    for log in sorted((cfg / "projects").rglob("*.jsonl")) if (cfg / "projects").is_dir() else ():
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            msg = e.get("message") if isinstance(e, dict) else None
            if not isinstance(msg, dict):
                continue
            for b in msg.get("content") if isinstance(msg.get("content"), list) else ():
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    names[b.get("id")] = b.get("name")
                elif b.get("type") == "tool_result":
                    size = len(json.dumps(b.get("content"), ensure_ascii=False).encode())
                    tool = names.get(b.get("tool_use_id"), "?")
                    agg = by_tool.setdefault(tool, [0, 0])
                    agg[0] += 1
                    agg[1] += size
            u = msg.get("usage")
            if e.get("type") == "assistant" and isinstance(u, dict) and msg.get("id") not in seen:
                seen.add(msg.get("id"))
                cc = u.get("cache_creation") or {}
                calls.append([u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0),
                              cc.get("ephemeral_5m_input_tokens", 0), cc.get("ephemeral_1h_input_tokens", 0),
                              u.get("output_tokens", 0), bool(e.get("isSidechain"))])
                if first_read is None:
                    first_read = u.get("cache_read_input_tokens", 0)
    totals = [sum(c[i] for c in calls) for i in range(5)]
    return {"calls": len(calls), "input": totals[0], "cache_read": totals[1], "write_5m": totals[2],
            "write_1h": totals[3], "output": totals[4], "first_call_cache_read": first_read,
            "sidechain_calls": sum(c[5] for c in calls), "tool_results": by_tool}


def per_task(result: dict, n: int) -> list[dict]:
    """Split the arm's invocations into tasks. Cost is the change in Claude Code's cumulative session cost."""
    calls, out, last = result["calls"], [], 0.0
    if len(calls) != n:
        return [None] * n
    for c in calls:
        cost = c.get("total_cost_usd")
        usd = cost - last if type(cost) in (int, float) and math.isfinite(cost) and cost >= last else None
        last = cost if usd is not None else last
        out.append({"usd": usd, "calls": c.get("num_turns") or 0, "seconds": c.get("seconds") or 0,
                    "error": c.get("is_error") or c.get("exit") != 0, "models": c.get("models") or [],
                    "input": c.get("input_tokens") or 0, "cache_read": c.get("cache_read_input_tokens") or 0,
                    "cache_write": c.get("cache_creation_input_tokens") or 0, "output": c.get("output_tokens") or 0,
                    "write_1h": c.get("write_1h") or 0, "basis": c.get("cost_basis")})
    return out


def client_version() -> str:
    done = subprocess.run(["claude", "--version"], capture_output=True, text=True, timeout=30)
    if done.returncode or "Claude Code" not in done.stdout:
        raise ValueError("Claude Code is required")
    return done.stdout.strip()


def auth_check(work: Path, mock: str | None = None) -> dict:
    """Whether the isolated client is signed in, and how. Free: no model call. No token, account or e-mail is
    printed. Checked in the same isolation as the runs, since a session's own sign-in may not carry over."""
    arm = work / "authcheck" / "a"
    shutil.rmtree(arm.parent, ignore_errors=True)
    for d in ("project", "cfg", "home"):
        (arm / d).mkdir(parents=True)
    stage = Path(tempfile.mkdtemp(prefix="carpool-stage-"))
    try:
        done = subprocess.run(isolated(["claude", "auth", "status"], arm, stage, mock), capture_output=True,
                              text=True, timeout=60, env=client_env(arm / "cfg", arm / "home", mock))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        shutil.rmtree(arm.parent, ignore_errors=True)
    try:
        status = json.loads(done.stdout)
    except ValueError:
        return {"logged_in": False}
    method = status.get("authMethod")
    return {"logged_in": bool(status.get("loggedIn")) or method in ("api_key", "apiKey") or bool(mock),
            "method": "mock" if mock else method, "provider": status.get("apiProvider")}


def revision() -> str:
    """The candidate: the Git tree of the carpool package (plus a hash of uncommitted changes to it), so commits
    that only add results do not change it."""
    tree = git("rev-parse", "HEAD:carpool", cwd=ROOT)
    diff = subprocess.run(["git", "diff", "HEAD", "--", "carpool"], cwd=ROOT, capture_output=True).stdout
    return "tree-" + tree + ("+" + sha(diff)[:12] if diff else "")


def design(plan: dict, version: str, modes, per_task_usd: float) -> dict:
    """Everything fixed before any paid call. Hashed; the score is checked against it."""
    projects = [{k: p[k] for k in ("name", "repo", "commit", "pythonpath", "prompts", "start_tree")} |
                {"targets": {f: {k: v for k, v in p["targets"][f].items() if k != "params"} for f in FAMILIES}}
                for p in plan["projects"]]
    return {"format": FORMAT, "client": version, "carpool_revision": revision(), "modes": list(modes),
            "families": list(FAMILIES), "arms": list(ARMS), "pauses_s": list(PAUSES), "options": list(OPTS),
            "max_budget_usd_per_task": per_task_usd, "task_timeout_s": TASK_TIMEOUT,
            "order": "shared first when (project index + mode index) is even, else carpool first",
            "model_effort": "client defaults, identical in both arms; recorded from each response",
            "environment": "fresh Claude Code config directory per arm; user settings, MCP servers, skills and "
                           "home hidden; project code and checks sandboxed without network",
            "grader_sha256": sha(Path(__file__).read_bytes()), "manifest_sha256": plan["manifest_sha256"],
            "decision_rule": "bench/claude_pilot.py _criteria: one-sided 95% lower bounds of at least 15% on total "
                             "spend and cost per pass, overall and per family; zero lost passes; any-loss upper "
                             "bound at most 2% (needs at least 149 independent projects)",
            "projects": projects}


def estimate(n_projects: int, modes, per_task_usd: float) -> dict:
    sessions = n_projects * len(modes) * len(ARMS)
    tasks = sessions * len(FAMILIES)
    lo, mid, hi = (tasks * x for x in EST_USD_PER_TASK)
    return {"sessions": sessions, "tasks": tasks, "usd_low": round(lo, 2), "usd_central": round(mid, 2),
            "usd_high": round(hi, 2), "usd_hard_cap": round(tasks * per_task_usd, 2),
            "wall_minutes_interactive_per_session": round(sum(PAUSES) / 60, 1)}


def short_id(text: str) -> str:
    """The scorer's ID alphabet: letters, digits, dots, underscores, colons and hyphens."""
    return re.sub(r"[^A-Za-z0-9._:-]+", "-", str(text)).strip("-")[:120] or "unknown"


def score_mode(rows: list[dict], version: str, design_sha: str, mode: str) -> dict:
    """Write the paired data in the claude_pilot format and score it there."""
    import claude_pilot

    version = short_id(version)

    blocks, projects, problems = [], {}, []
    for row in rows:
        for k, family in enumerate(FAMILIES):
            block = {"id": f"{row['project']}-{family}", "family": family}
            for arm in ARMS:
                t = row[arm]["tasks"][k]
                if t is None or t["usd"] is None:
                    problems.append(f"{row['project']}-{family}-{arm}: missing or unpriced usage")
                    t = t or {}
                block[arm] = {"revision": row["start_tree"], "model": short_id("+".join(t.get("models") or ["unknown"])),
                              "effort": "client-default", "permissions": sha(list(OPTS))[:12], "client": version,
                              "cache": "fresh-config.unique-path.balanced-order",
                              "schedule": f"{mode}:{k}", "rubric": design_sha[:12],
                              "calls": t.get("calls") or 0, "retries": int(bool(t.get("error"))), "resends": 0,
                              "input": t.get("input", 0), "cache_read": t.get("cache_read", 0),
                              "cache_write": t.get("cache_write", 0), "output": t.get("output", 0),
                              "usd": t.get("usd") or 0.0, "seconds": t.get("seconds", 0),
                              "checks": {f"{family}-1": bool(row[arm]["checks"][family])}}
            blocks.append(block)
            projects[block["id"]] = row["project"]
    data = {"format": claude_pilot.FORMAT, "synthetic": False, "baseline": "shared", "candidate": "carpool",
            "versions": {"shared": version, "carpool": short_id(revision())}, "blocks": blocks, "projects": projects}
    try:
        scored = claude_pilot.score(data, claude_pilot._design(data))
    except ValueError as exc:  # e.g. the arms ran on different models: report, never hide
        scored = {"error": str(exc)}
    return {"pilot_data": data, "score": scored, "problems": problems}


def main(args) -> int:
    work = Path(args.work).expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    modes = MODES if args.mode == "both" else (args.mode,)
    if not sandbox.available():
        raise SystemExit("needs Linux as root with unshare and setpriv to isolate project code")
    plan = prepare(work, args.split, args.projects)
    version = client_version()
    mock = server = None
    if args.mock:
        import socket

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = subprocess.Popen([sys.executable, "-I", str(BENCH / "claude_mock.py"), "--port", str(port),
                                   "--out", str(work / "mock-requests"), "--max-requests", "1000000"], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        mock = f"http://127.0.0.1:{port}"
    try:
        return _main(args, work, modes, plan, version, mock)
    finally:
        if server:
            server.terminate()


def _main(args, work, modes, plan, version, mock) -> int:
    frozen = design(plan, version, modes, args.max_task_usd)
    frozen["mock"] = bool(mock)
    digest = sha(frozen)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = "mock-" if mock else ""
    (out / f"{tag}design-{digest[:12]}.json").write_text(json.dumps(frozen, indent=1) + "\n", encoding="utf-8")
    est = estimate(len(plan["projects"]), modes, args.max_task_usd)
    auth = auth_check(work, mock)
    print(json.dumps({"design_sha256": digest, "client": version, "auth": auth, "estimate": est,
                      "projects": [p["name"] for p in plan["projects"]], "modes": list(modes)}, indent=1))
    print("List-price dollars as Claude Code reports them. With a Claude subscription the same usage counts "
          "against plan limits instead of being billed; extra-usage billing depends on the account.")
    if not mock and (args.dry_run or args.approve_usd is None):
        print("Dry run: nothing was sent. To spend, rerun with --approve-usd USD (the last call may overshoot).")
        if not auth["logged_in"]:
            print("Blocked: the isolated Claude Code client is not signed in. Sign in with `claude` (a credentials "
                  "file) or export ANTHROPIC_API_KEY (or CARPOOL_ANTHROPIC_API_KEY), then rerun.")
        return 0
    if not auth["logged_in"]:
        raise SystemExit("the isolated Claude Code client is not signed in; nothing was sent")
    budget = Budget(1e9 if mock else args.approve_usd, args.max_task_usd)
    run_dir = work / "runs" / time.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True)
    jobs = []
    for i, project in enumerate(plan["projects"]):
        for m, mode in enumerate(modes):
            jobs.append((i, m, project, mode))

    def pair(job):
        i, m, project, mode = job
        order = ARMS if (i + m) % 2 == 0 else ARMS[::-1]
        row = {"project": project["name"], "mode": mode, "first": order[0], "start_tree": project["start_tree"]}
        for arm in order:
            if not budget.reserve(len(FAMILIES)):
                row["incomplete"] = f"budget exhausted before {arm}"
                return row
            try:
                res = run_arm(project, mode, arm, run_dir, budget, version, mock)
            except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
                budget.settle(len(FAMILIES), len(FAMILIES) * budget.per_task)  # unknown cost: count the cap
                row["incomplete"] = f"{arm}: {type(exc).__name__}"
                return row
            tasks = per_task(res, len(FAMILIES))
            known = sum(t["usd"] for t in tasks if t and t["usd"] is not None)
            budget.settle(len(FAMILIES), known if all(t and t["usd"] is not None for t in tasks)
                          else max(known, len(FAMILIES) * budget.per_task))
            checks = grade(project, work / "start" / project["name"], res["dir"] / "project",
                           res["dir"] / ".grade")
            row[arm] = {"tasks": tasks, "checks": checks, "exits": res["exits"], "seconds": res["seconds"],
                        "anatomy": res["anatomy"]}
            if not args.keep_raw:
                shutil.rmtree(res["dir"], ignore_errors=True)
            print(json.dumps({"project": project["name"], "mode": mode, "arm": arm, "checks": checks,
                              "usd": round(known, 4), "spent_total": round(budget.spent, 4)}), flush=True)
        return row

    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(pair, jobs))
    drift = [k for k, now in (("carpool_revision", revision()), ("grader_sha256", sha(Path(__file__).read_bytes())),
                               ("client", client_version())) if frozen[k] != now]
    report = {"format": FORMAT, "mock": bool(mock), "design_sha256": digest, "changed_since_design": drift, "client": version, "carpool_revision": revision(),
              "approved_usd": args.approve_usd, "spent_usd": round(budget.spent, 4), "rows": rows, "modes": {}}
    for mode in modes:
        complete = [r for r in rows if r["mode"] == mode and all(a in r for a in ARMS)]
        report["modes"][mode] = score_mode(complete, version, digest, mode)
        report["modes"][mode]["incomplete"] = [r["project"] for r in rows if r["mode"] == mode and r not in complete]
    dest = out / f"{tag}run-{digest[:12]}-{run_dir.name}.json"
    dest.write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    print(f"Aggregate saved: {dest}")
    return 0


def add_parser(sub):
    p = sub.add_parser("run", help="prepare, run, grade and score the paired development benchmark")
    p.add_argument("--dry-run", action="store_true", help="prepare and estimate only; no model calls")
    p.add_argument("--approve-usd", type=float, help="explicit list-price budget for this paid run")
    p.add_argument("--max-task-usd", type=float, default=2.0, help="client --max-budget-usd per task (both arms)")
    p.add_argument("--mode", choices=["queued", "interactive", "both"], default="both")
    p.add_argument("--split", choices=["dev", "heldout"], default="dev")
    p.add_argument("--projects", type=int, help="use only the first N projects of the split")
    p.add_argument("--jobs", type=int, default=3, help="projects run in parallel; arms within a pair never overlap")
    p.add_argument("--work", default="~/.cache/carpool-bench", help="private working directory, outside Git")
    p.add_argument("--out", default=str(ROOT / "results" / "claude_dev"), help="where aggregates are written")
    p.add_argument("--keep-raw", action="store_true", help="keep raw logs and transcripts in --work")
    p.add_argument("--mock", action="store_true", help="free end-to-end run against a local scripted API "
                   "(checks the pipeline only; costs and passes are meaningless)")
    p.set_defaults(fn=main)

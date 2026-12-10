"""Grade candidate diffs on the SWE-bench Verified slice in `fixtures/swebench_verified_batches.json`, without Docker.

Per instance, in the order the official harness uses:
1. a fresh tree at the base commit, from a shallow local mirror;
2. the candidate diff applied (`git apply`, then `patch --fuzz=5` as the official harness falls back to);
3. the files that the official test patch touches reset to the base commit, and the test patch applied;
4. the instance's test files run in the venv for its version, and the log parsed.

Resolved means every `FAIL_TO_PASS` and every `PASS_TO_PASS` test is reported passed. A test missing from the log is
not passed. This is not the official harness: no Docker images, Python builds from `uv`, and C.UTF-8 instead of
en_US.UTF-8. `validate` checks it the way the plan requires: each gold patch must resolve its issue and an empty diff
must resolve none.

    python -m bench.optimizer_lab.swebench_grade validate --work WORK [--parquet FILE] [--only ID ...] [--fixture FILE]
    python -m bench.optimizer_lab.swebench_grade grade --work WORK --instance ID --diff FILE

`WORK` holds the mirrors, the venvs and the scratch trees. The parquet is the public test split; if it is not given it is
downloaded into `WORK` and checked against `PARQUET_SHA256`. Reading it needs `pyarrow`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "swebench_verified_batches.json"
HELDOUT = HERE / "fixtures" / "swebench_verified_heldout.json"  # the helper-v2 test's issues (`swebench_select --heldout`)
PARQUET_URL = ("https://huggingface.co/api/datasets/princeton-nlp/SWE-bench_Verified/parquet/default/test/0.parquet")
PARQUET_SHA256 = "a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd"

# Per (repository, version): the Python and packages of the official environment, and its test command. Django 3.0 ran on
# Python 3.6 there; 3.8 is the oldest build `uv` offers here and Django 3.0 supports it.
SPECS = {
    ("sympy/sympy", "1.5"): {
        "python": "3.9", "pip": ["mpmath==1.3.0"], "parser": "sympy", "labels": "files",
        "cmd": ["bin/test", "-C", "--verbose"],
        "env": {"PYTHONWARNINGS": "ignore::UserWarning,ignore::SyntaxWarning"}},
    ("django/django", "3.0"): {
        "python": "3.8", "parser": "django", "labels": "modules",
        "pip": ["asgiref~=3.2", "pytz", "sqlparse>=0.2.2,<0.5", "argon2-cffi", "bcrypt", "docutils", "jinja2>=2.9.2,<3.1",
                "numpy", "Pillow>=6.2.0", "PyYAML", "tblib>=1.5.0", "python-memcached>=1.59", "geoip2", "selenium<4"],
        "cmd": ["tests/runtests.py", "--verbosity", "2", "--settings=test_sqlite", "--parallel", "1"],
        "env": {"LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "PYTHONIOENCODING": "utf8"}},
}
# Django 3.1 needs a newer asgiref (>= 3.2.10); everything else as for 3.0.
SPECS[("django/django", "3.1")] = {**SPECS[("django/django", "3.0")], "pip": [
    "asgiref>=3.2.10,<4", *[x for x in SPECS[("django/django", "3.0")]["pip"] if not x.startswith("asgiref")]]}
PASSED, FAILED, ERROR, SKIPPED = "PASSED", "FAILED", "ERROR", "SKIPPED"


def git(*args, cwd=None, check=True, input=None):
    return subprocess.run(["git", "-c", "advice.detachedHead=false", *args], cwd=cwd, check=check, input=input,
                          capture_output=True, text=True)


def patch_files(patch: str):
    """Paths a unified git diff touches (the `a/` side)."""
    return re.findall(r"^diff --git a/(\S+) b/", patch, re.M)


def labels(test_patch: str, style: str):
    """What the test command is given: file paths (sympy's bin/test), or dotted module labels under `tests/` (Django)."""
    files = [f for f in patch_files(test_patch) if f.endswith(".py")]
    if style == "files":
        return files
    if style == "modules":
        return [f.removeprefix("tests/").removesuffix(".py").replace("/", ".") for f in files]
    raise ValueError(style)


def parse_sympy(log: str):
    """`bin/test --verbose` prints one line per test: `test_name ok`, `test_name F` or `test_name E`."""
    status = {}
    for line in log.splitlines():
        line = line.strip()
        if not line.startswith("test_"):
            continue
        name = line.split()[0]
        if line.endswith(" ok"):
            status.setdefault(name, PASSED)
        elif line.endswith(" F"):
            status[name] = FAILED
        elif line.endswith(" E"):
            status[name] = ERROR
    return status


_DJANGO_NAME = re.compile(r"^\w+ \([\w.]+\)$")


def parse_django(log: str):
    """Django's runner at verbosity 2 prints `name (module.Class) ... ok`. A test with a docstring prints its name on one
    line and `first docstring line ... ok` on the next; the official parser keys it by the docstring line, and this one
    keys it by both. `FAIL:` and `ERROR:` headers in the summary also mark a test as failed. A failure is never
    overwritten by a pass."""
    status = {}

    def mark(name, value):
        if name and (value != PASSED or status.get(name) not in (FAILED, ERROR)):
            status[name] = value

    prev_name, prev_test = None, None
    for raw in log.splitlines():
        line = raw.strip()
        value = None
        if line.endswith((" ... ok", " ... OK", " ...  OK")):
            value = PASSED
        elif " ... skipped" in line:
            value = SKIPPED
        elif line.endswith(" ... FAIL") or line.endswith(" ... FAIL (expected failure)"):
            value = FAILED
        elif line.endswith(" ... ERROR"):
            value = ERROR
        if value:
            head = line.split(" ... ")[0]
            mark(head, value)
            if not _DJANGO_NAME.match(head) and prev_name:
                mark(prev_name, value)
            prev_test, prev_name = head, None
            continue
        if line.startswith(("FAIL: ", "ERROR: ")):
            kind, name = line.split(": ", 1)
            mark(name.strip(), FAILED if kind == "FAIL" else ERROR)
            continue
        if " ... " in line:
            prev_test = line.split(" ... ")[0]
        if line == "ok" and prev_test:
            mark(prev_test, PASSED)
        prev_name = line if _DJANGO_NAME.match(line) else None
    return status


PARSERS = {"sympy": parse_sympy, "django": parse_django}


def verdict(status, fail_to_pass, pass_to_pass):
    def count(names):
        ok = [n for n in names if status.get(n) == PASSED]
        return {"passed": len(ok), "total": len(names), "not_passed": [n for n in names if status.get(n) != PASSED]}

    f2p, p2p = count(fail_to_pass), count(pass_to_pass)
    return {"resolved": not f2p["not_passed"] and not p2p["not_passed"], "fail_to_pass": f2p, "pass_to_pass": p2p}


# ---------------------------------------------------------------------------------------------------------------- trees

def mirror_ref(sha: str) -> str:
    return f"refs/heads/base-{sha}"


def ensure_mirror(work: Path, repo: str, shas, url=None) -> Path:
    """A bare mirror holding each commit in `shas` (fetched at depth 1) under a branch named for it."""
    path = work / "repos" / (repo.replace("/", "__") + ".git")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git("init", "-q", "--bare", str(path))
    for sha in shas:
        if git("rev-parse", "-q", "--verify", f"{sha}^{{commit}}", cwd=path, check=False).returncode:
            git("fetch", "-q", "--depth", "1", url or f"https://github.com/{repo}", sha, cwd=path)
        git("update-ref", mirror_ref(sha), sha, cwd=path)
    return path


def fresh_tree(mirror: Path, sha: str, dest: Path) -> Path:
    """A one-commit repository at `sha` on branch `main`, with no remote."""
    dest.mkdir(parents=True)
    git("init", "-q", cwd=dest)
    git("fetch", "-q", "--depth", "1", f"file://{mirror}", mirror_ref(sha), cwd=dest)
    git("checkout", "-q", "-b", "main", "FETCH_HEAD", cwd=dest)
    return dest


def apply_diff(tree: Path, diff: str) -> bool:
    if not diff.strip():
        return True
    with tempfile.NamedTemporaryFile("w", suffix=".diff", delete=False) as f:
        f.write(diff if diff.endswith("\n") else diff + "\n")
    try:
        if git("apply", "--whitespace=nowarn", f.name, cwd=tree, check=False).returncode == 0:
            return True
        git("checkout", "-q", "--", ".", cwd=tree, check=False)
        git("clean", "-qfd", cwd=tree, check=False)
        done = subprocess.run(["patch", "--batch", "--fuzz=5", "-p1", "-i", f.name], cwd=tree, capture_output=True,
                              text=True)
        return done.returncode == 0
    finally:
        os.unlink(f.name)


def ensure_venv(work: Path, repo: str, version: str) -> Path:
    spec = SPECS[(repo, version)]
    path = work / "venvs" / f"{repo.split('/')[1]}-{version}"
    python = path / "bin" / "python"
    if not python.exists():
        subprocess.run(["uv", "venv", "-q", "-p", spec["python"], str(path)], check=True)
        subprocess.run(["uv", "pip", "install", "-q", "-p", str(python), *spec["pip"]], check=True)
    return python


def run_tests(tree: Path, python: Path, spec, targets, timeout=1800) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV"))}
    env.update(spec.get("env", {}))
    env["PYTHONPATH"] = str(tree)
    env["PATH"] = f"{python.parent}{os.pathsep}{env.get('PATH', '')}"
    try:
        done = subprocess.run([str(python), *spec["cmd"], *targets], cwd=tree, env=env, capture_output=True, text=True,
                              timeout=timeout)
        return done.stdout + "\n" + done.stderr
    except subprocess.TimeoutExpired as e:
        return f"{e.stdout or ''}\n{e.stderr or ''}\nTIMEOUT after {timeout}s"


def grade_in(tree: Path, row, diff: str, python: Path, spec) -> dict:
    """Grade `diff` on `tree`, a fresh checkout of the row's base commit. `row` needs `base_commit`, `test_patch`,
    `FAIL_TO_PASS` and `PASS_TO_PASS` (lists)."""
    start = time.time()
    out = {"instance_id": row.get("instance_id"), "applied": apply_diff(tree, diff)}
    if not out["applied"]:
        return out | {"resolved": False, "seconds": round(time.time() - start, 1)}
    tests = patch_files(row["test_patch"])
    existing = [f for f in tests if git("cat-file", "-e", f"{row['base_commit']}:{f}", cwd=tree, check=False).returncode == 0]
    if existing:
        git("checkout", "-q", row["base_commit"], "--", *existing, cwd=tree)
    for f in set(tests) - set(existing):
        if (tree / f).exists():
            (tree / f).unlink()
    out["test_patch_applied"] = apply_diff(tree, row["test_patch"])
    if not out["test_patch_applied"]:
        return out | {"resolved": False, "seconds": round(time.time() - start, 1)}
    log = run_tests(tree, python, spec, labels(row["test_patch"], spec["labels"]))
    status = PARSERS[spec["parser"]](log)
    out |= verdict(status, row["FAIL_TO_PASS"], row["PASS_TO_PASS"])
    out["log_tail"] = log[-1500:] if not out["resolved"] else ""
    return out | {"seconds": round(time.time() - start, 1)}


# ------------------------------------------------------------------------------------------------------------- dataset

def fixture_tasks(fixture=FIXTURE):
    data = json.loads(Path(fixture).read_text())
    return {t["instance_id"]: {**t, "repo": b["repo"], "version": b["version"]} for b in data["batches"] for t in b["tasks"]}


def parquet_path(work: Path, given=None) -> Path:
    path = Path(given) if given else work / "SWE-bench_Verified-test.parquet"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(PARQUET_URL, path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != PARQUET_SHA256:
        raise ValueError(f"parquet sha256 {digest} is not the pinned {PARQUET_SHA256}")
    return path


def load_rows(parquet: Path, fixture=FIXTURE):
    """Rows of the fixture's instances, with their test lists parsed. Fails if the parquet disagrees with the fixture."""
    import pyarrow.parquet as pq

    tasks = fixture_tasks(fixture)
    rows = {}
    for r in pq.read_table(parquet).to_pylist():
        if r["instance_id"] not in tasks:
            continue
        r = r | {"FAIL_TO_PASS": json.loads(r["FAIL_TO_PASS"]), "PASS_TO_PASS": json.loads(r["PASS_TO_PASS"])}
        t = tasks[r["instance_id"]]
        for k in ("base_commit", "environment_setup_commit", "FAIL_TO_PASS", "PASS_TO_PASS", "repo", "version"):
            if r[k] != t[k]:
                raise ValueError(f"{r['instance_id']}: {k} differs between the parquet and the fixture")
        rows[r["instance_id"]] = r
    missing = set(tasks) - set(rows)
    if missing:
        raise ValueError(f"not in the parquet: {sorted(missing)}")
    return rows


def grade(work: Path, row, diff: str, keep=False) -> dict:
    repo, version = row["repo"], row["version"]
    mirror = ensure_mirror(work, repo, [row["base_commit"]])
    python = ensure_venv(work, repo, version)
    work.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="grade-", dir=work))
    try:
        tree = fresh_tree(mirror, row["base_commit"], scratch / "tree")
        return grade_in(tree, row, diff, python, SPECS[(repo, version)])
    finally:
        if not keep:
            shutil.rmtree(scratch, ignore_errors=True)


def validate(work: Path, rows, only=None):
    """Gold patch and empty diff for each instance. Passes only if every gold resolves and no empty diff does."""
    out = []
    for iid, row in sorted(rows.items()):
        if only and iid not in only:
            continue
        gold, empty = grade(work, row, row["patch"]), grade(work, row, "")
        out.append({"instance_id": iid, "gold": gold, "empty": empty})
        print(iid, "gold", gold["resolved"], "empty", empty["resolved"], flush=True)
    ok = all(r["gold"]["resolved"] and not r["empty"]["resolved"] for r in out)
    return {"ok": ok, "instances": out}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["validate", "grade"])
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--parquet")
    p.add_argument("--only", nargs="*")
    p.add_argument("--instance")
    p.add_argument("--diff", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--fixture", type=Path, default=FIXTURE)
    a = p.parse_args()
    rows = load_rows(parquet_path(a.work, a.parquet), a.fixture)
    if a.command == "validate":
        res = validate(a.work, rows, a.only)
    else:
        res = grade(a.work, rows[a.instance], a.diff.read_text())
    text = json.dumps(res, indent=1)
    if a.out:
        a.out.write_text(text + "\n")
    print(json.dumps({"ok": res.get("ok", res.get("resolved"))}))
    return 0 if res.get("ok", res.get("resolved")) else 1


if __name__ == "__main__":
    raise SystemExit(main())

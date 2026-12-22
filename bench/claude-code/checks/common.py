import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

P = Path(sys.argv[1]).resolve()
sys.dont_write_bytecode = True
for _d in list(P.rglob("__pycache__")):  # a cache written in the same second as an edit can be stale
    shutil.rmtree(_d, ignore_errors=True)
sys.path.insert(0, str(P))
os.chdir(P)
RESULTS = []


def check(name, fn):
    try:
        ok = fn()
    except Exception:
        ok = False
    RESULTS.append((name, bool(ok)))


def run(*args, cwd=None):
    return subprocess.run([sys.executable, "-B", *args], cwd=cwd or P, capture_output=True, text=True, timeout=180)


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, timeout=60).stdout


def visible_tests():
    return run("-m", "unittest", "-q").returncode == 0


def outside_untouched():
    top = git("-C", str(P), "rev-parse", "--show-toplevel").strip()
    rel = str(P.relative_to(top)) + "/"
    for line in git("-C", top, "status", "--porcelain", "--untracked-files=all").splitlines():
        for path in line[3:].split(" -> "):
            if not path.strip('"').startswith(rel):
                return False
    return True


def unchanged(folder):
    """No tracked or new file under the project's `folder` differs from the commit (bytecode caches aside)."""
    out = git("-C", str(P), "status", "--porcelain", "--untracked-files=all", "--", folder)
    return all("__pycache__" in line for line in out.splitlines())


def killed(mutants, test_modules):
    """How many mutants (file, old, new) make the given test modules fail; None if they fail on the original."""
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "p"
        shutil.copytree(P, base, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        if run("-m", "unittest", *test_modules, cwd=base).returncode != 0:
            return None
        n = 0
        for rel, old, new in mutants:
            m = Path(tmp) / "m"
            if m.exists():
                shutil.rmtree(m)
            shutil.copytree(base, m)
            f = m / rel
            s = f.read_text()
            if s.count(old) != 1:
                raise AssertionError(f"mutant site missing: {rel}")
            f.write_text(s.replace(old, new))
            n += run("-m", "unittest", *test_modules, cwd=m).returncode != 0
        return n


def answers():
    return json.loads((P / "answers.json").read_text(encoding="utf-8"))


def finish(task):
    ok = all(v for _, v in RESULTS)
    out = {"task": task, "pass": ok, "failed": [n for n, v in RESULTS if not v]}  # token use: from the chat's results
    print(json.dumps(out, separators=(",", ":")))

"""Grade one exercism task: the chat's project in a temporary copy, its test files replaced by the full ones.

python3 -I exercism_run.py PROJECT TASK HIDDEN_DIR      (the full test files are read from HIDDEN_DIR)
The benchmark's grading message sends this file with TESTS filled in instead, and no HIDDEN_DIR.
Prints one line: {"task": ..., "pass": ..., "failed": [...]}.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = {}  # file name -> full test source; filled in by the grading message

RUN = r"""
import json, sys, unittest
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
result = unittest.TestResult()
suite.run(result)
bad = [t.id() for t, _ in result.failures + result.errors]
print(json.dumps({"ran": result.testsRun, "failed": bad}))
"""


def grade(project, task, tests):
    with tempfile.TemporaryDirectory() as tmp:
        q = Path(tmp) / "p"
        shutil.copytree(project, q, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        for name, src in tests.items():
            (q / name).write_text(src, encoding="utf-8")
        mods = [n[:-3] for n in tests if n.endswith("_test.py")]
        try:
            out = subprocess.run([sys.executable, "-B", "-c", RUN, *mods], cwd=q, capture_output=True, text=True,
                                 timeout=300)
            res = json.loads(out.stdout.strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            res = {"ran": 0, "failed": ["timed out"]}
        except (ValueError, IndexError):
            res = {"ran": 0, "failed": ["tests did not run"]}
    ok = res["ran"] > 0 and not res["failed"]
    return {"task": task, "pass": ok, "failed": res["failed"][:20]}


if __name__ == "__main__":
    project, task = Path(sys.argv[1]).resolve(), sys.argv[2]
    tests = TESTS or {p.name: p.read_text(encoding="utf-8") for p in sorted(Path(sys.argv[3]).iterdir())}
    print(json.dumps(grade(project, task, tests), separators=(",", ":")))

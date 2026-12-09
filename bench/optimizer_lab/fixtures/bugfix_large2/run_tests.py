"""Run test_solution.py in a project directory and report like `pytest -v`: one line per test, a FAILURES section
with the traceback of each failure, a short summary, and the counts. Exit 0 only if all pass. Output is deterministic."""
import importlib
import linecache
import os
import sys
import traceback

sys.dont_write_bytecode = True
project = os.path.abspath(sys.argv[1])
sys.path.insert(0, project)
WIDTH = 80


def rule(title="", ch="="):
    if not title:
        return ch * WIDTH
    side = (WIDTH - len(title) - 2) // 2
    return f"{ch * side} {title} {ch * (WIDTH - len(title) - 2 - side)}"


print(rule("test session starts"))
try:
    module = importlib.import_module("test_solution")
except Exception as exc:  # syntax error or import failure in the edited solution
    print("collected 0 items / 1 error")
    print(rule("ERRORS"))
    print(rule("ERROR collecting test_solution.py", "_"))
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename.startswith(project):
            print(f"{frame.filename[len(project):].lstrip('/')}:{frame.lineno}: in {frame.name}")
            print(f">   {(frame.line or '').strip()}")
    print(f"E   {type(exc).__name__}: {exc}")
    print(rule("short test summary info"))
    print(f"ERROR test_solution.py - {type(exc).__name__}: {exc}")
    print(rule("1 error"))
    sys.exit(1)
names = sorted(n for n in dir(module) if n.startswith("test_"))
print(f"collected {len(names)} items")
print()
failures = []
for k, name in enumerate(names, 1):
    try:
        getattr(module, name)()
        status = "PASSED"
    except Exception as exc:
        failures.append((name, exc))
        status = "FAILED"
    left = f"test_solution.py::{name} {status}"
    right = f"[{100 * k // len(names):3d}%]"
    print(left + " " * max(1, WIDTH - len(left) - len(right)) + right)
if failures:
    print()
    print(rule("FAILURES"))
for name, exc in failures:
    print(rule(name, "_"))
    for frame in traceback.extract_tb(exc.__traceback__):
        if not frame.filename.startswith(project):
            continue
        short = frame.filename[len(project):].lstrip("/")
        print(f"{short}:{frame.lineno}: in {frame.name}")
        print(f">   {(frame.line or linecache.getline(frame.filename, frame.lineno)).strip()}")
    print(f"E   {type(exc).__name__}: {exc}")
    print()
if failures:
    print(rule("short test summary info"))
    for name, exc in failures:
        print(f"FAILED test_solution.py::{name} - {type(exc).__name__}: {exc}")
counts = ", ".join(x for x in (f"{len(failures)} failed" if failures else "", f"{len(names) - len(failures)} passed") if x)
print(rule(counts))
sys.exit(1 if failures else 0)

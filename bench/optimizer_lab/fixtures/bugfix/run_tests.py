"""Run test_solution.py in a project directory: prints one line per failure and a summary; exit 0 only if all pass."""
import importlib
import sys
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
try:
    module = importlib.import_module("test_solution")
except Exception as exc:  # syntax error or import failure in the edited solution
    print(f"ERROR importing tests: {type(exc).__name__}: {exc}")
    sys.exit(1)
names = sorted(n for n in dir(module) if n.startswith("test_"))
failed = 0
for name in names:
    try:
        getattr(module, name)()
    except AssertionError as exc:
        failed += 1
        print(f"FAILED {name}: {exc}")
    except Exception as exc:
        failed += 1
        line = traceback.extract_tb(exc.__traceback__)[-1]
        print(f"FAILED {name}: {type(exc).__name__}: {exc} (line {line.lineno})")
print(f"{len(names) - failed} passed, {failed} failed")
sys.exit(1 if failed else 0)

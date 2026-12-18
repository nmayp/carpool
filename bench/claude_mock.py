"""A scripted stand-in for the Messages API so the paired benchmark can run end to end without spending.

    python3 bench/claude_mock.py --port PORT --out DIR

Every task gets the same two steps: one search through Bash, whose numbered matches Carpool's hook can group, then
a short final answer. Nothing is forwarded and no project code is run by the script. Results exercise the plumbing
(both arms, logs, checks, aggregation, scoring); they say nothing about savings or quality.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "optimizer_lab"))
import capture_proxy  # noqa: E402

STEP = ("Bash", {"command": 'grep -rn "def " --include=*.py .', "description": "Find function definitions"})
capture_proxy.SCRIPT.clear()
capture_proxy.SCRIPT.update({n: [STEP, None] for n in range(1, 10)})

if __name__ == "__main__":
    sys.argv = [sys.argv[0], "--mock", *sys.argv[1:]]
    capture_proxy.main()

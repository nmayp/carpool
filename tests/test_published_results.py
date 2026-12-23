"""The plugin's published paired tests recompute from their saved chats: hashes, token checks and every figure."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("folder", ["claude-code-full", "claude-code-universal"])
def test_every_published_figure_recomputes_from_the_saved_chats(folder):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "results" / folder / "analyze.py")],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "every published figure reproduced" in r.stdout


@pytest.mark.parametrize("script", ["keep-warm/analyze.py", "plan-meter/fit.py", "band-range/analyze.py"])
def test_the_other_published_checks_pass(script):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "results" / script)], capture_output=True, text=True,
                       timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "every published figure reproduced" in r.stdout

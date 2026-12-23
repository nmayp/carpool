"""The plugin's published paired tests recompute from their saved chats: hashes, token checks and every figure."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("folder", ["claude-code-full", "claude-code-concept", "claude-code-fresh", "claude-code-universal"])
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


def test_the_page_checker_counts_every_number_outside_code_names_and_dates(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "results"))
    from pagecheck import Page
    page = tmp_path / "README.md"
    page.write_text("Run `fit.py --steps 5` on 2026-12-23 at commit `5adbf7d` and 9fae28c. Step 2 of chat 36 exits 1.\n"
                    "It read 54,457 tokens in 30 requests, 9 of 10 passed, 46.9% saved, $1.02 spent, 1.85 weight,\n"
                    "a 5-minute write, pairs 7-14, 600k tokens and 12.\n"
                    "1. A numbered item, on Claude Code 2.1.352.\n")
    p = Page(page)
    assert [x.split(": ", 1)[1] for x in p.uncovered()] == ["54,457", "30", "9 of 10", "46.9%", "$1.02", "1.85",
                                                            "7-14", "600k", "12"]
    p.want("54,457 tokens")
    p.given("in 30 requests")
    p.unchecked("9 of 10 passed", "no data")
    p.given("pairs 7-14, 600k tokens and 12.")
    assert [x.split(": ", 1)[1] for x in p.uncovered()] == ["46.9%", "$1.02", "1.85"]
    p.want("not on the page")
    assert any("not on the page" in b for b in p.report())

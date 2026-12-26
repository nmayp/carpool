"""Every number on the public cost page has to match the saved results it links to."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "bench" / "optimizer_lab" / "results" / "public-own-arm.json"
PAGE = ROOT / "docs" / "guides" / "claude-code-subagent-cost.md"
TOKENS = ("input", "cache_write", "cache_read", "output")


def test_the_cost_page_matches_the_saved_results():
    sessions = json.loads(RESULTS.read_text(encoding="utf-8"))["full_run"]["sessions"]
    page = PAGE.read_text(encoding="utf-8")
    cost, tokens, calls, solved = {}, {}, {}, {}
    for arm in ("own", "on2", "off"):
        runs = [s for s in sessions if s["arm"] == arm]
        assert len(runs) == 8
        cost[arm] = sum(s["cost_usd"] for s in runs) / 8
        tokens[arm] = sum(s["usage"][k] for s in runs for k in TOKENS) / 8
        calls[arm] = sum(s["usage"]["calls"] for s in runs) / 8
        solved[arm] = sum(sum(s["resolved"].values()) for s in runs)
    own, shared, each = "own", "on2", "off"
    row = "| {} | {} | {} | {} |".format
    assert row("Cost per session, at list price", *(f"${cost[a]:.2f}" for a in (own, shared, each))) in page
    assert row("Compared with doing them itself", *(f"{cost[a] / cost[own]:.1f}×" for a in (own, shared, each))) in page
    assert row("Tokens per session, cache reads included", *(f"{round(tokens[a], -3):,.0f}" for a in (own, shared, each))) in page
    assert row("Requests to the model", *(f"{calls[a]:.0f}" for a in (own, shared, each))) in page
    assert row("Fixes solved", *(f"{solved[a]} of 48" for a in (own, shared, each))) in page
    assert f"**{100 * (1 - (cost[shared] / solved[shared]) / (cost[each] / solved[each])):.1f}%" in page
    extra = (cost[each] - cost[own]) / 6, (tokens[each] - tokens[own]) / 6
    assert f"about ${extra[0]:.2f} and {round(extra[1], -3):,.0f} tokens each" in page

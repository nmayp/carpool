"""Every number on the measurement pages has to match the saved results they link to."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GUIDES = ROOT / "docs" / "guides"
SAVED = ROOT / "results" / "savings"


def page(name):
    return " ".join((GUIDES / f"{name}.md").read_text(encoding="utf-8").split())


def saved(name):
    return json.loads((SAVED / f"{name}.json").read_text(encoding="utf-8"))


def test_unused_tools_matches_the_trial():
    r, text = saved("r62-startup-trim"), page("claude-code-unused-mcp-servers-and-tools")
    kit, block = r["kit_vs_normal"], r["startup_block_median_tokens"]
    low, high = (round(100 * x) for x in kit["interval_90"])
    assert f"**{100 * kit['saving_per_resolved_issue']:.0f}% of the cost in short, one-task chats** (90% range {low}% to {high}%)" in text
    assert f"| {block['N']:,.0f} tokens | {block['K']:,.0f} tokens |" in text
    assert f"| {kit['resolved_of_24']['N']} of 24 | {kit['resolved_of_24']['K']} of 24 |" in text
    assert f"| ${r['cost_usd_by_arm']['N']:.2f} | ${r['cost_usd_by_arm']['K']:.2f} |" in text
    assert round(100 * r["projection_long_human_chats"]["startup_part"]) == 2 and "about 2%" in text
    assert f"We ran {r['sessions']} Claude Code sessions" in text


@pytest.mark.parametrize("name, chats, tasks", [("r78-opus-main-chats", 4, 6), ("r80-opus-main-chats-v4", 3, 4)])
def test_one_chat_or_many_matches_the_two_tests(name, chats, tasks):
    r, text = saved(name), page("claude-code-one-session-or-fresh-sessions")
    truth = [100 * s["truth_usd"] for s in r["per_session"].values()]
    fixed = r["quality"]["grouped_fixed"], r["quality"]["grouped_tasks"]
    assert len(truth) == chats and fixed == (chats * tasks, chats * tasks)
    assert r["quality"]["solo_fixed"] == r["quality"]["solo_runs"]
    row = f"| {chats} | {tasks} | **{sum(truth) / chats:.0f}% less** ({min(truth):.0f}% to {max(truth):.0f}%) | {fixed[0]} of {fixed[1]} |"
    assert row in text


def test_the_usage_limit_page_repeats_the_same_numbers():
    text, trial = page("claude-code-usage-limit"), saved("r62-startup-trim")
    kit, low = trial["kit_vs_normal"], trial["low_effort"]
    a, b = (round(100 * x) for x in kit["interval_90"])
    assert f"**{100 * kit['saving_per_resolved_issue']:.0f}% less** (90% range {a}% to {b}%)" in text
    assert f"{100 * low['E_vs_K']['saving']:.0f}% less again, but it solved the fewest: {low['resolved_of_24']['E']} of 24" in text
    assert f"replies got {100 * trial['reply_line']['visible_text_change_per_session']:.0f}% longer" in text
    runs = json.loads((ROOT / "bench/optimizer_lab/results/public-own-arm.json").read_text(encoding="utf-8"))["full_run"]["sessions"]
    cost = {arm: sum(s["cost_usd"] for s in runs if s["arm"] == arm) for arm in ("own", "on2", "off")}
    assert f"**{cost['off'] / cost['own']:.1f}×**" in text
    assert f"**{100 * (1 - cost['on2'] / cost['off']):.0f}% less** than one subagent each" in text


@pytest.mark.parametrize("name", ["claude-code-usage-limit", "claude-code-unused-mcp-servers-and-tools", "claude-code-one-session-or-fresh-sessions", "claude-code-subagent-cost"])
def test_the_commands_on_the_pages_exist(name):
    from carpool import cli

    text = page(name)
    for command in ("plan", "startup"):
        if f"carpool {command}" in text:
            with pytest.raises(SystemExit) as stop:
                cli.main([command, "--help"])
            assert stop.value.code == 0
    assert "plugin" in text and "Carpool" in text  # the maker is named

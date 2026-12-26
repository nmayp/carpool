"""Replay the published R80 comparison from aggregate results. No prompts, API calls or credentials."""
import json
from pathlib import Path
from statistics import mean

SOURCE = Path(__file__).resolve().parents[1] / "results/savings/r80-opus-main-chats-v4.json"


def panels():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    quality = data["quality"]
    yield "The task", [
        "Claude Code  /  Opus 5.5  /  5-minute cache",
        "Three chats. Four toy bug fixes in each.",
        "The first fix changes between chats.",
        "Each fix also ran once in its own fresh chat.",
    ]
    yield "Did the fixes work?", [
        f"Grouped fixes        {quality['grouped_fixed']:>2} / {quality['grouped_tasks']:>2} passed",
        f"Fresh-chat fixes     {quality['solo_fixed']:>2} / {quality['solo_runs']:>2} passed",
        f"Whole study          USD {data['guard']['total_usd']:.4f}",
        "One small package. Broader quality is untested.",
    ]
    sessions = data["per_session"]
    rows = ["Chat     Estimated 90% range     Observed"]
    for key, run in sessions.items():
        low, high = run["dollars"]
        rows.append(f"{key}       {low:5.1%} to {high:5.1%}          {run['truth_usd']:5.1%}")
    yield "API savings on tasks 2–4 vs fresh chats", rows
    observed = mean(r["truth_usd"] for r in sessions.values())
    yield "What does this tell us?", [
        f"Mean observed grouping savings      {observed:.1%}",
        f"Median range half-width             {data['v4']['dollars_median_hw']} points",
        "Already working in one chat? You get that reuse.",
        "The added value of Junyir's settings is still open.",
    ]


if __name__ == "__main__":
    print("R80 · replay of published aggregate results · no live calls")
    for title, lines in panels():
        print("\n" + title + "\n" + "\n".join(lines))
    print("\nInspect your own session with junyir savings --latest")

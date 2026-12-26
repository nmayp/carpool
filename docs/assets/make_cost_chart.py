"""Draw docs/assets/cost-before-after.svg from the full run's saved chats.

    python3 docs/assets/make_cost_chart.py          # rewrite the picture
    python3 docs/assets/make_cost_chart.py --check  # exit 1 if the picture on disk differs

Standard library only. The two totals are the list-price cost of the 155 projects' first two steps in each arm, summed
from results/claude-code-full/chats.jsonl; the script stops if they are not the figures the full run's page and
results/claude-code-full/analyze.py publish ($67.19, $35.69, 46.9%), so the picture cannot drift from the result.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().with_name("cost-before-after.svg")
PUBLISHED = (67.19, 35.69, 46.9)  # control, with Carpool, saving %: results/claude-code-full/README.md


def totals():
    by = defaultdict(dict)
    for line in open(ROOT / "results" / "claude-code-full" / "chats.jsonl"):
        r = json.loads(line)
        by[r["task"]][r["arm"]] = sum(d["cost"] for d in r["steps"].values())
    pairs = [v for v in by.values() if "control" in v and "all" in v]
    control, withc = sum(p["control"] for p in pairs), sum(p["all"] for p in pairs)
    return len(pairs), control, withc


def svg():
    n, control, withc = totals()
    got = (round(control, 2), round(withc, 2), round(100 * (1 - withc / control), 1))
    if got != PUBLISHED or n != 155:
        sys.exit(f"the saved chats give {n} projects and {got}, not 155 and {PUBLISHED}")
    x0, full = 178, 400  # bars start here; the larger total is this wide
    w_with = round(full * withc / control)
    font = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
    alt = (f"Cost of {n} coding projects at list price: ${control:.2f} without Carpool, ${withc:.2f} with it, "
           f"{got[2]}% lower.")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="720" height="258" viewBox="0 0 720 258" role="img" aria-labelledby="t d" font-family="{font}">
  <title id="t">Cost of {n} coding projects, without and with Carpool</title>
  <desc id="d">{alt} 310 paired chats, Claude Sonnet 5.6, hidden tests; 0 of 154 passes lost.</desc>
  <rect x="0.5" y="0.5" width="719" height="257" rx="8" fill="#ffffff" stroke="#d0d7de"/>
  <text x="24" y="36" font-size="17" font-weight="600" fill="#1f2328">Cost of {n} coding projects, without and with Carpool</text>
  <text x="24" y="58" font-size="12.5" fill="#57606a">Claude Code, Sonnet 5.6, list price, 310 paired chats, graded by hidden tests: 0 of 154 passes lost</text>
  <text x="24" y="106" font-size="14" fill="#1f2328">Without Carpool</text>
  <rect x="{x0}" y="86" width="{full}" height="30" rx="4" fill="#8c959f"/>
  <text x="{x0 + full + 12}" y="107" font-size="15" font-weight="600" fill="#1f2328">${control:.2f}</text>
  <text x="24" y="160" font-size="14" fill="#1f2328">With Carpool</text>
  <rect x="{x0}" y="140" width="{w_with}" height="30" rx="4" fill="#0969da"/>
  <text x="{x0 + w_with + 12}" y="161" font-size="15" font-weight="600" fill="#1f2328">${withc:.2f}</text>
  <text x="{x0 + w_with + 82}" y="161" font-size="15" font-weight="600" fill="#0550ae">{got[2]}% lower</text>
  <text x="24" y="210" font-size="12" fill="#57606a">A setup full of unused connectors: lean setups and very long chats save less (see the table below).</text>
  <text x="24" y="230" font-size="12" fill="#57606a">One model and public exercises. Drawn from results/claude-code-full/chats.jsonl by docs/assets/make_cost_chart.py.</text>
</svg>
"""


if __name__ == "__main__":
    text = svg()
    if "--check" in sys.argv:
        sys.exit(0 if OUT.read_text() == text else "docs/assets/cost-before-after.svg is out of date")
    OUT.write_text(text)
    print("wrote", OUT.relative_to(ROOT))

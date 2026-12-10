"""The public-facing results figure must say what the results file says.

`docs/assets/helper-v2-cost.svg` is a committed file. These tests read its text and rectangles back and compare them
with numbers recomputed from `bench/optimizer_lab/results/public-helper-v2.json`. They never import `make_figures`
(CI has no Latin Modern fonts), so a hand-edited SVG, a stale regeneration or a results file that changed all fail here.
Each check also has a failure control: a planted fault the check must reject.
"""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG = ROOT / "docs/assets/helper-v2-cost.svg"
RESULTS = ROOT / "bench/optimizer_lab/results/public-helper-v2.json"
NS = {"s": "http://www.w3.org/2000/svg"}

# Axis geometry fixed by the generator: bars start at x=296 and $0.16 spans 394 px.
X0, SPAN, VMAX = 296.0, 394.0, 0.16


def expected(results):
    full = results["full_run"]
    usd = full["usd_per_input_token"]
    v2 = full["comparisons"]["on2_vs_off"]["cost"]
    v1 = full["comparisons"]["on_vs_off"]["cost"]
    off, on2, on1 = v2["per_resolved"]["off"] * usd, v2["per_resolved"]["on"] * usd, v1["per_resolved"]["on"] * usd
    return {
        "bars": [("One subagent per issue", off), ("/carpool:helper, one task at a time", on1),
                 ("/carpool:helper, every task at launch", on2)],
        "saving": 1 - on2 / off,
        "lo": v2["saving_lower_90"], "hi": v2["saving_upper_90"],
        "resolved": v2["resolved"]["on"], "attempts": v2["attempts"]["on"],
        "same_resolved": v2["resolved"]["off"] == v2["resolved"]["on"] == v1["resolved"]["on"],
    }


def figure_problems(svg_text, results):
    """Every way the figure can disagree with the results. An empty list means it agrees."""
    exp, problems = expected(results), []
    root = ET.fromstring(svg_text)
    texts = ["".join(t.itertext()) for t in root.iterfind(".//s:text", NS)]
    rects = [(float(r.get("x")), float(r.get("width"))) for r in root.iterfind(".//s:rect", NS)
             if r.get("height") == "22"]
    if not exp["same_resolved"]:
        problems.append("the three arms did not resolve the same number of issues, so the caption is not true")
    if len(rects) != 3:
        problems.append(f"expected 3 bars, found {len(rects)}")
    for (label, usd), (x, width) in zip(exp["bars"], rects):
        if label not in texts:
            problems.append(f"missing row label {label!r}")
        if f"${usd:.4f}" not in texts:
            problems.append(f"missing bar value ${usd:.4f} for {label!r}")
        if abs(x - X0) > 1e-6 or abs(width - usd / VMAX * SPAN) > 0.06:
            problems.append(f"bar for {label!r} is {width} px wide, expected {usd / VMAX * SPAN:.1f}")
    pct = lambda x: f"{x * 100:.1f}%"
    headline = (f"{pct(exp['saving'])} lower than one subagent per issue "
                f"(10th–90th percentile {pct(exp['lo'])} to {pct(exp['hi'])}),")
    if headline not in texts:
        problems.append(f"headline line does not read {headline!r}")
    tail = f"with the same {exp['resolved']} of {exp['attempts']} issues resolved in every arm."
    if tail not in texts:
        problems.append(f"resolved line does not read {tail!r}")
    if not any("Claude Code 2.1.341" in t for t in texts):
        problems.append("the Claude Code version is not on the figure")
    return problems


def load():
    return SVG.read_text(encoding="utf-8"), json.loads(RESULTS.read_text(encoding="utf-8"))


def test_figure_matches_results_file():
    svg, results = load()
    assert figure_problems(svg, results) == []


def test_figure_numbers_are_the_documented_ones():
    # Guards the guard: the recomputed values are the ones the README, diary and changelog quote.
    exp = expected(load()[1])
    assert [f"${v:.4f}" for _, v in exp["bars"]] == ["$0.1443", "$0.1267", "$0.0654"]
    assert f"{exp['saving'] * 100:.1f}" == "54.7"
    assert (f"{exp['lo'] * 100:.1f}", f"{exp['hi'] * 100:.1f}") == ("51.8", "57.6")


def test_failure_control_changed_bar_value():
    svg, results = load()
    assert "$0.0654" in svg
    assert any("$0.0654" in p for p in figure_problems(svg.replace("$0.0654", "$0.0754"), results))


def test_failure_control_changed_bar_length():
    svg, results = load()
    wrong = re.sub(r'(<rect x="296" y="206" width=")[0-9.]+', r"\g<1>200.0", svg)
    assert wrong != svg
    assert any("wide" in p for p in figure_problems(wrong, results))


def test_failure_control_changed_headline():
    svg, results = load()
    wrong = svg.replace("54.7% lower", "64.7% lower")
    assert wrong != svg
    assert any("headline" in p for p in figure_problems(wrong, results))


def test_failure_control_results_file_changed():
    svg, results = load()
    results["full_run"]["comparisons"]["on2_vs_off"]["cost"]["per_resolved"]["on"] *= 1.5
    assert figure_problems(svg, results)


def test_failure_control_arms_resolve_different_counts():
    svg, results = load()
    results["full_run"]["comparisons"]["on2_vs_off"]["cost"]["resolved"]["on"] = 43
    assert any("same number" in p for p in figure_problems(svg, results))

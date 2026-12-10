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


# ---- README first screen -------------------------------------------------------------------------------------------

README = ROOT / "README.md"
PLUGIN_RESULTS = ROOT / "bench/optimizer_lab/results/public-plugin-test.json"
INSTALL = ["claude plugin marketplace add nmayp/carpool", "claude plugin install carpool@carpool"]


def readme_problems(readme, helper, plugin):
    """The first screen (everything before '## start here') against the results files it quotes."""
    exp, problems = expected(helper), []
    top = readme.split("## start here")[0]
    claims = [
        f"{exp['saving'] * 100:.1f}% lower cost per resolved issue on 12 public SWE-bench Verified issues",
        f"{exp['bars'][0][1]:.4f}", f"{exp['bars'][1][1]:.4f}", f"{exp['bars'][2][1]:.4f}",
        f"{exp['resolved']} of {exp['attempts']}",
        f"{plugin['full_run']['compare']['saving'] * 100:.1f}% lower, within noise",
    ]
    for claim in claims:
        if claim not in top:
            problems.append(f"first screen does not contain {claim!r}")
    if "docs/assets/helper-v2-cost.svg" not in top:
        problems.append("first screen does not show the figure")
    if "Claude Code 2.1.341" not in top:
        problems.append("first screen does not pin the Claude Code version")
    if "not measured" in top.lower() or "guarantee" in top.lower():
        problems.append("first screen carries a hedge the results do not need; reword or remove")
    # Both install commands appear, in this order, before the CLI install.
    body = readme.split("## start here")[1].split("## results")[0]
    positions = [body.find(c) for c in INSTALL + ["uv tool install"]]
    if -1 in positions or positions != sorted(positions):
        problems.append("plugin install commands must come first and in order, before the CLI install")
    return problems


def readme_inputs():
    return (README.read_text(encoding="utf-8"), json.loads(RESULTS.read_text(encoding="utf-8")),
            json.loads(PLUGIN_RESULTS.read_text(encoding="utf-8")))


def test_readme_first_screen_matches_results_files():
    assert readme_problems(*readme_inputs()) == []


def test_readme_install_commands_match_the_connections_guide():
    guide = (ROOT / "docs/guides/connections.md").read_text(encoding="utf-8")
    for command in INSTALL:
        assert command in guide


def test_readme_links_to_files_that_exist():
    readme = README.read_text(encoding="utf-8")
    top = readme.split("## results")[0]
    for target in re.findall(r'\]\((docs/[^)#\s]+)', top) + re.findall(r'src="(docs/[^"]+)"', top):
        assert (ROOT / target).exists(), target


def test_failure_control_readme_headline_changed():
    readme, helper, plugin = readme_inputs()
    wrong = readme.replace("**54.7% lower cost per resolved issue", "**64.7% lower cost per resolved issue", 1)
    assert wrong != readme
    assert any("54.7%" in p for p in readme_problems(wrong, helper, plugin))


def test_failure_control_readme_plugin_alone_caveat_dropped():
    readme, helper, plugin = readme_inputs()
    wrong = readme.replace("0.3% lower, within noise", "no cost")
    assert wrong != readme
    assert any("within noise" in p for p in readme_problems(wrong, helper, plugin))


def test_failure_control_readme_install_order_changed():
    readme, helper, plugin = readme_inputs()
    wrong = readme.replace("claude plugin install carpool@carpool\n", "", 1)
    assert wrong != readme
    assert any("install commands" in p for p in readme_problems(wrong, helper, plugin))


# ---- reproduction guide and replication form -----------------------------------------------------------------------

GUIDE = ROOT / "docs/guides/reproduce-public-test.md"
FORM = ROOT / ".github/ISSUE_TEMPLATE/public-test-replication.yml"


def run_cost(results, arm):
    full = results["full_run"]
    return sum(r["cost"] for r in full["sessions"] if r["arm"] == arm) * full["usd_per_input_token"]


def guide_problems(guide, helper, sources):
    """The guide's published numbers against the results file, and its commands against the driver source."""
    exp, problems = expected(helper), []
    off, on2 = run_cost(helper, "off"), run_cost(helper, "on2")
    claims = [f"${off:.2f} and ${on2:.2f}", f"${off + on2:.2f} in all", f"{exp['saving'] * 100:.1f}% lower",
              f"{exp['lo'] * 100:.1f}% to {exp['hi'] * 100:.1f}%", f"{exp['resolved']} of {exp['attempts']}",
              f"${exp['bars'][0][1]:.4f}", f"${exp['bars'][2][1]:.4f}", "Claude Code 2.1.341", "claude-opus-5-5"]
    for claim in claims:
        if claim not in guide:
            problems.append(f"guide does not contain {claim!r}")
    blocks = re.findall(r"```bash\n(.*?)```", guide, re.S)
    for command in re.findall(r"python -m (bench\.optimizer_lab\.\w+)([^\n]*(?:\\\n[^\n]*)*)", "\n".join(blocks)):
        module, args = command
        source = sources.get(module)
        if source is None:
            problems.append(f"guide runs unknown module {module}")
            continue
        for flag in set(re.findall(r"(--[a-z0-9-]+)", args)):
            if f'"{flag}"' not in source:
                problems.append(f"{module} has no option {flag}")
    return problems


def guide_inputs():
    sources = {f"bench.optimizer_lab.{name}": (ROOT / "bench/optimizer_lab" / f"{name}.py").read_text(encoding="utf-8")
               for name in ("swebench_select", "swebench_grade", "swebench_sessions")}
    return GUIDE.read_text(encoding="utf-8"), json.loads(RESULTS.read_text(encoding="utf-8")), sources


def test_guide_numbers_and_commands_match_results_and_driver():
    assert guide_problems(*guide_inputs()) == []


def test_guide_names_the_batches_and_arms_the_driver_accepts():
    guide = GUIDE.read_text(encoding="utf-8")
    driver = (ROOT / "bench/optimizer_lab/swebench_sessions.py").read_text(encoding="utf-8")
    for batch in ("django30b", "django31"):
        assert batch in guide and f'"{batch}"' in driver
    assert "--arms off on" in guide


def test_readme_cost_of_reproduction_matches_the_guide():
    helper = json.loads(RESULTS.read_text(encoding="utf-8"))
    total = run_cost(helper, "off") + run_cost(helper, "on2")
    assert f"Reproduce it for about ${round(total)}" in README.read_text(encoding="utf-8")


def test_replication_form_is_valid_and_points_at_the_guide():
    text = FORM.read_text(encoding="utf-8")
    assert "docs/guides/reproduce-public-test.md" in text
    assert "template=public-test-replication.yml" in GUIDE.read_text(encoding="utf-8")
    for field in ("claude-code", "commit", "resolved", "cost", "saving", "gate"):
        assert f"id: {field}" in text
    assert "required: true" in text and "transcripts" in text


def test_failure_control_guide_number_changed():
    guide, helper, sources = guide_inputs()
    wrong = guide.replace("54.7% lower", "64.7% lower")
    assert wrong != guide
    assert any("54.7% lower" in p for p in guide_problems(wrong, helper, sources))


def test_failure_control_guide_uses_a_flag_the_driver_lacks():
    guide, helper, sources = guide_inputs()
    wrong = guide.replace("--design helper", "--design-helper")
    assert wrong != guide
    assert any("--design-helper" in p for p in guide_problems(wrong, helper, sources))


def test_failure_control_guide_cost_total_changed():
    guide, helper, sources = guide_inputs()
    wrong = guide.replace("in all", "in total")
    assert wrong != guide
    assert any("in all" in p for p in guide_problems(wrong, helper, sources))


# ---- social preview card -------------------------------------------------------------------------------------------

import hashlib
import struct

CARD_SVG = ROOT / "docs/assets/social-preview.svg"
CARD_PNG = ROOT / "docs/assets/social-preview.png"


def png_facts(data):
    """(width, height, text chunks) of a PNG, with the standard library alone."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    texts, at = {}, 8
    while at < len(data):
        (length,) = struct.unpack(">I", data[at:at + 4])
        kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + length]
        if kind == b"tEXt":
            key, _, value = body.partition(b"\0")
            texts[key.decode("latin-1")] = value.decode("latin-1")
        at += 12 + length
    return width, height, texts


def card_problems(svg_bytes, png_bytes, results):
    exp, problems = expected(results), []
    root = ET.fromstring(svg_bytes)
    texts = ["".join(t.itertext()) for t in root.iterfind(".//s:text", NS)]
    if (root.get("width"), root.get("height")) != ("1280", "640"):
        problems.append("the card SVG is not 1280 x 640")
    pct = f"{exp['saving'] * 100:.1f}%"
    for want in (f"{pct} lower cost per resolved issue,", f"−{pct}",
                 f"{exp['resolved']} of {exp['attempts']} resolved in every arm. Claude Code 2.1.341, Claude Opus 5.5."):
        if want not in texts:
            problems.append(f"card does not say {want!r}")
    for _, usd in exp["bars"]:
        if f"${usd:.4f}" not in texts:
            problems.append(f"card does not show ${usd:.4f}")
    heights = [float(r.get("height")) for r in root.iterfind(".//s:rect", NS) if r.get("width") == "130.0"]
    if len(heights) != 3:
        problems.append(f"expected 3 bars, found {len(heights)}")
    else:
        for h, (_, usd) in zip(heights, exp["bars"]):
            if abs(h / heights[0] - usd / exp["bars"][0][1]) > 0.002:
                problems.append(f"bar of ${usd:.4f} is not to scale")
    width, height, chunks = png_facts(png_bytes)
    if (width, height) != (1280, 640):
        problems.append(f"the PNG is {width} x {height}, not 1280 x 640")
    if len(png_bytes) > 1_000_000:
        problems.append("the PNG is over GitHub's 1 MB limit for a social preview")
    if chunks.get("source-sha256") != hashlib.sha256(svg_bytes).hexdigest():
        problems.append("the PNG was not rendered from this SVG (run docs/assets/make_social_preview.py)")
    return problems


def card_inputs():
    return CARD_SVG.read_bytes(), CARD_PNG.read_bytes(), json.loads(RESULTS.read_text(encoding="utf-8"))


def test_social_preview_matches_results_and_its_source():
    assert card_problems(*card_inputs()) == []


def test_failure_control_card_number_changed():
    svg, png, results = card_inputs()
    wrong = svg.replace(b"$0.0654", b"$0.0554")
    assert wrong != svg
    assert any("0.0654" in p for p in card_problems(wrong, png, results))


def test_failure_control_card_png_from_another_svg():
    svg, png, results = card_inputs()
    wrong = svg.replace(b"related coding tasks.", b"related coding tasks!")
    assert wrong != svg
    assert any("not rendered from this SVG" in p for p in card_problems(wrong, png, results))


def test_failure_control_card_bar_not_to_scale():
    svg, png, results = card_inputs()
    wrong = re.sub(rb'(<rect x="1060" y="[0-9.]+" width="130\.0" height=")[0-9.]+', rb"\g<1>250.0", svg)
    assert wrong != svg
    assert any("not to scale" in p for p in card_problems(wrong, png, results))


def test_failure_control_card_png_wrong_size():
    svg, png, results = card_inputs()
    bad = png[:16] + struct.pack(">II", 1200, 630) + png[24:]
    assert any("1280 x 640" in p for p in card_problems(svg, bad, results))

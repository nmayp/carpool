"""The public-facing figure, card, README first screen, guide and form must say what the results file says.

`docs/assets/helper-v2-cost.svg` and `docs/assets/social-preview.svg` are committed files. These tests read their
text and rectangles back and compare them with numbers recomputed from
`bench/optimizer_lab/results/public-own-arm.json`. They never import `make_figures` (CI has no Latin Modern fonts), so
a hand-edited SVG, a stale regeneration or a results file that changed all fail here. Each check also has a failure
control: a planted fault the check must reject.

Every public claim is made against the same reference as the results file: Claude Code doing the issues itself. A
saving against one subagent per issue may only appear next to the comparison with that reference.
"""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG = ROOT / "docs/assets/helper-v2-cost.svg"
RESULTS = ROOT / "bench/optimizer_lab/results/public-own-arm.json"
NS = {"s": "http://www.w3.org/2000/svg"}

# Axis geometry fixed by the generator: bars start at x=296 and $0.16 spans 394 px.
X0, SPAN, VMAX = 296.0, 394.0, 0.16

ROWS = ["Claude Code on its own, no helpers", "/carpool:helper, every task at launch",
        "/carpool:helper, one task at a time", "One subagent per issue"]


def pct(x):
    return f"{abs(x) * 100:.1f}%"


def expected(results):
    full = results["full_run"]
    usd = full["usd_per_input_token"]
    cmp = full["comparisons"]
    v2_own, v1_own, off_own = (cmp[k]["cost"] for k in ("on2_vs_own", "on_vs_own", "off_vs_own"))
    v2_off = cmp["on2_vs_off"]["cost"]
    own = v2_own["per_resolved"]["off"] * usd
    costs = [own, v2_own["per_resolved"]["on"] * usd, v1_own["per_resolved"]["on"] * usd,
             off_own["per_resolved"]["on"] * usd]
    multiples = [c / own for c in costs]
    arms = [v2_own["resolved"]["off"], v2_own["resolved"]["on"], v1_own["resolved"]["on"], off_own["resolved"]["on"]]
    return {
        "bars": list(zip(ROWS, costs, multiples)),
        "resolved": arms[0], "attempts": v2_own["attempts"]["off"],
        "same_resolved": len(set(arms)) == 1,
        "vs_off": v2_off["saving"], "vs_off_lo": v2_off["saving_lower_90"], "vs_off_hi": v2_off["saving_upper_90"],
        # saving is negative against `own`: the helper costs more.
        "more_than_own": -v2_own["saving"], "more_lo": -v2_own["saving_upper_90"], "more_hi": -v2_own["saving_lower_90"],
        "sessions": v2_own["sessions"]["off"],
        # own, off and on2 (the published `on`), in the order of the guide's table
        "arms": [arms[0], arms[3], arms[1]],
    }


def figure_problems(svg_text, results):
    """Every way the figure can disagree with the results. An empty list means it agrees."""
    exp, problems = expected(results), []
    root = ET.fromstring(svg_text)
    texts = ["".join(t.itertext()) for t in root.iterfind(".//s:text", NS)]
    rects = [(float(r.get("x")), float(r.get("width"))) for r in root.iterfind(".//s:rect", NS)
             if r.get("height") == "22"]
    if not exp["same_resolved"]:
        problems.append("the four arms did not resolve the same number of issues, so the caption is not true")
    if len(rects) != 4:
        problems.append(f"expected 4 bars, found {len(rects)}")
    for (label, usd, mult), (x, width) in zip(exp["bars"], rects):
        if label not in texts:
            problems.append(f"missing row label {label!r}")
        if f"${usd:.4f} · {mult:.1f}×" not in texts:
            problems.append(f"missing bar value ${usd:.4f} · {mult:.1f}× for {label!r}")
        if abs(x - X0) > 1e-6 or abs(width - usd / VMAX * SPAN) > 0.06:
            problems.append(f"bar for {label!r} is {width} px wide, expected {usd / VMAX * SPAN:.1f}")
    own, v2, _, off = exp["bars"]
    lines = [f"Doing the issues itself was cheapest, ${own[1]:.4f} per resolved issue.",
             f"One subagent per issue cost {off[2]:.1f} times as much; one helper given every task, {v2[2]:.1f} times.",
             f"The same {exp['resolved']} of {exp['attempts']} issues were resolved in every arm."]
    for line in lines:
        if line not in texts:
            problems.append(f"summary line does not read {line!r}")
    if not any("against Claude Code on its own" in t for t in texts):
        problems.append("the figure does not say what the multiples are against")
    if not any("Claude Code 2.1.341" in t for t in texts):
        problems.append("the Claude Code version is not on the figure")
    if any("lower than one subagent" in t for t in texts):
        problems.append("the figure states a saving against one subagent per issue without the reference arm")
    return problems


def load():
    return SVG.read_text(encoding="utf-8"), json.loads(RESULTS.read_text(encoding="utf-8"))


def test_figure_matches_results_file():
    svg, results = load()
    assert figure_problems(svg, results) == []


def test_figure_numbers_are_the_documented_ones():
    # Guards the guard: the recomputed values are the ones the README, diary and changelog quote.
    exp = expected(load()[1])
    assert [f"${c:.4f}" for _, c, _ in exp["bars"]] == ["$0.0435", "$0.0654", "$0.1267", "$0.1443"]
    assert [f"{m:.1f}" for _, _, m in exp["bars"]] == ["1.0", "1.5", "2.9", "3.3"]
    assert pct(exp["vs_off"]) == "54.7%" and (pct(exp["vs_off_lo"]), pct(exp["vs_off_hi"])) == ("51.8%", "57.6%")
    assert pct(exp["more_than_own"]) == "50.2%" and (pct(exp["more_lo"]), pct(exp["more_hi"])) == ("41.8%", "59.2%")
    assert (exp["resolved"], exp["attempts"], exp["sessions"]) == (44, 48, 8)


def test_failure_control_changed_bar_value():
    svg, results = load()
    assert "$0.0654" in svg
    assert any("$0.0654" in p for p in figure_problems(svg.replace("$0.0654", "$0.0754"), results))


def test_failure_control_changed_multiple():
    svg, results = load()
    wrong = svg.replace("· 3.3×", "· 2.3×")
    assert wrong != svg
    assert any("3.3×" in p for p in figure_problems(wrong, results))


def test_failure_control_changed_bar_length():
    svg, results = load()
    wrong = re.sub(r'(<rect x="296" y="166" width=")[0-9.]+', r"\g<1>300.0", svg)
    assert wrong != svg
    assert any("wide" in p for p in figure_problems(wrong, results))


def test_failure_control_changed_summary_line():
    svg, results = load()
    wrong = svg.replace("Doing the issues itself was cheapest", "Using the plugin was cheapest")
    assert wrong != svg
    assert any("summary line" in p for p in figure_problems(wrong, results))


def test_failure_control_figure_states_the_saving_without_the_reference():
    svg, results = load()
    wrong = svg.replace("One subagent per issue cost 3.3 times", "54.7% lower than one subagent per issue, 3.3 times")
    assert wrong != svg
    assert any("without the reference" in p for p in figure_problems(wrong, results))


def test_failure_control_results_file_changed():
    svg, results = load()
    results["full_run"]["comparisons"]["on2_vs_own"]["cost"]["per_resolved"]["on"] *= 1.5
    assert figure_problems(svg, results)


def test_failure_control_arms_resolve_different_counts():
    svg, results = load()
    results["full_run"]["comparisons"]["on2_vs_own"]["cost"]["resolved"]["on"] = 43
    assert any("same number" in p for p in figure_problems(svg, results))


# ---- README first screen -------------------------------------------------------------------------------------------

README = ROOT / "README.md"
PLUGIN_RESULTS = ROOT / "bench/optimizer_lab/results/public-plugin-test.json"
INSTALL = ["claude plugin marketplace add nmayp/carpool", "claude plugin install carpool@carpool"]


def flat(text):
    return " ".join(text.split())


def readme_problems(readme, own_arm, plugin):
    """The first screen (before '## start here') and the results section against the results files they quote."""
    exp, problems = expected(own_arm), []
    opening = flat(readme.split("## start here")[0])
    for phrase in ("carpool savings --demo", "carpool savings --latest", "carpool code", "one fresh chat per task",
                   "already get that reuse", "synthetic", "local randomized experiment"):
        if phrase not in opening:
            problems.append(f"first screen missing {phrase!r}")
    top = flat(readme.split("### public benchmark checks")[1].split("### live Claude Code subagent tests")[0])
    own, v2, v1, off = exp["bars"]
    claims = [
        f"One subagent per fix cost {off[2]:.1f}× as much as Claude Code doing the fixes itself.",
        f"One helper given every task cost {v2[2]:.1f}×.",
        f"one helper given every task cost {pct(exp['vs_off'])} less than one subagent per issue, "
        f"and still {pct(exp['more_than_own'])} more than not delegating",
        f"{exp['resolved']} of {exp['attempts']}",
        "Doing the issues in the main conversation was the cheapest option",
        "docs/assets/helper-v2-cost.svg",
        "Claude Code 2.1.341",
    ] + [f"${c:.4f}" for _, c, _ in exp["bars"]]
    for claim in claims:
        if claim not in top:
            problems.append(f"benchmark section does not contain {claim!r}")
    # A saving is only ever quoted next to the comparison with Claude Code doing the issues itself.
    if pct(exp["vs_off"]) in top and "not delegating" not in top:
        problems.append("benchmark section quotes the saving against one subagent per issue without the reference arm")
    # The offline CLI works without the plugin.
    body = readme.split("## start here")[1].split("## results")[0]
    positions = [body.find(c) for c in ["uv tool install .", "carpool savings --demo"] + INSTALL]
    if -1 in positions or positions != sorted(positions):
        problems.append("install commands must lead with the standalone CLI demo, then the optional plugin")
    # The results section: the three-arm table, both comparisons, and the plugin-alone caveat.
    results = flat(readme.split("### public benchmark checks")[1].split("### live Claude Code subagent tests")[0])
    rows = [f"| Issues resolved | {exp['resolved']}/{exp['attempts']} | {exp['resolved']}/{exp['attempts']} | "
            f"{exp['resolved']}/{exp['attempts']} |",
            f"| Cost per resolved issue, at list price | ${own[1]:.4f} | ${off[1]:.4f} | ${v2[1]:.4f} |",
            f"| Against on its own | 1.0× | {off[2]:.1f}× | {v2[2]:.1f}× |",
            f"**{pct(exp['vs_off'])} lower** with `/carpool:helper` (10th–90th percentile: "
            f"{pct(exp['vs_off_lo'])} to {pct(exp['vs_off_hi'])})",
            f"**{pct(exp['more_than_own'])} higher** ({pct(exp['more_lo'])} to {pct(exp['more_hi'])})",
            f"Cost was {pct(plugin['full_run']['compare']['saving'])} lower with the plugin",
            "its sessions ran about 1.5 hours after the others"]
    for row in rows:
        if row not in results:
            problems.append(f"results section does not contain {row!r}")
    return problems


def readme_inputs():
    return (README.read_text(encoding="utf-8"), json.loads(RESULTS.read_text(encoding="utf-8")),
            json.loads(PLUGIN_RESULTS.read_text(encoding="utf-8")))


def test_readme_matches_results_files():
    assert readme_problems(*readme_inputs()) == []


def test_readme_helper_counts_are_the_ones_the_sessions_show():
    # The table says 0, 6 and 1 helpers per session; read them from the sessions themselves.
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    per_arm = {}
    for r in results["full_run"]["sessions"]:
        per_arm.setdefault(r["arm"], set()).add(r["helpers"])
    assert (per_arm["own"], per_arm["off"], per_arm["on2"]) == ({0}, {6}, {1})
    assert "| Helpers launched per session | 0 | 6 | 1 |" in flat(README.read_text(encoding="utf-8"))


def test_readme_install_commands_match_the_connections_guide():
    guide = (ROOT / "docs/guides/connections.md").read_text(encoding="utf-8")
    for command in INSTALL:
        assert command in guide


def test_readme_links_to_files_that_exist():
    readme = README.read_text(encoding="utf-8")
    top = readme.split("## results")[0]
    for target in re.findall(r'\]\((docs/[^)#\s]+)', top) + re.findall(r'src="(docs/[^"]+)"', top):
        assert (ROOT / target).exists(), target
    for target in re.findall(r'\]\((bench/[^)#\s]+)', readme):
        assert (ROOT / target).exists(), target


def test_failure_control_readme_headline_changed():
    readme, own_arm, plugin = readme_inputs()
    old = "cost 3.3× as much as Claude Code doing the fixes itself"
    wrong = readme.replace(old, old.replace("3.3", "2.3"), 1)
    assert wrong != readme
    assert any("3.3×" in p for p in readme_problems(wrong, own_arm, plugin))


def test_failure_control_readme_reference_comparison_dropped():
    readme, own_arm, plugin = readme_inputs()
    wrong = readme.replace("and still 50.2% more than not delegating", "and so saves money", 1)
    assert wrong != readme
    assert any("more than not delegating" in p for p in readme_problems(wrong, own_arm, plugin))


def test_failure_control_readme_plugin_alone_caveat_dropped():
    readme, own_arm, plugin = readme_inputs()
    wrong = readme.replace("Cost was 0.3% lower with the plugin", "The plugin saved money", 1)
    assert wrong != readme
    assert any("lower with the plugin" in p for p in readme_problems(wrong, own_arm, plugin))


def test_failure_control_readme_install_order_changed():
    readme, own_arm, plugin = readme_inputs()
    wrong = readme.replace("claude plugin install carpool@carpool\n", "", 1)
    assert wrong != readme
    assert any("install commands" in p for p in readme_problems(wrong, own_arm, plugin))


# ---- reproduction guide and replication form -----------------------------------------------------------------------

GUIDE = ROOT / "docs/guides/reproduce-public-test.md"
# the per-session budget the guide passes (`--budget`), the one the published run used
BUDGET = 8
FORM = ROOT / ".github/ISSUE_TEMPLATE/public-test-replication.yml"


def run_cost(results, arm):
    full = results["full_run"]
    return sum(r["cost"] for r in full["sessions"] if r["arm"] == arm) * full["usd_per_input_token"]


def guide_problems(guide_text, own_arm, sources):
    """The guide's published numbers against the results file, and its commands against the driver source."""
    exp, problems = expected(own_arm), []
    first_test = json.loads((ROOT / "bench/optimizer_lab/results/public-plugin-test.json").read_text(encoding="utf-8"))
    own_cost, off_cost, v2_cost = (run_cost(own_arm, a) for a in ("own", "off", "on2"))
    guide = flat(guide_text)
    bars = exp["bars"]
    claims = [
        f"${own_cost:.2f}, ${off_cost:.2f} and ${v2_cost:.2f}",
        f"${own_cost + off_cost + v2_cost:.2f} in all for {3 * exp['sessions']} sessions",
        f"cost {pct(exp['vs_off'])} less than one subagent per issue and {pct(exp['more_than_own'])} more than "
        f"Claude Code on its own",
        f"every arm resolved {exp['resolved']} of {exp['attempts']}",
        f"| `on` against `off`, saving | {pct(exp['vs_off'])} ({pct(exp['vs_off_lo'])} to {pct(exp['vs_off_hi'])}) |",
        f"| `on` against `own`, saving | −{pct(exp['more_than_own'])} (−{pct(exp['more_hi'])} to −{pct(exp['more_lo'])}) |",
        f"| Cost per resolved issue, `own` | ${bars[0][1]:.4f} |",
        f"| Cost per resolved issue, `off` | ${bars[3][1]:.4f} |",
        f"| Cost per resolved issue, `on` | ${bars[1][1]:.4f} |",
        f"{bars[3][2]:.1f} times", f"{bars[1][2]:.1f} times",
        "Claude Code 2.1.341", "claude-opus-5-5", "public-own-arm.json",
        f"cost per resolved issue was ${bars[0][1]:.4f}, ${bars[3][1]:.4f} ({bars[3][2]:.1f} times) and ${bars[1][1]:.4f}",
        f"| Issues resolved, `own` / `off` / `on` | " + ", ".join(f"{n}/{exp['attempts']}" for n in exp["arms"][:2])
        + f" and {exp['arms'][2]}/{exp['attempts']} |",
        f"So {3 * exp['sessions']} sessions could pass ${3 * exp['sessions'] * BUDGET} in the worst case",
        f"`--budget {BUDGET}` is passed to Claude Code as `--max-budget-usd {BUDGET}`",
        f"an earlier helper that saved {pct(own_arm['full_run']['compare']['saving'])} against `off` and failed the gate",
        f"whose plugin saved {pct(first_test['full_run']['compare']['saving'])} and failed them",
        "public-helper-v2.json",
    ]
    for claim in claims:
        if claim not in guide:
            problems.append(f"guide does not contain {claim!r}")
    blocks = re.findall(r"```bash\n(.*?)```", guide_text, re.S)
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
    assert "--arms own off on" in guide
    # The driver builds the comparisons the guide tells the reader to read.
    assert '("own", "on")' in driver and '("own", "off")' in driver
    for key in ("comparisons.on_vs_own", "comparisons.off_vs_own"):
        assert key in guide


def test_readme_cost_of_reproduction_matches_the_guide():
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    total = sum(run_cost(results, arm) for arm in ("own", "off", "on2"))
    assert f"Reproduce it for about ${round(total)}" in README.read_text(encoding="utf-8")


def test_replication_form_is_valid_and_points_at_the_guide():
    text = FORM.read_text(encoding="utf-8")
    assert "docs/guides/reproduce-public-test.md" in text
    assert "template=public-test-replication.yml" in GUIDE.read_text(encoding="utf-8")
    for field in ("claude-code", "commit", "resolved", "cost", "saving", "gate"):
        assert f"id: {field}" in text
    assert "required: true" in text and "transcripts" in text
    # The form asks for the reference arm and for both comparisons.
    for want in ("own / off / on", "against off and against own", "All 24 completed"):
        assert want in text


def test_failure_control_guide_number_changed():
    guide, own_arm, sources = guide_inputs()
    wrong = guide.replace("54.7% less", "64.7% less")
    assert wrong != guide
    assert any("54.7% less" in p for p in guide_problems(wrong, own_arm, sources))


def test_failure_control_guide_drops_the_reference_comparison():
    guide, own_arm, sources = guide_inputs()
    wrong = guide.replace("`on` against `own`, saving | −50.2%", "`on` against `own`, saving | 50.2%")
    assert wrong != guide
    assert any("against `own`" in p for p in guide_problems(wrong, own_arm, sources))


def test_failure_control_guide_uses_a_flag_the_driver_lacks():
    guide, own_arm, sources = guide_inputs()
    wrong = guide.replace("--design helper", "--design-helper")
    assert wrong != guide
    assert any("--design-helper" in p for p in guide_problems(wrong, own_arm, sources))


def test_failure_control_guide_cost_total_changed():
    guide, own_arm, sources = guide_inputs()
    wrong = guide.replace("in all", "in total")
    assert wrong != guide
    assert any("in all" in p for p in guide_problems(wrong, own_arm, sources))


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
    own, v2, _, off = exp["bars"]
    for want in ("One subagent per fix", f"cost {off[2]:.1f}× as much", "as Claude Code doing the fixes itself.",
                 f"One helper given every task: {v2[2]:.1f}×.",
                 f"{exp['resolved']} of {exp['attempts']} resolved in every arm. Claude Code 2.1.341, Claude Opus 5.5."):
        if want not in texts:
            problems.append(f"card does not say {want!r}")
    for _, usd, mult in exp["bars"]:
        for shown in (f"${usd:.4f}", f"{mult:.1f}×"):
            if shown not in texts:
                problems.append(f"card does not show {shown}")
    heights = [float(r.get("height")) for r in root.iterfind(".//s:rect", NS) if r.get("width") == "100.0"]
    if len(heights) != 4:
        problems.append(f"expected 4 bars, found {len(heights)}")
    else:
        for h, (_, usd, _) in zip(heights, exp["bars"]):
            if abs(h / heights[-1] - usd / off[1]) > 0.002:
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


def test_failure_control_card_drops_the_reference():
    svg, png, results = card_inputs()
    wrong = svg.replace(b"as Claude Code doing the fixes itself.", b"as before.")
    assert wrong != svg
    assert any("doing the fixes itself" in p for p in card_problems(wrong, png, results))


def test_failure_control_card_png_from_another_svg():
    svg, png, results = card_inputs()
    wrong = svg.replace(b"One helper given every task", b"One helper given each task")
    assert wrong != svg
    assert any("not rendered from this SVG" in p for p in card_problems(wrong, png, results))


def test_failure_control_card_bar_not_to_scale():
    svg, png, results = card_inputs()
    wrong = re.sub(rb'(<rect x="864" y="[0-9.]+" width="100\.0" height=")[0-9.]+', rb"\g<1>250.0", svg)
    assert wrong != svg
    assert any("not to scale" in p for p in card_problems(wrong, png, results))


def test_failure_control_card_png_wrong_size():
    svg, png, results = card_inputs()
    bad = png[:16] + struct.pack(">II", 1200, 630) + png[24:]
    assert any("1280 x 640" in p for p in card_problems(svg, bad, results))

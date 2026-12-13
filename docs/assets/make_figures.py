"""Build the README cost figure (SVG) from the public benchmark.

    python docs/assets/make_figures.py

Style: white page, black ink, greys, one accent blue (#1840ff); Latin Modern serif for text and
Latin Modern Mono, uppercase and tracked, for labels (embedded, see fonts.py). Series are told
apart by fill pattern as well as colour: hatched black, solid black, solid blue, and every bar
carries its value.
"""
import json
from pathlib import Path

from fonts import MONO, SERIF, SERIF_BOLD, font_face_css, visible_text

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent

INK, INK2, INK3, RULE, BLUE, PAPER = "#000000", "#444444", "#666666", "#e4e4e4", "#1840ff", "#ffffff"


def svg(w, h, body, title):
    css = font_face_css(visible_text(body) + title)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{title}">\n<title>{title}</title>\n<style>{css}</style>\n'
            f'<defs><pattern id="hatch" width="4" height="4" patternUnits="userSpaceOnUse" '
            f'patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="4" stroke="{INK}" stroke-width="1.1"/>'
            f'</pattern></defs>\n<rect width="{w}" height="{h}" fill="{PAPER}"/>\n{body}</svg>\n')


def mono(x, y, s, size=10.5, fill=INK3, anchor="start", spacing=1.4):
    return (f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="{size}" fill="{fill}" '
            f'letter-spacing="{spacing}" text-anchor="{anchor}">{s.upper()}</text>')


def serif(x, y, s, size=14, fill=INK, anchor="start", bold=False):
    fam = SERIF_BOLD if bold else SERIF
    return f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" fill="{fill}" text-anchor="{anchor}">{s}</text>'


def header(fig, label, title, sub):
    return [mono(32, 34, f"Fig. {fig} · {label}"),
            serif(32, 66, title, size=24, bold=True),
            serif(32, 90, sub, size=14, fill=INK2)]


def footnote(y, text):
    return [f'<line x1="32" y1="{y}" x2="128" y2="{y}" stroke="{INK}" stroke-width="0.8"/>',
            serif(32, y + 18, text, size=12, fill=INK3)]


def bar(x, y, w, h, kind):
    if kind == "hatch":
        return f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" fill="url(#hatch)" stroke="{INK}" stroke-width="0.8"/>'
    fill = {"black": INK, "grey": INK3}.get(kind, BLUE)
    return f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" fill="{fill}"/>'


def helper_data():
    """The four arms of the held-out public check, read from its results file (`bench/optimizer_lab/results/`):
    Claude Code doing the issues itself ("own"), one subagent per issue ("off"), and /carpool:helper with the tasks sent
    one at a time ("v1") and with every task at launch ("v2")."""
    full = json.loads((ROOT / "bench" / "optimizer_lab" / "results" / "public-own-arm.json").read_text())["full_run"]
    usd = full["usd_per_input_token"]
    c = full["comparisons"]
    v2, v1, off = c["on2_vs_own"]["cost"], c["on_vs_own"]["cost"], c["off_vs_own"]["cost"]
    if len({v2["resolved"]["off"], v2["resolved"]["on"], v1["resolved"]["on"], off["resolved"]["on"]}) != 1:
        raise ValueError("the caption says every arm resolved the same number of issues; the results do not")
    own = v2["per_resolved"]["off"] * usd
    arms = {"own": own, "v2": v2["per_resolved"]["on"] * usd, "v1": v1["per_resolved"]["on"] * usd,
            "off": off["per_resolved"]["on"] * usd}
    return {**arms, "x_v2": arms["v2"] / own, "x_v1": arms["v1"] / own, "x_off": arms["off"] / own,
            "resolved": v2["resolved"]["off"], "attempts": v2["attempts"]["off"], "sessions": v2["sessions"]["off"],
            "delegating_saving": c["on2_vs_off"]["cost"]["saving"]}


def fig_helper():
    d = helper_data()
    W, H = 820, 470
    x0, x1, vmax = 296, 690, 0.16
    sx = lambda v: x0 + (x1 - x0) * v / vmax
    b = header(4, "Public check", "Cost per resolved issue",
               "US dollars at list price, every call counted; lower is better.")
    rows = [("Claude Code on its own, no helpers", d["own"], "hatch", "1.0×"),
            ("/carpool:helper, every task at launch", d["v2"], "blue", f"{d['x_v2']:.1f}×"),
            ("/carpool:helper, one task at a time", d["v1"], "grey", f"{d['x_v1']:.1f}×"),
            ("One subagent per issue", d["off"], "black", f"{d['x_off']:.1f}×")]
    top, bottom = 112, 280
    for v in (0, 0.05, 0.10, 0.15):
        x = sx(v)
        b.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" stroke="{RULE}" stroke-width="0.6"/>')
        b.append(mono(f"{x:.1f}", bottom + 16, f"${v:.2f}" if v else "$0", anchor="middle", spacing=0.5))
    b.append(f'<line x1="{x0}" y1="{top}" x2="{x0}" y2="{bottom}" stroke="{INK}" stroke-width="0.8"/>')
    y = top + 14
    for name, v, kind, times in rows:
        w = sx(v) - x0
        b.append(serif(x0 - 14, y + 16, name, size=14, anchor="end"))
        b.append(bar(x0, y, w, 22, kind))
        b.append(mono(f"{x0 + w + 8:.1f}", y + 15, f"${v:.4f} · {times}", fill=INK, spacing=0.4))
        y += 40
    b.append(serif(32, bottom + 52, f"Doing the issues itself was cheapest, ${d['own']:.4f} per resolved issue.", size=15, bold=True))
    b.append(serif(32, bottom + 72, f"One subagent per issue cost {d['x_off']:.1f} times as much; one helper given every task, "
                   f"{d['x_v2']:.1f} times.", size=15, bold=True))
    b.append(serif(32, bottom + 92, f"The same {d['resolved']} of {d['attempts']} issues were resolved in every arm.", size=15,
                   bold=True))
    b += footnote(H - 72, f"12 SWE-bench Verified issues (Django 3.0 and 3.1, rated &lt;15 min fix), {d['sessions']} sessions per arm, "
                          f"six issues per session.")
    b.append(serif(32, H - 34, "Multiples are against Claude Code on its own, with no helpers and no plugin.", size=12, fill=INK3))
    b.append(serif(32, H - 14, "Claude Code 2.1.341, Claude Opus 5.5; graded in venvs, not the official Docker harness.",
                   size=12, fill=INK3))
    return svg(W, H, "\n".join(b) + "\n", "Cost per resolved issue on 12 SWE-bench Verified issues: Claude Code on its own, "
                                          "carpool helper with every task at launch, carpool helper one task at a time, "
                                          "one subagent per issue")


if __name__ == "__main__":
    (OUT / "helper-v2-cost.svg").write_text(fig_helper())

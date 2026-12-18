"""Build the README diagram with python docs/assets/make_architecture.py."""
from pathlib import Path

OUT = Path(__file__).with_name("architecture.svg")
# Keep the original font subsets and the homepage artwork local for offline builds.
DEFS = OUT.with_name("architecture-defs.xml")
SERIF = "LMRoman, 'Latin Modern Roman', 'Computer Modern', Georgia, serif"
SERIF_BOLD = "LMRomanBold, 'Latin Modern Roman', Georgia, serif"
MONO = "LMMono, 'Latin Modern Mono', ui-monospace, monospace"
INK, INK2, INK3, BLUE, PAPER = "#000000", "#444444", "#666666", "#1840ff", "#ffffff"
PANEL, TINT = "#f1f2f3", "#e9eeff"
W, H = 760, 640
CW = 186                # column width
GAP = (W - 64 - 3 * CW) / 2
COLS = (32, 32 + CW + GAP, 32 + 2 * (CW + GAP))  # left edge of each column
TOP, BOTTOM = 150, 446  # top and bottom of the three columns


def mono(x, y, s, size=10.5, fill=INK3, anchor="start", spacing=1.4):
    return (f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="{size}" fill="{fill}" '
            f'letter-spacing="{spacing}" text-anchor="{anchor}">{s.upper()}</text>')


def serif(x, y, s, size=13, fill=INK, anchor="start", bold=False):
    fam = SERIF_BOLD if bold else SERIF
    return f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" fill="{fill}" text-anchor="{anchor}">{s}</text>'


def box(x, y, w, h, title, lines, accent=False, num=None):
    fill = TINT if accent else PANEL
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="13" fill="{fill}"/>']
    tx = x + 12
    if num is not None:
        out.append(mono(x + 12, y + 20, f"{num}", size=10.5, fill=INK3, spacing=0))
        tx = x + 28
    out.append(serif(tx, y + 20, title, size=14, bold=True))
    for i, line in enumerate(lines):
        out.append(serif(tx, y + 38 + 16 * i, line, size=12.5, fill=INK2))
    return out


def arrow(x1, y1, x2, y2, color=INK, label=None, label_y=None, dashed=False):
    dash = ' stroke-dasharray="3 3"' if dashed else ""
    mid = {BLUE: "arrowblue", INK3: "arrowgrey"}.get(color, "arrow")
    out = [f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.2"{dash} '
           f'marker-end="url(#{mid})"/>']
    if label:
        out.append(mono((x1 + x2) / 2, label_y if label_y is not None else y1 - 6, label, size=9, fill=color,
                        anchor="middle", spacing=1.0))
    return out


def stack(x, items, gap=14, accent_first=False, numbered=False):
    """Boxes of the given heights from TOP to BOTTOM; returns the drawing and each box's (top, bottom)."""
    out, spans, y = [], [], TOP
    for i, (h, title, lines) in enumerate(items):
        out += box(x, y, CW, h, title, lines, accent=accent_first and i == 0, num=(i + 1) if numbered else None)
        spans.append((y, y + h))
        y += h + gap
    assert abs(y - gap - BOTTOM) < 0.5, (x, y - gap)
    return out, spans


def figure():
    b = [mono(32, 34, "Fig. A · Architecture"),
         serif(32, 66, "Where carpool sits", size=24, bold=True),
         serif(32, 90, "Built for Claude Code first. The same core serves other agents, apps and gateways.",
               size=14, fill=INK2)]
    for x, label in zip(COLS, ("your agent or app", "the carpool policy", "model backends")):
        b.append(mono(x, 132, label))

    left, lspan = stack(COLS[0], [
        (112, "Claude Code", ["plugin: hooks and skill", "/carpool command", "live status line",
                              "session measure, compare"]),
        (78, "Other coding agents", ["Codex, Cursor, Gemini CLI,", "OpenCode, via MCP or skill"]),
        (78, "Apps and gateways", ["Python and CLI, proxy,", "LiteLLM gateway"]),
    ], accent_first=True)
    b += left
    tag_x, tag_y = COLS[0] + CW - 52, lspan[0][0] + 9
    b.append(f'<rect x="{tag_x}" y="{tag_y}" width="42" height="15" rx="7.5" fill="{BLUE}"/>')
    b.append(mono(tag_x + 21, tag_y + 11, "first", size=9, fill=PAPER, anchor="middle", spacing=1.2))

    mid, mspan = stack(COLS[1], [
        (48, "Exact work as code", ["lookups, sums: no model"]),
        (48, "Group the rest", ["one call, an ID per task"]),
        (48, "Trim the evidence", ["only if a preflight allows"]),
        (48, "Check every answer", ["against the source it cites"]),
        (48, "Retry what failed", ["one at a time, full evidence"]),
    ], gap=14, numbered=True)
    b += mid
    for (t0, b0), (t1, _) in zip(mspan, mspan[1:]):
        b += arrow(COLS[1] + CW / 2, b0 + 1, COLS[1] + CW / 2, t1 - 2)

    right, rspan = stack(COLS[2], [
        (90, "Signed-in CLIs", ["Claude Code, Codex,", "Gemini CLI"]),
        (100, "Provider APIs", ["Anthropic, with batches", "and prompt caching;", "OpenAI-compatible, Gemini"]),
        (78, "Local and offline", ["Ollama, or a mock model", "for the offline demo"]),
    ])
    b += right

    lx, mx, rx = COLS[0] + CW, COLS[1], COLS[2]
    centre = lambda span: (span[0] + span[1]) / 2
    # a bus on each side: every agent or app reaches the policy, and the policy reaches whichever backend is set
    lbus, rbus = lx + 10, rx - 10
    y_tasks, y_back = centre(mspan[0]), centre(mspan[4])
    y_call, y_ans = centre(mspan[1]), centre(mspan[3])
    b.append(f'<line x1="{lbus}" y1="{y_tasks}" x2="{lbus}" y2="{y_back}" stroke="{INK}" stroke-width="1.2"/>')
    for sp in lspan:
        b.append(f'<line x1="{lx}" y1="{centre(sp)}" x2="{lbus}" y2="{centre(sp)}" stroke="{INK}" stroke-width="1.2"/>')
    ry0, ry1 = min(y_call, centre(rspan[0])), max(y_ans, centre(rspan[-1]))
    b.append(f'<line x1="{rbus}" y1="{ry0}" x2="{rbus}" y2="{ry1}" stroke="{INK}" stroke-width="1.2"/>')
    for sp in rspan:
        b.append(f'<line x1="{rbus}" y1="{centre(sp)}" x2="{rx}" y2="{centre(sp)}" stroke="{INK}" stroke-width="1.2"/>')
    b += arrow(lbus, y_tasks, mx - 3, y_tasks, label="tasks")
    b += arrow(mx - 1, y_back, lbus + 4, y_back, label="results")
    b += arrow(mx + CW + 1, y_call, rbus - 1, y_call, color=BLUE, label="one call")
    b += arrow(rbus, y_ans, mx + CW + 3, y_ans, label="answers")

    band_top, band_h = 480, 92
    for x in COLS:
        b += arrow(x + CW / 2, BOTTOM + 4, x + CW / 2, band_top - 3, color=INK3, dashed=True)
    b.append(f'<rect x="32" y="{band_top}" width="{W - 64}" height="{band_h}" rx="13" fill="{PANEL}"/>')
    # The pond follows the two right corners and stays clear of the accounting text.
    # Raw-file viewers that block embedded images still show the pale blue shape.
    b.append(f'<g transform="translate({W - 32 - 160} {band_top})" aria-hidden="true">'
             '<path id="lilies" d="M8 92 C64 80 32 0 113 0 H147 '
             'A13 13 0 0 1 160 13 V79 A13 13 0 0 1 147 92 Z" fill="#e1e9f8"/>'
             '<clipPath id="corner"><use href="#lilies"/></clipPath>'
             '<g clip-path="url(#corner)">'
             '<path d="M0 0H160V92H0Z" filter="url(#pond)" opacity="0.58"/></g></g>')
    b.append(mono(54, band_top + 22, "honest accounting, under every path"))
    b.append(serif(54, band_top + 44, "Counts new input, cache writes, cache reads and output separately, divides by the",
                   size=13, fill=INK2))
    b.append(serif(54, band_top + 62, "answers that passed, and flags any task that got worse. You see where the saving went.",
                   size=13, fill=INK2))
    b.append(mono(54, band_top + 82, "session measure · compare · audit · replay · certify · rollout · drift",
                  size=9.5, fill=INK, spacing=0.8))

    fy = H - 36
    b.append(f'<line x1="32" y1="{fy}" x2="128" y2="{fy}" stroke="{INK}" stroke-width="0.8"/>')
    b.append(serif(32, fy + 18, "Savings are measured on Claude Code, plus one earlier Codex study. "
                                "Other connections work but are unmeasured.", size=12, fill=INK3))

    body = "\n".join(b) + "\n"
    title = "Where carpool sits: agents and apps, the carpool policy, model backends, and honest accounting"
    defs = DEFS.read_text(encoding="utf-8")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
            f'role="img" aria-label="{title}">\n<title>{title}</title>\n{defs}'
            '<defs>'
            f'<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 Z" fill="{INK}"/></marker>'
            f'<marker id="arrowblue" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 Z" fill="{BLUE}"/></marker>'
            f'<marker id="arrowgrey" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 Z" fill="{INK3}"/></marker></defs>\n'
            f'<rect width="{W}" height="{H}" fill="{PAPER}"/>\n{body}</svg>\n')


if __name__ == "__main__":
    OUT.write_text(figure(), encoding="utf-8")
    print("wrote", OUT)

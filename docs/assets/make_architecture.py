"""Rebuild the inline diagram with python docs/assets/make_architecture.py."""
from pathlib import Path

OUT = Path(__file__).with_name("architecture.svg")
RED = "#98162b"
GRAY = "#f4f4f4"


def label(x, y, value, size=21, bold=False):
    weight = 600 if bold else 400
    return (f'<text x="{x}" y="{y}" text-anchor="middle" font-size="{size}" '
            f'font-weight="{weight}" letter-spacing="-0.5">{value}</text>')


def panel(x, y, width, height, radius=18):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{GRAY}"/>'


def connector(path):
    return (f'<path d="{path}" fill="none" stroke="{RED}" stroke-width="2.8" '
            'stroke-linecap="round" stroke-linejoin="round"/>')


def figure():
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1140" height="456" viewBox="0 0 1140 456" '
        'role="img" aria-labelledby="title desc" font-family="Inter, -apple-system, Arial, sans-serif">',
        '<title id="title">How Carpool connects tools and models</title>',
        '<desc id="desc">Coding agents and apps send tasks to Carpool. A coding queue shares a chat. '
        'Independent questions can share a request. Carpool checks results and counts retries in usage.</desc>',
        '<rect width="1140" height="456" fill="white"/>',
        label(148, 54, "Your tools", 26, True),
        label(570, 54, "Carpool", 26, True),
        label(992, 54, "Model access", 26, True),
        connector("M528 68h84"),
    ]
    for y, client, backend in [
        (124, "Claude Code", "Signed-in CLI"),
        (222, "Other agents", "Provider API"),
        (320, "Apps and proxies", "Local model"),
    ]:
        lines.extend([panel(24, y - 37, 248, 74), label(148, y + 7, client),
                      panel(868, y - 37, 248, 74), label(992, y + 7, backend)])
    # The outer paths join the middle path before entering the shared policy.
    lines.extend([
        connector("M284 124 C336 124 302 222 350 222 M284 320 C336 320 302 222 350 222"),
        connector("M284 222 H358 m-10 -10 10 10 -10 10"),
        panel(372, 87, 396, 270, 22),
        label(570, 136, "Coding queue", 23, True),
        label(570, 171, "One chat for related tasks"),
        label(570, 201, "Check after each task"),
        label(570, 262, "Grouped questions", 23, True),
        label(570, 297, "One request per batch"),
        label(570, 327, "Retry only failed items"),
        connector("M780 222 C830 222 802 124 856 124 M780 222 C830 222 802 320 856 320"),
        connector("M780 222 H856 M846 114 l10 10 -10 10 M846 212 l10 10 -10 10 M846 310 l10 10 -10 10"),
        connector("M570 371 v27 m-8 -8 8 8 8 -8"),
        label(570, 432, "Usage includes model calls made during retries.", 21),
        "</svg>",
    ])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    OUT.write_text(figure(), encoding="utf-8")

"""Build the GitHub social preview card (1280x640) from the public check (four arms).

    python docs/assets/make_social_preview.py            # writes social-preview.svg and social-preview.png
    CHROME=/path/to/chrome python docs/assets/make_social_preview.py

The SVG is the source: every number on it comes from `bench/optimizer_lab/results/public-own-arm.json`, so
`tests/test_growth_assets.py` can read it back in CI. The PNG is that SVG rasterised by headless Chrome, with the SVG's
sha256 stored in a `source-sha256` text chunk, so the test can tell whether the PNG was rendered from the committed SVG.
Needs TeX Live's Latin Modern fonts (see fonts.py), fontTools and a Chrome or Chromium binary.

GitHub does not let a repository set its social preview through the API: upload the PNG under
Settings > General > Social preview.
"""
import hashlib
import os
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

from make_figures import BLUE, INK, INK2, INK3, OUT, bar, helper_data, mono, serif, svg

W, H = 1280, 640
CHROME_CANDIDATES = ("google-chrome", "chromium", "chromium-browser", "/opt/pw-browsers/chromium")


def card():
    d = helper_data()
    x_off, x_v2 = f"{d['x_off']:.1f}×", f"{d['x_v2']:.1f}×"
    b = [serif(56, 62, "carpool", size=26, bold=True),
         mono(1224, 62, "Measured · rerunnable", size=13, spacing=2.4, anchor="end"),
         mono(56, 186, "Public check · SWE-bench Verified", size=14, spacing=2.4),
         serif(56, 262, "One subagent per fix", size=60, bold=True),
         serif(56, 330, f"cost {x_off} as much", size=60, bold=True),
         serif(56, 394, "as Claude Code doing the fixes itself.", size=28, fill=INK2),
         serif(56, 430, f"One helper given every task: {x_v2}.", size=28, fill=INK2),
         f'<line x1="56" y1="500" x2="166" y2="500" stroke="{INK}" stroke-width="1"/>',
         serif(56, 528, "12 public SWE-bench Verified issues, small Django fixes;", size=16, fill=INK3),
         serif(56, 552, f"{d['resolved']} of {d['attempts']} resolved in every arm. Claude Code 2.1.341, Claude Opus 5.5.",
               size=16, fill=INK3),
         mono(56, 606, "Claude Code plugin · MCP server · Python library", size=13, spacing=2.4),
         mono(1224, 606, "github.com/nmayp/carpool", size=13, spacing=2.4, anchor="end")]
    # The four arms, to scale, from one baseline.
    base, tall, bw, gap, x0 = 520, 300.0, 100, 24, 740
    scale = tall / d["off"]
    arms = [("On its own,", "no helpers", d["own"], "hatch", "1.0×"),
            ("Helper, every", "task at launch", d["v2"], "blue", x_v2),
            ("Helper, one", "task at a time", d["v1"], "grey", f"{d['x_v1']:.1f}×"),
            ("One subagent", "per issue", d["off"], "black", x_off)]
    b.append(mono(x0, 150, "Cost per resolved issue, US dollars", size=13, spacing=1.6))
    for i, (l1, l2, value, kind, times) in enumerate(arms):
        x = x0 + i * (bw + gap)
        h = value * scale
        b.append(bar(x, f"{base - h:.1f}", bw, f"{h:.1f}", kind))
        b.append(mono(x + bw / 2, base - h - 12, f"${value:.4f}", size=15, fill=INK, spacing=0.4, anchor="middle"))
        b.append(serif(x + bw / 2, base - h - 36, times, size=24, bold=True, anchor="middle"))
        b.append(serif(x + bw / 2, base + 28, l1, size=16, anchor="middle"))
        b.append(serif(x + bw / 2, base + 50, l2, size=16, anchor="middle"))
    return svg(W, H, "\n".join(b) + "\n", f"Carpool: on 12 public SWE-bench Verified issues, one subagent per issue cost {x_off} as "
                                          f"much per resolved issue as Claude Code doing the issues itself; one helper given "
                                          f"every task cost {x_v2}")


def find_chrome():
    for name in (os.environ.get("CHROME"), *CHROME_CANDIDATES):
        if name and shutil.which(name):
            return shutil.which(name)
    raise FileNotFoundError("set CHROME to a Chrome or Chromium binary")


def with_text_chunk(png: bytes, key: str, value: str) -> bytes:
    """Insert a tEXt chunk before the first IDAT; readable with the standard library alone."""
    chunk = key.encode("latin-1") + b"\0" + value.encode("latin-1")
    raw = struct.pack(">I", len(chunk)) + b"tEXt" + chunk + struct.pack(">I", zlib.crc32(b"tEXt" + chunk))
    at = png.index(b"IDAT") - 4
    return png[:at] + raw + png[at:]


def render(svg_path: Path, png_path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        shot = Path(tmp) / "card.png"
        subprocess.run([find_chrome(), "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        f"--window-size={W},{H}", f"--screenshot={shot}", "--force-device-scale-factor=1",
                        svg_path.resolve().as_uri()], check=True, capture_output=True, timeout=120)
        png = shot.read_bytes()
    digest = hashlib.sha256(svg_path.read_bytes()).hexdigest()
    png_path.write_bytes(with_text_chunk(png, "source-sha256", digest))


if __name__ == "__main__":
    svg_path, png_path = OUT / "social-preview.svg", OUT / "social-preview.png"
    svg_path.write_text(card())
    render(svg_path, png_path)
    print("wrote", svg_path.name, png_path.name, png_path.stat().st_size, "bytes")

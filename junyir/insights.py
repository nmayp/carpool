"""Portable offline views for Claude Code. Escape every field and load no external assets."""
from __future__ import annotations

import json
import shutil
from html import escape
from importlib.util import find_spec
from pathlib import Path

from . import __version__, code, experiment, setup


def diagnostics():
    agent = setup.agents(Path.home())["claude"]
    try:
        config = json.loads(agent.config.read_text(encoding="utf-8")) if agent.config.exists() else {}
        entry = config.get(agent.mcp_key, {}).get("junyir")
        mcp = "configured" if entry else "optional, absent"
    except (OSError, ValueError, AttributeError):
        mcp = "unreadable configuration"
    return {"Junyir": __version__, "Claude Code": "on PATH" if shutil.which("claude") else "missing from PATH",
            "Project transcripts": "found" if any(code.project_dir(Path.cwd()).glob("*.jsonl")) else "none yet",
            "Last run": "found" if code.state_path().is_file() else "none yet",
            "User MCP": mcp, "User skill": (agent.skill / "junyir" / "SKILL.md").is_file(),
            "Experiment statistics": "available" if find_spec("numpy") else "optional, install the experiment extra",
            "Experiment": experiment.status()}


def write_new(path, text):
    with path.open("x", encoding="utf-8") as f:
        f.write(text + "\n")


STYLE = """
*{box-sizing:border-box}body{background:#f5f6ef;color:#162f31;font:16px/1.6 system-ui;margin:0}
main{width:min(840px,95vw);margin:4vw auto;padding:3vw}header{color:#196755;letter-spacing:.14em;font-weight:700}
h1{font-size:clamp(28px,5vw,46px);margin:.1em 0 .6em;line-height:1.2}
section{background:white;padding:clamp(14px,3vw,26px);border:1px solid #dfe3dd;border-radius:16px;margin:16px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}
.grid div{background:#dceee4;padding:15px;border-radius:10px;font-size:14px}
b{display:block;font:600 23px/1.4 system-ui;font-variant-numeric:tabular-nums}
p{margin:.5em 0;overflow-wrap:anywhere}footer{font-size:.87em;color:#46605c}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:.5em .1em;border-bottom:1px solid #dde4de;text-align:right}
td:first-child,th:first-child{text-align:left}
@media print{section{break-inside:avoid}main{margin:0;padding:0;width:100%}}
"""


def _metrics(pairs):
    return '<div class="grid">' + "".join(
        f"<div>{escape(name)}<b>{escape(value)}</b></div>" for name, value in pairs) + "</div>"


def page(title, text, report):
    cards = ""
    if isinstance(report, dict) and report.get("usage"):
        u = report["usage"]
        cards = _metrics([(name, f"{u[key]:,}") for name, key in
                          (("Calls", "calls"), ("Output", "output"), ("Cache reads", "cache_read"),
                           ("Cache writes", "cache_write"))])
    elif isinstance(report, dict) and "arms" in report:
        cards = '<section><table><tr><th>Per arm</th><th>Control</th><th>Junyir</th></tr>'
        for name, key, spec in [("Sessions", "sessions", "d"), ("Mean USD / task", "usd_per_task", ".4f"),
                                ("USD / accepted", "usd_per_accepted", ".4f"), ("Checks", "acceptance_rate", ".1%"),
                                ("Seconds / task", "seconds_per_task", ".1f")]:
            cards += f"<tr><td>{name}</td>"
            for arm in ("control", "junyir"):
                value = report["arms"][arm][key]
                cards += "<td>" + ("Unknown" if value is None else format(value, spec)) + "</td>"
            cards += "</tr>"
        cards += "</table></section>"
    body = "".join("<section>" + "".join(f"<p>{escape(line)}</p>" for line in part.splitlines()) + "</section>"
                   for part in text.split("\n\n"))
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(title)} | Junyir</title><style>{STYLE}</style>
<main><header>JUNYIR &nbsp; / &nbsp; CLAUDE CODE</header><h1>{escape(title)}</h1>{cards}{body}
<footer>Junyir {escape(__version__)} · Generated locally. List prices and modeled savings do not measure quota.</footer>
</main></html>"""

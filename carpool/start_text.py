"""The start-up text cut (lever `startup-text`): the text a session the app started carries on every request for
connectors and skills your recent history never used, cut down. Standard library only: hooks/register.tsx applies the
same three rules to the text the model is sent, and this module sizes them on your past chats for the replay.

- connector notes (MCP server instructions) of a server your history never called are left out, with one line
  naming them;
- the deferred tool list keeps your servers' tools by name and gives each other server one line, its tool count and
  how ToolSearch finds them (every tool stays reachable);
- a skill your history never used keeps its name and the first SKILL_CHARS characters of its description.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SKILL_CHARS = 60
CHARS_PER_TOKEN = 2.97  # measured on real requests (holdout_arm.CHARS_PER_TOKEN)


def server(name: str) -> str:
    """A server's name as its tools carry it: mcp__<server>__<tool>."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", name.strip())


def _skill_used(name: str, skills) -> bool:
    short = name.split(":")[-1]
    return name in skills or any(s.split(":")[-1] == short for s in skills)


# "Use this skill whenever the user wants to " and the like, dropped before a description is cut so the characters
# kept say what the skill is for (the plugin's shorten() in hooks/register.tsx alike)
USE_WHEN = re.compile(r"^(?:Use|Read|Invoke|Load|Call|Apply|Trigger)\b[^.:;]{0,80}?\b(?:whenever|when|any time|anytime|if"
                      r"|for|before)\b\s*(?:the user|users|a user|someone|you)?\s*(?:wants?|asks?|needs?|is|are)?\s*"
                      r"(?:to|for|about)?\s*", re.I)


def shorten(desc: str, chars: int) -> str:
    rest = USE_WHEN.sub("", desc, count=1)
    s = rest[:1].upper() + rest[1:] if rest != desc and len(rest) >= 20 else desc
    return s[: chars - 1].rstrip() + "…" if len(s) > chars else s


def cut_skills(text: str, skills, chars: int = SKILL_CHARS) -> str:
    out = []
    for line in text.split("\n"):
        m = re.match(r"^(\s*- ([^:\n]+(?::[^:\s\n]+)?): )(.*)$", line)
        if m and not _skill_used(m.group(2).strip(), skills) and len(m.group(3)) > chars:
            line = m.group(1) + shorten(m.group(3), chars)
        out.append(line)
    return "\n".join(out)


def cut_deferred(text: str, servers) -> str:
    """Lines `mcp__S__tool` (with or without a description) of servers not in `servers` become one line per server."""
    out, counts, at = [], {}, {}
    for line in text.split("\n"):
        m = re.match(r"^mcp__([^_\s]+(?:_[^_\s]+)*?)__\S", line)
        if m and m.group(1) not in servers:
            s = m.group(1)
            if s not in counts:
                at[s] = len(out)
                out.append(None)
            counts[s] = counts.get(s, 0) + 1
            continue
        out.append(line)
    for s, i in at.items():
        out[i] = f'mcp__{s}__* ({counts[s]} tools; ToolSearch "+{s}" lists them)'
    return "\n".join(out)


def cut_instructions(text: str, servers, known) -> str:
    """`## Server` sections of servers not in `servers` left out (only servers in `known`: a section that names no
    server with tools stays), with one line naming them."""
    parts = re.split(r"(?m)^(?=## )", text)
    kept, left = [], []
    for p in parts:
        m = re.match(r"## (.+)", p)
        s = server(m.group(1)) if m else None
        if s and s not in servers and s in known:
            left.append(m.group(1).strip())
        else:
            kept.append(p)
    if not left:
        return text
    body = "".join(kept).rstrip("\n")
    return body + "\n\n## Left out\nNotes of servers your recent chats never used: " + ", ".join(left) + \
        ". Their tools still work; ToolSearch finds them.\n"


def sizes(path, servers, skills, trim_chars=None) -> dict:
    """Characters the three cuts take out of one chat, from the attachments its transcript records (the last of each
    kind). `trim_chars`: trim's own cut of skill descriptions, already taken out when trim is on."""
    att = {}
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    for line in lines:
        if '"attachment"' not in line:
            continue
        try:
            a = json.loads(line).get("attachment")
        except ValueError:
            continue
        if isinstance(a, dict) and a.get("type") in ("mcp_instructions_delta", "deferred_tools_delta", "skill_listing"):
            prev = att.get(a["type"])
            if prev is None or len(json.dumps(a)) >= len(json.dumps(prev)):
                att[a["type"]] = a
    out = {}
    d = att.get("deferred_tools_delta") or {}
    dl = "\n".join(str(x) for x in d.get("addedLines") or [])
    known = set(re.findall(r"(?m)^mcp__([^_\s]+(?:_[^_\s]+)*?)__\S", dl))
    if dl:
        out["deferred"] = len(dl) - len(cut_deferred(dl, servers))
    mi = att.get("mcp_instructions_delta") or {}
    names, blocks = mi.get("addedNames") or [], mi.get("addedBlocks") or []
    it = "".join(f"## {n}\n{b}\n\n" for n, b in zip(names, blocks) if isinstance(b, str))
    if it:
        out["instructions"] = max(0, len(it) - len(cut_instructions(it, servers, known)))
    sk = (att.get("skill_listing") or {}).get("content")
    if isinstance(sk, str) and sk:
        base = _cut_all(sk, trim_chars) if trim_chars else sk
        out["skills"] = len(base) - len(cut_skills(base, skills))
    return out


def _cut_all(text: str, chars: int) -> str:
    return cut_skills(text, (), chars)


def tokens(path, servers, skills, trim_chars=None) -> int:
    return int(sum(sizes(path, servers, skills, trim_chars).values()) / CHARS_PER_TOKEN)

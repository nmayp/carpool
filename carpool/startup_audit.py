"""`carpool startup`: what the start-up block of every Claude Code call is made of, what your history uses, and
switching off what it does not.

    carpool startup                  # measure and report; changes nothing
    carpool startup --apply          # switch off MCP servers, tools, agents and skills unused in your history
    carpool startup --restore        # take back exactly what --apply added

Claude Code sends the same start-up block (system prompt, tool definitions, the lists of deferred tools, agents
and skills, MCP server instructions, memory files) with every model call, and every call reads it again. The
block is measured by running `claude -p` once against a local stand-in for the API, in this folder and with your
own settings: the request never leaves the computer, nothing is charged, and no credential or text is stored.
Your recorded conversations (`~/.claude/projects`) say which servers, tools, agents and skills were used, and
`carpool session simulate`'s cache model turns the tokens of the unused ones into a share of your recent spend.

`--apply` writes only settings Claude Code documents: `permissions.deny` rules (`mcp__SERVER`, a tool name,
`Agent(TYPE)`) and `skillOverrides` set to "off", to your user settings or, with `--project`, to this folder's
`.claude/settings.local.json`. It switches off only what no conversation in the window used, needs enough
conversations to judge, never touches the core tools or Carpool's own MCP server and skill, and records what it
added so `--restore` removes exactly that.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional, Sequence

from . import code, session_sim

CHARS_PER_TOKEN = 3.6
CORE_TOOLS = {"Bash", "Read", "Edit", "Write", "MultiEdit", "Glob", "Grep", "Agent", "Task", "Skill", "ToolSearch",
              "DeferredToolPlaceholder", "NotebookEdit", "WebFetch", "WebSearch", "TodoWrite", "TaskCreate",
              "TaskUpdate", "TaskGet", "TaskList", "ExitPlanMode", "EnterPlanMode", "AskUserQuestion"}
CORE_AGENTS = {"general-purpose", "Explore", "Plan"}
CARPOOL = {("mcp", "carpool"), ("skill", "carpool")}
MIN_SESSIONS = 10
MIN_TOKENS = 20  # a deferred tool name costs a few tokens, and a deny rule does not remove it from that list
WINDOW_DAYS = 30
PROMPT = "Reply with the word ok."
DUMMY_KEY = "sk-ant-" + "carpool-local-audit-not-a-key"  # split so secret scanners do not flag it


@dataclass
class Unit:
    kind: str           # system, tool, mcp, agent, skill, memory, other
    name: str
    bytes: int = 0
    removable: bool = True
    used: int = 0       # conversations in the window that used it
    saving: Optional[float] = None
    parts: list = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return int(self.bytes / CHARS_PER_TOKEN)

    def key(self):
        return (self.kind, self.name)


# --- capture -------------------------------------------------------------------------------------------------

def _reply() -> bytes:
    events = [
        ("message_start", {"type": "message_start", "message": {
            "id": "msg_carpool_audit", "type": "message", "role": "assistant", "model": "local-audit", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}),
        ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "ok"}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                           "usage": {"output_tokens": 1}}),
        ("message_stop", {"type": "message_stop"})]
    return "".join(f"event: {n}\ndata: {json.dumps(d)}\n\n" for n, d in events).encode()


class _Stand(BaseHTTPRequestHandler):
    """Answers every request locally. Keeps only parsed request bodies in memory; never headers."""
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(min(length, 64 * 1024 * 1024)) if length else b""
        path = self.path.split("?")[0].rstrip("/")
        if path == "/v1/messages":
            try:
                body = json.loads(raw)
                if isinstance(body, dict):
                    self.server.bodies.append(body)
            except ValueError:
                pass
            payload, kind = _reply(), "text/event-stream"
        elif path.endswith("/count_tokens"):
            payload, kind = b'{"input_tokens": 0}', "application/json"
        else:
            payload, kind = b"{}", "application/json"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")


def capture(claude: Sequence[str] = ("claude",), cwd=None, env=None, timeout: float = 180) -> tuple[dict, str]:
    """The largest request with tools that `claude -p` sends here, and how it was signed in ("own" or "local key")."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Stand)
    server.bodies = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = dict(os.environ if env is None else env)
        base.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_address[1]}", CARPOOL_SESSION="1",
                    DISABLE_AUTOUPDATER="1", DISABLE_TELEMETRY="1")
        no_proxy = [x for x in (base.get("NO_PROXY") or base.get("no_proxy") or "").split(",") if x]
        base["NO_PROXY"] = base["no_proxy"] = ",".join(["127.0.0.1", "localhost", *no_proxy])
        for mode in ("own", "local key"):
            run_env = dict(base)
            if mode == "local key":
                run_env["ANTHROPIC_API_KEY"] = DUMMY_KEY  # only ever sent to the local stand-in
            subprocess.run([*claude, "-p", PROMPT, "--no-session-persistence", "--max-turns", "1"], cwd=cwd,
                           env=run_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=timeout)
            with_tools = [b for b in server.bodies if b.get("tools")]
            if with_tools:
                return max(with_tools, key=lambda b: len(json.dumps(b))), mode
            if "ANTHROPIC_API_KEY" in base:
                break
    finally:
        server.shutdown()
        server.server_close()
    raise ValueError("Claude Code sent no request with tools to the local stand-in; is it installed?")


# --- attribution ---------------------------------------------------------------------------------------------

def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _texts(body: dict) -> list[str]:
    """Text of the messages before the first assistant turn: where Claude Code puts its lists and reminders."""
    out = []
    for m in body.get("messages") or []:
        if m.get("role") == "assistant":
            break
        content = m.get("content")
        if isinstance(content, str):
            out.append(content)
        elif isinstance(content, list):
            out += [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return out


def attribute(body: dict) -> list[Unit]:
    units: dict = {}

    def add(kind, name, size, removable=True):
        u = units.setdefault((kind, name), Unit(kind, name, removable=removable))
        u.bytes += size

    add("system", "Claude Code system prompt", len(json.dumps(body.get("system") or [], ensure_ascii=False)), False)
    for tool in body.get("tools") or []:
        name = str(tool.get("name", ""))
        size = len(json.dumps(tool, ensure_ascii=False))
        if name.startswith("mcp__"):
            add("mcp", name.split("__")[1], size)
        else:
            add("tool", name, size, name not in CORE_TOOLS)
    servers = {n for k, n in units if k == "mcp"}
    for text in _texts(body):
        section, rest = None, 0
        for line in text.split("\n"):
            size = len(line.encode()) + 1
            low = line.strip()
            if low.startswith("The following deferred tools are now available"):
                section = "deferred"
            elif low.startswith("Available agent types for the Agent tool"):
                section = "agents"
            elif low.startswith("The following skills are available for use with the Skill tool"):
                section = "skills"
            elif low.startswith("# MCP Server Instructions"):
                section = "instructions"
            elif re.match(r"^Contents of .+:", low):
                section = "memory"
                add("memory", low[len("Contents of "):].rstrip(":").strip()[-80:], size, False)
                continue
            elif section == "deferred" and low and " " not in low:
                if low.startswith("mcp__"):
                    servers.add(low.split("__")[1])
                    add("mcp", low.split("__")[1], size)
                else:
                    add("tool", low, size, low not in CORE_TOOLS)
                continue
            elif section in ("agents", "skills") and low.startswith("- "):
                m = re.match(r"- (.+?)(?: \(|: |:$|$)", low)
                name = m.group(1).strip() if m else low[2:]
                add(section[:-1], name, size, not (section == "agents" and name in CORE_AGENTS))
                continue
            elif section == "instructions" and low.startswith("## "):
                heading = low[3:].strip()
                match = next((s for s in servers if _norm(s) == _norm(heading.split(":")[-1])), heading)
                section = ("server", match)
                add("mcp", match, size)
                continue
            elif isinstance(section, tuple) and not low.startswith("# "):
                add("mcp", section[1], size)
                continue
            elif section == "memory" and not low.startswith("# "):
                units[next(k for k in reversed(list(units)) if k[0] == "memory")].bytes += size
                continue
            elif not low or low.startswith("# "):
                section = None if low.startswith("# ") and section != "instructions" else section
            rest += size
        add("other", "environment and reminders", rest, False)
    return sorted(units.values(), key=lambda u: -u.bytes)


# --- history -------------------------------------------------------------------------------------------------

def history(projects: Path, days: float = WINDOW_DAYS, now: Optional[float] = None) -> dict:
    """What the conversations of the last `days` used, by unit key, and the logs themselves (for pricing)."""
    now = time.time() if now is None else now
    used: dict = {}
    files, sessions = [], 0
    for path in sorted(Path(projects).rglob("*.jsonl")) if Path(projects).is_dir() else []:
        try:
            if now - path.stat().st_mtime > days * 86400:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        files.append(path)
        sessions += "subagents" not in path.parts
        seen = set()
        for line in text.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            m = e.get("message") if isinstance(e, dict) and isinstance(e.get("message"), dict) else {}
            content = m.get("content")
            if isinstance(content, str):
                for name in re.findall(r"<command-name>/?([^<\s]+)</command-name>", content):
                    seen.add(("skill", name))
                continue
            for b in content if isinstance(content, list) else ():
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text":
                    for name in re.findall(r"<command-name>/?([^<\s]+)</command-name>", b.get("text") or ""):
                        seen.add(("skill", name))
                if b.get("type") != "tool_use":
                    continue
                name, args = str(b.get("name", "")), b.get("input") if isinstance(b.get("input"), dict) else {}
                if name.startswith("mcp__"):
                    seen.add(("mcp", name.split("__")[1]))
                    seen.add(("mcp-tool", name))  # what the plugin keeps loaded when it defers the rest
                else:
                    seen.add(("tool", name))
                if name == "Skill" and isinstance(args.get("skill"), str):
                    seen.add(("skill", args["skill"]))
                if name in ("Agent", "Task") and isinstance(args.get("subagent_type"), str):
                    seen.add(("agent", args["subagent_type"]))
        for k in seen:
            used[k] = used.get(k, 0) + 1
    return {"used": used, "files": files, "sessions": sessions}


def _used(unit: Unit, used: dict) -> int:
    n = used.get(unit.key(), 0)
    if unit.kind == "skill":  # a plugin skill may be called by its short name, or the reverse
        short = unit.name.split(":")[-1]
        n += sum(v for (k, name), v in used.items() if k == "skill" and name != unit.name
                 and name.split(":")[-1] == short)
    return n


def price(units: list[Unit], files: list[Path], trim_of) -> None:
    """Each unit's share of the window's spend, from the session simulator's cache model."""
    convs = []
    for f in files:
        try:
            conv = session_sim.load(f)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if conv:
            conv["trimmed_tools_used"] = False
            convs.append(conv)
    if not convs:
        return
    base = sum(session_sim.simulate(c, session_sim.Policy("base"))["units"] for c in convs)
    for u in units:
        tokens = trim_of(u)
        if tokens:
            after = sum(session_sim.simulate(c, session_sim.Policy("t", trim=tokens))["units"] for c in convs)
            u.saving = 1 - after / base


# --- settings ------------------------------------------------------------------------------------------------

def rule(unit: Unit):
    """The documented setting that switches a unit off: ("deny", rule) or ("skill", name)."""
    if unit.kind == "mcp":
        return ("deny", f"mcp__{unit.name}")
    if unit.kind == "tool":
        return ("deny", unit.name)
    if unit.kind == "agent":
        return ("deny", f"Agent({unit.name})")
    if unit.kind == "skill" and ":" not in unit.name:  # skillOverrides does not reach a plugin's skills
        return ("skill", unit.name)
    if unit.kind == "plugin":
        return ("plugin", unit.name)
    return None


def plugin_of(unit: Unit) -> Optional[str]:
    return unit.name.split(":")[0] if unit.kind in ("skill", "agent") and ":" in unit.name else None


def installed_plugins(env=None, cwd=None) -> dict:
    """Plugin name -> its `name@marketplace` ID, for plugins your settings turn on. Plugins your account syncs
    are not listed there, and no setting here can turn them off."""
    found = {}
    cwd = Path(cwd or Path.cwd())
    for path in (code.config_dir(env) / "settings.json", cwd / ".claude" / "settings.json",
                 cwd / ".claude" / "settings.local.json"):
        try:
            enabled = _read(path).get("enabledPlugins")
        except (OSError, ValueError):
            continue
        for ident, on in (enabled.items() if isinstance(enabled, dict) else ()):
            if on is True and isinstance(ident, str) and "@" in ident:
                found[ident.split("@")[0]] = ident
    return found


def candidates(units: list[Unit], sessions: int, plugins: Optional[dict] = None) -> list[Unit]:
    """Unused parts with a setting that removes them: plugins only whole, and only when no part was used."""
    if sessions < MIN_SESSIONS:
        return []
    out, by_plugin = [], {}
    for u in units:
        name = plugin_of(u)
        if name:
            by_plugin.setdefault(name, []).append(u)
        elif (u.removable and not u.used and u.key() not in CARPOOL and u.tokens >= MIN_TOKENS and rule(u)):
            out.append(u)
    for name, parts in by_plugin.items():
        ident = (plugins or {}).get(name)
        if ident and name != "carpool" and not any(p.used for p in parts):
            out.append(Unit("plugin", ident, bytes=sum(p.bytes for p in parts), parts=parts))
    return out


def record_path(env=None) -> Path:
    return code.state_path(env).parent / "startup-audit.json"


def block_path(env=None) -> Path:
    """The start-up block `carpool startup` last measured here, in tokens."""
    return code.state_path(env).parent / "startup-block.json"


def settings_path(project: Optional[Path], env=None) -> Path:
    if project is not None:
        return Path(project) / ".claude" / "settings.local.json"
    return code.config_dir(env) / "settings.json"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object")
    return data


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".carpool-{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def apply(units: list[Unit], path: Path, env=None) -> dict:
    data = _read(path)
    perms = data.setdefault("permissions", {})
    deny = perms.setdefault("deny", [])
    skills = data.setdefault("skillOverrides", {})
    if not isinstance(deny, list) or not isinstance(skills, dict):
        raise ValueError(f"unexpected permissions.deny or skillOverrides in {path}")
    plugins = data.setdefault("enabledPlugins", {})
    if not isinstance(plugins, dict):
        raise ValueError(f"unexpected enabledPlugins in {path}")
    added = {"deny": [], "skills": [], "plugins": {}}
    for u in units:
        kind, value = rule(u)
        if kind == "deny" and value not in deny:
            deny.append(value)
            added["deny"].append(value)
        elif kind == "skill" and value not in skills:
            skills[value] = "off"
            added["skills"].append(value)
        elif kind == "plugin" and plugins.get(value) is not False:
            added["plugins"][value] = plugins.get(value)
            plugins[value] = False
    for key, value in (("skillOverrides", skills), ("enabledPlugins", plugins)):
        if not value:
            del data[key]
    if not deny:
        del perms["deny"]
    if not perms:
        del data["permissions"]
    if added["deny"] or added["skills"] or added["plugins"]:
        _write(path, data)
    rec_file = record_path(env)
    records = _read(rec_file).get("changes", []) if rec_file.exists() else []
    records.append({"settings": str(path), **added})
    _write(rec_file, {"format": "carpool-startup/1", "changes": records})
    return added


def restore(env=None, last: bool = False) -> list[dict]:
    """Take back what --apply added (only its latest change with `last`), leaving anything you changed since."""
    rec_file = record_path(env)
    if not rec_file.exists():
        return []
    done = []
    changes = _read(rec_file).get("changes", [])
    for change in reversed(changes[-1:] if last else changes):
        path = Path(change["settings"])
        data = _read(path)
        perms = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
        deny = perms.get("deny") if isinstance(perms.get("deny"), list) else []
        skills = data.get("skillOverrides") if isinstance(data.get("skillOverrides"), dict) else {}
        plugins = data.get("enabledPlugins") if isinstance(data.get("enabledPlugins"), dict) else {}
        removed = {"deny": [r for r in change.get("deny", []) if r in deny],
                   "skills": [s for s in change.get("skills", []) if skills.get(s) == "off"],
                   "plugins": [i for i in change.get("plugins", {}) if plugins.get(i) is False]}
        for r in removed["deny"]:
            deny.remove(r)
        for s in removed["skills"]:
            del skills[s]
        for i in removed["plugins"]:
            before = change["plugins"][i]
            if before is None:
                del plugins[i]
            else:
                plugins[i] = before
        if "enabledPlugins" in data and not plugins:
            del data["enabledPlugins"]
        if perms is not None and "deny" in perms and not deny:
            del perms["deny"]
        if "permissions" in data and not data["permissions"]:
            del data["permissions"]
        if "skillOverrides" in data and not skills:
            del data["skillOverrides"]
        if removed["deny"] or removed["skills"] or removed["plugins"]:
            _write(path, data)
        done.append({"settings": str(path), **removed})
    if last and len(changes) > 1:
        _write(rec_file, {"format": "carpool-startup/1", "changes": changes[:-1]})
    else:
        rec_file.unlink()
    return done


def apply_checked(off: list[Unit], path: Path, claude: Sequence[str] = ("claude",), cwd=None, env=None) -> dict:
    """Apply, measure again, and keep only the settings that removed what they were meant to remove."""
    apply(off, path, env)
    present = {u.key() for u in attribute(capture(claude, cwd=cwd, env=env)[0])}
    gone = lambda u: not any(p.key() in present for p in (u.parts or [u]))
    kept = [u for u in off if gone(u)]
    if len(kept) < len(off):
        restore(env, last=True)
        if kept:
            apply(kept, path, env)
    after = sum(u.tokens for u in attribute(capture(claude, cwd=cwd, env=env)[0]))
    if kept:  # what `carpool plan` replays as the start-up audit lever
        rec = _read(record_path(env))
        rec["changes"][-1]["tokens_removed"] = int(sum(u.tokens for u in kept))
        _write(record_path(env), rec)
    return {"kept": kept, "no_effect": [u for u in off if not gone(u)], "block_tokens_after": after}


# --- report --------------------------------------------------------------------------------------------------

def groups(units: list[Unit]) -> list[Unit]:
    """Display rows: a plugin's skills, agents and server together; everything else as it is."""
    rows: dict = {}
    for u in units:
        plugin = u.name.split(":")[0] if u.kind in ("skill", "agent") and ":" in u.name else None
        key = ("plugin", plugin) if plugin else u.key()
        row = rows.get(key)
        if row is None:
            row = rows[key] = Unit(key[0], key[1], removable=u.removable)
        row.bytes += u.bytes
        row.used += u.used
        row.parts.append(u)
    return sorted(rows.values(), key=lambda r: -r.bytes)


def first_calls(files: list[Path]) -> Optional[int]:
    """Median context of the first model call of the window's main conversations: the start-up block as billed."""
    sizes = []
    for f in files:
        if "subagents" in f.parts:
            continue
        try:
            conv = session_sim.load(f)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if conv:
            sizes.append(conv["calls"][0].context)
    return sorted(sizes)[len(sizes) // 2] if sizes else None


def audit(claude: Sequence[str] = ("claude",), cwd=None, env=None, days: float = WINDOW_DAYS,
          body: Optional[dict] = None) -> dict:
    mode = "given"
    if body is None:
        body, mode = capture(claude, cwd=cwd, env=env)
    units = attribute(body)
    hist = history(code.config_dir(env) / "projects", days)
    for u in units:
        u.used = _used(u, hist["used"])
    off = candidates(units, hist["sessions"], installed_plugins(env, cwd))
    off_keys = {u.key() for u in off} | {p.key() for u in off for p in u.parts}
    rows = groups(units)
    price(rows, hist["files"], lambda r: sum(u.tokens for u in r.parts if u.removable and u.key() not in CARPOOL))
    together = sum(u.tokens for u in off)
    total = Unit("all", "switch-off together", bytes=int(together * CHARS_PER_TOKEN))
    price([total], hist["files"], lambda u: together)
    for r in rows:
        r.removable = any(u.removable for u in r.parts)
        r.name = r.name if r.kind != "plugin" else f"{r.name} ({len(r.parts)} part{'s' * (len(r.parts) > 1)})"
        r.off = sum(1 for u in r.parts if u.key() in off_keys)
    block = sum(u.tokens for u in units)
    if mode != "given":  # measured here: the plan compares it with what your logged calls start at
        try:
            path = block_path(env)
            path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            path.write_text(json.dumps({"block_tokens": block, "measured_at": int(time.time())}) + "\n",
                            encoding="utf-8")
        except OSError:
            pass
    return {"format": "carpool-startup/1", "signed_in": mode, "window_days": days,
            "conversations": hist["sessions"], "logs": len(hist["files"]),
            "block_tokens": block, "logged_first_call": first_calls(hist["files"]),
            "units": units, "rows": rows, "off": off, "off_tokens": together, "off_saving": total.saving}


def render(rep: dict) -> str:
    note = ("; signed in with a local placeholder key, so claude.ai connectors may be missing"
            if rep["signed_in"] == "local key" else "")
    lines = [f"Start-up block: about {rep['block_tokens']:,} tokens, read again by every model call (measured "
             f"locally, nothing sent{note})."]
    logged = rep.get("logged_first_call")
    if logged and logged > 1.2 * rep["block_tokens"]:
        lines.append(f"Your logged conversations start at a median of {logged:,} tokens: the rest comes from the first "
                     "message and from what the app running Claude Code adds, which settings here cannot change.")
    lines += [f"History: {rep['conversations']} conversations in the last {rep['window_days']:g} days "
              f"({rep['logs']} logs with subagents).", "",
              f"{'part':52} {'tokens':>7} {'used':>5} {'share':>6}  action"]
    small = [0, 0]
    for r in rep["rows"]:
        if r.tokens < 60:
            small[0] += 1
            small[1] += r.tokens
            continue
        carpool = any(u.key() in CARPOOL for u in r.parts)
        action = (f"switch off {r.off} of {len(r.parts)}" if r.kind == "plugin" and r.off and r.off < len(r.parts)
                  else "switch off" if r.off else "kept: Carpool" if carpool else "kept: core" if not r.removable
                  else "kept: used" if r.used else "kept")
        share = f"{r.saving:.1%}" if r.saving is not None else "-"
        lines.append(f"{(r.kind + ' ' + r.name)[:52]:52} {r.tokens:>7,} {str(r.used) if r.removable else '-':>5} "
                     f"{share:>6}  {action}")
    if small[0]:
        lines.append(f"{small[0]} smaller parts{'':38} {small[1]:>7,}")
    lines.append("")
    if rep["conversations"] < MIN_SESSIONS:
        lines.append(f"Fewer than {MIN_SESSIONS} conversations in the window: not enough history to switch anything "
                     "off.")
    elif rep["off"]:
        share = f"about {rep['off_saving']:.1%} of the window's list cost" if rep["off_saving"] is not None else "an unknown share"
        lines.append(f"Switching off the {len(rep['off'])} unused parts removes about {rep['off_tokens']:,} tokens per "
                     f"call: {share}, replayed (cost only; quality not measured). `carpool startup --apply` does "
                     "it; `carpool startup --restore` undoes it.")
    else:
        lines.append("Nothing unused to switch off.")
    lines.append("Tokens are estimated from bytes. Shares are separate replays of the window and do not add up.")
    return "\n".join(lines)


def as_json(rep: dict) -> dict:
    out = {k: v for k, v in rep.items() if k not in ("units", "off", "rows")}
    out["units"] = [{"kind": u.kind, "name": u.name, "tokens": u.tokens, "used": u.used, "removable": u.removable,
                     "saving": u.saving} for u in rep["units"]]
    out["off"] = [{"kind": u.kind, "name": u.name} for u in rep["off"]]
    return out


def project_key(cwd=None) -> str:
    return hashlib.sha256(str(Path(cwd or Path.cwd()).resolve()).encode()).hexdigest()

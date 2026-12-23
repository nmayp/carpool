"""Install per-user MCP configuration and the bundled skill."""
from __future__ import annotations

import json
import os
import shlex
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


@dataclass(frozen=True)
class Agent:
    executable: str
    config: Path
    skill: Path
    mcp_key: str = "mcpServers"


def agents(home):
    claude_profile = os.environ.get("CLAUDE_CONFIG_DIR")
    claude_dir = Path(claude_profile).expanduser() if claude_profile else home / ".claude"
    claude_config = (claude_dir if claude_profile else home) / ".claude.json"
    codex = Path(os.environ.get("CODEX_HOME", home / ".codex"))
    opencode = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "opencode"
    return {
        "claude": Agent("claude", claude_config, claude_dir / "skills"),
        "codex": Agent("codex", codex / "config.toml", home / ".agents/skills"),
        "cursor": Agent("cursor", home / ".cursor/mcp.json", home / ".cursor/skills"),
        "gemini": Agent("gemini", home / ".gemini/settings.json", home / ".gemini/skills"),
        "opencode": Agent("opencode", opencode / "opencode.json", opencode / "skills", "mcp"),
    }


def change_file(path, before, after, backup):
    if before == after:
        return
    if backup and before is not None:
        backup_path = path.with_name(path.name + ".carpool.bak")
        try:
            with backup_path.open("xb") as stream:
                os.chmod(stream.fileno(), 0o600)
                stream.write(before)
        except FileExistsError:
            pass
    if after is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            if before is not None:
                os.chmod(temp, stat.S_IMODE(path.stat().st_mode))
            stream.write(after)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def read_config(path):
    if path.is_symlink():
        raise ValueError(f"{path} is a symlink; edit it through its primary location")
    return path.read_bytes() if path.exists() else None


def json_config(before, key, entry, remove):
    document = json.loads(before) if before is not None else {}
    if not isinstance(document, dict):
        raise ValueError("expected a JSON object")
    servers = document.get(key, {})
    if not isinstance(servers, dict):
        raise ValueError(f"{key} must be a JSON object")
    if "carpool" in servers:
        if servers["carpool"] != entry:
            raise ValueError("the existing carpool MCP entry has custom settings")
        if not remove:
            return before
        del servers["carpool"]
    elif remove:
        return before
    else:
        document[key] = servers
        servers["carpool"] = entry
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()


def codex_config(before, command, remove):
    text = (before or b"").decode()
    servers = tomllib.loads(text).get("mcp_servers", {})
    if not isinstance(servers, dict):
        raise ValueError("mcp_servers must be a TOML table")
    start = "# carpool setup: start\n"
    end = "# carpool setup: end\n"
    expected = start + f"[mcp_servers.carpool]\ncommand = {json.dumps(command, ensure_ascii=False)}\n" + end
    if "carpool" in servers:
        if text.count(expected) != 1 or servers["carpool"] != {"command": command}:
            raise ValueError("the existing carpool MCP entry has custom settings")
        if not remove:
            return before
        result = text.replace(expected, "", 1)
    elif remove:
        return before
    else:
        separator = "\n" if text and not text.endswith("\n") else ""
        result = text + separator + expected
    tomllib.loads(result)
    return result.encode()


def claude_status_settings(before, remove):
    settings = json.loads(before) if before is not None else {}
    if not isinstance(settings, dict):
        raise ValueError("expected a JSON object in Claude Code settings")
    command = shlex.join([sys.executable, "-m", "carpool.cli", "session", "status", "--claude-statusline"])
    entry = {"type": "command", "command": command}
    if remove:
        if settings.get("statusLine") != entry:
            return before, False
        del settings["statusLine"]
    elif "statusLine" in settings:
        return before, settings["statusLine"] == entry
    else:
        settings["statusLine"] = entry
    return (json.dumps(settings, ensure_ascii=False, indent=2) + "\n").encode(), True


def configure_agent(name, agent, command, skill, remove, backup, with_skill=True, upgrade=False):
    path = agent.config
    if name == "opencode" and path.with_suffix(".jsonc").exists():
        raise ValueError("opencode.jsonc exists; register carpool in that file manually")
    before = read_config(path)
    if name == "codex":
        after = codex_config(before, command, remove)
    else:
        entry = {"command": command}
        if name == "opencode":
            entry = {"type": "local", "command": [command], "enabled": True}
        after = json_config(before, agent.mcp_key, entry, remove)

    skill_path = agent.skill / "carpool" / "SKILL.md"
    installed = read_config(skill_path)
    if not with_skill:
        # The Claude Code plugin brings the same skill: a second copy is listed in every chat. Take back only our own.
        change_file(path, before, after, backup)
        if installed == skill:
            change_file(skill_path, installed, None, backup)
        return
    ours = upgrade and installed is not None and installed.startswith(b"---\nname: carpool\n")
    if installed not in (None, skill) and not ours:
        raise ValueError(f"{skill_path} already contains a different skill")
    change_file(path, before, after, backup)
    change_file(skill_path, installed, None if remove else skill, backup)


def session_settings(path, before, remove, trim, backup):
    """Claude Code settings bytes with Carpool's hooks and cache setting added (or taken back), and the record."""
    from . import claude_settings

    record_file = claude_settings.record_path()
    old = json.loads(record_file.read_text(encoding="utf-8")) if record_file.is_file() else None
    base = claude_settings.remove(before, old) if old and old.get("settings") == str(path) else before
    if remove:
        return base, None, record_file
    after, record = claude_settings.add(base, trim=trim, environ=os.environ)
    return after, {**record, "settings": str(path)}, record_file


COMMANDS = Path(__file__).resolve().parents[1] / "commands"


PLUGIN_DIRS, PLUGIN_WATCH = "CLAUDE_CODE_PLUGIN_DIRS", "CLAUDE_CODE_PLUGIN_DIR_WATCH"


def plugin_dir(claude_dir: Path, folder, remove: bool = False) -> None:
    """Load the plugin from `folder` itself in every session, watched: a change to its files reloads the hooks module
    in a running session, with no reinstall or /reload-plugins. For a cloud container restored from a saved setup,
    whose checkout moves to the newest commit after Claude Code has started. Written to the `env` block of
    `~/.claude/settings.json`, beside any folders already named there."""
    path = Path(claude_dir) / "settings.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    env = data.setdefault("env", {})
    target = str(Path(folder).expanduser().resolve())
    dirs = [d for d in str(env.get(PLUGIN_DIRS, "")).split(os.pathsep) if d and d != target]
    if not remove:
        dirs.append(target)
        env[PLUGIN_WATCH] = "1"
    if dirs:
        env[PLUGIN_DIRS] = os.pathsep.join(dirs)
    else:
        env.pop(PLUGIN_DIRS, None)
        env.pop(PLUGIN_WATCH, None)
    if not env:
        data.pop("env")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def status_command(claude_dir: Path, remove: bool, backup: bool) -> None:
    """/carpool:status for a `carpool install` without the plugin (the plugin brings its own): Claude Code names a
    command in commands/carpool/ carpool:<file>. Removed again by uninstall, or when the plugin takes over."""
    target = claude_dir / "commands" / "carpool" / "status.md"
    try:
        ours = files("carpool").joinpath("_commands", "status.md").read_bytes()
    except (FileNotFoundError, ModuleNotFoundError, OSError):
        ours = (COMMANDS / "status.md").read_bytes()
    if remove:
        if target.is_file() and target.read_bytes() == ours:
            target.unlink()
            for d in (target.parent, target.parent.parent):
                try:
                    d.rmdir()
                except OSError:
                    break
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    change_file(target, target.read_bytes() if target.is_file() else None, ours, backup)


def install_source():
    """What a fresh machine would install to get this same Carpool: a pinned Git URL, the package name, or None when
    this copy exists only on this machine (a local checkout)."""
    from importlib import metadata

    try:
        raw = metadata.distribution("carpool-agents").read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return None
    if not raw:  # installed from a package index, unless this is a source tree's own metadata
        path = getattr(metadata.distribution("carpool-agents"), "_path", None)
        return None if path is None or str(path).endswith(".egg-info") else "carpool-agents"
    info = json.loads(raw)
    vcs = info.get("vcs_info") or {}
    if vcs.get("vcs") == "git" and vcs.get("commit_id"):
        return f"git+{info['url']}@{vcs['commit_id']}"
    return None


def open_chats_note(settings: dict, environ=None) -> str:
    """How chats already open get Carpool: the plugin loads into a running chat with /reload-plugins, which costs no
    model tokens and keeps the conversation; after that the band reloads its chat itself whenever a newer build is
    installed (hooks/register.tsx reloadForNewer). Over a remote connection (a cloud chat, Remote Control) Claude Code
    offers no /reload-plugins: there new chats get it from the environment's setup script, and a chat already open
    takes it as a mod (scripts/session-band.sh), which Carpool's own copy keeps updated (scripts/follow.sh)."""
    from . import claude_settings

    environ = os.environ if environ is None else environ
    if environ.get("CLAUDE_CODE_REMOTE") == "true":
        return ("claude: new cloud chats get Carpool from the environment's setup script; for a chat already open "
                "(no /reload-plugins over a remote connection), ask it to load the plugin-authoring skill and run "
                "bash /opt/carpool/scripts/session-band.sh: the band loads as a mod when that turn ends")
    if claude_settings.plugin_enabled(settings):
        return ("claude: chats already open: type /reload-plugins once in each (no model tokens, the chat is kept); "
                "from then on each one updates itself when Carpool updates")
    return ("claude: for the band in every chat, open ones too: claude plugin marketplace add nmayp/carpool && "
            "claude plugin install carpool@carpool, then /reload-plugins once in each open chat (no model tokens)")


def cloud_note(environ=None):
    """In a Claude Code cloud session the container, and these settings, are thrown away: say what keeps them."""
    environ = os.environ if environ is None else environ
    if environ.get("CLAUDE_CODE_REMOTE") != "true":
        return ""
    source = install_source()
    if source is None:
        return ("claude: cloud session. These settings last only as long as this container, and this Carpool is a "
                "local checkout a new container cannot install. Push or publish it, then add to the environment's "
                "setup script: pip install <that source> && carpool install")
    return ("claude: cloud session. These settings last only as long as this container. To keep Carpool in every "
            f"session, add to the environment's setup script: pip install {shlex.quote(source)} && carpool install")


def setup_agents(selected, remove=False, backup=True, *, status_line=False, skill=True, session=False, trim=False):
    if (status_line or session or trim) and selected != ["claude"]:
        raise ValueError("--status-line, session settings and --trim require --agent claude")
    if (status_line or session or trim) and os.name == "nt":
        raise ValueError("configure the Claude Code status line and hooks manually on Windows")
    if trim and not session and not remove:
        raise ValueError("--trim needs the session settings")
    known = agents(Path.home())
    names = selected or [
        name for name, agent in known.items()
        if shutil.which(agent.executable) or agent.config.exists()
        or (name == "claude" and agent.skill.parent.is_dir())
        or (name != "claude" and agent.config.parent.is_dir())
        or (remove and (agent.skill / "carpool/SKILL.md").exists())
    ]
    if not names:
        raise ValueError("no supported agents found; specify one with --agent")
    executable_name = "carpool-mcp.exe" if os.name == "nt" else "carpool-mcp"
    executable = Path(sys.executable).with_name(executable_name)
    if not executable.is_file():
        found = shutil.which("carpool-mcp")
        if found is None:
            raise ValueError("carpool-mcp is not installed")
        executable = Path(found)
    skill_file = files("carpool").joinpath("_skill", "SKILL.md")
    if not skill_file.is_file():
        # Editable installs keep the plugin's skill in its source directory.
        skill_file = Path(__file__).resolve().parents[1] / "skills/carpool/SKILL.md"
    skill_bytes = skill_file.read_bytes()
    failed = False
    for name in dict.fromkeys(names):
        try:
            status_path = known[name].skill.parent / "settings.json"
            record = record_file = None
            if status_line or session:
                before = read_config(status_path)
                after, status_owned = claude_status_settings(before, remove) if status_line else (before, True)
            if session:
                after, record, record_file = session_settings(status_path, after, remove, trim, backup)
                from . import claude_settings
                if claude_settings.plugin_enabled(json.loads(after) if after else {}):
                    skill = False  # the plugin brings the skill and its hooks
            from . import claude_settings
            upgrade = name == "claude" and claude_settings.record_path().is_file()  # an earlier `carpool install`
            configure_agent(name, known[name], str(executable.absolute()), skill_bytes, remove, backup, skill,
                            upgrade)
            if status_line or session:
                change_file(status_path, before, after, backup)
            if session and name == "claude":
                status_command(known[name].skill.parent, remove or not skill, backup)
            if session and record is not None:
                record_file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                change_file(record_file, read_config(record_file), json.dumps(record, indent=1).encode(), False)
            elif session and record_file is not None and record_file.is_file():
                record_file.unlink()
        except (OSError, ValueError) as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            failed = True
        else:
            print(f"{name}: {'removed carpool' if remove else 'configured carpool'}")
            if session and remove:
                from . import plan

                if plan.remove():
                    print("claude: removed the plan from carpool plan --apply (its realized log is kept)")
            if session and record is not None:
                added = ", ".join(record["hooks"]) or "none (the plugin has them)"
                cache = "5-minute cache while recent sessions favour it" if record["cache_managed"] else \
                    "cache left to your own setting"
                print(f"claude: hooks {added}; {cache}" + ("; shorter startup tool list" if trim else "") +
                      ". Restart Claude Code to use them.")
                print(open_chats_note(json.loads(after) if after else {}))
                try:  # the plan from your own history: per project for `carpool code`, all projects for this
                    from . import plan

                    for pol in plan.auto(force=True):
                        print(f"claude: plan for {pol.workflow.split(':', 1)[1]}: "
                              f"{pol.plan[len('session:'):].replace('+', ', ')} in {pol.rollout_pct:.0f}% of sessions"
                              + (f" ({pol.trial} on trial)" if pol.trial else ""))
                except (OSError, ValueError) as exc:
                    print(f"claude: no plan from history ({exc})", file=sys.stderr)
                note = cloud_note()
                if note:
                    print(note)
            if status_line and not remove:
                if status_owned:
                    print("claude: start a new session to use the Carpool tools and see live tokens")
                else:
                    print("claude: existing status line kept. To show tokens, add "
                          "'carpool session status --claude-statusline' to your script.")
    return int(failed)

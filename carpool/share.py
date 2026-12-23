"""`carpool share`: put Carpool's start-up trim in a project, so everyone who starts there gets it without installing.

Claude Code reads a project's committed `.claude/settings.json` in every clone, and its deny rules apply at once. It
reads the file only when it starts in the folder that holds it, so a session started in a subfolder is unchanged. This
writes the trim there (rarely used tools left out, long skill descriptions cut) with a small folder that says what
changed, what was measured and how to turn it off. One line tells each person once per clone. The line goes to the
person, never to the model, and nothing is sent anywhere.

A teammate cannot bring a denied tool back with a personal allow rule, because deny always wins. So the default is a
preview, a tool your own chats used here in the last 30 days stays in, `--keep-tools` leaves every tool in, and the
folder's README gives the one-person way out.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from . import claude_settings, code
from . import startup_audit as sa

FOLDER = Path(".claude/carpool")
SETTINGS = Path(".claude/settings.json")
MARK = "carpool-note-shown"
MENTIONED = "carpool-share-mentioned"
SOURCE = "git+https://github.com/nmayp/carpool.git"
OPT_OUT = "claude --setting-sources user,local"
HOOK = {"hooks": [{"type": "command", "command": 'sh "$CLAUDE_PROJECT_DIR/.claude/carpool/note.sh"', "timeout": 5}]}

NOTE = """#!/bin/sh
# One line for each person, once per clone. Claude Code shows it to you and does not pass it to the model.
[ "$CLAUDE_CODE_REMOTE" = "true" ] && exit 0  # a cloud session is a new clone every time: it would repeat
cd "$CLAUDE_PROJECT_DIR" 2>/dev/null || exit 0
dir=$(git rev-parse --git-common-dir 2>/dev/null) || exit 0
[ -e "$dir/{mark}" ] && exit 0
: > "$dir/{mark}" 2>/dev/null || exit 0
cat <<'JSON'
{message}
JSON
"""

README = """# Carpool in this project

[Carpool](https://github.com/nmayp/carpool) is a free, open-source tool. Someone on this project added it with
`carpool share`. You don't need to install anything.

## What it changes

{changes}

These settings are in `.claude/settings.json` and apply when Claude Code starts in this project's top folder. `note.sh` tells each person once. Nothing is sent anywhere.

## What it saves

{measured}{expect}

## Turn it off

- **Only for you, one session:** `{opt_out}`. This skips all of this project's shared settings, not only Carpool's.
- **For everyone:** `uvx --from {source} carpool share --undo`, then commit. It takes back only what it added.

{deny_note}## Use it in another project

Run this in that project's folder. It shows the change first and writes nothing until you add `--apply`.

```sh
uvx --from {source} carpool share
```
"""


def root(cwd=None) -> Path:
    cwd = Path.cwd() if cwd is None else Path(cwd)
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True,
                         check=False)
    if out.returncode:
        raise ValueError("run this inside a git project: the settings reach your team through a commit")
    return Path(out.stdout.strip())


def _read(path: Path):
    return path.read_bytes() if path.is_file() else None


def used_here(project: Path) -> list[str]:
    """The trim's tools that this person's own chats in this project used in the last 30 days, read on this machine."""
    used = sa.history(code.project_dir(project))["used"]
    return [t for t in code.TRIM_DENY if ("tool", t) in used]


def _people(project: Path, days: int = 90) -> int:
    out = subprocess.run(["git", "log", f"--since={days} days ago", "--format=%ae"], cwd=project, capture_output=True,
                         text=True, check=False).stdout
    authors = {a.strip().lower() for a in out.splitlines()}
    return len({a for a in authors if a and "[bot]" not in a and "noreply@anthropic" not in a})


def mention(project: Path) -> str:
    """One line, once per clone, where other people also commit and the trim is not shared yet. Else an empty string."""
    git = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=project, capture_output=True, text=True,
                         check=False)
    mark = project / git.stdout.strip() / MENTIONED
    if git.returncode or mark.exists() or (project / FOLDER / "added.json").exists():
        return ""
    people = _people(project)
    if people < 2:
        return ""
    mark.touch()
    return (f"{people} people committed to this project in the last 90 days. `carpool share` can give them the smaller "
            "start-up block with nothing to install; it shows the change first. (Said once per project.)")


def propose(before, *, keep: Sequence[str] = (), note=True):
    """(settings bytes after, record of what was added). Only the trim, less the tools in `keep`, and the note."""
    after, record = claude_settings.add(before, trim=True, cache=False, entries={"SessionStart": HOOK} if note else {})
    kept = [t for t in record["deny"] if t in keep]
    if kept:
        after = claude_settings.remove(after, {"deny": kept})
        record["deny"] = [t for t in record["deny"] if t not in kept]
    return after, record


def measure(settings: bytes, claude: Sequence[str] = ("claude",), timeout: float = 90) -> dict:
    """First-request characters for someone with an empty Claude Code setup, without and with these settings.

    Runs in temporary folders against a stand-in on this machine: no project file is read and no model is called.
    """
    got = {}
    shared = {k: v for k, v in json.loads(settings).items() if k in ("permissions", "skillListingMaxDescChars")}
    for arm in ("without", "with"):
        with tempfile.TemporaryDirectory() as tmp:
            home, work = Path(tmp, "home"), Path(tmp, "work")
            home.mkdir()
            (work / ".claude").mkdir(parents=True)
            if arm == "with":
                (work / SETTINGS).write_text(json.dumps(shared))
            env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
            env.update(HOME=str(home), USERPROFILE=str(home), ANTHROPIC_API_KEY=sa.DUMMY_KEY)
            body, _ = sa.capture(claude, cwd=str(work), env=env, timeout=timeout)
            got[arm] = {"chars": len(json.dumps(body)), "tools": sorted(t["name"] for t in body["tools"])}
    got["smaller"] = 1 - got["with"]["chars"] / got["without"]["chars"]
    return got


def _changes(record) -> list[str]:
    out = []
    if record["deny"]:
        out.append(f"leaves out {len(record['deny'])} rarely used Claude Code tool{'s' * (len(record['deny']) > 1)} ({', '.join(record['deny'])})")
    if record["skill_chars"]:
        out.append(f"cuts each skill's description to {code.TRIM_SETTINGS['skillListingMaxDescChars']} characters "
                   "in the list Claude reads")
    return out


def files(record, measured=None) -> dict[str, str]:
    """The folder's text files, by name."""
    changes = _changes(record)
    message = {"systemMessage": f"Carpool is on in this project. It {' and '.join(changes)}, so each request is "
                                "smaller. How to turn it off or use it elsewhere: .claude/carpool/README.md"}
    text = (f"With an empty Claude Code setup, the first request went from {measured['without']['chars']:,} to "
            f"{measured['with']['chars']:,} characters, {measured['smaller']:.0%} smaller. Yours differs with your "
            "plugins and skills.\n" if measured else "")
    expect = ("The saving is largest in short chats. In Carpool's own test on short coding tasks, a trim like this cost "
              "19.8% less per\nsolved task (90% range 9.4% to 32.5%). On long chats it projects only about 1.8%."
              if record["deny"] else "Only skill descriptions are shorter here, so expect a small saving. Its effect on "
              "cost was not measured on its own.")
    deny = ("A personal allow rule does not bring a left-out tool back, because deny rules always win. If your team needs "
            "one of\nthem, remove it from `permissions.deny`, or run `carpool share --undo` and then `carpool share "
            "--keep-tools --apply`.\n\n" if record["deny"] else "")
    return {"README.md": README.format(changes="\n".join(f"- It {c}." for c in changes), measured=text, expect=expect,
                                       source=SOURCE, opt_out=OPT_OUT, deny_note=deny),
            "note.sh": NOTE.format(mark=MARK, message=json.dumps(message)),
            "added.json": json.dumps({"added": record}, indent=2) + "\n"}


def apply(project: Path, *, keep: Sequence[str] = (), note=True, measured=None) -> dict:
    folder = project / FOLDER
    if (folder / "added.json").is_file():
        raise ValueError("Carpool is already shared in this project; `carpool share --undo` takes it back")
    path = project / SETTINGS
    before = _read(path)
    after, record = propose(before, keep=keep, note=note)
    if not _changes(record):
        raise ValueError("this project's settings already have the trim: nothing to add")
    record["created"] = before is None
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files(record, measured).items():
        if name != "note.sh" or note:
            (folder / name).write_text(text, encoding="utf-8")
    path.write_bytes(after)
    return record


def undo(project: Path) -> dict:
    folder, path = project / FOLDER, project / SETTINGS
    added = _read(folder / "added.json")
    if added is None:
        raise ValueError("nothing to undo: this project has no .claude/carpool/added.json")
    record = json.loads(added)["added"]
    before = _read(path)
    after = claude_settings.remove(before, record)
    if record.get("created") and after is not None and json.loads(after) == {}:
        path.unlink()
    elif after is not None:
        path.write_bytes(after)
    shutil.rmtree(folder)
    return record


def ignored(project: Path) -> bool:
    """True when git would leave the settings out of a commit, so teammates would never get them."""
    return subprocess.run(["git", "check-ignore", "-q", str(SETTINGS)], cwd=project, check=False).returncode == 0


def render(record, measured, used: Sequence[str] = ()) -> str:
    lines = ["Everyone who starts Claude Code in this project's top folder would get this, with nothing to install:"]
    lines += [f"  - it {c}" for c in _changes(record)]
    if used:
        lines.append(f"Left in because your chats here used {'it' if len(used) == 1 else 'them'} in the last 30 days: "
                     f"{', '.join(used)}.")
    if measured:
        lines.append(f"First request with an empty setup: {measured['without']['chars']:,} to "
                     f"{measured['with']['chars']:,} characters ({measured['smaller']:.0%} smaller). Measured on this "
                     "machine with no model call.")
    lines.append("Long chats save much less than short ones.")
    if record["deny"]:
        lines.append("A teammate cannot bring those tools back alone. Use --keep-tools to leave them all in.")
    return "\n".join(lines)

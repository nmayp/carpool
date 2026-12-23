"""`carpool share` puts the trim in a project, says so once to each person, and takes back exactly what it added."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

from carpool import cli, code, share

TEAM = {"permissions": {"deny": ["Read(./.env)", "Workflow"]}, "env": {"TEAM": "x"}}
MEASURED = {"without": {"chars": 50_000, "tools": []}, "with": {"chars": 30_000, "tools": []}, "smaller": 0.4}


@pytest.fixture
def project(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def _settings(project):
    return json.loads((project / share.SETTINGS).read_text())


def test_share_then_undo_restores_the_teams_settings(project):
    (project / ".claude").mkdir()
    (project / share.SETTINGS).write_text(json.dumps(TEAM))
    record = share.apply(project, measured=MEASURED)
    s = _settings(project)
    assert s["env"] == TEAM["env"] and s["permissions"]["deny"][:2] == TEAM["permissions"]["deny"]
    assert set(code.TRIM_DENY) <= set(s["permissions"]["deny"]) and "Workflow" not in record["deny"]
    assert s["skillListingMaxDescChars"] == 150 and list(s["hooks"]) == ["SessionStart"]
    assert "FORCE_PROMPT_CACHING_5M" not in s["env"]  # a cache choice is personal, never a team's
    share.undo(project)
    assert _settings(project) == TEAM and not (project / share.FOLDER).exists()


def test_undo_removes_a_settings_file_that_share_created_and_keeps_later_edits(project):
    share.apply(project)
    share.undo(project)
    assert not (project / share.SETTINGS).exists()
    share.apply(project)
    s = _settings(project)
    s["model"] = "opus"
    (project / share.SETTINGS).write_text(json.dumps(s))
    share.undo(project)
    assert _settings(project) == {"model": "opus"}


def test_keep_tools_denies_nothing_and_does_not_borrow_the_trims_result(project):
    record = share.apply(project, keep=code.TRIM_DENY)
    assert record["deny"] == [] and "permissions" not in _settings(project)
    text = (project / share.FOLDER / "README.md").read_text()
    assert "19.8%" not in text and "leaves out" not in text


def test_nothing_is_written_twice_or_without_a_change(project):
    share.apply(project)
    with pytest.raises(ValueError, match="already shared"):
        share.apply(project)
    share.undo(project)
    (project / ".claude").mkdir(exist_ok=True)
    (project / share.SETTINGS).write_text(json.dumps(code.TRIM_SETTINGS))
    with pytest.raises(ValueError, match="nothing to add"):
        share.apply(project)


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("sh"), reason="needs a POSIX shell")
def test_the_note_is_for_the_person_once_per_clone(project):
    share.apply(project, measured=MEASURED)
    script = ["sh", str(project / share.FOLDER / "note.sh")]
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(project)}
    cloud = subprocess.run(script, env={**env, "CLAUDE_CODE_REMOTE": "true"}, capture_output=True, text=True,
                           check=False)
    assert cloud.returncode == 0 and cloud.stdout == ""
    first = subprocess.run(script, env=env, capture_output=True, text=True, check=True)
    said = json.loads(first.stdout)
    assert list(said) == ["systemMessage"]  # nothing for the model: no additionalContext, no decision
    assert "Workflow" in said["systemMessage"] and "README.md" in said["systemMessage"]
    assert subprocess.run(script, env=env, capture_output=True, text=True, check=True).stdout == ""


def test_cli_previews_by_default_and_warns_when_git_ignores_the_file(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    monkeypatch.setattr(share, "measure", lambda *a, **k: MEASURED)
    cli.main(["share"])
    assert "Nothing written" in capsys.readouterr().out and not (project / ".claude").exists()
    (project / ".gitignore").write_text(".claude/\n")
    cli.main(["share", "--apply"])
    out = capsys.readouterr().out
    assert "40% smaller" in out and "will not reach them" in out and (project / share.SETTINGS).is_file()
    cli.main(["share", "--undo"])
    assert not (project / share.FOLDER).exists()


def test_it_needs_a_git_project(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(ValueError, match="git project"):
        share.root(tmp_path)


def test_a_tool_the_project_uses_stays_in(project, monkeypatch, capsys, tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    monkeypatch.chdir(project)
    logs = code.project_dir(project)
    logs.mkdir(parents=True)
    call = {"message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Workflow", "input": {}}]}}
    (logs / "a.jsonl").write_text(json.dumps(call))
    cli.main(["share", "--apply", "--no-measure"])
    assert "Workflow." in capsys.readouterr().out
    assert _settings(project)["permissions"]["deny"] == ["ScheduleWakeup", "ReportFindings", "ListAgents"]


def _commit(project, email):
    subprocess.run(["git", "-c", "user.name=x", "-c", f"user.email={email}", "commit", "-q", "--allow-empty", "-m", "x"],
                   cwd=project, check=True)


def test_share_is_mentioned_once_and_only_where_other_people_commit(project):
    _commit(project, "a@example.invalid")
    _commit(project, "1+dependabot[bot]@example.invalid")
    assert share.mention(project) == ""
    _commit(project, "b@example.invalid")
    assert share.mention(project).startswith("2 people")
    assert share.mention(project) == ""


def test_share_is_not_mentioned_where_it_is_already_on(project):
    _commit(project, "a@example.invalid")
    _commit(project, "b@example.invalid")
    share.apply(project)
    assert share.mention(project) == ""

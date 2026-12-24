"""Every skill folder must load in Claude Code, and the job-named ones must not make a chat start larger."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted(path.parent for path in (ROOT / "skills").glob("*/SKILL.md"))


def front_matter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    block = text[4 : text.index("\n---\n", 4)]
    return dict(line.split(": ", 1) for line in block.splitlines())


@pytest.mark.parametrize("skill", SKILLS, ids=lambda path: path.name)
def test_skill_name_matches_its_folder(skill: Path) -> None:
    fields = front_matter(skill / "SKILL.md")
    assert fields["name"] == skill.name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", skill.name) and len(skill.name) <= 64
    assert 0 < len(fields["description"]) <= 1024
    if skill.name != "carpool":  # plain YAML, so strict readers load it too
        assert ": " not in fields["description"] and " #" not in fields["description"]


@pytest.mark.parametrize("skill", [path for path in SKILLS if path.name != "carpool"], ids=lambda path: path.name)
def test_job_named_skill_adds_nothing_to_the_start(skill: Path) -> None:
    fields = front_matter(skill / "SKILL.md")
    assert fields.get("disable-model-invocation") == "true"
    body = (skill / "SKILL.md").read_text(encoding="utf-8")
    for command in re.findall(r"!`([^`]+)`", body):
        assert f"Bash({command})" in fields["allowed-tools"]


def test_job_named_helper_uses_the_same_launch_text() -> None:
    fence = re.compile(r"exactly this prompt[^\n]*\n\s*```\n(.*?)\n\s*```", re.S)
    command = fence.findall((ROOT / "commands/helper.md").read_text(encoding="utf-8"))
    skill = fence.findall((ROOT / "skills/claude-code-reuse-one-subagent-instead-of-one-per-task/SKILL.md").read_text(encoding="utf-8"))
    assert len(command) == 1 and command == skill

"""The one-helper schedule in the skill and in /carpool:helper must agree: one launch text, every task in the launch."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/carpool/SKILL.md"
COMMAND = ROOT / "commands/helper.md"
FENCE = re.compile(r"exactly this prompt[^\n]*\n\s*```\n(.*?)\n\s*```", re.S)
# every part of the schedule: helper type, effort, one launch text, retries by SendMessage, size
SKILL_STEPS = ["general-purpose", "`effort: low`", "byte for byte", "SendMessage", "at most twice", "6 tasks"]
COMMAND_STEPS = ["general-purpose", "`effort: low`", "byte for byte", "SendMessage", "at most twice", "6 tasks"]


def launch_text(text):
    found = FENCE.findall(text)
    if len(found) != 1:
        raise ValueError(f"expected one launch prompt, found {len(found)}")
    return "\n".join(line.strip() for line in found[0].splitlines())


def problems(skill, command):
    try:
        a, b = launch_text(skill), launch_text(command)
    except ValueError as exc:
        return [str(exc)]
    out = [] if a == b else ["launch texts differ"]
    if re.search(r"[$<>{}\[\]]|\d", a):
        out.append("launch text has per-run text")
    out += [f"skill misses {s}" for s in SKILL_STEPS if s not in skill]
    out += [f"command misses {s}" for s in COMMAND_STEPS if s not in command]
    return out


def test_skill_and_command_carry_the_measured_schedule():
    assert problems(SKILL.read_text(), COMMAND.read_text()) == []


def test_the_schedule_check_rejects_drift():
    skill, command = SKILL.read_text(), COMMAND.read_text()
    assert problems(skill, command.replace("one short line per task.", "one line per task.")) == ["launch texts differ"]
    dated = "one short line per task. Today is 2026-12-10."
    assert problems(skill.replace("one short line per task.", dated), command.replace("one short line per task.", dated)) == [
        "launch text has per-run text"]
    assert problems(skill.replace("`effort: low`", "default effort"), command) == ["skill misses `effort: low`"]
    assert problems(skill, command.replace("at most twice", "until they pass")) == ["command misses at most twice"]
    assert problems(skill.replace("exactly this prompt", "this prompt"), command)[0].startswith("expected one")


def test_hook_notes_point_to_the_schedule():
    import importlib.util

    for hook in ("prompt_hint", "fanout_hint"):
        spec = importlib.util.spec_from_file_location(hook, ROOT / "hooks" / f"{hook}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert "helper in turn (carpool skill, section 6)" in module.NOTE, hook
        assert "do them yourself" in module.NOTE or "done yourself" in module.NOTE, hook  # do not push users toward helpers


def test_the_skill_says_what_the_public_check_found_about_not_delegating():
    skill = " ".join(SKILL.read_text().split())
    assert "do them yourself, or give one helper all of them" in skill
    assert "cheapest way" in skill and "$0.0435" in skill and "still costs 50% more than not delegating" in skill

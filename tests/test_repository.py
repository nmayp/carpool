"""Check tracked files without printing potentially sensitive matches in CI."""
from pathlib import Path
import re
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
SECRET = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|"
    rb"\b(?:sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}|gh[pousr]_[a-zA-Z0-9]{36,}|github_pat_[\w]{40,})\b"
)
INTERNAL = re.compile(
    rb"(?i)\b(?:handoff between accounts|what \w+ decides|"
    rb"\w+'s (?:subscription|go-ahead)|repos/[^/\s]+/[^/\s]+/traffic/(?:views|clones))\b"
)


def problem(path, data):
    if path.parts[0] in {".private", "outreach", ".agents"} or path.parts[:2] == ("docs", "drafts"):
        return "private workspace"
    if path.name in {".env", "HANDOFF.md", "outreach-posts.md"} or (
        path.name.startswith(".env.") and path.name != ".env.example"
    ):
        return "private file"
    if len(data) > 1_000_000 and path.suffix.lower() in {".jsonl", ".json", ".log", ".csv", ".md"}:
        return "large report or data file"
    if SECRET.search(data):
        return "possible credential"
    if path.suffix in {".md", ".json", ".jsonl"} and INTERNAL.search(data):
        return "internal note"


def test_tracked_files():
    if not (ROOT / ".git").exists():
        pytest.skip("the tracked-file inventory requires a Git checkout")
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    failures = []
    for name in filter(None, names):
        path = ROOT / name
        if not path.is_symlink() and path.is_file():
            reason = problem(Path(name), path.read_bytes())
            if reason:
                failures.append(f"{name} ({reason})")
    assert not failures, failures


def test_repository_guard_examples():
    assert problem(Path("report.json"), b"sk-" + b"x" * 40) == "possible credential"
    assert problem(Path("notes.md"), b"handoff between accounts") == "internal note"
    assert problem(Path("data.jsonl"), b" " * 1_000_001) == "large report or data file"
    assert problem(Path(".env.local"), b"") == "private file"
    assert problem(Path("outreach/draft.md"), b"") == "private workspace"
    assert problem(Path(".env.example"), b"API_KEY=") is None

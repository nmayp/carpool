"""JSON Lines helpers.

A JSONL file is split on "\\n" only. str.splitlines() also splits on U+2028, U+2029, U+0085 and others, which are
legal inside a JSON string, so it cuts valid records in half (real WildChat text lost 2 lines this way).
"""
from __future__ import annotations

from pathlib import Path


def lines(text: str) -> list[str]:
    """The non-empty lines of a JSONL document, split on newline characters only."""
    return [l for l in text.replace("\r\n", "\n").split("\n") if l.strip()]


def read_lines(path) -> list[str]:
    return lines(Path(path).read_text(encoding="utf-8"))

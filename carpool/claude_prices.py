"""Claude's list prices, from platform.claude.com/docs/en/about-claude/pricing (read 2026-12-23).

Every model writes the 5-minute cache at 1.25 times its input price, the hour-long cache at 2 and outputs at 5. A cache
read costs 0.025 of input on Claude Fable and Mythos 5.1 and 5.2, 0.05 on Claude Opus and Sonnet 5.5 and 5.6, and the
standard 0.1 on every other model. hooks/register.tsx (readRatio) holds the same read table for the band.
"""
from __future__ import annotations

import re
from typing import Optional

W5, W1, OUT = 1.25, 2.0, 5.0
STANDARD_READ = 0.1

# A model id as Claude Code, Bedrock or Vertex report it, matched without a date stamp; a version is never followed by
# another digit or version part ("claude-opus-5" is not "claude-opus-5-5").
_END = r"(?![-.]?[0-9])"
_READ = [(re.compile(r"claude-(fable|mythos)-5-[12]" + _END), 0.025),
         (re.compile(r"claude-(opus|sonnet)-5-[56]" + _END), 0.05)]
# Base input price in dollars per million tokens. Claude Haiku 5.5's is for prompts of 100,000 tokens or fewer; a longer
# prompt (cache reads and writes included) pays five times as much on every part of that request.
_INPUT = [(re.compile(p + _END), usd) for p, usd in (
    (r"claude-(fable|mythos)-5-2", 8.0),
    (r"claude-(fable|mythos)-5(-1)?", 10.0),
    (r"claude-opus-5-[56]", 4.0),
    (r"claude-opus-(5|4-[5-8])", 5.0),
    (r"claude-opus-4(-[01])?", 15.0),  # "claude-opus-4-0" is Claude Opus 4's alias
    (r"claude-sonnet-5(-[56])?", 2.0),
    (r"claude-sonnet-4(-[056])?", 3.0),
    (r"claude-haiku-5-5", 0.10),
    (r"claude-haiku-4-5", 1.0),
)]
HAIKU_LONG = 100_000


def _id(model: Optional[str]) -> str:
    return re.sub(r"[-@][0-9]{8}", "", str(model or "").lower())


def read_ratio(model: Optional[str]) -> float:
    """A cache read's list price as a share of the model's input price: 0.1 for a model the table does not name."""
    m = _id(model)
    return next((r for pat, r in _READ if pat.search(m)), STANDARD_READ)


def input_usd(model: Optional[str], prompt_tokens: int = 0) -> Optional[float]:
    """The model's base input price in dollars per token for a request whose prompt holds `prompt_tokens` (input,
    cache reads and cache writes); None for a model the table does not name."""
    m = _id(model)
    usd = next((u for pat, u in _INPUT if pat.search(m)), None)
    if usd is None:
        return None
    if usd == 0.10 and prompt_tokens > HAIKU_LONG and "haiku-5-5" in m:
        usd *= 5
    return usd / 1e6

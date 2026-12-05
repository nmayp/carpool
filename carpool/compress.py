"""Optional context compression for long records. Stdlib only.

`extractive(ratio)` keeps the sentences of a record that share the most terms with the instructions and
schema field names (plus every sentence with a number when `keep_numbers`), up to `ratio` of the original
length, in their original order. It is a plain baseline: no model, no learned importance. For learned
compression, `llmlingua(rate)` wraps Microsoft's LLMLingua if you install it (`pip install llmlingua`);
the wrapper was checked with LLMLingua-2 on CPU (docs/reference/BENCHMARKS.md), but carpool's test suite does not
install it.

Compression only ever applies to a record's first attempt (see `carpool.extract`): retries send the
original text, and checks such as `grounded` always look at the original, so a value the compressor cut
cannot pass as grounded. Measure it with `carpool replay`: on the simulated model it cost more in retries
than it saved; live, LLMLingua-2 on long contracts saved 67% at 5x the elapsed time (docs/reference/BENCHMARKS.md).
"""
from __future__ import annotations

import re
from typing import Callable

from .compact import stems

Compressor = Callable[[str, str], str]


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;])\s+|\n+", text) if s.strip()]


def extractive(ratio: float = 0.5, extra_terms: str = "", keep_numbers: bool = False,
               min_chars: int = 400) -> Compressor:
    if not 0 < ratio <= 1:
        raise ValueError("ratio must be in (0, 1]")

    def compress(text: str, instructions: str) -> str:
        if len(text) <= min_chars:
            return text
        sents = _sentences(text)
        q = stems(instructions + " " + extra_terms)
        scored = []
        for i, s in enumerate(sents):
            score = len(q & stems(s)) + (100 if keep_numbers and re.search(r"\d", s) else 0)
            scored.append((score, -i, s))
        budget = ratio * len(text)
        keep, used = set(), 0
        for score, neg_i, s in sorted(scored, reverse=True):
            if used + len(s) > budget and keep:
                continue
            keep.add(-neg_i)
            used += len(s) + 1
        return " ".join(s for i, s in enumerate(sents) if i in keep)

    compress.__name__ = f"extractive({ratio})"
    return compress


def llmlingua(rate: float = 0.5, **kw) -> Compressor:  # pragma: no cover - needs the optional package
    try:
        from llmlingua import PromptCompressor
    except ImportError as e:
        raise ImportError("llmlingua is not installed: pip install llmlingua") from e
    pc = PromptCompressor(**kw)

    def compress(text: str, instructions: str) -> str:
        return pc.compress_prompt(text, instruction=instructions, rate=rate)["compressed_prompt"]

    compress.__name__ = f"llmlingua({rate})"
    return compress

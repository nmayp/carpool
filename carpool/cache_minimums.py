"""Minimum cacheable prompt length per model, for provider prompt caching.

A prefix shorter than the model's minimum is sent normally and NOT cached, with no error: the response
reports cache_creation_input_tokens = cache_read_input_tokens = 0. The table is the one place these
numbers live; check it against the source before relying on it.

Source (Anthropic prompt caching docs, "Cache limitations"), read 2026-11-28:
https://platform.claude.com/docs/en/build-with-claude/prompt-caching
(https://docs.claude.com/en/docs/build-with-claude/prompt-caching redirects there).
Applies to the Claude API; Amazon Bedrock has its own list. Other providers: not listed (returns None).
"""
from __future__ import annotations

from typing import Optional

CACHE_MIN_SOURCE = "https://platform.claude.com/docs/en/build-with-claude/prompt-caching"

# model-name prefix -> minimum cacheable tokens. Longest matching prefix wins.
ANTHROPIC_MIN_CACHE_TOKENS: dict[str, int] = {
    "claude-fable-5": 512, "claude-mythos-5": 512, "claude-opus-5": 512,       # 5, 5.1, 5.2, 5.5
    "claude-sonnet-5-5": 512, "claude-haiku-5-5": 512,
    "claude-sonnet-5": 1024, "claude-sonnet-4": 1024, "claude-opus-4-8": 1024, "claude-opus-4-1": 1024,
    "claude-opus-4-0": 1024, "claude-opus-4-20": 1024,
    "claude-opus-4-7": 2048, "claude-mythos-preview": 2048,
    "claude-opus-4-6": 4096, "claude-opus-4-5": 4096, "claude-haiku-4-5": 4096,
}


def min_cache_tokens(model: str) -> Optional[int]:
    """Minimum cacheable prompt tokens for an Anthropic model name (also accepts "anthropic:<model>"
    specs and a dated suffix), or None if the model is not in the table."""
    m = model.split(":", 1)[1] if model.startswith("anthropic:") else model
    best = max((p for p in ANTHROPIC_MIN_CACHE_TOKENS if m.startswith(p)), key=len, default=None)
    return ANTHROPIC_MIN_CACHE_TOKENS[best] if best else None


def cache_note(model: str, prefix_tokens: int) -> str:
    """A note for cache rows when the shared prefix is under the model's minimum ('' otherwise)."""
    need = min_cache_tokens(model)
    if need is None or prefix_tokens >= need:
        return ""
    return (f"shared prefix is about {prefix_tokens} tokens (chars/4 estimate), under {model}'s {need}-token "
            f"minimum for prompt caching: the provider will not cache it, so cache rows should equal "
            f"plain grouped (source: {CACHE_MIN_SOURCE})")

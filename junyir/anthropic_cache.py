"""Anthropic conversation caching without changing message or tool content."""
from __future__ import annotations

from .cache_minimums import min_cache_tokens

CACHE_CONVERSATION = "cache-conversation"


def has_cache_control(value) -> bool:
    if isinstance(value, dict):
        return "cache_control" in value or any(has_cache_control(item) for item in value.values())
    if isinstance(value, list):
        return any(has_cache_control(item) for item in value)
    return False


def cache_conversation(body):
    """Use the provider's moving breakpoint after a substantial local tool result."""
    model = body.get("model")
    minimum = min_cache_tokens(model) if isinstance(model, str) else None
    messages = body.get("messages")
    if (minimum is None or not isinstance(messages, list) or not messages
            or has_cache_control(body) or body.get("context_management") is not None):
        return body
    result_chars = 0
    result_turns = 0
    for msg in messages:
        if not isinstance(msg, dict):
            return body
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        has_result = False
        for block in content:
            if not isinstance(block, dict):
                return body
            kind = block.get("type", "")
            if not isinstance(kind, str) or kind == "server_tool_use" or kind.endswith("_tool_result"):
                return body
            if msg.get("role") == "user" and kind == "tool_result" and not block.get("is_error"):
                has_result = True
                result = block.get("content")
                if isinstance(result, str):
                    result_chars += len(result)
                elif isinstance(result, list):
                    result_chars += sum(len(b["text"]) for b in result if isinstance(b, dict)
                                        and b.get("type") == "text" and isinstance(b.get("text"), str))
        result_turns += has_result
    output = body.get("output_config")
    tool_choice = body.get("tool_choice")
    final_answer = (isinstance(output, dict) and output.get("format") is not None
                    or isinstance(tool_choice, dict) and tool_choice.get("type") == "none")
    if result_turns == 1 and final_answer:
        return body  # A single tool round followed by an answer can end before a cache write pays back.
    # This coarse minimum avoids writing caches for brief prompts and small tool responses.
    # Anthropic determines the actual token count and chooses the cacheable block.
    if result_chars < max(4000, 6 * minimum):
        return body
    return {**body, "cache_control": {"type": "ephemeral"}}

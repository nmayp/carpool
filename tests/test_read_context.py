import json

import pytest

from carpool.proxy_policy import CHAT, MESSAGES, RESPONSES, ProxyPolicy, ProxyPolicies, transform_conversation
from carpool.read_context import excerpt_python_read


QUERY = "Explain streaming and SSE delivery."
SOURCE = "\n".join([
    "def emit_sse(stream):",
    "    frame = 'data: ' + stream",
    "    return frame + '\\n\\n'",
    "",
    "def asset_manifest():",
    *[f"    entry_{i} = 'static asset identifier {i}'" for i in range(90)],
    "    return entry_0",
])
NUMBERED = "\n".join(f"{i}\t{line}" for i, line in enumerate(SOURCE.split("\n"), 1))


def test_excerpt_retains_original_lines_and_full_matching_function():
    excerpt = excerpt_python_read(NUMBERED, QUERY, 0.65)
    assert len(excerpt) <= len(NUMBERED) * 0.65
    assert "[Lines " in excerpt
    assert "1\tdef emit_sse(stream):\n2\t    frame = 'data: ' + stream\n3\t    return frame + '\\n\\n'" in excerpt
    original = set(NUMBERED.split("\n"))
    assert all(line in original for line in excerpt.split("\n") if not line.startswith("["))


def test_excerpt_retains_relevant_helpers_across_functions():
    code = ["def open_stream():", "    return 'transport streaming socket'", "",
            "def emit_sse(stream):", "    return 'streaming SSE delivery'", "", *SOURCE.split("\n")[4:]]
    numbered = "\n".join(f"{i}\t{line}" for i, line in enumerate(code, 1))
    excerpt = excerpt_python_read(numbered, "Explain transport streaming and SSE delivery.", 0.65)
    assert len(excerpt) < len(numbered)
    assert "return 'transport streaming socket'" in excerpt
    assert "return 'streaming SSE delivery'" in excerpt


@pytest.mark.parametrize("value,query", [(NUMBERED, "Show every line"), (NUMBERED, "Read the file"), (SOURCE, QUERY),
                                         ("2" + NUMBERED[1:], QUERY), (NUMBERED, "Fix streaming and SSE delivery.")])
def test_excerpt_leaves_ambiguous_or_unrecognized_evidence_intact(value, query):
    assert excerpt_python_read(value, query, 0.65) == value


@pytest.mark.parametrize("path", [CHAT, MESSAGES, RESPONSES])
def test_native_tool_context_preserves_tool_links_stream_and_settings(path):
    first = {"role": "user", "content": QUERY}
    args = {"file_path": "src/transport.py"}
    if path == MESSAGES:
        proposal = {"role": "assistant", "content": [{"type": "tool_use", "name": "Read", "id": "call1", "input": args}]}
        result = {"type": "tool_result", "tool_use_id": "call1", "content": NUMBERED, "cache_control": {"type": "ephemeral"}}
        last = {"role": "user", "content": [result]}
        field, value_key = "messages", "content"
    elif path == CHAT:
        proposal = {"role": "assistant", "tool_calls": [{"id": "call1", "type": "function",
                                                          "function": {"name": "Read", "arguments": json.dumps(args)}}]}
        result = last = {"role": "tool", "tool_call_id": "call1", "content": NUMBERED}
        field, value_key = "messages", "content"
    else:
        proposal = {"type": "function_call", "name": "Read", "call_id": "call1", "arguments": json.dumps(args)}
        result = last = {"type": "function_call_output", "call_id": "call1", "output": NUMBERED}
        field, value_key = "input", "output"
    request = {"model": "large", "stream": True, "tools": [{"name": "Read"}], field: [first, proposal, last]}
    if path == MESSAGES:
        request["thinking"] = {"type": "disabled"}
    policy = ProxyPolicy("dev", "large", "tool-context:0.65")
    output, cache = transform_conversation(path, request, policy)
    new_result = output[field][-1]["content"][0] if path == MESSAGES else output[field][-1]
    assert cache is False
    assert output[field][:-1] == [first, proposal] and output["stream"] is True
    assert dict(new_result, **{value_key: NUMBERED}) == result
    excerpt = new_result[value_key]
    assert len(excerpt) < len(NUMBERED) and "def emit_sse(stream)" in excerpt
    assert result[value_key] == NUMBERED and output["tools"] == request["tools"]
    if path == MESSAGES:
        default = {k: v for k, v in request.items() if k != "thinking"}
        assert transform_conversation(path, default, policy) == (default, False)


@pytest.mark.parametrize("variant", ["error", "wrong_id", "partial", "new_instruction"])
def test_tool_context_declines_unmatched_or_incomplete_reads(variant):
    args = {"file_path": "src/transport.py"}
    proposal = {"type": "tool_use", "name": "Read", "id": "call1", "input": args}
    result = {"type": "tool_result", "tool_use_id": "call1", "content": NUMBERED}
    if variant == "error":
        result["is_error"] = True
    if variant == "wrong_id":
        result["tool_use_id"] = "other"
    if variant == "partial":
        args["offset"] = 2
    last = [result]
    if variant == "new_instruction":
        last.append({"type": "text", "text": "Now read the whole file."})
    request = {"model": "large", "thinking": {"type": "disabled"},
               "messages": [{"role": "user", "content": QUERY},
                                                {"role": "assistant", "content": [proposal]},
                                                {"role": "user", "content": last}]}
    assert transform_conversation(MESSAGES, request, ProxyPolicy("dev", "large", "tool-context")) == (request, False)


def test_repeated_read_returns_complete_source():
    calls = [{"role": "user", "content": QUERY}]
    for identifier in ("call1", "call2"):
        calls.extend([{"role": "assistant", "content": [{"type": "tool_use", "name": "Read", "id": identifier,
                        "input": {"file_path": "src/transport.py"}}]},
                      {"role": "user", "content": [{"type": "tool_result", "tool_use_id": identifier,
                                                        "content": NUMBERED}]}])
    request = {"model": "large", "messages": calls, "thinking": {"type": "disabled"}}
    assert transform_conversation(MESSAGES, request, ProxyPolicy("dev", "large", "tool-context")) == (request, False)


def test_native_excerpt_suggests_only_supported_range_reads():
    request = {"model": "large", "thinking": {"type": "disabled"},
               "tools": [{"name": "Read", "input_schema": {"properties": {"offset": {}, "limit": {}}}}],
               "messages": [{"role": "user", "content": QUERY}, {"role": "assistant", "content": [
                   {"type": "tool_use", "name": "Read", "id": "read1", "input": {"file_path": "fixture.py"}}]},
                   {"role": "user", "content": [
                       {"type": "tool_result", "tool_use_id": "read1", "content": NUMBERED}]}]}
    output, _ = transform_conversation(MESSAGES, request, ProxyPolicy("dev", "large", "tool-context"))
    assert "use offset and limit" in output["messages"][-1]["content"][0]["content"]


def test_policy_file_loads_tool_context_and_rejects_bad_ratio(tmp_path):
    p = tmp_path / "policies.json"
    config = {"default_workflow": "dev", "policies": {"dev": {"model": "large", "plan": "tool-context:0.65"}}}
    p.write_text(json.dumps(config))
    assert ProxyPolicies(p).policies["dev"].plan == "tool-context:0.65"
    config["policies"]["dev"]["plan"] = "tool-context:1"
    p.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="tool-context ratio"):
        ProxyPolicies(p)

"""Keep exact excerpts from numbered Python file reads in the current tool turn."""
from __future__ import annotations

import ast
import json
import re
from collections import Counter
from copy import deepcopy
from itertools import groupby
from pathlib import PurePath

from .compact import stems

_NUMBERED = re.compile(r" *([0-9]+)\t(.*)")
_IDENTIFIER_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|_+")
_PYTHON_PATH = re.compile(r"[\w./-]+\.py\b", re.I)
_WHOLE_FILE = re.compile(r"\b(?:entire|whole|exhaustive(?:ly)?|every|all\s+(?:lines|functions|references|uses))\b", re.I)
_EDIT = re.compile(r"\b(?:edit|modify|rewrite|patch|implement|refactor|replace|fix)\b", re.I)
_NO_EDIT = re.compile(r"\b(?:do not|don['’]t|never)\s+(?:edit|modify|rewrite|patch|implement|refactor|replace|fix)\b", re.I)
_GENERIC = stems("read reviewing repo repository checkout carpool public file path source code test testing cite relevant "
                 "describe coverage final answer report keep line find look edit inspect call tell show please python py "
                 "files lines calls your our you them not never only also all could should would must")
_DECLARATIONS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
_READ_NAMES = {"Read": "file_path", "read_file": "path"}


def _terms(text):
    return {term for term in stems(_IDENTIFIER_BOUNDARY.sub(" ", text)) if len(term) >= 3}


def excerpt_python_read(value: str, query: str, ratio: float, *, range_read: bool = False) -> str:
    """Keep all matches for discriminating query terms, nearby lines and original declarations."""
    if (not 1000 <= len(value) <= 200_000 or len(query) > 8192 or _WHOLE_FILE.search(query)
            or _EDIT.search(_NO_EDIT.sub("", query))):
        return value
    lines = value.split("\n")
    if not lines[-1]:
        lines.pop()
    matches = [_NUMBERED.fullmatch(line.rstrip("\r")) for line in lines]
    if not all(match and match[1].lstrip("0") == str(i) for i, match in enumerate(matches, 1)):
        return value
    code = [match[2] for match in matches]
    try:
        tree = ast.parse("\n".join(code))
    except (SyntaxError, ValueError, RecursionError):
        return value

    query_terms = _terms(_PYTHON_PATH.sub(" ", query)) - _GENERIC
    indexed = [_terms(line) & query_terms for line in code]
    frequency = Counter(term for terms in indexed for term in terms)
    anchors = {term for term, count in frequency.items() if count <= max(6, len(code) // 35)}
    if len(anchors) < 2:
        return value

    include = set(range(min(6, len(code))))
    for i, terms in enumerate(indexed):
        if terms & anchors:
            include.update(range(max(0, i - 1), min(len(code), i + 2)))
    relevant = []
    for node in ast.walk(tree):
        if not isinstance(node, _DECLARATIONS):
            continue
        start = min((d.lineno for d in node.decorator_list), default=node.lineno) - 1
        signature_end = max(node.lineno, node.body[0].lineno - 1)
        include.update(range(start, signature_end))
        if isinstance(node, ast.ClassDef):
            continue
        found = set().union(*indexed[start:node.end_lineno]) & anchors
        # A question can depend on behavior split across helpers. Preserve each function with
        # multiple matching terms, and named functions where one matching term is in the signature.
        if len(found) >= 2 or found & _terms(node.name):
            relevant.append((start, node.end_lineno))
    if not relevant:
        return value
    for start, stop in relevant:
        include.update(range(start, stop))

    recovery = ("If you need omitted lines, use offset and limit to read just those lines." if range_read
                else "Read this file again if the omitted lines are needed.")
    chunks = [f"[Carpool file excerpt. Original line numbers are retained. Omitted lines are marked below. {recovery}]"]
    for kept, group in groupby(range(len(lines)), include.__contains__):
        indices = list(group)
        if kept:
            chunks.extend(lines[i] for i in indices)
        else:
            chunks.append(f"[Lines {indices[0] + 1}-{indices[-1] + 1} omitted]")
    excerpt = "\n".join(chunks)
    return excerpt if len(excerpt) <= len(value) * ratio else value


def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(b, dict) and b.get("type") in ("text", "input_text")
                                      and isinstance(b.get("text"), str) for b in value):
        return "\n".join(b["text"] for b in value)
    return None


def _read_path(call, path):
    function = call.get("function") if path == "/chat/completions" else call
    name = function.get("name") if isinstance(function, dict) else None
    if not isinstance(name, str) or name not in _READ_NAMES:
        return None
    arguments = function.get("input") if path == "/messages" else function.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return None
    key = _READ_NAMES[name]
    if (not isinstance(arguments, dict) or set(arguments) != {key} or not isinstance(arguments[key], str)
            or PurePath(arguments[key]).suffix.lower() != ".py"):
        return None
    return arguments[key]


def _result_fields(path, turns):
    """Return trailing tool results and the identifier/content keys for their wire format."""
    last = turns[-1]
    if path == "/messages":
        content = last.get("content")
        if (last.get("role") != "user" or not isinstance(content, list)
                or not all(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)):
            return [], "tool_use_id", "content"
        return content, "tool_use_id", "content"
    key, kind = ("type", "function_call_output") if path == "/responses" else ("role", "tool")
    tail = []
    for turn in reversed(turns):
        if turn.get(key) != kind:
            break
        tail.append(turn)
    id_key, value_key = ("call_id", "output") if path == "/responses" else ("tool_call_id", "content")
    return tail, id_key, value_key


def _calls_in_exchange(path, turns):
    for turn in turns:
        content = turn.get("content")
        if path == "/messages" and turn.get("role") == "assistant" and isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    yield block.get("id"), block
        elif path == "/chat/completions" and turn.get("role") == "assistant":
            calls = turn.get("tool_calls")
            if isinstance(calls, list):
                for block in calls:
                    if isinstance(block, dict) and block.get("type") == "function":
                        yield block.get("id"), block
        elif path == "/responses" and turn.get("type") == "function_call":
            yield turn.get("call_id"), turn


def _native_range_tools(body):
    tools = body.get("tools")
    if not isinstance(tools, list):
        return set()
    supported = set()
    for tool in tools:
        name = tool.get("name") if isinstance(tool, dict) else None
        if not isinstance(name, str) or name not in _READ_NAMES:
            continue
        schema = tool.get("input_schema")
        properties = schema.get("properties") if isinstance(schema, dict) else None
        if isinstance(properties, dict) and {"offset", "limit"} <= properties.keys():
            supported.add(name)
    return supported


def compact_tool_reads(path: str, body: dict, ratio: float) -> dict:
    """Rewrite supported recent read results only, preserving call IDs and provider metadata."""
    # Anthropic can sign thinking blocks against the compacted request. The client can later
    # replay those blocks with its original, longer context, which fails provider validation.
    if path == "/messages" and body.get("thinking") != {"type": "disabled"}:
        return body
    field = "input" if path == "/responses" else "messages"
    turns = body.get(field)
    if not isinstance(turns, list) or not turns or not all(isinstance(turn, dict) for turn in turns):
        return body
    tail, id_key, value_key = _result_fields(path, turns)
    if not tail:
        return body
    for index in range(len(turns) - 1, -1, -1):
        if turns[index].get("role") == "user" and (query := _text(turns[index].get("content"))):
            break
    else:
        return body
    range_tools = _native_range_tools(body) if path == "/messages" else set()
    calls = [(identifier, _read_path(call, path), call.get("name"))
             for identifier, call in _calls_in_exchange(path, turns[index + 1:])]
    reads = Counter(filename for _, filename, _ in calls if filename is not None)
    out = None
    for pos, result in enumerate(tail):
        ref = result.get(id_key)
        if not isinstance(ref, str) or not ref or result.get("is_error"):
            continue
        matches = [(filename, name) for identifier, filename, name in calls if identifier == ref]
        if len(matches) != 1 or matches[0][0] is None or reads[matches[0][0]] != 1:
            continue
        value = result.get(value_key)
        text = _text(value)
        if text is None or isinstance(value, list) and len(value) != 1:
            continue
        tool_name = matches[0][1]
        excerpt = excerpt_python_read(text, query, ratio, range_read=isinstance(tool_name, str) and tool_name in range_tools)
        if excerpt == text:
            continue
        if out is None:
            out = deepcopy(body)
            copied_tail = _result_fields(path, out[field])[0]
        copied_tail[pos][value_key] = excerpt if isinstance(value, str) else [{**value[0], "text": excerpt}]
    return body if out is None else out

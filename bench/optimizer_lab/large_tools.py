"""Toolset for the large bug-fix fixture (`fixtures/bugfix_large/`), and the ingestion cap used by arm R.

Every arm gets the same five tools, modelled on a coding agent's: line-numbered reads with an optional line range, a regex
search, an exact-match edit, a whole-file write, and a test run that reports like `pytest -v`. Results are not truncated.
Arm R differs only in that every tool result longer than CAP characters is cut to its head and tail, at line boundaries,
with one line saying what was left out and how to see it. The cap is applied when the result is produced (at ingestion),
so the model never sees the full text and every later request carries the capped one: cache-compatible by construction.
Local-model measurement harness; no provider calls.
"""
from __future__ import annotations

import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

SYSTEM = ("You are a careful coding assistant working in a Python project directory. Use the tools to inspect files, fix the "
          "bug, and run the tests. When the tests pass, reply with a one-line summary and no tool call.")
USER = "Bug report: {issue}\nThe project has solution.py and test_solution.py. Fix solution.py so that the tests pass."
USER_IMPLEMENT = "Task: {issue}\nThe project has solution.py and test_solution.py. Make the tests pass."


def first_message(spec):
    """The user turn for a task manifest entry: a bug report, or an implementation task (`"kind": "implement"`)."""
    return (USER_IMPLEMENT if spec.get("kind") == "implement" else USER).format(issue=spec["issue"])


def _fn(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
                                             "parameters": {"type": "object", "properties": properties, "required": required}}}


TOOLS = [
    _fn("read_file", "Read a file in the project directory. Lines are numbered. Give start_line and end_line (1-based, "
        "inclusive) to read part of a file.",
        {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, ["path"]),
    _fn("search", "Search the project files for a regular expression. Returns the matching lines with file name and line number.",
        {"pattern": {"type": "string"}}, ["pattern"]),
    _fn("edit_file", "Replace the one exact occurrence of old_string in a file with new_string. old_string must match the file "
        "exactly (whitespace included) and occur once.",
        {"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}},
        ["path", "old_string", "new_string"]),
    _fn("write_file", "Replace the whole content of a file in the project directory.",
        {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    _fn("run_tests", "Run test_solution.py and report the results like pytest -v.", {}, []),
]
REPLACE_LINES = _fn(
    "replace_lines", "Replace lines start_line to end_line (1-based, inclusive, as numbered by read_file) of a file with "
    "new_text. Several replace_lines calls in one reply are applied from the bottom of the file up, so they can all use the "
    "line numbers of the last read.",
    {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"},
     "new_text": {"type": "string"}}, ["path", "start_line", "end_line", "new_text"])
SYSTEM_W = ("Change existing files with replace_lines or edit_file instead of rewriting them with write_file; several tool "
            "calls can go in one reply.")
MAX_STEPS = 12
MAX_NEW = 3072  # new tokens per step (thinking included): room to write a whole 8 KB module in one call
CAP, HEAD, TAIL = 2000, 1200, 800
RESULT_LIMIT = 20000  # safety bound for every arm; far above the fixture's results
SEARCH_LIMIT = 40
HARNESS = "v2"  # v1: strict JSON and exact-match edits (runs before 2026-12-09 08:00 UTC); v2: see run_tool; v3: v2, and a
# non-thinking turn is shown in later prompts without its empty think block (local_paired.render)


def system_text(edit_lines=False):
    """The system turn; `edit_lines` (arm W) adds the replace_lines tool and one sentence preferring edits to rewrites."""
    tools = "".join("\n" + json.dumps(t, ensure_ascii=False) for t in TOOLS + ([REPLACE_LINES] if edit_lines else []))
    system = SYSTEM + (" " + SYSTEM_W if edit_lines else "")
    return ("<|im_start|>system\n" + system + "\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
            "You are provided with function signatures within <tools></tools> XML tags:\n<tools>" + tools + "\n</tools>\n\n"
            "For each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:\n"
            "<tool_call>\n{\"name\": <function-name>, \"arguments\": <args-json-object>}\n</tool_call><|im_end|>\n")


def numbered(text, start=1):
    return "".join(f"{n:>4}\t{line}\n" for n, line in enumerate(text.splitlines(), start))


def cap_result(text, cap=CAP, head=HEAD, tail=TAIL):
    """Head and tail of `text` at line boundaries if it is longer than `cap`, with one line naming the omitted lines."""
    if len(text) <= cap:
        return text
    lines = text.splitlines(keepends=True)
    first, used = 0, 0
    while first < len(lines) and used + len(lines[first]) <= head:
        used, first = used + len(lines[first]), first + 1
    last, used = len(lines), 0
    while last > first and used + len(lines[last - 1]) <= tail:
        used, last = used + len(lines[last - 1]), last - 1
    if last <= first:
        return text
    omitted = "".join(lines[first:last])
    note = (f"[... {last - first} lines ({len(omitted)} characters) omitted from this output. To see file lines, call read_file "
            f"with start_line and end_line, or search. ...]\n")
    return "".join(lines[:first]) + note + "".join(lines[last:])


def repair_json(raw):
    """Escape what a local model leaves unescaped inside JSON strings: a quote not followed by `,` `}` `]` or `:` (e.g. a
    Python docstring's triple quotes), and raw newlines, tabs and carriage returns."""
    out, i, n, in_str = [], 0, len(raw), False
    while i < n:
        c = raw[i]
        if not in_str:
            out.append(c)
            in_str = c == '"'
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            out.append(raw[i:i + 2])
            i += 2
            continue
        if c == '"':
            j = i + 1
            while j < n and raw[j] in " \t\r\n":
                j += 1
            if j >= n or raw[j] in ",}]:":
                out.append(c)
                in_str = False
            else:
                out.append('\\"')
            i += 1
            continue
        out.append({"\n": "\\n", "\t": "\\t", "\r": "\\r"}.get(c, c))
        i += 1
    return "".join(out)


def loads_call(raw, lenient=True):
    """(parsed JSON, repaired?) for a tool call's text. Strict `json.loads` first; with `lenient` (harness v2), then
    control characters allowed, then `repair_json`. Raises ValueError if nothing parses."""
    try:
        return json.loads(raw), False
    except ValueError:
        if not lenient:
            raise
    for candidate in (raw, repair_json(raw)):
        try:
            return json.loads(candidate, strict=False), True
        except ValueError:
            pass
    raise ValueError("invalid JSON")


def _args(call, lenient=True):
    spec, _ = loads_call(call, lenient)
    name, args = spec.get("name"), spec.get("arguments") or {}
    if isinstance(args, str):
        args = loads_call(args, lenient)[0]
    if not isinstance(args, dict):
        raise ValueError("arguments")
    return name, args


NUM_PREFIX = re.compile(r"^\s*\d+\t")


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def tolerant_replace(text, old, new):
    """Harness v2 fallback for edit_file: the one block of `text` whose lines equal `old`'s lines with leading and trailing
    whitespace ignored (blank edge lines dropped; line numbers copied from read_file's output removed). `new` is re-indented
    with the indentation map of the matched lines (old level -> file level; other levels shift with the nearest lower
    mapped level). Returns (new text, first line) or None if there is no unique match."""
    olines, nlines = old.split("\n"), new.split("\n")
    if any(l.strip() for l in olines) and all(NUM_PREFIX.match(l) for l in olines if l.strip()):
        olines = [NUM_PREFIX.sub("", l) for l in olines]
        if all(NUM_PREFIX.match(l) for l in nlines if l.strip()):
            nlines = [NUM_PREFIX.sub("", l) for l in nlines]
    while olines and not olines[0].strip():
        olines.pop(0)
    while olines and not olines[-1].strip():
        olines.pop()
    if not olines:
        return None
    flines = text.split("\n")
    key = [l.strip() for l in olines]
    stripped = [l.strip() for l in flines]
    hits = [i for i in range(len(flines) - len(key) + 1) if stripped[i:i + len(key)] == key]
    if len(hits) != 1:
        return None
    at = hits[0]
    levels = {}
    for o, f in zip(olines, flines[at:at + len(key)]):
        if o.strip():
            levels.setdefault(_indent(o), _indent(f))
    def reindent(line):
        if not line.strip():
            return line
        ind = _indent(line)
        base = max((k for k in levels if k <= ind), default=None)
        target = levels[base] + ind - base if base is not None else ind + min(levels.values()) - min(levels)
        return " " * max(0, target) + line.lstrip(" ")
    return "\n".join(flines[:at] + [reindent(l) for l in nlines] + flines[at + len(key):]), at + 1


def _not_found(target, text, old):
    """The error for an old_string with no exact match: names the closest file line to its first non-blank line."""
    first = next((l.strip() for l in old.split("\n") if l.strip()), "")
    lines = text.split("\n")
    close = difflib.get_close_matches(first, [l.strip() for l in lines], n=1, cutoff=0.6) if first else []
    if not close:
        return f"Error: old_string was not found in {target.name}."
    n = next(k for k, l in enumerate(lines, 1) if l.strip() == close[0])
    return f"Error: old_string was not found in {target.name}. The closest line is line {n}: {lines[n - 1]!r}"


def _occurs(target, text, old, count):
    starts, at = [], text.find(old)
    while at >= 0:
        starts.append(text[:at].count("\n") + 1)
        at = text.find(old, at + 1)
    where = ", ".join(map(str, starts[:10]))
    return (f"Error: old_string occurs {count} times in {target.name} (lines {where}); include more surrounding lines, such "
            f"as the def line, so that it occurs once.")


def execution_order(calls):
    """Order in which one reply's tool calls run: replace_lines calls run bottom-up (by start_line, descending) in the slots
    they occupy, so several of them can use the numbering of the last read; every other call keeps its place."""
    keyed = []
    for i, call in enumerate(calls):
        try:
            name, args = _args(call)
            start = int(args.get("start_line")) if name == "replace_lines" else None
        except (ValueError, AttributeError, TypeError):
            start = None
        keyed.append(start)
    slots = [i for i, k in enumerate(keyed) if k is not None]
    order = list(range(len(calls)))
    for slot, i in zip(slots, sorted(slots, key=lambda i: -keyed[i])):
        order[slot] = i
    return order


def run_tool(call, workdir: Path, runner: Path, counters, lenient=None):
    """Execute one tool call. Returns (tool name, result text), like local_paired.run_tool. `lenient` (default: the module's
    HARNESS) turns on harness v2: repaired JSON, whitespace-tolerant edits, errors that name the closest line or each
    occurrence's line. Counters `repaired_calls` and `tolerant_edits` record how often v2 changed an outcome."""
    lenient = HARNESS != "v1" if lenient is None else lenient
    try:
        name, args = _args(call, lenient)
    except (ValueError, AttributeError):
        return "unparsed", "Error: the tool call is not valid JSON."
    if lenient:
        try:
            json.loads(call)
        except ValueError:
            counters["repaired_calls"] = counters.get("repaired_calls", 0) + 1
    if name == "run_tests":
        done = subprocess.run([sys.executable, str(runner), str(workdir)], capture_output=True, text=True, timeout=30)
        counters["test_runs"] += 1
        counters["last_test_passed"] = done.returncode == 0
        return name, (done.stdout + done.stderr).strip()[:RESULT_LIMIT] or "(no output)"
    if name == "search":
        pattern = str(args.get("pattern", ""))
        try:
            rx = re.compile(pattern)
        except re.error:
            rx = re.compile(re.escape(pattern))
        hits = []
        for f in sorted(workdir.glob("*.py")):
            for n, line in enumerate(f.read_text().splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{f.name}:{n}: {line}")
        more = f"\n({len(hits) - SEARCH_LIMIT} more matches not shown)" if len(hits) > SEARCH_LIMIT else ""
        return name, ("\n".join(hits[:SEARCH_LIMIT]) + more) if hits else "No matches."
    target = workdir / Path(str(args.get("path", ""))).name
    if name == "read_file":
        if not target.is_file():
            return name, f"Error: {target.name} does not exist."
        lines = target.read_text().splitlines()
        try:
            start = max(1, int(args.get("start_line") or 1))
            end = min(len(lines), int(args.get("end_line") or len(lines)))
        except (TypeError, ValueError):
            return name, "Error: start_line and end_line must be integers."
        if start > end:
            return name, f"Error: empty range; {target.name} has {len(lines)} lines."
        return name, numbered("\n".join(lines[start - 1:end]), start)[:RESULT_LIMIT].rstrip("\n")
    if name in ("edit_file", "write_file", "replace_lines") and target.name.startswith("test_"):
        return name, "Error: the test file is read-only."
    if name == "edit_file":
        if not target.is_file():
            return name, f"Error: {target.name} does not exist."
        old, new = str(args.get("old_string", "")), str(args.get("new_string", ""))
        text = target.read_text()
        count = text.count(old) if old else 0
        if count == 0 and lenient and old.strip():
            tolerant = tolerant_replace(text, old, new)
            if tolerant:
                counters["tolerant_edits"] = counters.get("tolerant_edits", 0) + 1
                new_text, at = tolerant
                target.write_text(new_text)
                return name, f"Edited {target.name}: replaced lines {at}-{at + old.strip(chr(10)).count(chr(10))}."
        if count != 1:
            if lenient:
                return name, _not_found(target, text, old) if count == 0 else _occurs(target, text, old, count)
            return name, (f"Error: old_string was not found in {target.name}." if count == 0 else
                          f"Error: old_string occurs {count} times in {target.name}; include more surrounding lines.")
        at = text[:text.index(old)].count("\n") + 1
        target.write_text(text.replace(old, new, 1))
        return name, f"Edited {target.name}: replaced lines {at}-{at + old.count(chr(10))}."
    if name == "replace_lines":
        if not target.is_file():
            return name, f"Error: {target.name} does not exist."
        lines = target.read_text().splitlines(keepends=True)
        try:
            start, end = int(args.get("start_line")), int(args.get("end_line"))
        except (TypeError, ValueError):
            return name, "Error: start_line and end_line must be integers."
        if not 1 <= start <= end <= len(lines):
            return name, f"Error: lines {start}-{end} are outside {target.name} (1-{len(lines)})."
        new = str(args.get("new_text", ""))
        if new and not new.endswith("\n"):
            new += "\n"
        target.write_text("".join(lines[:start - 1]) + new + "".join(lines[end:]))
        return name, f"Replaced lines {start}-{end} of {target.name} with {new.count(chr(10))} lines."
    if name == "write_file":
        content = str(args.get("content", ""))
        target.write_text(content)
        return name, f"Wrote {target.name} ({len(content)} characters)."
    return "unknown", f"Error: unknown tool {name!r}."

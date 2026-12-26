"""Build the large bug-fix fixture (`fixtures/bugfix_large/`) from the small one, deterministically.

Each task is one module of ten documented functions (about 300 lines): nine correct helpers and one buggy target taken from
`fixtures/bugfix/`, with the target in the middle and a neutral docstring on every function. The tests cover all ten
functions (about 30 tests) and the runner reports like `pytest -v` (one line per test, a FAILURES section with tracebacks, a
short summary), so reading the file (about 8 KB) and running the tests (about 3 to 4 KB) produce long tool results. Used to
test result caps at ingestion and write stubs where they matter. Public synthetic fixture; no external code.

    python bench/optimizer_lab/fixtures/make_bugfix_large.py            # writes fixtures/bugfix_large/ and checks it
    python bench/optimizer_lab/fixtures/make_bugfix_large.py --out bugfix_large2 --targets fizzbuzz vowels ...
                                                                       # the same construction for other targets
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SMALL, LARGE = HERE / "bugfix", HERE / "bugfix_large"

CORRECT = {
    "palindrome": 'def is_palindrome(text):\n    cleaned = text.replace(" ", "").lower()\n    return cleaned == cleaned[::-1]\n',
    "fizzbuzz": 'def fizzbuzz(n):\n    if n % 15 == 0:\n        return "FizzBuzz"\n    if n % 3 == 0:\n        return "Fizz"\n'
                '    if n % 5 == 0:\n        return "Buzz"\n    return str(n)\n',
    "median": "def median(values):\n    ordered = sorted(values)\n    mid = len(ordered) // 2\n    if len(ordered) % 2:\n"
              "        return ordered[mid]\n    return (ordered[mid - 1] + ordered[mid]) / 2\n",
    "vowels": 'def count_vowels(text):\n    return sum(1 for ch in text.lower() if ch in "aeiou")\n',
    "factorial": "def factorial(n):\n    result = 1\n    for k in range(2, n + 1):\n        result *= k\n    return result\n",
    "flatten": "def flatten(items):\n    out = []\n    for item in items:\n        if isinstance(item, list):\n"
               "            out.extend(flatten(item))\n        else:\n            out.append(item)\n    return out\n",
    "bsearch": "def binary_search(items, target):\n    lo, hi = 0, len(items) - 1\n    while lo <= hi:\n        mid = (lo + hi) // 2\n"
               "        if items[mid] == target:\n            return mid\n        if items[mid] < target:\n            lo = mid + 1\n"
               "        else:\n            hi = mid - 1\n    return -1\n",
    "wordcount": "def word_count(text):\n    return len(text.split())\n",
    "fahrenheit": "def celsius_to_fahrenheit(c):\n    return c * 9 / 5 + 32\n",
    "dedupe": "def remove_duplicates(items):\n    return list(dict.fromkeys(items))\n",
    "chunk": "def chunk(items, size):\n    return [items[i:i + size] for i in range(0, len(items), size)]\n",
    "capwords": 'def capitalize_words(text):\n    return " ".join(word.capitalize() for word in text.split(" "))\n',
    "gcd": "def gcd(a, b):\n    while b:\n        a, b = b, a % b\n    return abs(a)\n",
    "prime": "def is_prime(n):\n    if n < 2:\n        return False\n    k = 2\n    while k * k <= n:\n        if n % k == 0:\n"
             "            return False\n        k += 1\n    return True\n",
    "runsum": "def running_sum(values):\n    out, total = [], 0\n    for v in values:\n        total += v\n        out.append(total)\n"
              "    return out\n",
    "parsekv": 'def parse_kv(text):\n    result = {}\n    for part in text.split(";"):\n        if part:\n'
               '            key, value = part.split("=")\n            result[key] = value\n    return result\n',
    "clamp": "def clamp(x, lo, hi):\n    return max(lo, min(x, hi))\n",
    "rotate": "def rotate(items, k):\n    if not items:\n        return []\n    k %= len(items)\n    return items[-k:] + items[:-k] if k else list(items)\n",
    "merge": "def merge_sorted(a, b):\n    i = j = 0\n    out = []\n    while i < len(a) and j < len(b):\n        if a[i] <= b[j]:\n"
             "            out.append(a[i])\n            i += 1\n        else:\n            out.append(b[j])\n            j += 1\n"
             "    out.extend(a[i:])\n    out.extend(b[j:])\n    return out\n",
    "safediv": "def safe_div(a, b):\n    if b == 0:\n        return None\n    return a / b\n",
    "roman": "def roman_to_int(text):\n    total = 0\n    for i, ch in enumerate(text):\n        value = VALUES[ch]\n"
             "        if i + 1 < len(text) and VALUES[text[i + 1]] > value:\n            total -= value\n        else:\n"
             "            total += value\n    return total\n",
    "second": "def second_largest(values):\n    distinct = sorted(set(values), reverse=True)\n    return distinct[1]\n",
    "spaces": 'def normalize_whitespace(text):\n    return re.sub(r"\\s+", " ", text).strip()\n',
    "leapyear": "def days_in_month(year, month):\n    if month == 2:\n        leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0\n"
                "        return 29 if leap else 28\n    if month in (4, 6, 9, 11):\n        return 30\n    return 31\n",
}
PREAMBLE = {"roman": 'VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}\n', "spaces": "import re\n"}
TARGETS = ["palindrome", "median", "factorial", "bsearch", "fahrenheit", "chunk", "gcd", "runsum", "clamp", "merge", "roman",
           "spaces"]

# One neutral summary line per function (a correct helper must not carry a bug report in its docstring).
SUMMARY = {
    "palindrome": "Return True if text reads the same backwards, ignoring case and spaces.",
    "fizzbuzz": "Return the FizzBuzz word for n, or n as a string.",
    "median": "Return the median of a non-empty list of numbers.",
    "vowels": "Count the vowels in text, in either case.",
    "factorial": "Return n factorial for a non-negative integer n.",
    "flatten": "Flatten arbitrarily nested lists into one flat list.",
    "bsearch": "Return the index of target in the sorted list items, or -1.",
    "wordcount": "Count the words in text, separated by any run of whitespace.",
    "fahrenheit": "Convert a temperature from Celsius to Fahrenheit.",
    "dedupe": "Remove duplicates from items, keeping the first occurrence of each.",
    "chunk": "Split items into consecutive chunks of the given size; the last chunk may be shorter.",
    "capwords": "Capitalize every word of text.",
    "gcd": "Return the greatest common divisor of two integers.",
    "prime": "Return True if n is a prime number.",
    "runsum": "Return the running totals of values.",
    "parsekv": "Parse 'a=1;b=2' style text into a dict of strings.",
    "clamp": "Limit x to the closed interval [lo, hi].",
    "rotate": "Rotate items right by k positions.",
    "merge": "Merge two sorted lists into one sorted list.",
    "safediv": "Divide a by b, returning None when b is zero.",
    "roman": "Convert a Roman numeral, including subtractive forms like IV, to an integer.",
    "second": "Return the second largest distinct value.",
    "spaces": "Collapse runs of whitespace to one space and strip both ends.",
    "leapyear": "Return the number of days in the given month of the given year.",
}

RUNNER = '''"""Run test_solution.py in a project directory and report like `pytest -v`: one line per test, a FAILURES section
with the traceback of each failure, a short summary, and the counts. Exit 0 only if all pass. Output is deterministic."""
import importlib
import linecache
import os
import sys
import traceback

sys.dont_write_bytecode = True
project = os.path.abspath(sys.argv[1])
sys.path.insert(0, project)
WIDTH = 80


def rule(title="", ch="="):
    if not title:
        return ch * WIDTH
    side = (WIDTH - len(title) - 2) // 2
    return f"{ch * side} {title} {ch * (WIDTH - len(title) - 2 - side)}"


print(rule("test session starts"))
try:
    module = importlib.import_module("test_solution")
except Exception as exc:  # syntax error or import failure in the edited solution
    print("collected 0 items / 1 error")
    print(rule("ERRORS"))
    print(rule("ERROR collecting test_solution.py", "_"))
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename.startswith(project):
            print(f"{frame.filename[len(project):].lstrip('/')}:{frame.lineno}: in {frame.name}")
            print(f">   {(frame.line or '').strip()}")
    print(f"E   {type(exc).__name__}: {exc}")
    print(rule("short test summary info"))
    print(f"ERROR test_solution.py - {type(exc).__name__}: {exc}")
    print(rule("1 error"))
    sys.exit(1)
names = sorted(n for n in dir(module) if n.startswith("test_"))
print(f"collected {len(names)} items")
print()
failures = []
for k, name in enumerate(names, 1):
    try:
        getattr(module, name)()
        status = "PASSED"
    except Exception as exc:
        failures.append((name, exc))
        status = "FAILED"
    left = f"test_solution.py::{name} {status}"
    right = f"[{100 * k // len(names):3d}%]"
    print(left + " " * max(1, WIDTH - len(left) - len(right)) + right)
if failures:
    print()
    print(rule("FAILURES"))
for name, exc in failures:
    print(rule(name, "_"))
    for frame in traceback.extract_tb(exc.__traceback__):
        if not frame.filename.startswith(project):
            continue
        short = frame.filename[len(project):].lstrip("/")
        print(f"{short}:{frame.lineno}: in {frame.name}")
        print(f">   {(frame.line or linecache.getline(frame.filename, frame.lineno)).strip()}")
    print(f"E   {type(exc).__name__}: {exc}")
    print()
if failures:
    print(rule("short test summary info"))
    for name, exc in failures:
        print(f"FAILED test_solution.py::{name} - {type(exc).__name__}: {exc}")
counts = ", ".join(x for x in (f"{len(failures)} failed" if failures else "", f"{len(names) - len(failures)} passed") if x)
print(rule(counts))
sys.exit(1 if failures else 0)
'''


def function_name(source):
    return re.search(r"^def (\w+)\(", source, re.M).group(1)


def documented(task, source, issue_like):
    """Add a long docstring (summary, parameters, returns, examples, notes) to the function in `source`."""
    name = function_name(source)
    head, body = source.split("\n", 1)
    params = re.search(r"\((.*?)\)", head).group(1)
    lines = [f'    """{issue_like}', "", "    Parameters", "    ----------"]
    for p in [x.strip() for x in params.split(",") if x.strip()]:
        lines += [f"    {p}", f"        Input value `{p}` for {name}; see the examples below for the accepted shapes."]
    lines += ["", "    Returns", "    -------", f"    The result of {name} for the given input.", "", "    Examples", "    --------"]
    lines += [f"    See test_solution.py: the tests named test_{task}_* exercise {name} on typical and edge-case inputs.", "",
              "    Notes", "    -----", f"    {name} is a small, dependency-free helper kept in this module for the utilities that call it.",
              "    It must not mutate its inputs. Keep the behaviour stable: other helpers in this module rely on it.", '    """']
    return head + "\n" + "\n".join(lines) + "\n" + body


def test_block(task):
    text = (SMALL / task / "test_solution.py").read_text()
    body = text.split("\n\n\n", 2)[2] if text.count("\n\n\n") >= 2 else text
    body = re.sub(r"^def test_", f"def test_{task}_", body, flags=re.M)
    return body.strip() + "\n"


def build(targets=TARGETS, large=LARGE):
    manifest = json.loads((SMALL / "tasks.json").read_text())
    order = list(manifest)
    if large.exists():
        shutil.rmtree(large)
    large.mkdir()
    (large / "run_tests.py").write_text(RUNNER)
    out_manifest = {}
    for k, target in enumerate(targets):
        helpers = [t for t in order if t != target]
        helpers = [helpers[(k * 5 + j * 7) % len(helpers)] for j in range(9)]
        helpers = list(dict.fromkeys(helpers))
        while len(helpers) < 9:
            helpers.append(next(t for t in order if t not in helpers and t != target))
        members = helpers[:4] + [target] + helpers[4:]
        preamble = "".join(sorted({PREAMBLE[t] for t in members if t in PREAMBLE}, key=lambda s: not s.startswith("import")))
        parts = [f'"""Utility helpers for the {target} feature and its neighbours (generated fixture module).\n\nEach function is '
                 'self-contained and documented; the tests in test_solution.py cover all of them."""\n']
        if preamble:
            parts.append(preamble)
        for t in members:
            source = (SMALL / t / "solution.py").read_text() if t == target else CORRECT[t]
            source = "\n".join(ln for ln in source.splitlines() if not ln.startswith(("import ", "VALUES = "))).strip() + "\n"
            parts.append(documented(t, source, SUMMARY[t]))
        module = "\n\n".join(p.strip("\n") + "\n" for p in parts)
        names = [function_name(CORRECT[t]) for t in members]
        tests = (f"from solution import {', '.join(names)}\n\n\ndef eq(got, want, what):\n"
                 "    assert got == want, f\"{what} returned {got!r}, expected {want!r}\"\n\n\n"
                 + "\n\n".join(test_block(t) for t in members))
        task_dir = large / f"{target}_large"
        task_dir.mkdir()
        (task_dir / "solution.py").write_text(module)
        (task_dir / "test_solution.py").write_text(tests)
        out_manifest[f"{target}_large"] = {"issue": manifest[target]["issue"] + f" (the function is in solution.py, which has "
                                                                               f"{module.count(chr(10))} lines)",
                                           "function": manifest[target].get("function", function_name(CORRECT[target]))}
    (large / "tasks.json").write_text(json.dumps(out_manifest, indent=1) + "\n")
    return out_manifest


def check(manifest, large=LARGE):
    """Every task fails as built and passes when the target is replaced by its correct version."""
    for task in manifest:
        target = task.removesuffix("_large")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "p"
            shutil.copytree(large / task, work)
            bad = subprocess.run([sys.executable, str(large / "run_tests.py"), str(work)], capture_output=True, text=True)
            buggy = (SMALL / target / "solution.py").read_text()
            buggy_body = "\n".join(ln for ln in buggy.splitlines() if not ln.startswith(("import ", "VALUES = "))).strip()
            text = (work / "solution.py").read_text()
            head = buggy_body.split("\n", 1)[0]
            start = text.index(head)
            end = text.index("\n\n\n", start) if "\n\n\n" in text[start:] else len(text)
            fixed_body = CORRECT[target].strip()
            doc_end = text.index('"""', text.index('"""', start) + 3) + 3
            fixed = text[:start] + fixed_body.split("\n", 1)[0] + text[start + len(head):doc_end] + "\n" + fixed_body.split("\n", 1)[1]
            fixed += text[end:] if end < len(text) else "\n"
            (work / "solution.py").write_text(fixed)
            good = subprocess.run([sys.executable, str(large / "run_tests.py"), str(work)], capture_output=True, text=True)
            lines = (large / task / "solution.py").read_text().count("\n")
            print(f"{task}: lines {lines}, buggy exit {bad.returncode}, fixed exit {good.returncode}, "
                  f"test output {len(bad.stdout)} chars", flush=True)
            assert bad.returncode == 1 and good.returncode == 0, (task, good.stdout[-500:])


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=LARGE.name, help="fixture folder name under fixtures/")
    ap.add_argument("--targets", nargs="+", default=TARGETS, choices=sorted(CORRECT))
    a = ap.parse_args()
    check(build(a.targets, HERE / a.out), HERE / a.out)

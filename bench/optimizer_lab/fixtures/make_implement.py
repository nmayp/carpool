"""Build the implement fixture (`fixtures/implement/`): write new code to a spec, deterministically.

Each task is a module of five documented functions whose bodies raise NotImplementedError; the agent must implement all
five so that test_solution.py passes. The functions, docstrings, tests and runner come from the bug-fix fixtures (the
reference bodies are `make_bugfix_large.CORRECT`). The agent writes 25 to 60 lines of new code per task, so the text it
generates and later re-sends (write_file content, edit_file new_string) is long enough for write stubs to matter.
Public synthetic fixture; no external code.

    python bench/optimizer_lab/fixtures/make_implement.py            # writes fixtures/implement/ and checks it
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_bugfix_large import CORRECT, PREAMBLE, RUNNER, SUMMARY, documented, function_name, test_block  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "implement"
ORDER = sorted(CORRECT)
TASKS = 12
PER_TASK = 5


def stub(source):
    head = source.split("\n", 1)[0]
    return head + "\n    raise NotImplementedError\n"


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    (OUT / "run_tests.py").write_text(RUNNER)
    manifest = {}
    for k in range(TASKS):
        members = [ORDER[(k * 7 + j * 5) % len(ORDER)] for j in range(PER_TASK)]
        members = list(dict.fromkeys(members))
        j = 0
        while len(members) < PER_TASK:
            extra = ORDER[(k + j) % len(ORDER)]
            if extra not in members:
                members.append(extra)
            j += 1
        names = [function_name(CORRECT[t]) for t in members]
        preamble = "".join(sorted({PREAMBLE[t] for t in members if t in PREAMBLE}, key=lambda s: not s.startswith("import")))
        parts = [f'"""Helpers to implement: {", ".join(names)} (generated fixture module).\n\nEach function below has a docstring '
                 'and a stub body; implement every one so that the tests in test_solution.py pass."""\n']
        if preamble:
            parts.append(preamble)
        for t in members:
            parts.append(documented(t, stub(CORRECT[t]), SUMMARY[t]))
        module = "\n\n".join(p.strip("\n") + "\n" for p in parts)
        tests = (f"from solution import {', '.join(names)}\n\n\ndef eq(got, want, what):\n"
                 "    assert got == want, f\"{what} returned {got!r}, expected {want!r}\"\n\n\n"
                 + "\n\n".join(test_block(t) for t in members))
        task = f"impl{k:02d}_" + "_".join(members[:2])
        (OUT / task).mkdir()
        (OUT / task / "solution.py").write_text(module)
        (OUT / task / "test_solution.py").write_text(tests)
        manifest[task] = {"issue": f"Implement the {PER_TASK} functions in solution.py ({', '.join(names)}); each body currently "
                                   "raises NotImplementedError. Follow the docstrings.", "kind": "implement", "functions": names,
                          "members": members}
    (OUT / "tasks.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def check(manifest):
    """Every task fails as built and passes with the reference bodies in place of the stubs."""
    for task, spec in manifest.items():
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "p"
            shutil.copytree(OUT / task, work)
            bad = subprocess.run([sys.executable, str(OUT / "run_tests.py"), str(work)], capture_output=True, text=True)
            text = (work / "solution.py").read_text()
            for t in spec["members"]:
                ref = CORRECT[t]
                head, body = ref.split("\n", 1)
                start = text.index(head)
                doc_end = text.index('"""', text.index('"""', start) + 3) + 3
                stub_at = text.index("    raise NotImplementedError\n", doc_end)
                text = text[:stub_at] + body + text[stub_at + len("    raise NotImplementedError\n"):]
            (work / "solution.py").write_text(text)
            good = subprocess.run([sys.executable, str(OUT / "run_tests.py"), str(work)], capture_output=True, text=True)
            lines = (OUT / task / "solution.py").read_text().count("\n")
            ref_lines = sum(CORRECT[t].count("\n") - 1 for t in spec["members"])
            print(f"{task}: lines {lines}, reference body lines {ref_lines}, stub exit {bad.returncode}, reference exit "
                  f"{good.returncode}, test output {len(bad.stdout)} chars", flush=True)
            assert bad.returncode == 1 and good.returncode == 0, (task, good.stdout[-800:])


if __name__ == "__main__":
    check(build())

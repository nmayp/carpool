"""The venv grading harness for the public plugin test: log parsers, the resolution rule, and the whole grading order
(diff applied, test files reset, test patch applied, tests run) on a small local repository. No network, no venvs."""
import subprocess
import sys
import textwrap

import pytest

from bench.optimizer_lab import swebench_grade as sg

SYMPY_LOG = """\
============================= test process starts ==============================
sympy/simplify/tests/test_simplify.py[3]
test_posify ok
test_issue_7263 F
test_nthroot E
________________________________ xpassed tests _________________________________
"""

DJANGO_LOG = """\
test_ascii_validator (auth_tests.test_validators.UsernameValidatorsTests) ... ok
test_unicode_validator (auth_tests.test_validators.UsernameValidatorsTests) ... FAIL
test_doc (test_utils.tests.AssertRaisesMsgTest)
assertRaisesMessage shouldn't interpret RE special chars. ... ok
test_skip (test_utils.tests.SkipTest) ... skipped 'no db'
test_noisy (test_utils.tests.NoisyTest) ... some output
ok
test_late (test_utils.tests.LateTest) ... ok
test_one (a.tests.First)
Same docstring. ... FAIL
test_two (a.tests.Second)
Same docstring. ... ok

======================================================================
ERROR: test_late (test_utils.tests.LateTest)
----------------------------------------------------------------------
"""


def test_sympy_parser_reads_one_status_per_test_line():
    s = sg.parse_sympy(SYMPY_LOG)
    assert s == {"test_posify": sg.PASSED, "test_issue_7263": sg.FAILED, "test_nthroot": sg.ERROR}


def test_django_parser_keys_docstring_tests_both_ways_and_never_lets_a_pass_hide_a_failure():
    s = sg.parse_django(DJANGO_LOG)
    assert s["test_ascii_validator (auth_tests.test_validators.UsernameValidatorsTests)"] == sg.PASSED
    assert s["test_unicode_validator (auth_tests.test_validators.UsernameValidatorsTests)"] == sg.FAILED
    # The official parser keys a docstring test by its docstring line; the name line is kept as well.
    assert s["assertRaisesMessage shouldn't interpret RE special chars."] == sg.PASSED
    assert s["test_doc (test_utils.tests.AssertRaisesMsgTest)"] == sg.PASSED
    assert s["test_skip (test_utils.tests.SkipTest)"] == sg.SKIPPED
    assert s["test_noisy (test_utils.tests.NoisyTest)"] == sg.PASSED
    # Two tests share a docstring line; one failed. The shared key stays failed, each name keeps its own status.
    assert s["Same docstring."] == sg.FAILED
    assert s["test_one (a.tests.First)"] == sg.FAILED and s["test_two (a.tests.Second)"] == sg.PASSED
    # Reported ok inline, then as an error in the summary (an error in tearDown): the error wins.
    assert s["test_late (test_utils.tests.LateTest)"] == sg.ERROR


def test_resolution_needs_every_listed_test_reported_passed():
    status = {"a": sg.PASSED, "b": sg.PASSED, "c": sg.SKIPPED}
    assert sg.verdict(status, ["a"], ["b"])["resolved"]
    assert not sg.verdict(status, ["a"], ["b", "c"])["resolved"]  # skipped is not passed
    missing = sg.verdict(status, ["a", "gone"], ["b"])
    assert not missing["resolved"] and missing["fail_to_pass"]["not_passed"] == ["gone"]


def test_labels_follow_each_test_command():
    patch = "diff --git a/tests/utils_tests/test_text.py b/tests/utils_tests/test_text.py\n" \
            "diff --git a/tests/data/x.txt b/tests/data/x.txt\n"
    assert sg.labels(patch, "modules") == ["utils_tests.test_text"]
    assert sg.labels(patch, "files") == ["tests/utils_tests/test_text.py"]


# ------------------------------------------------------------------------------------------ the whole order, locally

RUNNER = textwrap.dedent('''\
    import importlib.util, sys
    for path in sys.argv[1:]:
        spec = importlib.util.spec_from_file_location("t", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for name in sorted(n for n in dir(mod) if n.startswith("test_")):
            try:
                getattr(mod, name)()
                print(name, "ok")
            except AssertionError:
                print(name, "F")
            except Exception:
                print(name, "E")
''')
TESTS = "import calc\n\n\ndef test_sub():\n    assert calc.sub(3, 1) == 2\n"


def _git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=fixture@example.invalid", *args], cwd=cwd, check=True,
                   capture_output=True)


def _diff(tree, path, new):
    """The diff that turns `path` in the committed tree into `new`."""
    old = (tree / path).read_text() if (tree / path).exists() else None
    (tree / path).parent.mkdir(parents=True, exist_ok=True)
    (tree / path).write_text(new)
    _git("add", "-A", cwd=tree)
    out = subprocess.run(["git", "diff", "--cached", "--binary", "HEAD"], cwd=tree, capture_output=True, text=True,
                         check=True).stdout
    _git("reset", "-q", "--hard", "HEAD", cwd=tree)
    if old is None and (tree / path).exists():
        (tree / path).unlink()
    return out


@pytest.fixture()
def toy(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n")
    (src / "run.py").write_text(RUNNER)
    (src / "tests").mkdir()
    (src / "tests" / "test_calc.py").write_text(TESTS)
    _git("init", "-q", cwd=src)
    _git("add", "-A", cwd=src)
    _git("commit", "-qm", "base", cwd=src)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=src, capture_output=True, text=True).stdout.strip()
    gold = _diff(src, "calc.py", "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n")
    test_patch = _diff(src, "tests/test_calc.py", TESTS + "\n\ndef test_add():\n    assert calc.add(2, 2) == 4\n")
    cheat = _diff(src, "tests/test_calc.py", "import calc\ncalc.add = lambda a, b: a + b\n" + TESTS[len("import calc\n"):])
    mirror = tmp_path / "mirror.git"
    _git("clone", "-q", "--bare", str(src), str(mirror), cwd=tmp_path)
    _git("update-ref", sg.mirror_ref(sha), sha, cwd=mirror)
    row = {"instance_id": "toy-1", "base_commit": sha, "test_patch": test_patch, "FAIL_TO_PASS": ["test_add"],
           "PASS_TO_PASS": ["test_sub"]}
    spec = {"cmd": ["run.py"], "parser": "sympy", "labels": "files"}
    counter = iter(range(100))

    def grade(diff):
        tree = sg.fresh_tree(mirror, sha, tmp_path / f"tree{next(counter)}")
        return sg.grade_in(tree, row, diff, sg.Path(sys.executable), spec)

    return grade, {"gold": gold, "cheat": cheat}


def test_gold_resolves_and_empty_does_not(toy):
    grade, diffs = toy
    gold = grade(diffs["gold"])
    assert gold["resolved"] and gold["fail_to_pass"] == {"passed": 1, "total": 1, "not_passed": []}
    empty = grade("")
    assert not empty["resolved"] and empty["fail_to_pass"]["not_passed"] == ["test_add"]
    assert empty["pass_to_pass"]["passed"] == 1


def test_edits_to_the_official_test_files_are_reset_before_grading(toy):
    """Failure control for the reset step: the cheat patches `calc.add` from inside the test file the test patch
    touches. Without the reset it would pass."""
    grade, diffs = toy
    cheat = grade(diffs["cheat"])
    assert cheat["applied"] and cheat["test_patch_applied"] and not cheat["resolved"]


def test_a_diff_that_does_not_apply_is_not_resolved(toy):
    grade, _ = toy
    bad = grade("diff --git a/calc.py b/calc.py\n--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n-nothing here\n+x\n")
    assert bad == {"instance_id": "toy-1", "applied": False, "resolved": False, "seconds": bad["seconds"]}


def test_the_heldout_issues_are_new_and_the_grader_judges_each_of_them():
    import json

    main, held = sg.fixture_tasks(), sg.fixture_tasks(sg.HELDOUT)
    assert len(held) == 12 and not set(main) & set(held)
    assert sorted({(t["repo"], t["version"]) for t in held.values()}) == [("django/django", "3.0"), ("django/django", "3.1")]
    # Every held-out issue: the official fix resolves it in the venvs, an empty change does not.
    data = json.loads((sg.HERE / "results" / "swebench-heldout-validation.json").read_text())
    assert set(data["instances"]) == set(held) and data["ok"]
    assert all(v["gold"]["resolved"] and not v["empty"]["resolved"] for v in data["instances"].values())
    assert ("django/django", "3.1") in sg.SPECS

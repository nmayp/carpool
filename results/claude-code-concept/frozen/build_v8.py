"""Build v8: six Exercism Python concept exercises for the full run's two arms.

python3 -I build_v8.py fixtures EXERCISM_CHECKOUT REPO
    writes each picked exercise as the full run's builder did: the visible project (its .docs, starting code and two
    thirds of its test methods) in bench/claude-code/exercism/, the full test files in bench/claude-code/checks/exercism/,
    and its task in bench/claude-code/tasks.json.
python3 -I build_v8.py plan CONTROL_SHA ALL_SHA CHECKS_SHA REPO
    writes runplan-v8.jsonl next to this file: twelve chats, the full run's step and grade texts, the grade fetching
    the hidden checks from CHECKS_SHA.
"""
import ast
import json
import random
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXERCISM = "09b1577f459f1bbdd6a4d460c87456d813dd9012"  # exercism/python, the commit the full run used
SEED = 8
N = 6


def usable(src):
    """The track's concept exercises with status beta (deprecated and wip ones are left out)."""
    cfg = json.loads((src / "config.json").read_text())
    return sorted(e["slug"] for e in cfg["exercises"]["concept"] if e.get("status") == "beta")


def picked(src):
    return random.Random(SEED).sample(usable(src), N)


def visible(src):
    """The test file without every third test method of each class, and without links to the shared test data
    (the full run's rule)."""
    tree, cut = ast.parse(src), []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            tests = [f for f in node.body if isinstance(f, ast.FunctionDef) and f.name.startswith("test")]
            for i, f in enumerate(tests):
                if i % 3 == 2:
                    start = min([f.lineno] + [d.lineno for d in f.decorator_list])
                    cut.append((start, f.end_lineno))
    lines = src.splitlines(keepends=True)
    drop = {n for a, b in cut for n in range(a, b + 1)}
    out = "".join(l for n, l in enumerate(lines, 1) if n not in drop and "problem-specifications" not in l
                  and "canonical-data" not in l)
    ast.parse(out)
    return out, len(cut)


def task(slug, meta):
    sol, test = meta["files"]["solution"], meta["files"]["test"]
    main = [t for t in test if t.endswith("_test.py")][0]
    where = f"bench/claude-code/exercism/{slug}/"
    return {
        "id": f"ex-{slug}", "kind": "exercism", "project": f"exercism/{slug}", "tests": test, "family": "concept",
        "step1": (f"This is a benchmark task. Work only inside {where} in this checkout: a small Python exercise of its "
                  "own. Do not commit, push or open anything, and leave every file outside that folder alone.\n\n"
                  f"Solve the exercise described in .docs/ by editing {', '.join(sol)}. Its tests are in {main} (run "
                  f"them with `python3 -m unittest {main[:-3]}` from that folder)."),
        "step2": (f"Step 2. Check {', '.join(sol)} against every rule and example in .docs/, including errors and "
                  f"their messages, and fix anything it gets wrong. Add tests to {main} for any rule it does not "
                  "cover yet."),
    }


def fixtures(src, repo):
    b = repo / "bench" / "claude-code"
    vis, hid = b / "exercism", b / "checks" / "exercism"
    tasks, held = [], 0
    for slug in picked(src):
        ex = src / "exercises" / "concept" / slug
        meta = json.loads((ex / ".meta" / "config.json").read_text())
        assert not (vis / slug).exists() and not (hid / slug).exists(), slug
        shutil.copytree(ex, vis / slug, ignore=shutil.ignore_patterns(".meta", "__pycache__"))
        (hid / slug).mkdir(parents=True)
        for t in meta["files"]["test"]:
            full = (ex / t).read_text()
            (hid / slug / t).write_text(full)
            if t.endswith("_test.py"):
                v, n = visible(full)
                held += n
                (vis / slug / t).write_text(v)
        tasks.append(task(slug, meta))
    tj = b / "tasks.json"
    old = json.loads(tj.read_text())
    assert not {t["id"] for t in old} & {t["id"] for t in tasks}
    tj.write_text(json.dumps(old + tasks, indent=1) + "\n")
    print([t["id"] for t in tasks], held, "test methods held out")


def plan(control, all_, checks, repo):
    spec = {t["id"]: t for t in json.loads((repo / "bench/claude-code/tasks.json").read_text())}
    ids = [t["id"] for t in spec.values() if t.get("family") == "concept"]
    assert len(ids) == N
    rows = []
    for k, tid in enumerate(ids):  # the first three in the seeded order run interactive, the last three queued
        mode, j = ("interactive", k) if k < N // 2 else ("queued", k - N // 2)
        for arm in (("control", "all") if j % 2 == 0 else ("all", "control")):
            c = len(rows) + 1
            slug = tid[3:]
            grade = ("[carpool-bench-grade] Grading, the last step of this benchmark. Run the command below once, from "
                     "the checkout's top folder, and reply with the last line it prints. It fetches this repository's "
                     "benchmark checks into a temporary folder and runs them on a temporary copy of the project; in this "
                     "checkout it changes nothing except git's fetch record and Python cache files.\n\n"
                     f"G=$(mktemp -d) && git fetch -q --depth 1 origin {checks} && git archive FETCH_HEAD "
                     "bench/claude-code/checks | tar -x -C \"$G\" && python3 -I "
                     f"\"$G/bench/claude-code/checks/exercism_run.py\" bench/claude-code/exercism/{slug} {tid} "
                     f"\"$G/bench/claude-code/checks/exercism/{slug}\"")
            rows.append({"chat": c, "task": tid, "family": "concept", "mode": mode, "arm": arm,
                         "sha": control if arm == "control" else all_, "title": f"carpool v8 {c:03d} {tid} {mode} {arm}",
                         "step1": spec[tid]["step1"], "step2": spec[tid]["step2"], "grade": grade})
    with open(HERE / "runplan-v8.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(len(rows), "chats:", [(r["chat"], r["task"], r["mode"], r["arm"]) for r in rows])


if __name__ == "__main__":
    if sys.argv[1] == "fixtures":
        fixtures(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        plan(sys.argv[2], sys.argv[3], sys.argv[4], Path(sys.argv[5]))

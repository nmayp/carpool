"""Can an unchanged failing check be reported as one line instead of its full traceback?

A debugging loop reruns a failing check after edits that do not fix it. Each rerun prints the same
failure again. Failing output is far larger than passing output (see failure_digest.py), so this is
where check reuse could matter for tokens. This replay measures, offline:

    M0  a mutant of Carpool that makes some visible checks fail  (the "buggy state")
    E   a later single-function edit from the same dev corpus, composed on top of M0

For every (M0, E) pair and every check failing under M0, the ground truth is whether rerunning
the check under M0+E gives the same failure. A policy that predicts "unchanged" must never be
wrong: a false "unchanged" hides a fix, a new failure mode or a different error from the agent.

Policies (all deterministic, none uses the outcome):
  P1 module AST identical to M0         P2 canonical form of E's function identical
  P3 check never entered E's function   P4 check never executed E's edited statements (line level)
  P5 = P2 or P4 (the sound stack)       P6 = P4 or ambient-guard-free (reported for comparison only)
Existing tools (`pytest --lf`, testmon) rerun previously failed tests and print them again, so the
baseline saving is zero bytes.

    python -m bench.optimizer_lab.repeat_failure --work WORK --out results/repeat-failure-dev.jsonl
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import check_reuse as cr
from .failure_digest import parse_failures

DIGITS = re.compile(r"\d+")
ADDRESS = re.compile(r"0x[0-9a-fA-F]+")
TIMING = re.compile(r"\d+\.\d+s")


def function_text(source: str, qualname: str):
    tree = ast.parse(source)
    node = dict(cr.functions_in(tree))[qualname]
    start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno) - 1
    lines = source.splitlines()
    return lines[start:node.end_lineno], node, start


def compose(base_source: str, edit_source: str, qualname: str):
    """Put the edited function of ``edit_source`` into ``base_source`` (a different version of the same file)."""
    new_lines, _, _ = function_text(edit_source, qualname)
    _, node, start = function_text(base_source, qualname)
    lines = base_source.splitlines()
    return "\n".join(lines[:start] + new_lines + lines[node.end_lineno:]) + "\n"


def normalized(block):
    """Failure identity that ignores line numbers, addresses and timings."""
    body = "\n".join(line for line in block["lines"])
    return DIGITS.sub("N", ADDRESS.sub("0x?", TIMING.sub("T", body)))


FRAME = re.compile(r"^\S+\.py:\d+: in ")


def frames_view(block):
    """Failure identity without echoed source text: frame headers and ``E`` lines, digits ignored.

    Added after the first run (see DIARY): edits are stored through ``ast.unparse``, so composing one
    into a state reformats the function and pytest echoes the reformatted source line. That is not a
    change of failure. Source echoes and caret lines are dropped here; the registered metric stays.
    """
    kept = [line for line in block["lines"] if FRAME.match(line) or line.startswith("E ")]
    return DIGITS.sub("N", ADDRESS.sub("0x?", TIMING.sub("T", "\n".join(kept))))


def run_checks(work: Path, tree: Path, tests, line_keys=None):
    out = work / f"r{os.getpid()}.json"
    select = work / f"r{os.getpid()}.select.json"
    select.write_text(json.dumps(sorted(tests)))
    extra = {"CR_ROOT": str(tree), "CR_OUT": str(out), "CR_SELECT": str(select)}
    if line_keys:
        keys = work / f"r{os.getpid()}.keys.json"
        keys.write_text(json.dumps(line_keys))
        extra["CR_LINES"] = str(keys)
        extra["CR_COVER"] = "0"
    targets = sorted({t.split("::")[0] for t in tests})
    try:
        run = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
                              "-p", "check_reuse_worker", *targets], cwd=tree, capture_output=True, text=True,
                             timeout=120, env=cr.env_for(work, plugin="plugin2", **extra))
    except subprocess.TimeoutExpired:
        return None, None
    data = json.loads(out.read_text()) if out.exists() else None
    out.unlink(missing_ok=True)
    return run.stdout, data


def job(spec):
    work = Path(spec["work"])
    m0, followers, tests = spec["m0"], spec["followers"], spec["tests"]
    keys = spec["keys"]
    tree = cr.fresh_tree(work, f"r{os.getpid()}")
    (tree / m0["module"]).write_text(m0["source"])
    text0, data0 = run_checks(work, tree, tests, keys)
    if text0 is None or data0 is None:
        return []
    base = {b["name"]: b for b in parse_failures(text0)}
    failing = [t for t, v in data0["outcomes"].items() if v == "failed"]
    # Control: the same unchanged state run twice more. A check whose printed failure differs between
    # identical runs (assertion ``where`` chains that embed float timings, for example) has no
    # reproducible failure text, so "unchanged" cannot be scored for it.
    unstable = set()
    for _ in range(2):
        again, _data = run_checks(work, tree, failing)
        repeat = {b["name"]: b for b in parse_failures(again or "")}
        for test in failing:
            short = test.split("::", 1)[1].replace("::", ".")
            b0 = next((b for n, b in base.items() if n == short or short.endswith(n)), None)
            b1 = next((b for n, b in repeat.items() if n == short or short.endswith(n)), None)
            if b0 and (not b1 or frames_view(b0) != frames_view(b1)):
                unstable.add(test)
    rows = []
    for edit in followers:
        composed = compose(m0["source"], edit["source"], edit["qualname"])
        (tree / m0["module"]).write_text(composed)
        old_fn = dict(cr.functions_in(ast.parse(m0["source"])))[edit["qualname"]]
        new_fn = dict(cr.functions_in(ast.parse(composed)))[edit["qualname"]]
        sites = set(cr.edit_sites(old_fn, new_fn))
        key = f"{m0['module']}::{edit['qualname']}"
        ast_equal = ast.dump(ast.parse(composed)) == ast.dump(ast.parse(m0["source"]))
        canon = cr.canonical_dump(old_fn) == cr.canonical_dump(new_fn)
        text1, data1 = run_checks(work, tree, failing)
        if text1 is None or data1 is None:
            continue
        after = {b["name"]: b for b in parse_failures(text1)}
        for test in failing:
            short = test.split("::", 1)[1].replace("::", ".")
            b0 = next((b for n, b in base.items() if n == short or short.endswith(n)), None)
            b1 = next((b for n, b in after.items() if n == short or short.endswith(n)), None)
            entered = data0["lines"].get(key, {}).get(test) is not None
            reached = bool(sites & set(data0["lines"].get(key, {}).get(test, [])))
            still_fails = data1["outcomes"].get(test) == "failed"
            same_strict = bool(b0 and b1 and "\n".join(b0["lines"]) == "\n".join(b1["lines"]))
            same_semantic = bool(b0 and b1 and normalized(b0) == normalized(b1))
            same_frames = bool(b0 and b1 and frames_view(b0) == frames_view(b1))
            rows.append({"m0": m0["id"], "edit": edit["id"], "edit_class": edit["class"], "edit_kind": edit["kind"],
                         "test": hashlib.sha1(test.encode()).hexdigest()[:8], "still_fails": still_fails,
                         "same_strict": same_strict, "same_semantic": same_semantic,
                         "same_frames": same_frames, "unparsed": b0 is None, "unstable": test in unstable,
                         "bytes": len("\n".join(b0["lines"]).encode()) if b0 else 0,
                         "p1_ast": ast_equal, "p2_canon": canon or ast_equal, "p3_function": not entered,
                         "p4_line": not reached, "signature": cr.signature_changed(old_fn, new_fn),
                         "ambient": cr.ambient_reads(old_fn)})
    shutil.rmtree(tree, ignore_errors=True)
    return rows


def build(work: Path, m0_per_module=4, followers=8, limit=48, split="dev"):
    data = json.loads((work / "v0.json").read_text())
    edits = [json.loads(line) for line in (work / f"edits-{split}.jsonl").read_text().splitlines()]
    truth = {json.loads(line)["id"]: json.loads(line) for line in (work / f"truth-{split}.jsonl").read_text().splitlines()}
    visible = {t for t in data["passed"] if cr.is_visible(t)}
    by_module = defaultdict(list)
    for edit in edits:
        row = truth[edit["id"]]
        failed = sorted(t for t, v in row["outcomes"].items() if v == "failed" and t in visible)
        if edit["class"] == "mutant" and 1 <= len(failed) <= 12 and not row.get("timeout") and not row["full"]:
            by_module[edit["module"]].append((edit, failed))
    keys = [f"{c['module']}::{c['qualname']}" for c in data["candidates"]]
    specs = []
    for module, items in sorted(by_module.items()):
        items.sort(key=lambda x: hashlib.sha1(x[0]["id"].encode()).hexdigest())
        for m0, failed in items[:m0_per_module]:
            pool = [e for e in edits if e["module"] == module and e["qualname"] != m0["qualname"]]
            pool.sort(key=lambda e: hashlib.sha1((m0["id"] + e["id"]).encode()).hexdigest())
            specs.append({"work": str(work), "m0": m0, "followers": pool[:followers], "tests": failed,
                          "keys": [k for k in keys if k.startswith(module + "::")]})
    return specs[:limit]


def summarize(rows):
    gt = [r for r in rows if r["still_fails"]]
    parsed = [r for r in rows if not r["unparsed"] and not r["unstable"]]
    out = {"pairs_checks": len(rows), "still_failing": len(gt), "same_strict": sum(r["same_strict"] for r in gt),
           "same_semantic": sum(r["same_semantic"] for r in gt), "bytes_all": sum(r["bytes"] for r in rows),
           "bytes_same_semantic": sum(r["bytes"] for r in gt if r["same_semantic"]),
           "unparsed_baseline": sum(1 for r in rows if r["unparsed"]),
           "unstable_baseline": sum(1 for r in rows if r["unstable"] and not r["unparsed"]),
           "same_frames": sum(r["same_frames"] for r in gt if not r["unparsed"] and not r["unstable"]),
           "bytes_same_frames": sum(r["bytes"] for r in gt if r["same_frames"]), "policies": {}}
    policies = {"P1_ast": lambda r: r["p1_ast"], "P2_canon": lambda r: r["p2_canon"],
                "P3_function": lambda r: r["p3_function"], "P4_line": lambda r: r["p4_line"],
                "P5_canon_or_line": lambda r: r["p2_canon"] or r["p4_line"],
                "P5g_guarded_line": lambda r: (r["p2_canon"] or r["p4_line"]) and not r["signature"]}
    for name, rule in policies.items():
        flagged = [r for r in rows if rule(r)]
        measurable = [r for r in flagged if not r["unparsed"] and not r["unstable"]]
        out["policies"][name] = {"predicted_unchanged": len(flagged),
                                 "unparsed": sum(1 for r in flagged if r["unparsed"]),
                                 "unstable": sum(1 for r in flagged if r["unstable"] and not r["unparsed"]),
                                 "false_unchanged_frames": sum(1 for r in measurable if not r["same_frames"]),
                                 "false_by_class": dict(sorted(defaultdict(int, {
                                     c: sum(1 for r in measurable if not r["same_frames"] and r["edit_class"] == c)
                                     for c in ("mutant", "safe", "hazard")}).items())),
                                 "no_longer_failing": sum(1 for r in measurable if not r["still_fails"]),
                                 "false_unchanged_semantic":
                                 sum(1 for r in flagged if not r["same_semantic"]),
                                 "false_unchanged_strict": sum(1 for r in flagged if not r["same_strict"]),
                                 "bytes_suppressed": sum(r["bytes"] for r in flagged),
                                 "bytes_suppressed_correctly": sum(r["bytes"] for r in flagged if r["same_semantic"])}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=48)
    parser.add_argument("--split", default="dev", choices=["dev", "held"])
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    specs = build(Path(args.work), limit=args.limit, split=args.split)
    print(f"{len(specs)} buggy states", flush=True)
    rows = []
    with ProcessPoolExecutor(args.workers) as pool:
        for part in pool.map(job, specs):
            rows.extend(part)
    summary = summarize(rows)
    Path(args.out).write_text(json.dumps(summary) + "\n" + "".join(json.dumps(r) + "\n" for r in rows))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()

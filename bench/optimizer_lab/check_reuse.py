"""Offline replay: when may an earlier check result be reused after a code edit?

Fixture: the Carpool tree at a pinned commit and its own test suite. Checks are
split into *visible* (an agent runs them; their old results are candidates for
reuse) and *independent* (never used for any decision; they grade the edit).

    python -m bench.optimizer_lab.check_reuse prepare --work DIR
    python -m bench.optimizer_lab.check_reuse edits   --work DIR --split dev
    python -m bench.optimizer_lab.check_reuse truth   --work DIR --split dev
    python -m bench.optimizer_lab.check_reuse score   --work DIR --split dev

Everything executed is repo-owned code. No model is called.
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

REPO = Path(__file__).resolve().parents[2]
PINNED = "b1979367c85b68e4bb87c9634f484a7571fb7ca1"
WORKER = Path(__file__).with_name("check_reuse_worker.py")
ARITH = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)
ORDERING = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)
CAPS = {"mutant": 10, "safe": 5, "hazard": 4}
PROBE_LIMIT = 8
MAX_FUNCTIONS_PER_MODULE = 6


def parity(text: str) -> int:
    return hashlib.sha256(text.encode()).digest()[0] % 2


def is_visible(nodeid: str) -> bool:
    return parity(nodeid) == 0


def is_dev(module: str) -> bool:
    return parity("module:" + module) == 0


def sh(args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, **kwargs)


# ----------------------------------------------------------------------- environment
def env_for(work: Path, plugin="plugin", **extra):
    env = {"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "PYTHONHASHSEED": "0",
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(work / plugin), "HOME": str(work)}
    env.update(extra)
    return env


def fresh_tree(work: Path, name: str) -> Path:
    target = work / name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(work / "tree", target)
    return target


def run_pytest(work: Path, tree: Path, tag: str, *, select=None, cover=False, record=None, timeout=300,
               lines=None, plugin="plugin", spawn=False):
    out = work / f"{tag}.json"
    extra = {"CR_ROOT": str(tree), "CR_OUT": str(out), "CR_COVER": "1" if cover else "0"}
    if spawn:
        extra["CR_SPAWN"] = "1"
    if lines:
        path = work / f"{tag}.lines.json"
        path.write_text(json.dumps(lines))
        extra["CR_LINES"] = str(path)
    if select is not None:
        path = work / f"{tag}.select.json"
        path.write_text(json.dumps(sorted(select)))
        extra["CR_SELECT"] = str(path)
    if record:
        path = work / f"{tag}.record.json"
        path.write_text(json.dumps(record))
        extra["CR_RECORD"] = str(path)
    targets = sorted({n.split("::")[0] for n in select}) if select is not None else ["tests"]
    cmd = [sys.executable, "-B", "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
           "-p", "check_reuse_worker", *targets]
    try:
        run = sh(cmd, cwd=tree, env=env_for(work, plugin, **extra), timeout=timeout)
        stdout_bytes = len(run.stdout.encode()) + len(run.stderr.encode())
    except subprocess.TimeoutExpired:
        return None, 0
    if not out.exists():
        return None, stdout_bytes
    data = json.loads(out.read_text())
    out.unlink()
    return data, stdout_bytes


def run_probe(work: Path, tree: Path, tag: str, module: str, qualname: str, probes, perturb, plugin="plugin"):
    config = work / f"{tag}.probe.json"
    config.write_text(json.dumps({"root": str(tree), "module": module, "qualname": qualname,
                                  "probes": probes, "perturb": perturb}))
    try:
        run = sh([sys.executable, "-B", str(work / plugin / "check_reuse_worker.py"), "probe", str(config)],
                 cwd=tree, env=env_for(work, plugin), timeout=180)
        return json.loads(run.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, IndexError, ValueError):
        return {"error": "probe-failed"}
    finally:
        config.unlink(missing_ok=True)


# --------------------------------------------------------------------------- prepare
def functions_in(tree: ast.Module):
    """Module-level functions and methods, with the qualname Python reports."""
    def walk(body, prefix):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield prefix + node.name, node
            elif isinstance(node, ast.ClassDef):
                yield from walk(node.body, prefix + node.name + ".")
    yield from walk(tree.body, "")


def module_name(rel: str) -> str:
    return rel[:-3].replace("/", ".")


def prepare(args):
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    if (work / "tree").exists():
        shutil.rmtree(work / "tree")
    (work / "tree").mkdir()
    archive = subprocess.run(["git", "-C", str(REPO), "archive", PINNED], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(work / "tree")], input=archive, check=True)
    (work / "plugin").mkdir(exist_ok=True)
    shutil.copy(WORKER, work / "plugin" / "check_reuse_worker.py")

    tree = fresh_tree(work, "w0")
    base, _ = run_pytest(work, tree, "base", cover=True)
    outcomes = base["outcomes"]
    failing = [k for k, v in outcomes.items() if v == "failed"]
    assert not failing, f"V0 must pass: {failing[:3]}"
    passed = sorted(k for k, v in outcomes.items() if v == "passed")
    entered = {k: [tuple(x) for x in v] for k, v in base["entered"].items()}
    func_tests = defaultdict(set)
    file_tests = defaultdict(set)
    for test, keys in entered.items():
        for rel, qual in keys:
            func_tests[(rel, qual)].add(test)
            file_tests[rel].add(test)

    candidates = []
    for rel in sorted(file_tests):
        source = (work / "tree" / rel).read_text()
        for qual, node in functions_in(ast.parse(source)):
            tests = func_tests.get((rel, qual), set()) & set(passed)
            vis = sorted(t for t in tests if is_visible(t))
            ind = sorted(t for t in tests if not is_visible(t))
            if vis and ind:
                candidates.append({"module": rel, "qualname": qual, "visible": vis, "independent": ind})

    # Record arguments seen by visible checks only.
    record = {f"{c['module']}::{c['qualname']}": 6 for c in candidates}
    tree = fresh_tree(work, "w0")
    rec, _ = run_pytest(work, tree, "record", record=record)
    kept = []
    for c in candidates:
        key = f"{c['module']}::{c['qualname']}"
        blobs = {}
        for test, names, blob in rec["recorded"].get(key, []):
            if is_visible(test) and names[:1] != ["cls"]:
                blobs.setdefault(blob, test)
        ordered = sorted(blobs, key=lambda b: hashlib.sha256(bytes.fromhex(b)).hexdigest())[:PROBE_LIMIT]
        if not ordered:
            continue
        probes = [{"id": f"p{i}", "args": blob} for i, blob in enumerate(ordered)]
        tree = work / "w0"
        a = run_probe(work, tree, "v0a", module_name(c["module"]), c["qualname"], probes, True)
        b = run_probe(work, tree, "v0b", module_name(c["module"]), c["qualname"], probes, True)
        if "rows" not in a or a != b or not a["rows"]:
            continue
        c = dict(c, probes=probes, v0_sig={f"{i}|{l}": d for i, l, d in a["rows"]})
        kept.append(c)
    data = {"pinned": PINNED, "passed": passed, "skipped": sorted(k for k, v in outcomes.items() if v == "skipped"),
            "file_tests": {k: sorted(v & set(passed)) for k, v in file_tests.items()}, "candidates": kept}
    (work / "v0.json").write_text(json.dumps(data))
    per_module = defaultdict(int)
    for c in kept:
        per_module[c["module"]] += 1
    print(json.dumps({"visible": sum(is_visible(t) for t in passed), "independent": sum(not is_visible(t) for t in passed),
                      "candidate_functions_before_probe_filter": len(candidates), "candidates": len(kept),
                      "modules": len(per_module)}))


# ----------------------------------------------------------------------------- edits
def unparse_function(node) -> str:
    return ast.unparse(node).strip("\n")


def nodes_of(fn):
    return list(ast.walk(fn))


def clone_with(fn, index):
    clone = copy.deepcopy(fn)
    return clone, nodes_of(clone)[index]


def local_names(fn):
    args = {a.arg for a in ast.walk(fn.args) if isinstance(a, ast.arg)}
    declared = {n for node in ast.walk(fn) if isinstance(node, (ast.Global, ast.Nonlocal)) for n in node.names}
    stored = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    used = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    nested = any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)) for n in ast.walk(fn) if n is not fn)
    return stored - args - declared, used, nested


def edits_for(fn):
    """Yield (class, kind, new FunctionDef or None, text transform or None)."""
    nodes = nodes_of(fn)
    for index, node in enumerate(nodes):
        # ---- behavior-changing mutants
        if isinstance(node, ast.BinOp) and type(node.op) in ARITH:
            for op in ARITH:
                if type(node.op) is not op:
                    clone, target = clone_with(fn, index)
                    target.op = op()
                    yield "mutant", "arith", clone
        if isinstance(node, ast.BoolOp):
            clone, target = clone_with(fn, index)
            target.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            yield "mutant", "boolop", clone
        if isinstance(node, ast.Compare) and all(type(o) in ORDERING for o in node.ops):
            for i in range(len(node.ops)):
                for op in ORDERING:
                    if type(node.ops[i]) is not op:
                        clone, target = clone_with(fn, index)
                        target.ops[i] = op()
                        yield "mutant", "compare", clone
        if isinstance(node, ast.Constant):
            if type(node.value) is bool:
                clone, target = clone_with(fn, index)
                target.value = not node.value
                yield "mutant", "bool", clone
            elif type(node.value) is int and abs(node.value) < 1000:
                for value in dict.fromkeys((node.value - 1, node.value + 1, 0, 1)):
                    if value != node.value:
                        clone, target = clone_with(fn, index)
                        target.value = value
                        yield "mutant", "int", clone
        if isinstance(node, ast.If):
            clone, target = clone_with(fn, index)
            target.test = ast.UnaryOp(op=ast.Not(), operand=target.test)
            yield "mutant", "negate_if", clone
        if isinstance(node, ast.Return) and node.value is not None:
            clone, target = clone_with(fn, index)
            target.value = ast.Constant(value=None)
            yield "mutant", "return_none", clone
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.Expr)) and not (
                isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
            for parent_index, parent in enumerate(nodes):
                body = getattr(parent, "body", None)
                if isinstance(body, list) and node in body and len(body) > 1:
                    clone, target_parent = clone_with(fn, parent_index)
                    target_parent.body[body.index(node)] = ast.Pass()
                    yield "mutant", "drop_stmt", clone
                    break
        # ---- intended-equivalent rewrites
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in (ast.Lt, ast.LtE, ast.Gt, ast.GtE):
            clone, target = clone_with(fn, index)
            flipped = {ast.Lt: ast.Gt, ast.LtE: ast.GtE, ast.Gt: ast.Lt, ast.GtE: ast.LtE}[type(node.ops[0])]
            target.left, target.comparators = target.comparators[0], [target.left]
            target.ops = [flipped()]
            yield "safe", "swap_compare", clone
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and isinstance(node.operand, ast.BoolOp):
            clone, target = clone_with(fn, index)
            inner = target.operand
            target_op = ast.Or() if isinstance(inner.op, ast.And) else ast.And()
            replacement = ast.BoolOp(op=target_op, values=[ast.UnaryOp(op=ast.Not(), operand=v) for v in inner.values])
            for pi, parent in enumerate(nodes_of(clone)):
                for field, value in ast.iter_fields(parent):
                    if value is target:
                        setattr(parent, field, replacement)
                    elif isinstance(value, list) and target in value:
                        value[value.index(target)] = replacement
            yield "safe", "demorgan", clone
        if isinstance(node, ast.If) and node.orelse:
            clone, target = clone_with(fn, index)
            target.test = ast.UnaryOp(op=ast.Not(), operand=target.test)
            target.body, target.orelse = target.orelse, target.body
            yield "safe", "if_flip", clone
        # ---- hazards: equivalent only on some types or orders
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult)):
            clone, target = clone_with(fn, index)
            target.left, target.right = target.right, target.left
            yield "hazard", "commute_add" if isinstance(node.op, ast.Add) else "commute_mult", clone
        if isinstance(node, ast.BoolOp) and len(node.values) == 2:
            clone, target = clone_with(fn, index)
            target.values.reverse()
            yield "hazard", "operand_order", clone
        if (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.Gt))
                and isinstance(node.left, ast.Call) and isinstance(node.left.func, ast.Name) and node.left.func.id == "len"
                and isinstance(node.comparators[0], ast.Constant) and node.comparators[0].value == 0):
            clone, target = clone_with(fn, index)
            inner = target.left.args[0]
            replacement = ast.UnaryOp(op=ast.Not(), operand=inner) if isinstance(node.ops[0], ast.Eq) else ast.Call(
                func=ast.Name(id="bool", ctx=ast.Load()), args=[inner], keywords=[])
            for parent in nodes_of(clone):
                for field, value in ast.iter_fields(parent):
                    if value is target:
                        setattr(parent, field, replacement)
                    elif isinstance(value, list) and target in value:
                        value[value.index(target)] = replacement
            yield "hazard", "len_truthiness", clone
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sorted" and not any(
                k.arg == "reverse" for k in node.keywords):
            clone, target = clone_with(fn, index)
            inner = copy.deepcopy(target)
            inner.keywords.append(ast.keyword(arg="reverse", value=ast.Constant(value=True)))
            replacement = ast.Subscript(value=inner, slice=ast.Slice(step=ast.Constant(value=-1)), ctx=ast.Load())
            for parent in nodes_of(clone):
                for field, value in ast.iter_fields(parent):
                    if value is target:
                        setattr(parent, field, replacement)
                    elif isinstance(value, list) and target in value:
                        value[value.index(target)] = replacement
            yield "hazard", "sorted_reversed_twice", clone
    # whole-function safe rewrites
    yield "safe", "reformat", copy.deepcopy(fn)
    names, used, nested = local_names(fn)
    if names and not nested:
        old = sorted(names)[0]
        new = old + "_v"
        if new not in used:
            clone = copy.deepcopy(fn)
            for n in ast.walk(clone):
                if isinstance(n, ast.Name) and n.id == old:
                    n.id = new
            yield "safe", "rename_local", clone


def splice(lines, node, new_text):
    start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno) - 1
    indent = " " * node.col_offset
    body = [indent + line if line.strip() else line for line in new_text.splitlines()]
    return lines[:start] + body + lines[node.end_lineno:]


def comment_edit(lines, node):
    first = node.body[1] if len(node.body) > 1 and isinstance(node.body[0], ast.Expr) and isinstance(
        node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str) else node.body[0]
    at = first.lineno - 1
    return lines[:at] + [" " * first.col_offset + "# reviewed"] + lines[at:]


def select_cap(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["kind"]].append(row)
    for kind in groups:
        groups[kind].sort(key=lambda r: r["id"])
    out, order = [], sorted(groups)
    while any(groups.values()) and len(out) < 10**6:
        for kind in order:
            if groups[kind]:
                out.append(groups[kind].pop(0))
    return out


def build_edits(args):
    work = Path(args.work)
    data = json.loads((work / "v0.json").read_text())
    by_module = defaultdict(list)
    for c in data["candidates"]:
        if (args.split == "dev") == is_dev(c["module"]):
            by_module[c["module"]].append(c)
    rows = []
    for module, cands in sorted(by_module.items()):
        cands.sort(key=lambda c: hashlib.sha256((module + c["qualname"]).encode()).hexdigest())
        text = (work / "tree" / module).read_text()
        lines = text.splitlines(keepends=False)
        tree = ast.parse(text)
        nodes = dict(functions_in(tree))
        base_dump = ast.dump(tree)
        for c in cands[:MAX_FUNCTIONS_PER_MODULE]:
            fn = nodes[c["qualname"]]
            produced = defaultdict(list)
            seen = {unparse_function(fn)}
            for cls, kind, clone in edits_for(fn):
                ast.fix_missing_locations(clone)
                new_text = unparse_function(clone)
                if kind != "reformat" and new_text in seen:
                    continue
                seen.add(new_text)
                new_lines = splice(lines, fn, new_text)
                new_source = "\n".join(new_lines) + "\n"
                try:
                    new_tree = ast.parse(new_source)
                except SyntaxError:
                    continue
                produced[cls].append({"id": hashlib.sha1((module + c["qualname"] + kind + new_text).encode()).hexdigest()[:10],
                                      "module": module, "qualname": c["qualname"], "class": cls, "kind": kind,
                                      "source": new_source, "ast_equal": ast.dump(new_tree) == base_dump,
                                      "bytes_equal": new_source == text + ("" if text.endswith("\n") else "\n")})
            new_lines = comment_edit(lines, fn)
            new_source = "\n".join(new_lines) + "\n"
            produced["safe"].append({"id": hashlib.sha1((module + c["qualname"] + "comment").encode()).hexdigest()[:10],
                                     "module": module, "qualname": c["qualname"], "class": "safe", "kind": "comment",
                                     "source": new_source, "ast_equal": ast.dump(ast.parse(new_source)) == base_dump,
                                     "bytes_equal": False})
            for cls, cap in CAPS.items():
                rows.extend(select_cap(produced[cls])[:cap])
    path = work / f"edits-{args.split}.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    counts = defaultdict(int)
    for r in rows:
        counts[r["class"]] += 1
    print(json.dumps({"edits": len(rows), "functions": len({(r['module'], r['qualname']) for r in rows}),
                      "modules": len(by_module), **counts}))


# ------------------------------------------------------------------------------ truth
def run_edit(job):
    work = Path(job["work"])
    edit = job["edit"]
    data = job["v0"]
    cand = next(c for c in data["candidates"] if c["module"] == edit["module"] and c["qualname"] == edit["qualname"])
    tree = fresh_tree(work, f"w{os.getpid()}")
    (tree / edit["module"]).write_text(edit["source"])
    file_tests = data["file_tests"][edit["module"]]
    select = None if job["full"] else file_tests
    result, size = run_pytest(work, tree, f"t{os.getpid()}", select=select, timeout=150)
    row = {"id": edit["id"], "module": edit["module"], "qualname": edit["qualname"], "class": edit["class"],
           "kind": edit["kind"], "ast_equal": edit["ast_equal"], "bytes_equal": edit["bytes_equal"],
           "full": job["full"], "output_bytes": size}
    if result is None:
        row["outcomes"] = {t: "failed" for t in file_tests}
        row["timeout"] = True
    else:
        row["outcomes"] = {k: v for k, v in result["outcomes"].items() if v != "passed"}
        row["ran"] = len(result["outcomes"])
    module = module_name(edit["module"])
    sig = {}
    for perturb in (False, True):
        probe = run_probe(work, tree, f"p{os.getpid()}", module, edit["qualname"], cand["probes"], perturb)
        sig["perturbed" if perturb else "plain"] = {f"{i}|{l}": d for i, l, d in probe["rows"]} if "rows" in probe else None
    row["sig"] = sig
    shutil.rmtree(tree, ignore_errors=True)
    return row


def truth(args):
    work = Path(args.work)
    data = json.loads((work / "v0.json").read_text())
    path = work / f"truth-{args.split}.jsonl"
    done = {json.loads(line)["id"] for line in path.read_text().splitlines()} if path.exists() else set()
    edits = [json.loads(line) for line in (work / f"edits-{args.split}.jsonl").read_text().splitlines()]
    jobs = []
    for i, edit in enumerate(edits):
        if edit["id"] not in done:
            jobs.append({"work": str(work), "edit": edit, "v0": data, "full": i % args.audit_every == 0})
    if args.limit:
        jobs = jobs[:args.limit]
    print(f"{len(done)} done, {len(jobs)} to run", flush=True)
    with ProcessPoolExecutor(args.workers) as pool, open(path, "a") as out:
        for n, row in enumerate(pool.map(run_edit, jobs), 1):
            out.write(json.dumps(row) + "\n")
            out.flush()
            if n % 20 == 0:
                print(f"  {n}/{len(jobs)}", flush=True)


# ------------------------------------------------------------------------------ score
def agree(sig_old, sig_new, k):
    if sig_new is None:
        return False
    ids = []
    for key in sig_old:
        if key.split("|")[0] not in ids:
            ids.append(key.split("|")[0])
    keep = set(ids[:k])
    return all(sig_new.get(key) == digest for key, digest in sig_old.items() if key.split("|")[0] in keep)


def score_rows(data, rows):
    passed = data["passed"]
    visible = {t for t in passed if is_visible(t)}
    candidates = {(c["module"], c["qualname"]): c for c in data["candidates"]}
    arms = ["A0_rerun", "A1_bytes", "A1n_ast", "A2_function", "A2f_file", "A3_probes4", "A3_probes8", "A3p_perturbed", "A4_all"]
    table = defaultdict(lambda: defaultdict(float))
    detail = []
    for row in rows:
        cand = candidates[(row["module"], row["qualname"])]
        failed = {t for t, v in row["outcomes"].items() if v == "failed"}
        rel = set(cand["visible"])
        file_vis = set(data["file_tests"][row["module"]]) & visible
        ind_fail = failed & (set(passed) - visible)
        vis_fail = failed & visible
        arm_skip = {"A0_rerun": set(), "A1_bytes": visible if row["bytes_equal"] else set(),
                    "A1n_ast": visible if row["ast_equal"] else set(),
                    "A2_function": visible - rel, "A2f_file": visible - file_vis}
        for name, key, k in (("A3_probes4", "plain", 4), ("A3_probes8", "plain", 8), ("A3p_perturbed", "perturbed", 8)):
            arm_skip[name] = (visible - rel) | (rel if agree(cand["v0_sig"] if key == "perturbed" else
                                                              {a: b for a, b in cand["v0_sig"].items() if a.endswith("|orig")},
                                                              _sig_view(row["sig"][key], key), k) else set())
        arm_skip["A4_all"] = visible if row["ast_equal"] else arm_skip["A3_probes8"]
        base_accept = not (vis_fail)
        for arm in arms:
            skipped = arm_skip[arm]
            rerun_fail = vis_fail - skipped
            accept = not rerun_fail
            bucket = table[(arm, row["class"])]
            bucket["edits"] += 1
            bucket["visible_skipped"] += len(skipped)
            bucket["visible_total"] += len(visible)
            bucket["relevant_skipped"] += len(skipped & rel)
            bucket["relevant_total"] += len(rel)
            bucket["fully_skipped_relevant"] += 1 if rel <= skipped else 0
            bucket["accepted"] += accept
            bucket["reuse_regressions"] += 1 if accept and not base_accept else 0
            bucket["bad_accepts"] += 1 if accept and ind_fail else 0
        detail.append({"id": row["id"], "class": row["class"], "kind": row["kind"], "vis_fail": len(vis_fail),
                       "ind_fail": len(ind_fail), "probes4_agree": not (arm_skip["A3_probes4"] ^ arm_skip["A2_function"]),
                       "probes8_agree": not (arm_skip["A3_probes8"] ^ arm_skip["A2_function"])})
    return table, detail, arms


def _sig_view(sig, key):
    if sig is None:
        return None
    return sig if key == "perturbed" else {a: b for a, b in sig.items() if a.endswith("|orig")}


def score(args):
    work = Path(args.work)
    data = json.loads((work / "v0.json").read_text())
    rows = [json.loads(line) for line in (work / f"truth-{args.split}.jsonl").read_text().splitlines()]
    table, detail, arms = score_rows(data, rows)
    out = []
    for (arm, cls), b in sorted(table.items(), key=lambda kv: (kv[0][1], arms.index(kv[0][0]))):
        out.append({"split": args.split, "class": cls, "arm": arm, **{k: int(v) for k, v in b.items()}})
    audit = [r for r in rows if r["full"]]
    outside = 0
    for r in audit:
        file_tests = set(data["file_tests"][r["module"]])
        outside += sum(1 for t, v in r["outcomes"].items() if v == "failed" and t not in file_tests)
    summary = {"split": args.split, "edits": len(rows), "audit_runs": len(audit),
               "audit_failures_outside_file_coverage": outside,
               "timeouts": sum(1 for r in rows if r.get("timeout")),
               "mean_output_bytes_pass": _mean([r["output_bytes"] for r in rows if not any(
                   v == "failed" for v in r["outcomes"].values())]),
               "mean_output_bytes_fail": _mean([r["output_bytes"] for r in rows if any(
                   v == "failed" for v in r["outcomes"].values())])}
    dest = Path(args.out) if args.out else REPO / "bench" / "optimizer_lab" / "results" / f"check-reuse-{args.split}.jsonl"
    dest.write_text(json.dumps(summary) + "\n" + "".join(json.dumps(r) + "\n" for r in out))
    print(json.dumps(summary))
    for r in out:
        print(r)


def _mean(values):
    return round(sum(values) / len(values), 1) if values else None



# ------------------------------------------------------------- phase 2: finer evidence
TRANSCRIPT_CAP = 40
COMPOUND_FIELDS = ("body", "orelse", "finalbody")


def _children(node):
    lists = []
    for field in COMPOUND_FIELDS:
        value = getattr(node, field, None)
        if isinstance(value, list) and value and hasattr(value[0], "lineno"):
            lists.append((field, value))
    if isinstance(node, ast.Try) and node.handlers:
        lists.append(("handlers", node.handlers))
    return lists


def _head_dump(node):
    clone = copy.copy(node)
    for field, _ in _children(node):
        setattr(clone, field, [])
    return ast.dump(clone)


def _header_end(node):
    firsts = [value[0].lineno for field, value in _children(node) if field != "handlers"]
    return min(firsts) - 1 if firsts else node.end_lineno


def _mark(node, out):
    out.update(range(node.lineno, node.end_lineno + 1))


def _mark_header(node, out):
    out.update(range(node.lineno, (_header_end(node) if _children(node) else node.end_lineno) + 1))


def _diff_lists(old, new, out):
    from difflib import SequenceMatcher
    matcher = SequenceMatcher(None, [ast.dump(x) for x in old], [ast.dump(x) for x in new], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace" and i2 - i1 == j2 - j1:
            for a, b in zip(old[i1:i2], new[j1:j2]):
                _diff_node(a, b, out)
        else:
            for a in old[i1:i2]:
                _mark(a, out)
            if tag == "insert":
                for k in (i1 - 1, i1):
                    if 0 <= k < len(old):
                        _mark_header(old[k], out)


def _diff_node(a, b, out):
    kids_a, kids_b = _children(a), _children(b)
    if type(a) is not type(b) or [f for f, _ in kids_a] != [f for f, _ in kids_b] or not kids_a:
        _mark(a, out)
        return
    if _head_dump(a) != _head_dump(b):
        out.update(range(a.lineno, _header_end(a) + 1))
    for (_, la), (_, lb) in zip(kids_a, kids_b):
        _diff_lists(la, lb, out)


def edit_sites(old_fn, new_fn):
    """Original-file lines of the statements an edit touches (conservative)."""
    out = set()
    _diff_lists(old_fn.body, new_fn.body, out)
    if not out and ast.dump(old_fn) != ast.dump(new_fn):
        out.update(range(old_fn.lineno, old_fn.end_lineno + 1))
    return sorted(out)


class Canon(ast.NodeTransformer):
    """Normal form for rewrites that are sound for built-in totally ordered types."""

    def __init__(self):
        self.names = {}

    def visit_Compare(self, node):
        self.generic_visit(node)
        if len(node.ops) == 1 and type(node.ops[0]) in (ast.Gt, ast.GtE):
            swapped = ast.Lt() if isinstance(node.ops[0], ast.Gt) else ast.LtE()
            return ast.Compare(left=node.comparators[0], ops=[swapped], comparators=[node.left])
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Not) and isinstance(node.operand, ast.BoolOp):
            flip = ast.Or() if isinstance(node.operand.op, ast.And) else ast.And()
            return ast.BoolOp(op=flip, values=[self.visit(ast.UnaryOp(op=ast.Not(), operand=v)) for v in node.operand.values])
        if isinstance(node.op, ast.Not) and isinstance(node.operand, ast.UnaryOp) and isinstance(node.operand.op, ast.Not):
            return ast.Call(func=ast.Name(id="bool", ctx=ast.Load()), args=[node.operand.operand], keywords=[])
        return node

    def visit_If(self, node):
        self.generic_visit(node)
        if node.orelse and isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not):
            node.test = node.test.operand
            node.body, node.orelse = node.orelse, node.body
        return node


def canonical_dump(fn):
    clone = copy.deepcopy(fn)
    names, used, nested = local_names(clone)
    if not nested:
        mapping = {}
        for node in ast.walk(clone):
            if isinstance(node, ast.Name) and node.id in names:
                mapping.setdefault(node.id, f"_l{len(mapping)}")
                node.id = mapping[node.id]
    clone = Canon().visit(clone)
    ast.fix_missing_locations(clone)
    return ast.dump(clone)


AMBIENT = {"environ", "getenv", "home", "cwd", "getcwd", "which", "open", "Popen", "run", "system", "check_output",
           "time", "monotonic", "perf_counter", "sleep", "random", "uuid4", "now", "today", "exists", "is_file",
           "is_dir", "read_text", "write_text", "read_bytes", "write_bytes", "mkdir", "glob", "iterdir", "listdir",
           "scandir", "stat", "unlink", "remove", "gethostname", "urlopen", "connect", "socket", "Thread", "Lock"}


def ambient_reads(fn) -> bool:
    """Static gate fixed before the held-out run: does the function touch state replay cannot supply?"""
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and node.id in AMBIENT:
            return True
        if isinstance(node, ast.Attribute) and node.attr in AMBIENT:
            return True
    return False


def signature_changed(old_fn, new_fn) -> bool:
    return (ast.dump(old_fn.args) != ast.dump(new_fn.args) or [ast.dump(d) for d in old_fn.decorator_list]
            != [ast.dump(d) for d in new_fn.decorator_list] or ast.dump(old_fn.returns or ast.Constant(None))
            != ast.dump(new_fn.returns or ast.Constant(None)))


def sites(args):
    work = Path(args.work)
    edits = [json.loads(line) for line in (work / f"edits-{args.split}.jsonl").read_text().splitlines()]
    originals = {}
    out = {}
    for edit in edits:
        module = edit["module"]
        if module not in originals:
            originals[module] = dict(functions_in(ast.parse((work / "tree" / module).read_text())))
        old_fn = originals[module][edit["qualname"]]
        new_fn = dict(functions_in(ast.parse(edit["source"])))[edit["qualname"]]
        out[edit["id"]] = {"lines": edit_sites(old_fn, new_fn), "canon_equal": canonical_dump(old_fn) == canonical_dump(new_fn),
                           "ambient": ambient_reads(old_fn), "signature": signature_changed(old_fn, new_fn)}
    (work / f"sites-{args.split}.json").write_text(json.dumps(out))
    print(json.dumps({"edits": len(out), "canon_equal": sum(v["canon_equal"] for v in out.values()),
                      "ast_equal": sum(e["ast_equal"] for e in edits),
                      "empty_sites": sum(not v["lines"] for v in out.values()),
                      "ambient": sum(v["ambient"] for v in out.values()), "signature": sum(v["signature"] for v in out.values())}))


def prepare2(args):
    work = Path(args.work)
    data = json.loads((work / "v0.json").read_text())
    plugin = work / "plugin2"
    plugin.mkdir(exist_ok=True)
    shutil.copy(WORKER, plugin / "check_reuse_worker.py")
    keys = [f"{c['module']}::{c['qualname']}" for c in data["candidates"]]
    tree = fresh_tree(work, "w2")
    base, _ = run_pytest(work, tree, "lines", lines=keys, plugin="plugin2", cover=True, spawn=True)
    lines = base["lines"]
    (work / "v0-spawn.json").write_text(json.dumps(base["spawned"]))
    func_tests, file_tests, via_fixture = defaultdict(set), defaultdict(set), base["via_fixture"]
    for test, entered in base["entered"].items():
        if base["outcomes"].get(test) != "passed":
            continue
        for rel, qual in entered:
            func_tests[f"{rel}::{qual}"].add(test)
            file_tests[rel].add(test)
    (work / "v0-fix.json").write_text(json.dumps({
        "func_tests": {k: sorted(v) for k, v in func_tests.items()},
        "file_tests": {k: sorted(v) for k, v in file_tests.items()},
        "via_fixture": {t: [list(x) for x in v] for t, v in via_fixture.items() if v}}))
    tree = fresh_tree(work, "w2")
    rec, _ = run_pytest(work, tree, "trace", record={k: TRANSCRIPT_CAP + 1 for k in keys}, plugin="plugin2")
    transcripts = {}
    for c in data["candidates"]:
        key = f"{c['module']}::{c['qualname']}"
        blobs, tests, seen = {}, {}, {}
        totals = rec["totals"].get(key, {})
        for test, names, blob in rec["recorded"].get(key, []):
            if not is_visible(test) or names[:1] == ["cls"]:
                continue
            bid = hashlib.sha1(bytes.fromhex(blob)).hexdigest()[:12]
            blobs[bid] = blob
            tests.setdefault(test, []).append(bid)
        complete = {t: len(v) == totals.get(t, -1) and len(v) <= TRANSCRIPT_CAP for t, v in tests.items()}
        probes = [{"id": bid, "args": blob} for bid, blob in sorted(blobs.items())]
        a = run_probe(work, work / "w2", "v2a", module_name(c["module"]), c["qualname"], probes, False, plugin="plugin2")
        b = run_probe(work, work / "w2", "v2b", module_name(c["module"]), c["qualname"], probes, False, plugin="plugin2")
        sig_a = {i: d for i, _, d in a.get("rows", [])}
        sig_b = {i: d for i, _, d in b.get("rows", [])}
        stable = {i for i in sig_a if sig_a[i] == sig_b.get(i) and sig_a[i] != "HARNESS"}
        for test in list(complete):
            if any(bid not in stable for bid in tests[test]) or [c["module"], c["qualname"]] in via_fixture.get(test, []):
                complete[test] = False
        first8 = sorted(stable, key=lambda bid: hashlib.sha256(bytes.fromhex(blobs[bid])).hexdigest())[:8]
        pert = {}
        if first8:
            sub = [{"id": bid, "args": blobs[bid]} for bid in first8]
            pa = run_probe(work, work / "w2", "v2c", module_name(c["module"]), c["qualname"], sub, True, plugin="plugin2")
            pb = run_probe(work, work / "w2", "v2d", module_name(c["module"]), c["qualname"], sub, True, plugin="plugin2")
            ra = {f"{i}|{l}": d for i, l, d in pa.get("rows", [])}
            rb = {f"{i}|{l}": d for i, l, d in pb.get("rows", [])}
            pert = {k: v for k, v in ra.items() if rb.get(k) == v and v != "HARNESS"}
        transcripts[key] = {"blobs": {bid: blobs[bid] for bid in stable}, "tests": tests, "complete": complete,
                            "v0": {i: sig_a[i] for i in stable}, "first8": first8, "pert_v0": pert}
    (work / "v0-lines.json").write_text(json.dumps(lines))
    (work / "v0-transcripts.json").write_text(json.dumps(transcripts))
    complete_checks = sum(sum(v["complete"].values()) for v in transcripts.values())
    all_checks = sum(len(v["complete"]) for v in transcripts.values())
    print(json.dumps({"functions": len(transcripts), "visible_function_checks": all_checks,
                      "complete_transcripts": complete_checks, "line_keys": len(lines)}))


def run_transcript(job):
    work = Path(job["work"])
    edit = job["edit"]
    trans = job["trans"]
    tree = fresh_tree(work, f"x{os.getpid()}")
    (tree / edit["module"]).write_text(edit["source"])
    probes = [{"id": bid, "args": blob} for bid, blob in sorted(trans["blobs"].items())]
    probe = run_probe(work, tree, f"x{os.getpid()}", module_name(edit["module"]), edit["qualname"], probes, False,
                      plugin="plugin2")
    first8 = [p for p in probes if p["id"] in set(trans["first8"])]
    pert = run_probe(work, tree, f"y{os.getpid()}", module_name(edit["module"]), edit["qualname"], first8, True,
                     plugin="plugin2") if first8 else {"rows": []}
    shutil.rmtree(tree, ignore_errors=True)
    return {"id": edit["id"], "sig": {i: d for i, _, d in probe["rows"]} if "rows" in probe else None,
            "sig_pert": {f"{i}|{l}": d for i, l, d in pert["rows"]} if "rows" in pert else None}


def transcripts_truth(args):
    work = Path(args.work)
    all_trans = json.loads((work / "v0-transcripts.json").read_text())
    path = work / f"trans-{args.split}.jsonl"
    done = {json.loads(line)["id"] for line in path.read_text().splitlines()} if path.exists() else set()
    edits = [json.loads(line) for line in (work / f"edits-{args.split}.jsonl").read_text().splitlines()]
    jobs = [{"work": str(work), "edit": e, "trans": all_trans[f"{e['module']}::{e['qualname']}"]}
            for e in edits if e["id"] not in done]
    print(f"{len(done)} done, {len(jobs)} to run", flush=True)
    with ProcessPoolExecutor(args.workers) as pool, open(path, "a") as out:
        for n, row in enumerate(pool.map(run_transcript, jobs), 1):
            out.write(json.dumps(row) + "\n")
            out.flush()


def run_delta(job):
    work = Path(job["work"])
    edit = job["edit"]
    tree = fresh_tree(work, f"d{os.getpid()}")
    (tree / edit["module"]).write_text(edit["source"])
    result, size = run_pytest(work, tree, f"d{os.getpid()}", select=job["tests"], timeout=150, plugin="plugin2")
    shutil.rmtree(tree, ignore_errors=True)
    if result is None:
        return {"id": edit["id"], "outcomes": {t: "failed" for t in job["tests"]}, "timeout": True, "output_bytes": size}
    return {"id": edit["id"], "outcomes": {k: v for k, v in result["outcomes"].items() if v != "passed"},
            "output_bytes": size}


def delta_truth(args):
    """Run tests that fixture-aware tracking adds to the file's dependency set but the first run skipped."""
    work = Path(args.work)
    data = json.loads((work / "v0.json").read_text())
    fix = json.loads((work / "v0-fix.json").read_text())
    passed = set(data["passed"])
    first = {json.loads(line)["id"]: json.loads(line) for line in (work / f"truth-{args.split}.jsonl").read_text().splitlines()}
    path = work / f"delta-{args.split}.jsonl"
    done = {json.loads(line)["id"] for line in path.read_text().splitlines()} if path.exists() else set()
    jobs = []
    for line in (work / f"edits-{args.split}.jsonl").read_text().splitlines():
        edit = json.loads(line)
        if edit["id"] in done or first[edit["id"]]["full"]:
            continue
        extra = sorted((set(fix["file_tests"].get(edit["module"], [])) & passed) - set(data["file_tests"][edit["module"]]))
        if extra:
            jobs.append({"work": str(work), "edit": edit, "tests": extra})
    print(f"{len(done)} done, {len(jobs)} to run", flush=True)
    with ProcessPoolExecutor(args.workers) as pool, open(path, "a") as out:
        for row in pool.map(run_delta, jobs):
            out.write(json.dumps(row) + "\n")
            out.flush()


def score2(args):
    """Phase-2 arms with fixture-aware dependencies, line level, canonical form and transcript replay."""
    work = Path(args.work)
    data = json.loads((work / "v0.json").read_text())
    fix = json.loads((work / "v0-fix.json").read_text())
    lines_v0 = json.loads((work / "v0-lines.json").read_text())
    trans_v0 = json.loads((work / "v0-transcripts.json").read_text())
    site_rows = json.loads((work / f"sites-{args.split}.json").read_text())
    trans_rows, pert_rows = {}, {}
    for line in (work / f"trans-{args.split}.jsonl").read_text().splitlines():
        row = json.loads(line)
        trans_rows[row["id"]] = row["sig"]
        pert_rows[row["id"]] = row.get("sig_pert")
    delta = {}
    delta_path = work / f"delta-{args.split}.jsonl"
    if delta_path.exists():
        for line in delta_path.read_text().splitlines():
            row = json.loads(line)
            delta[row["id"]] = row
    rows = [json.loads(line) for line in (work / f"truth-{args.split}.jsonl").read_text().splitlines()]
    passed = set(data["passed"])
    visible = {t for t in passed if is_visible(t)}
    candidates = {(c["module"], c["qualname"]): c for c in data["candidates"]}
    arms = ["A0_rerun", "A1n_ast", "A1c_canonical", "A2_function_naive", "A2x_function", "A2x_file", "A2xL_line",
            "A3_probes8", "A3p_perturbed", "A3c_transcript", "A3g_probes8_guarded", "A3cg_transcript_guarded",
            "A5_line_or_transcript", "A6_canon_line", "A7_full_stack", "A8_guarded_stack"]
    table = defaultdict(lambda: defaultdict(float))
    per_edit = []
    for row in rows:
        key = f"{row['module']}::{row['qualname']}"
        cand = candidates[(row["module"], row["qualname"])]
        rel_naive = set(cand["visible"])
        rel = set(fix["func_tests"].get(key, [])) & visible
        file_vis = set(fix["file_tests"].get(row["module"], [])) & visible
        site = set(site_rows[row["id"]]["lines"])
        canon = site_rows[row["id"]]["canon_equal"] or row["ast_equal"]
        outcomes = dict(row["outcomes"])
        outcomes.update({t: v for t, v in delta.get(row["id"], {}).get("outcomes", {}).items()})
        failed = {t for t, v in outcomes.items() if v == "failed"}
        vis_fail = failed & visible
        ind_fail = failed & (passed - visible)
        reached = {t for t in rel if site & set(lines_v0.get(key, {}).get(t, []))}
        trans = trans_v0[key]
        sig = trans_rows.get(row["id"])
        agree_check = set()
        for test in rel:
            bids = trans["tests"].get(test, [])
            if sig is not None and trans["complete"].get(test) and bids and all(sig.get(b) == trans["v0"].get(b) for b in bids):
                agree_check.add(test)
        first8 = trans["first8"]
        probes_agree = bool(first8) and sig is not None and all(sig.get(b) == trans["v0"].get(b) for b in first8)
        pert_agree = probes_agree and pert_rows.get(row["id"]) is not None and all(
            pert_rows[row["id"]].get(k) == v for k, v in trans["pert_v0"].items())
        skip = {"A0_rerun": set(), "A1n_ast": visible if row["ast_equal"] else set(),
                "A1c_canonical": visible if canon else set(), "A2_function_naive": visible - rel_naive,
                "A2x_function": visible - rel, "A2x_file": visible - file_vis, "A2xL_line": visible - reached,
                "A3_probes8": (visible - rel) | (rel if probes_agree else set()),
                "A3p_perturbed": (visible - rel) | (rel if pert_agree else set()),
                "A3c_transcript": (visible - rel) | agree_check}
        guard_ok = not site_rows[row["id"]]["ambient"] and not site_rows[row["id"]]["signature"]
        skip["A3g_probes8_guarded"] = (visible - rel) | (rel if probes_agree and guard_ok else set())
        skip["A3cg_transcript_guarded"] = (visible - rel) | (agree_check if guard_ok else set())
        skip["A5_line_or_transcript"] = (visible - rel) | (rel - reached) | agree_check
        skip["A6_canon_line"] = visible if canon else skip["A2xL_line"]
        skip["A7_full_stack"] = visible if canon else skip["A5_line_or_transcript"]
        skip["A8_guarded_stack"] = visible if canon else (visible - rel) | (rel - reached) | (agree_check if guard_ok else set())
        unsound = {"A3_probes8": rel if probes_agree else set(), "A3p_perturbed": rel if pert_agree else set(),
                   "A3c_transcript": agree_check, "A3g_probes8_guarded": rel if probes_agree and guard_ok else set(),
                   "A3cg_transcript_guarded": agree_check if guard_ok else set(),
                   "A8_guarded_stack": (agree_check & reached) if (guard_ok and not canon) else set(),
                   "A5_line_or_transcript": agree_check & reached, "A7_full_stack": (agree_check & reached) if not canon else set()}
        base_accept = not vis_fail
        flags = {}
        for arm in arms:
            skipped = skip[arm]
            accept = not (vis_fail - skipped)
            b = table[(arm, row["class"])]
            b["edits"] += 1
            b["visible_skipped"] += len(skipped)
            b["visible_total"] += len(visible)
            b["relevant_skipped"] += len(skipped & rel)
            b["relevant_total"] += len(rel)
            b["unsound_skips"] += len(unsound.get(arm, set()))
            b["fully_skipped_relevant"] += 1 if rel <= skipped else 0
            b["accepted"] += accept
            b["reuse_regressions"] += 1 if accept and not base_accept else 0
            b["bad_accepts"] += 1 if accept and ind_fail else 0
            flags[arm] = int(accept)
        per_edit.append({"id": row["id"], "module": row["module"], "function": row["qualname"], "class": row["class"],
                         "kind": row["kind"], "visible_failures": len(vis_fail), "independent_failures": len(ind_fail),
                         "relevant_checks": len(rel), "reached_checks": len(reached), "transcript_agree": len(agree_check),
                         "probes8_agree": probes_agree, "timeout": bool(row.get("timeout")), "accepted": flags})
    out = []
    for (arm, cls), b in sorted(table.items(), key=lambda kv: (kv[0][1], arms.index(kv[0][0]))):
        out.append({"split": args.split, "class": cls, "arm": arm, **{k: int(v) for k, v in b.items()}})
    stem = f"check-reuse-{args.split}"
    results = REPO / "bench" / "optimizer_lab" / "results"
    (results / f"{stem}-phase2.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))
    (results / f"{stem}-edits.jsonl").write_text("".join(json.dumps(r) + "\n" for r in per_edit))
    print(f"{'class':8} {'arm':22} {'edits':>5} {'rel_skipped':>13} {'regress':>7} {'bad_acc':>7} {'unsound':>7}")
    for r in out:
        print(f"{r['class']:8} {r['arm']:22} {r['edits']:>5} {r['relevant_skipped']:>6}/{r['relevant_total']:<6} "
              f"{r['reuse_regressions']:>7} {r['bad_accepts']:>7} {r.get('unsound_skips', 0):>7}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("prepare", "edits", "truth", "score", "prepare2", "sites", "transcripts", "delta", "score2"):
        p = sub.add_parser(name)
        p.add_argument("--work", required=True)
        if name not in ("prepare", "prepare2"):
            p.add_argument("--split", choices=("dev", "held"), default="dev")
        if name in ("truth", "transcripts", "delta"):
            p.add_argument("--workers", type=int, default=4)
            p.add_argument("--audit-every", type=int, default=8)
            p.add_argument("--limit", type=int, default=0)
        if name == "score":
            p.add_argument("--out")
    args = parser.parse_args(argv)
    {"prepare": prepare, "edits": build_edits, "truth": truth, "score": score, "prepare2": prepare2,
     "sites": sites, "transcripts": transcripts_truth, "delta": delta_truth, "score2": score2}[args.cmd](args)


if __name__ == "__main__":
    main()

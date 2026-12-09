"""Deterministic digests of failing pytest output, scored by whether the edit stays localizable.

A coding agent that reruns a check after an edit pays for every byte the check prints.
Passing runs are short; failing runs repeat one root cause across many tests. This module
compares byte-saving views of the same failure text without a model:

* ``full``      the ``--tb=short`` text as printed
* ``head``      the first N bytes (the usual blunt truncation)
* ``line``      one line per failing test: its innermost frame and error (``--tb=line`` style)
* ``cluster``   failures grouped by (error line, innermost project frame); the first
                traceback of each group is kept, the rest are listed by test id only

Quality proxy: *localization*. Does the view still contain a frame inside the edited
function? That is a necessary condition for an agent to find the edit from the output,
not a sufficient one; a model-in-the-loop check is the real gate.
"""
from __future__ import annotations

import re
from collections import OrderedDict

HEADER = re.compile(r"^_{3,} (.+?) _{3,}$")
FRAME = re.compile(r"^(\S+?\.py):(\d+): (?:in (\S+)|(\w[\w.]*)(?:: (.*))?)$")
ERROR = re.compile(r"^E\s+(.*)$")
SECTION = re.compile(r"^={3,} ")
NUMBERS = re.compile(r"\d+")
ADDRESS = re.compile(r"0x[0-9a-fA-F]+")


def parse_failures(text: str):
    """Split a ``--tb=short`` report into one dict per failing test."""
    blocks, current, inside = [], None, False
    for line in text.splitlines():
        if SECTION.match(line):
            inside = "FAILURES" in line or "ERRORS" in line
            if current:
                blocks.append(current)
                current = None
            continue
        if not inside:
            continue
        header = HEADER.match(line)
        if header:
            if current:
                blocks.append(current)
            current = {"name": header.group(1), "lines": [], "frames": [], "errors": []}
            continue
        if current is None:
            continue
        current["lines"].append(line)
        frame = FRAME.match(line)
        if frame:
            current["frames"].append((frame.group(1), int(frame.group(2))))
        error = ERROR.match(line)
        if error:
            current["errors"].append(error.group(1))
    if current:
        blocks.append(current)
    return blocks


WHERE = re.compile(r"where .*? = (?:<[^>]*>\.)?([A-Za-z_][\w.]*)\(")


def _innermost_project_frame(block, project_prefixes):
    for path, line in reversed(block["frames"]):
        if path.startswith(project_prefixes):
            return path, line
    return None


def callee_names(block):
    return sorted({m.group(1).split(".")[-1] for line in block["errors"] for m in [WHERE.search(line)] if m})


def cluster_key(block, project_prefixes=("carpool/",)):
    """Same normalized error, same innermost project frame (or, failing that, the same called names)."""
    error = NUMBERS.sub("N", ADDRESS.sub("0x?", block["errors"][0] if block["errors"] else ""))[:100]
    frame = _innermost_project_frame(block, project_prefixes)
    return error, frame, () if frame else tuple(callee_names(block))


def render_full(blocks):
    out = []
    for block in blocks:
        out.append(f"___ {block['name']} ___")
        out.extend(block["lines"])
    return "\n".join(out)


def render_line(blocks):
    out = []
    for block in blocks:
        path, line = block["frames"][-1] if block["frames"] else ("?", 0)
        error = block["errors"][0] if block["errors"] else ""
        out.append(f"{path}:{line}: {block['name']}: {error}"[:200])
    return "\n".join(out)


def render_cluster(blocks, project_prefixes=("carpool/",), listed=8):
    groups = OrderedDict()
    for block in blocks:
        groups.setdefault(cluster_key(block, project_prefixes), []).append(block)
    out = []
    for members in groups.values():
        first = members[0]
        out.append(f"___ {first['name']} ___")
        out.extend(first["lines"])
        if len(members) > 1:
            names = [m["name"] for m in members[1:listed + 1]]
            more = len(members) - 1 - len(names)
            out.append(f"... {len(members) - 1} more test(s) fail the same way: " + ", ".join(names)
                       + (f" (+{more} more)" if more > 0 else ""))
    return "\n".join(out)


def view_texts(text: str, head_bytes: int = 2000):
    blocks = parse_failures(text)
    last = text.strip().splitlines()[-1] if text.strip() else ""
    return {"full": text, "head": text.encode()[:head_bytes].decode(errors="ignore"),
            "line": render_line(blocks) + "\n" + last, "cluster": render_cluster(blocks) + "\n" + last}, blocks


def localizes(view: str, module: str, first_line: int, last_line: int, name: str = "") -> str:
    """How the view points at the edited function: ``frame`` (a frame inside it), ``name`` (the function is
    named in an error line, as ``where x = f(...)`` does for wrong return values), or ``""`` (neither)."""
    for match in re.finditer(re.escape(module) + r":(\d+)", view):
        if first_line <= int(match.group(1)) <= last_line:
            return "frame"
    if name and any(re.search(rf"\b{re.escape(name)}\(", line) for line in view.splitlines() if line.startswith("E")):
        return "name"
    return ""


# ----------------------------------------------------------------------------- study
def _run_text(work, edit, select, tb):
    import subprocess
    import sys
    from . import check_reuse as cr

    tree = cr.fresh_tree(work, f"f{__import__('os').getpid()}")
    (tree / edit["module"]).write_text(edit["source"])
    import json
    path = work / f"f{__import__('os').getpid()}.select.json"
    path.write_text(json.dumps(sorted(select)))
    targets = sorted({n.split("::")[0] for n in select})
    run = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", f"--tb={tb}", "-p", "no:cacheprovider",
                          "-p", "check_reuse_worker", *targets], cwd=tree, capture_output=True, text=True, timeout=150,
                         env=cr.env_for(work, plugin="plugin2", CR_ROOT=str(tree), CR_SELECT=str(path)))
    import shutil
    shutil.rmtree(tree, ignore_errors=True)
    return run.stdout


def _study_job(job):
    import ast
    from .check_reuse import functions_in
    work, edit, select = job["work"], job["edit"], job["select"]
    from pathlib import Path
    work = Path(work)
    new_fn = dict(functions_in(ast.parse(edit["source"])))[edit["qualname"]]
    first, last = new_fn.lineno, new_fn.end_lineno
    name = edit["qualname"].split(".")[-1]
    try:
        auto = _run_text(work, edit, select, "auto")
        short = _run_text(work, edit, select, "short")
        line = _run_text(work, edit, select, "line")
    except Exception:
        return None
    views, blocks = view_texts(short)
    views["full"] = auto
    views["short"] = short
    views["tbline"] = line
    sizes = {k: len(v.encode()) for k, v in views.items()}
    where = {k: localizes(v, edit["module"], first, last, name) for k, v in views.items()}
    return {"id": edit["id"], "kind": edit["kind"], "class": edit["class"], "failing_tests": len(blocks),
            "clusters": len({cluster_key(b) for b in blocks}), "bytes": sizes, "localized": where}


def study(work, split="dev", per_kind=12, workers=4):
    import hashlib
    import json
    from collections import defaultdict
    from concurrent.futures import ProcessPoolExecutor
    from pathlib import Path
    from . import check_reuse as cr

    work = Path(work)
    data = json.loads((work / "v0.json").read_text())
    edits = {json.loads(l)["id"]: json.loads(l) for l in (work / f"edits-{split}.jsonl").read_text().splitlines()}
    by_kind = defaultdict(list)
    for line in (work / f"truth-{split}.jsonl").read_text().splitlines():
        row = json.loads(line)
        failed = [t for t, v in row["outcomes"].items() if v == "failed"]
        if failed and not row.get("timeout") and not row["full"]:
            by_kind[(row["class"], row["kind"])].append((row["id"], failed))
    jobs = []
    for kind, items in sorted(by_kind.items()):
        items.sort(key=lambda x: hashlib.sha1(x[0].encode()).hexdigest())
        for eid, failed in items[:per_kind]:
            jobs.append({"work": str(work), "edit": edits[eid], "select": data["file_tests"][edits[eid]["module"]]})
    with ProcessPoolExecutor(workers) as pool:
        rows = [r for r in pool.map(_study_job, jobs) if r]
    return rows


def summarize(rows):
    import statistics
    arms = ["full", "short", "head", "tbline", "line", "cluster"]
    out = {"edits": len(rows), "failing_tests_median": statistics.median(r["failing_tests"] for r in rows),
           "failing_tests_mean": round(statistics.mean(r["failing_tests"] for r in rows), 1), "arms": {}}
    full_loc = [bool(r["localized"]["short"]) for r in rows]
    for arm in arms:
        sizes = [r["bytes"][arm] for r in rows]
        loc = [r["localized"][arm] for r in rows]
        out["arms"][arm] = {"bytes_mean": round(statistics.mean(sizes)), "bytes_median": round(statistics.median(sizes)),
                            "bytes_total": sum(sizes), "localized_frame": sum(x == "frame" for x in loc),
                            "localized_name": sum(x == "name" for x in loc), "not_localized": sum(x == "" for x in loc),
                            "lost_vs_short": sum(1 for a, b in zip(full_loc, loc) if a and not b)}
    return out


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True)
    parser.add_argument("--split", default="dev")
    parser.add_argument("--per-kind", type=int, default=12)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    rows = study(args.work, args.split, args.per_kind)
    summary = summarize(rows)
    Path(args.out).write_text(json.dumps(summary) + "\n" + "".join(json.dumps(r) + "\n" for r in rows))
    print(json.dumps(summary, indent=1))

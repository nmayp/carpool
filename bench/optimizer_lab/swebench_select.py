"""Pick the SWE-bench Verified tasks for the public plugin test by a fixed rule (`PLAN-public-plugin-test.md`).

Rule: for each (repository, version) in `RULE`, the `SIZE` instances rated "<15 min fix" with the lowest instance IDs.
Tasks of one version share an environment, so a helper that keeps its context can reuse what it read.

    python -m bench.optimizer_lab.swebench_select --parquet SWE-bench_Verified/test.parquet \\
        --out bench/optimizer_lab/fixtures/swebench_verified_batches.json

The parquet is the public `princeton-nlp/SWE-bench_Verified` test split. Reading it needs `pyarrow`; `select` itself
takes plain rows, so the rule is tested without it.

`--heldout` applies the rule of the helper-v2 test (DIARY, 2026-12-10), written before any of its sessions: the next six
Django 3.0 issues after the six above, and the first six of Django 3.1. An issue that the venv grader cannot judge (its
official fix does not resolve there, or an empty change does) is passed with `--exclude` and replaced by the next one.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

RULE = [("sympy/sympy", "1.5"), ("django/django", "3.0")]
HELDOUT = [("django/django", "3.0", 6), ("django/django", "3.1", 0)]  # (repository, version, issues skipped)
SIZE = 6
EASY = "<15 min fix"
KEEP = ("instance_id", "base_commit", "environment_setup_commit")


def select(rows, rule=RULE, size=SIZE, exclude=()):
    """Each rule entry is (repository, version) or (repository, version, skip): the `size` easy instances with the
    lowest IDs after the first `skip`, leaving out the excluded IDs (the skipped ones are counted before exclusion)."""
    batches = []
    for entry in rule:
        repo, version, skip = (*entry, 0)[:3]
        pool = sorted((r for r in rows if r["repo"] == repo and r["version"] == version and r["difficulty"] == EASY),
                      key=lambda r: r["instance_id"])[skip:]
        pool = [r for r in pool if r["instance_id"] not in exclude]
        if len(pool) < size:
            raise ValueError(f"{repo} {version}: {len(pool)} easy instances, need {size}")
        batches.append({"repo": repo, "version": version, "tasks": [
            {**{k: r[k] for k in KEEP}, "FAIL_TO_PASS": json.loads(r["FAIL_TO_PASS"]),
             "PASS_TO_PASS": json.loads(r["PASS_TO_PASS"])} for r in pool[:size]]})
    out = {"source": "princeton-nlp/SWE-bench_Verified, test split", "rule": {"pairs": rule, "size": size,
           "difficulty": EASY, "order": "instance_id"}, "batches": batches}
    if exclude:
        out["rule"]["excluded"] = sorted(exclude)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--parquet", type=Path, required=True)
    p.add_argument("--out", type=Path)
    p.add_argument("--heldout", action="store_true", help="the helper-v2 rule instead of the plugin test's")
    p.add_argument("--exclude", nargs="*", default=[], help="instance IDs the venv grader cannot judge")
    a = p.parse_args()
    import pyarrow.parquet as pq

    res = select(pq.read_table(a.parquet).to_pylist(), rule=HELDOUT if a.heldout else RULE, exclude=set(a.exclude))
    if a.out:
        a.out.write_text(json.dumps(res, indent=1) + "\n")
    for b in res["batches"]:
        print(b["repo"], b["version"], [t["instance_id"] for t in b["tasks"]])


if __name__ == "__main__":
    main()

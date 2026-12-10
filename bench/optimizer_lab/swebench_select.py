"""Pick the SWE-bench Verified tasks for the public plugin test by a fixed rule (`PLAN-public-plugin-test.md`).

Rule: for each (repository, version) in `RULE`, the `SIZE` instances rated "<15 min fix" with the lowest instance IDs.
Tasks of one version share an environment, so a helper that keeps its context can reuse what it read.

    python -m bench.optimizer_lab.swebench_select --parquet SWE-bench_Verified/test.parquet \\
        --out bench/optimizer_lab/fixtures/swebench_verified_batches.json

The parquet is the public `princeton-nlp/SWE-bench_Verified` test split. Reading it needs `pyarrow`; `select` itself
takes plain rows, so the rule is tested without it.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

RULE = [("sympy/sympy", "1.5"), ("django/django", "3.0")]
SIZE = 6
EASY = "<15 min fix"
KEEP = ("instance_id", "base_commit", "environment_setup_commit")


def select(rows, rule=RULE, size=SIZE):
    batches = []
    for repo, version in rule:
        pool = sorted((r for r in rows if r["repo"] == repo and r["version"] == version and r["difficulty"] == EASY),
                      key=lambda r: r["instance_id"])
        if len(pool) < size:
            raise ValueError(f"{repo} {version}: {len(pool)} easy instances, need {size}")
        batches.append({"repo": repo, "version": version, "tasks": [
            {**{k: r[k] for k in KEEP}, "FAIL_TO_PASS": json.loads(r["FAIL_TO_PASS"]),
             "PASS_TO_PASS": json.loads(r["PASS_TO_PASS"])} for r in pool[:size]]})
    return {"source": "princeton-nlp/SWE-bench_Verified, test split", "rule": {"pairs": rule, "size": size,
            "difficulty": EASY, "order": "instance_id"}, "batches": batches}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--parquet", type=Path, required=True)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    import pyarrow.parquet as pq

    res = select(pq.read_table(a.parquet).to_pylist())
    if a.out:
        a.out.write_text(json.dumps(res, indent=1) + "\n")
    for b in res["batches"]:
        print(b["repo"], b["version"], [t["instance_id"] for t in b["tasks"]])


if __name__ == "__main__":
    main()

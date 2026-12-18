"""Validate and score paired Claude Code queues from aggregate JSON."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

from carpool.session import label

FORMAT = "carpool-claude-pilot/1"
ARMS = ("fresh", "shared", "repeat", "balanced", "trim", "cache", "relay", "caveman", "rtk", "compact", "carpool")
MATCH = ("revision", "model", "effort", "permissions", "client", "cache", "schedule", "rubric")
COUNTS = ("calls", "retries", "resends", "input", "cache_read", "cache_write", "output")
# Each block is a queue. Split the repair, refactor and test blocks from the documentation queue.
PROJECTS = ("click", "requests", "lodash", "semver")
BLOCKS = (("repair", 1), ("refactor", 1), ("tests", 2), ("docs", 2))


def template(baseline="shared", candidate="balanced"):
    blocks, projects = [], {}
    for project in PROJECTS:
        for family, n in BLOCKS:
            block = {"id": f"{project}-{family}", "family": family}
            for arm in (baseline, candidate):
                block[arm] = {**dict.fromkeys(MATCH + COUNTS + ("usd", "seconds")),
                              "checks": {f"{family}-{i + 1}": None for i in range(n)}}
            blocks.append(block)
            projects[block["id"]] = project
    return {"format": FORMAT, "synthetic": False, "baseline": baseline, "candidate": candidate,
            "versions": {baseline: None, candidate: None}, "blocks": blocks, "projects": projects}


def fixture():
    """Invented counts to exercise the scorer, including a failed check and a more expensive family."""
    data = template("shared", "repeat")
    data.update(synthetic=True, versions={"shared": "fixture-a", "repeat": "fixture-b"})
    for i, block in enumerate(data["blocks"]):
        for arm in data["versions"]:
            run = block[arm]
            run.update(dict.fromkeys(MATCH, "fixture"))
            run.update(calls=3, retries=0, resends=0, input=200, cache_read=500, cache_write=80, output=30,
                       usd=0.1 if arm == "shared" else 0.13 if block["family"] == "docs" else 0.095,
                       seconds=10 + i)
            run["checks"] = dict.fromkeys(run["checks"], True)
    data["blocks"][0]["repeat"]["checks"]["repair-1"] = False
    return data


def _validate(data):
    if not (isinstance(data, dict) and data.get("format") == FORMAT and type(data.get("synthetic")) is bool
            and isinstance(data.get("blocks"), list) and data["blocks"] and isinstance(data.get("versions"), dict)):
        raise ValueError("expected a paired pilot file with blocks")
    arms = (data.get("baseline"), data.get("candidate"))
    if arms[0] == arms[1] or any(a not in ARMS for a in arms):
        raise ValueError("choose two distinct arms")
    for a in arms:
        label(data["versions"].get(a))
    seen = set()
    for block in data["blocks"]:
        if not isinstance(block, dict) or set(block) != {"id", "family", *arms}:
            raise ValueError("each block needs an ID, family and both arms")
        key = label(block["id"])
        label(block["family"])
        if key in seen:
            raise ValueError("duplicate block ID")
        seen.add(key)
        for arm in arms:
            r = block[arm]
            if not isinstance(r, dict) or set(r) != {*MATCH, *COUNTS, "seconds", "usd", "checks"}:
                raise ValueError(f"{key} must include all fields, including failed attempts")
            for name in MATCH:
                label(r[name])
                if r[name] != block[arms[0]][name]:
                    raise ValueError(f"{key} differs in {name}")
            if any(type(r[k]) is not int or not 0 <= r[k] < 10**14 for k in COUNTS):
                raise ValueError(f"{key} has invalid usage")
            for name in ("usd", "seconds"):
                if type(r[name]) not in (int, float) or not 0 <= r[name] < 1e12:
                    raise ValueError(f"{key} has missing or invalid {name}")
            if not isinstance(r["checks"], dict) or not r["checks"]:
                raise ValueError("provide a pass or fail for every task")
            for task, result in r["checks"].items():
                label(task)
                if type(result) is not bool:
                    raise ValueError("task decisions must be true or false")
        if block[arms[0]]["checks"].keys() != block[arms[1]]["checks"].keys():
            raise ValueError("different tasks or checks")
    if "projects" in data:
        projects = data["projects"]
        if not isinstance(projects, dict) or set(projects) != seen:
            raise ValueError("assign every queue to exactly one project")
        for project in projects.values():
            label(project)
    return arms


def _arm(blocks, arm):
    runs = [b[arm] for b in blocks]
    totals = {k: sum(r[k] for r in runs) for k in (*COUNTS, "usd", "seconds")}
    accepted = sum(sum(r["checks"].values()) for r in runs)
    n = sum(len(r["checks"]) for r in runs)
    uncached = totals["input"] + totals["output"] + totals["cache_write"]
    return dict(totals, tasks=n, accepted=accepted, pass_rate=accepted / n,
                usd_per_accepted=totals["usd"] / accepted if accepted else None,
                uncached_plus_output_per_accepted=uncached / accepted if accepted else None)


def _savings(pairs):
    """Fixed-work spend and cost per passing check have different denominators."""
    left, right, passed_left, passed_right = map(sum, zip(*pairs))
    spend = 100 * (1 - right / left) if left else None
    per_pass = None
    if left and passed_left and passed_right:
        per_pass = 100 * (1 - (right / passed_right) / (left / passed_left))
    return spend, per_pass


def _compare(blocks, a, b, projects):
    changes = {"regressions": [], "improvements": []}
    for x in blocks:
        for task, before in x[a]["checks"].items():
            if before != x[b]["checks"][task]:
                changes["regressions" if before else "improvements"].append([x["id"], task])
    # Keep every queue and every repeat from one project together, including both arms.
    groups = defaultdict(list)
    for x in blocks:
        groups[projects[x["id"]] if projects else x["id"]].append(x)
    pairs = []
    for group in groups.values():
        left, right = _arm(group, a), _arm(group, b)
        pairs.append((left["usd"], right["usd"], left["accepted"], right["accepted"]))
    spend, per_pass = _savings(pairs)
    interval = lower = spend_lower = None
    if len(pairs) >= 10:
        rng = random.Random(0)
        costs, reps = zip(*(_savings(rng.choices(pairs, k=len(pairs))) for _ in range(2000)))
        if None not in costs:
            spend_lower = sorted(costs)[99]
        if None not in reps:
            ordered = sorted(reps)
            interval, lower = [ordered[49], ordered[1950]], ordered[99]
    return {"queues": len(blocks), a: _arm(blocks, a), b: _arm(blocks, b), **changes,
            "spend_savings_pct": spend, "spend_lower_95_pct": spend_lower,
            "usd_per_accepted_savings_pct": per_pass,
            "resampling_unit": "project" if projects else "queue",
            "exploratory_paired_95_pct": interval, "savings_lower_95_pct": lower,
            "more_expensive": [x["id"] for x in blocks if x[b]["usd"] > x[a]["usd"]],
            "slower": [x["id"] for x in blocks if x[b]["seconds"] > x[a]["seconds"]]}


def _design(data):
    """The pre-run manifest fixes projects, schedules, versions, checks and matched conditions."""
    planned = json.loads(json.dumps(data))
    for block in planned["blocks"]:
        for arm in (planned["baseline"], planned["candidate"]):
            run = block[arm]
            run.update(dict.fromkeys((*COUNTS, "seconds", "usd")))
            run["checks"] = dict.fromkeys(run["checks"])
    return planned


def _criteria(data, design, overall, families):
    """Conservative screening rule for a fixed sample of independent projects with equal task mix.

    One project fails if ANY previously passing task is lost. For zero losses the exact
    binomial upper limit is 1 - alpha ** (1/n). This also bounds average pass-rate loss
    for the same mix. Gains never cancel losses. Nothing here verifies sampling or grading.
    """
    projects = data.get("projects", {})
    baseline, candidate = data["baseline"], data["candidate"]
    problems = []
    if data["synthetic"]:
        problems.append("synthetic data")
    if baseline != "shared" or candidate not in ("balanced", "compact", "carpool"):
        problems.append("requires shared Claude Code vs balanced, compact or the default carpool workflow")
    digest = None
    if design is not None:
        if design != _design(data):
            raise ValueError("results differ from the pre-run design or its planned checks")
        digest = hashlib.sha256(json.dumps(design, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    else:
        problems.append("missing pre-run design")
    if not {f for f, _ in BLOCKS}.issubset(families):
        problems.append("missing workload family")
    mix = defaultdict(Counter)
    if projects:
        for x in data["blocks"]:
            mix[projects[x["id"]]][x["family"]] += len(x[baseline]["checks"])
    balanced = bool(mix) and len({tuple(sorted(v.items())) for v in mix.values()}) == 1
    if not balanced:
        problems.append("requires the same planned task counts by family in each project")
    if any(not (x[arm]["usd"] and x[arm]["calls"] and x[arm]["seconds"])
           for x in data["blocks"] for arm in (baseline, candidate)):
        problems.append("empty run or unpriced usage")
    upper = None
    if overall["regressions"]:
        problems.append("lost at least one baseline pass")
    elif balanced:
        upper = -100 * math.expm1(math.log(.05) / len(mix))
        if upper > 2:
            problems.append("insufficient independent projects for the 2% risk limit")
    for family, report in [("pooled", overall), *families.items()]:
        for key, metric in (("spend_lower_95_pct", "total spend"), ("savings_lower_95_pct", "cost per pass")):
            if report[key] is None or report[key] < 15 - 1e-10:
                problems.append(f"{family} lacks a 95% lower savings bound of at least 15% on {metric}")
    return {"design_sha256": digest, "projects": len(mix), "any_loss_upper_95_pct_if_zero": upper,
            "minimum_savings_pct": 15, "max_loss_risk_pct": 2, "reasons": problems,
            "scope": "Fixed sample of independent comparable projects. Paired bootstrap cost bounds. "
                     "Exact one-sided zero-loss limit on any lost pass per project. "
                     "Check outcomes only. Sampling and pre-registration require external verification."}


def score(data, design=None):
    a, b = _validate(data)
    blocks, projects = data["blocks"], data.get("projects")
    overall = _compare(blocks, a, b, projects)
    families = {f: _compare([x for x in blocks if x["family"] == f], a, b, projects)
                for f in sorted({x["family"] for x in blocks})}
    criteria = _criteria(data, design, overall, families)
    decision = "fixture only" if data["synthetic"] else "inconclusive pilot"
    if not criteria["reasons"]:
        decision = "meets cost and checked-quality criteria for this design"
    return {"synthetic": data["synthetic"], "baseline": a, "candidate": b,
            "versions": {k: data["versions"][k] for k in (a, b)},
            "decision": decision, "criteria": criteria, "overall": overall, "families": families}


def main():
    import sys

    if sys.argv[1:2] == ["run"]:
        # One entry point: `run` prepares isolated copies, runs both arms, grades, saves aggregates and scores.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import claude_dev

        parser = argparse.ArgumentParser(prog="claude_pilot.py", description=claude_dev.__doc__,
                                         formatter_class=argparse.RawDescriptionHelpFormatter)
        claude_dev.add_parser(parser.add_subparsers(dest="command", required=True))
        args = parser.parse_args()
        raise SystemExit(args.fn(args))
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--fixture", action="store_true", help="score synthetic inputs")
    source.add_argument("--template", action="store_true", help="emit an unfilled 24-task design")
    source.add_argument("--score", type=Path, help="score paired aggregate JSON")
    parser.add_argument("--design", type=Path, help="frozen template with versions and matching conditions filled, "
                        "usage, costs, seconds and pass/fail values left null. Use with --score.")
    parser.add_argument("--baseline", choices=ARMS, default="shared")
    parser.add_argument("--candidate", choices=ARMS, default="balanced")
    args = parser.parse_args()
    try:
        if args.design and not args.score:
            parser.error("--design requires --score")
        if args.template:
            if args.baseline == args.candidate:
                parser.error("choose two distinct arms")
            result = template(args.baseline, args.candidate)
        else:
            design = json.loads(args.design.read_text(encoding="utf-8")) if args.design else None
            result = score(fixture() if args.fixture else json.loads(args.score.read_text(encoding="utf-8")), design)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

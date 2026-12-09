"""Show either arm of Carpool's recorded Click parser repair."""

import argparse
import json
from pathlib import Path


def main() -> None:
    labels = {"baseline": "without carpool", "candidate": "with carpool"}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=labels)
    arm = parser.parse_args().arm

    root = Path(__file__).resolve().parents[2]
    log = root / "results/dev-workflows/sonnet-conversation-cache.json"
    report = json.loads(log.read_text(encoding="utf-8"))
    task = next(item for item in report["tasks"] if item["task"] == "click-option-terminator")
    run = task[arm]

    print(labels[arm])
    print(f"{run['input_tokens']:,} input tokens  |  {run['calls']} model calls")
    print(f"{run['cache_reads']:,} read from cache  |  {run['cache_writes']:,} written to cache")
    print("Behavioral checks passed" if run["passed"] else "Behavioral checks failed")


if __name__ == "__main__":
    main()

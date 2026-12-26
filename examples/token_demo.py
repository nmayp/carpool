"""Run one arm of the offline token demo on the bundled 24 tasks."""

import argparse

from junyir.backends import MockBackend
from junyir.cli import load_tasks
from junyir.ledger import score
from junyir.router import run_junyir, run_individual


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    routes = {
        "direct": ("without junyir", run_individual),
        "grouped": ("with junyir", run_junyir),
    }
    parser.add_argument("route", choices=routes)
    args = parser.parse_args()

    tasks = load_tasks(None)
    backend = MockBackend({task.id: task.answers[0] for task in tasks}, overhead=1_200)
    name, run = routes[args.route]
    result = run(tasks, backend)
    report = score(name, tasks, result.answers, result.ledger)
    calls = report.ledger.n_calls
    print(name)
    print(f"{calls} {'call' if calls == 1 else 'calls'}  |  {report.ledger.total_tokens:,} estimated tokens")
    print(f"{report.accepted}/{report.total} answers accepted")


if __name__ == "__main__":
    main()

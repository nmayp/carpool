# Contributing to Carpool

- Install with `python -m pip install -e ".[dev]"`. Run `python -m pytest -q`,
  `carpool bench` and `carpool board --check` before submitting a change.
- Use fixtures for development. Live benchmarks consume API credit or subscription
  quota and require explicit permission from the person paying for the run.
- Follow the [research protocol](bench/optimizer_lab/PROTOCOL.md). Record the baseline,
  workload, quality checks and decision rule before testing. Report failed checks,
  inconclusive outcomes, cache pricing and client versions alongside any savings.
- Link claims to reproducible code and aggregate results. Keep transcripts, account
  details, private instructions, credentials and machine-specific paths out of Git.
- See [CONTRIBUTING.md](CONTRIBUTING.md) for the review process.

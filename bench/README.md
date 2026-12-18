# benchmarks

Start with `carpool bench` for a quick offline demo. It uses a mock model and makes no API calls.

- [See the benchmark suite](../docs/reference/BENCHMARKS.md) for extraction and workload tests, including the offline fixture run.
- [Compare full developer tasks](../docs/guides/DEV-TRAFFIC.md) for repairs, read-only work, and existing client caches.
- [Run an evaluation on your own data](../docs/guides/EVALUATE.md) for guidance on a fair baseline and what to measure.

[`data/`](data/) has task fixtures. [`suite/`](suite/) has runners and larger workload definitions.
See [`results/`](../results/) for saved runs and [dataset credits](../docs/reference/DATASETS.md) for sources.

For Claude Code tests and exploratory work, see the [optimizer lab](optimizer_lab/).

## Paired Claude Code benchmark

One command prepares isolated project copies, runs plain Claude Code in one shared chat and the default
`carpool code` workflow, grades both with hidden checks, saves aggregates and scores them:

```
python3 bench/claude_pilot.py run --dry-run          # free: fetch pinned projects, choose targets, freeze, estimate
python3 bench/claude_pilot.py run --mock             # free: the whole pipeline against a local scripted API
python3 bench/claude_pilot.py run --approve-usd 40   # paid: the dev split, queued and interactive, both arms
```

Projects are pinned public repositories ([`data/claude_dev/projects.json`](data/claude_dev/projects.json)). Each
becomes one chat of four tasks (repair a seeded bug, add tests, rename with an alias, document a function). The
seeded bug, the mutant the new tests must catch and all checks are chosen by mutation testing and never shown to the
model. Project code and checks run in a sandbox without network, home directory or credentials (Linux; root or user
namespaces). Each arm gets a fresh Claude Code config directory with the user's own settings, MCP servers and
skills hidden. The design (projects, targets, prompts, client, candidate tree, grader hash, decision rule) is
written before any call; a run reports anything that changed since. Raw logs stay in `--work` and are deleted
unless `--keep-raw`. Interactive use is measured as print-mode turns with fixed pauses, using the launcher's exact
arguments (`carpool.automatic.launch`); the real TUI also sends a larger tool list, which this does not capture.

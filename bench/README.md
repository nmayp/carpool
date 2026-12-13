# benchmarks

Start with `carpool bench` for a quick offline demo. It uses a mock model and makes no API calls.

- [See the benchmark suite](../docs/reference/BENCHMARKS.md) for extraction and workload tests, including the offline fixture run.
- [Compare full developer tasks](../docs/guides/DEV-TRAFFIC.md) for repairs, read-only work, and existing client caches.
- [Run an evaluation on your own data](../docs/guides/EVALUATE.md) for guidance on a fair baseline and what to measure.

[`data/`](data/) has task fixtures. [`suite/`](suite/) has runners and larger workload definitions.
See [`results/`](../results/) for saved runs and [dataset credits](../docs/reference/DATASETS.md) for sources.

For Claude Code tests and exploratory work, see the [optimizer lab](optimizer_lab/).

# results

Each guide explains the baseline, the quality checks, and how to reproduce the runs.

| what you're looking for | write-up | saved runs |
| --- | --- | --- |
| Claude Code plugin, 155 paired projects | [Full run](claude-code-full/README.md) | [Chats and frozen design](claude-code-full/) · `python3 results/claude-code-full/analyze.py` |
| Claude Code plugin, 6 new projects for the quality bound | [New projects (v8)](claude-code-concept/README.md) | [Chats and frozen design](claude-code-concept/) · `python3 results/claude-code-concept/analyze.py` |
| Claude Code plugin, a new user's first chats | [Fresh chat, no history (v9, v10)](claude-code-fresh/README.md) | [Chats and frozen design](claude-code-fresh/) · `python3 results/claude-code-fresh/analyze.py` |
| Claude Code plugin on every setup | [Long and lean chats](claude-code-universal/README.md) | [Chats and frozen designs](claude-code-universal/) · `python3 results/claude-code-universal/analyze.py` |
| How plan limits count cache writes | [Plan meter](plan-meter/README.md) | [Requests and readings](plan-meter/) · `python3 results/plan-meter/fit.py` |
| The band's saving range on unseen tasks | [Band range](band-range/README.md) | [Runs and frozen design](band-range/) · `python3 results/band-range/analyze.py` |
| Keeping the 5-minute cache warm (lost, removed) | [Keep-warm](keep-warm/README.md) | [Chats and frozen files](keep-warm/) · `python3 results/keep-warm/analyze.py` |
| Claude Code delegation | [Reproduction guide](../docs/guides/reproduce-public-test.md) | [Direct and delegated work](../bench/optimizer_lab/results/public-own-arm.json) |
| Estimating session savings | [33-round study](../bench/optimizer_lab/FINDINGS-session-savings.md) | [Final check](../bench/optimizer_lab/results/confirm-r33.json) |
| How much one session saved, from its own log | [Savings estimate](savings/README.md) | [Held-out test](savings/r54-held-out.json) · [Shipped convention](savings/r55-deploy-check.json) |
| Batching and compiling calls into code | [Measured results](../docs/RESULTS.md) | [Batching example](squad48-holdout-claude-lean.json) · [Compilation](compile-pilot/) |
| Extraction and other workload plans | [Benchmark suite](../docs/reference/BENCHMARKS.md) | [Public data](real-api/) · [Simulated fixtures](suite-fixture/) |
| Proxy savings on developer tasks | [Developer workflow results](../docs/guides/DEV-TRAFFIC.md#run-repairs-and-local-verification) | [Developer workflows](dev-workflows/) |
| Paired accuracy checks | [Replay guide](../docs/guides/REPLAY.md) | [Certification studies](theory-checks/README.md) |
| Runs contributed by other users | [Results board](../docs/BOARD.md) | [Submitted reports](community/) |

[Research experiments](../bench/optimizer_lab/) · [Archived runs and checksums](archive/)

## Check every figure

Check every figure on the seven plugin result pages for free, in seconds, with Python 3.9 or later and nothing to install, from a clone (`git clone https://github.com/nmayp/junyir`):

- `python3 results/claude-code-full/analyze.py`
- `python3 results/claude-code-concept/analyze.py`
- `python3 results/claude-code-fresh/analyze.py`
- `python3 results/claude-code-universal/analyze.py`
- `python3 results/keep-warm/analyze.py`
- `python3 results/plan-meter/fit.py`
- `python3 results/band-range/analyze.py` (the band's range)
- `python3 results/plan-meter/one_change.py` (slower, three to five minutes: the plan-meter range)

Each checks its frozen design's hash and exits 1 if any figure written in digits on its page, or any copy of its main figures on the front page (the README), differs from what it recomputes; numbers written in words are not checked. A figure on its page that it does not recompute must be named in the check as an input (a price, a design choice, another test's result) or as unchecked, and each unchecked one is printed with the reason. Figures on the front page from other tests, such as its other-tests section, come from the result files they link; these checks do not cover them. Each hash but v8's and v9's was first committed with or after its results, so git cannot show that the design came first; v8's and v9's designs were pushed before their first chats. The full run, new-projects, universality and keep-warm pages give the command to run their chats again (it spends plan quota or money and asks first); the band-range and plan-meter pages say what a new run needs. The pilot, clear-cold and startup-text pages keep no chats, so their figures cannot be checked from the repository.

## Measured under the old name

These tests ran when the project was called Carpool. Their frozen designs, recorded chats and logs keep that name, including in the commands, paths, environment names and repository addresses they record, and the commits they pin are from before the rename. In the committed `.json` result files only labels changed: route, arm and key names that began with the old name. Prompts, free text, `.jsonl` files, logs and every number are as recorded, and the figures on each page are still recomputed by its check.

Commit ids cited in frozen files and on these pages, such as the benchmark snapshot commits, are kept on the branch `archive/history-2026-12`, a copy of the full history from before `main` was squashed into a few commits. Fetch one with `git fetch origin <full commit id>`.

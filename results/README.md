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

Commit ids cited in frozen files and on these pages, such as the benchmark snapshot commits, are kept on the branch `archive/history-2026-12`, a copy of the full history from before `main` was squashed into a few commits. Fetch one with `git fetch origin <full commit id>`.

# Claude Code plugin: does the saving hold on every setup? (2026-12-22)

Two paired tests in Claude Code cloud sessions (Sonnet 5.6), each frozen before its first chat: v5 (sha256 prefix
`021cf9adac8d169c`, 60 chats) and v6 (`4945535b0570ecd1`, 40 chats). They follow the full run
([results/claude-code-full](../claude-code-full/README.md), 155 projects, 46.9%), which measured short chats on a
setup full of unused connectors.

- **Families**, 10 pairs each:
  - **long:** one chat solves five Exercism exercises one after another (step 1), then checks all five against their
    instructions and adds tests (step 2).
  - **lean-long:** the same ten five-exercise chains, on a lean setup.
  - **lean-short:** ten single exercises with two steps, as in the full run, on a lean setup.
- **Lean setup (emulated):** the cloud environment has many connectors. The `lean` arm runs the plugin's
  `startup-audit` and `startup-text` only, so those connectors' tools wait behind ToolSearch and their start-up text
  is cut. That leaves `trim` and `clear-cold` as the difference, plus, in v6, the cache lifetime.
- **Arms:**
  - v5: long is `control` against `all` (every lever, 1-hour cache writes, as in the full run). Both lean families are
    `lean` against `all`.
  - v6: both lean families are `lean` against `all5m`. `all5m` is every lever plus `FORCE_PROMPT_CACHING_5M=1`, which is
    what `carpool code` and `carpool install` turn on by default.
  - v6 reuses v5's lean rows unchanged: the same exercises, pairs, modes and arm order.
- **Modes:** 4 of every family's 10 pairs ran in interactive mode, with step 2 sent at least 65 minutes after step 1
  ended, so both cache lifetimes had run out. The other 6 ran in queued mode, with step 2 at once.
- **Hidden check:** after step 2, each exercise's full official tests ran on a temporary copy of its folder
  (`bench/claude-code/checks/exercism_run.py`). The chat's checkout held no checks.
- **Cost:** Claude Code's own list price (costUSD) of steps 1 and 2. Grading is left out. Every row passed a check that
  its tokens at Sonnet 5.6 list rates give its cost, with 5-minute writes at $2.50 a million and 1-hour writes at
  $4.00.
- **Rule:** per family, the one-sided 95% lower bound must be at least 15% on total spend and on cost per pass (paired
  bootstrap over pairs, 10,000 draws), with no baseline pass lost.

## Results

| family | test | base → Carpool, list price | saving | one-sided 95% lower bound | exercises passed |
|---|---|---|---|---|---|
| long | v5, control → all | $6.15 → $3.96 | **35.6%** | 31.4% | 50 / 50 both |
| lean-long | v5, lean → all (1-hour writes) | $4.02 → $3.97 | 1.4% | −5.5% | 50 / 50 both |
| lean-short | v5, lean → all (1-hour writes) | $2.47 → $2.36 | 4.4% | 2.5% | 10 / 10 both |
| lean-long | v6, lean → all5m | $4.05 → $3.11 | **23.2%** | 16.4% | 49 / 50 both |
| lean-short | v6, lean → all5m | $2.41 → $1.80 | **25.3%** | 22.4% | 10 / 10 both |
| three families as shipped (long v5, lean v6; mixed after both tests) | | $12.62 → $8.88 | **29.6%** | 25.9% | |
| queued (18 pairs) | | | 29.8% | 25.0% | |
| interactive (12 pairs) | | | 29.5% | 23.1% | |

By family and mode:

| family, mode | pairs | saving | lower bound |
|---|---|---|---|
| long queued / interactive (v5) | 6 / 4 | 32.5% / 38.3% | 25.1% / 35.7% |
| lean-long queued / interactive (v6) | 6 / 4 | 30.4% / 15.5% | 21.3% / 8.2% |
| lean-short queued / interactive (v6) | 6 / 4 | 22.1% / 28.6% | 18.7% / 27.0% |

- **Cost per pass:** the same as total spend in every family, because each pair passed the same exercises.
- **Lost passes:** none in 170 exercise pairs (v5 110, v6 60). One exercise (pov, in one lean-long chain) failed one
  hidden test in both arms, so no pass was lost. With none lost, the lost-pass rate is at most 2.69% by v5 alone,
  4.87% by v6 alone. Pooled with the full run, the 325 exercise pairs give 0.92%, but v5 and v6 ran the full run's
  exercises again, so they are not new projects: over the 147 distinct projects of the three tests it is **2.02%**. Six new projects in
  [v8](../claude-code-concept/README.md) later brought it under the 2% goal.
- **Why the lean setups needed the 5-minute cache:** a lean setup has little unused text to cut, and about half its
  bill is cache writes. Writing them for 5 minutes ($2.50 a million) instead of 1 hour ($4.00) is most of v6's
  saving. Five-minute writes lose only when a chat pauses 5 to 60 minutes and must write its context again. `carpool
  code` and `carpool install` learn that from your past chats and then switch it off.
- **List price, charges and quota:** every chat ran on a Claude subscription, so no money was charged per token.
  Measured steps came to $22.93 at list price in v5 and $11.38 in v6. Grading turns (about $0.10 to $0.19 each) and a
  $0.18 smoke check are not in those sums. Plan quota was not read from the account.

## Verdict per goal

| goal | result |
|---|---|
| lower bound ≥ 15% on total spend, per family | **met**, each family under its own test's frozen rule: long 31.4% (v5); lean-long 16.4% and lean-short 22.4% (v6, whose frozen rule is this, for the lean families). v5's own rule, all three families at once, was **not met**: with 1-hour writes its lean families gave −5.5% and 2.5% |
| lower bound ≥ 15% on total spend, overall | 25.9% for the three families as shipped. This mix of the two tests was chosen after both had run; neither frozen design names it |
| lower bound ≥ 15% on cost per pass | the same figures as total spend, family by family and for the mix |
| no lost baseline pass | **met**: 0 of 169 |
| any-loss upper bound ≤ 2% | **not met**: 2.02% over the 147 distinct projects of this test and the full run; 0.92% only if the 325 exercise pairs were independent, which they are not; 2.69% and 4.87% by each test alone. With [v8](../claude-code-concept/README.md)'s six new projects, none lost, it is under the 2% goal |
| interactive and queued apart | measured: queued 25.0%, interactive 23.1% overall; lean-long interactive alone 8.2% (4 pairs) |
| a consistent 15 to 25% | at least 15% on every family's lower bound; the point savings are 23% to 36% |
| independent reproduction | **pending** until someone unaffiliated runs it |

## Limits

- **Pauses of 5 to 60 minutes are the gap.** There, 5-minute writes cost more. Locally, Carpool switches them off
  once your history shows such pauses, and a lean setup then saves what v5 measured (1 to 4%). Keeping the 5-minute
  cache alive through the pause was tested and lost: 17.5% dearer over a 30-minute pause in 10 lean pairs
  ([keep-warm](../keep-warm/README.md)). At list price, holding the 5-minute cache would be cheaper for a person who
  comes back within about 70 minutes, but its refreshes are paid for nothing in a chat nobody comes back to, so the
  idle refreshes were taken out and no setting Carpool ships closes this gap.
- **Cloud sessions:** `scripts/cloud-setup.sh` installs with `--minimal`, which leaves the cache setting alone, so a
  plain cloud session keeps 1-hour writes. v6 turned 5-minute writes on with the repository's `.claude/settings.json`
  (`env.FORCE_PROMPT_CACHING_5M`), which a person can commit, or by running `carpool install` without `--minimal`.
- **Long is from v5,** without 5-minute writes. Only the lean families were measured with them.
- **Lean is an emulation:** each cut connector still leaves one line.
- **Long means five exercises in one chat** (about 100k tokens of context), not a session lasting hours.
- **Coverage:** one model, and public exercises that are likely in its training data.
- **Client version:** the cloud client was 2.1.355 in v5 and 2.1.356 in v6. Each test is compared only within its own
  pairs.
- **What went differently from the plan:**
  - Starts refused at the account's container limit were archived and started again.
  - One v6 chat's grade was read back by the parent session instead of its helper.
  - In v5 the interactive cap was raised from 12 to 24 live chats, but no more than 20 ran at once.
  - The v6 design said 55 exercise pairs; the plan has 60.

## Reproduce

### Check the published numbers (free)

Python 3.9 or later, nothing to install, a few seconds, no network or model calls:

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/claude-code-universal/analyze.py
```

It checks both designs' hashes against `frozen/` (each design, plan and build script byte for byte), checks every
chat's tokens against its reported cost, and recomputes from `chats-v5.jsonl` and `chats-v6.jsonl` (one line a chat,
session ids removed) every figure and verdict on this page that comes from the chats. It exits 1 if any differs. The
grading-turn costs, the smoke check and the client versions are not in the chats, so it cannot check them. Earlier
versions of this page printed three figures rounded twice (32.6% for 32.5%, $12.61 → $8.87 for $12.62 → $8.88, and
$11.37 for $11.38); the script caught all three.

**What the hashes prove, and what they do not.** Each hash was written down before the test's first chat, but it was
first committed together with the results. A match shows that the files in `frozen/` are the ones the hash names,
not that they came before the results: git cannot show that order here. The order rests on this account of it until a
test commits its hash before it starts.

### Run the chats again (paid)

With Claude Code installed and signed in, and this checkout installed with Python 3.10 or later (`pip install -e .`).
Each command prints its estimate (at $0.35 a chat: about $21 for v5's 60 chats and $14 for v6's 40) and asks before it
spends. The published runs came to $22.93 and $11.38 at list price (Sonnet 5.6). The 24 interactive
chats of v5, and the 16 of v6, each wait 65 minutes between their steps.

```bash
carpool code-bench --plan results/claude-code-universal/frozen/v6/runplan-v6.jsonl --published-code --model claude-sonnet-5-6 --out v6.jsonl
carpool code-bench --plan results/claude-code-universal/frozen/v5/runplan-univ.jsonl --published-code --model claude-sonnet-5-6 --out v5.jsonl
carpool code-bench --report --out v6.jsonl
carpool code-bench --report --out v5.jsonl
```

- `--published-code` runs each chat on the commit its frozen plan names, with that arm's file (`f7bd608` lean,
  `07777c6` all5m; v5 also `5adbf7d` control and `9fae28c` all). The bench fetches any commit a shallow clone lacks.
  `5adbf7d` and `9fae28c` are on this branch's history but not on `main`, so if a merge ever drops them the bench uses `c33f550`: with their arm file
  written and the checks taken out, as the bench does, it has their exact file tree
  (`tests/test_bench_code.py` checks this).
- Leave out `--published-code` to measure this checkout's plugin on the same chats.
  `bench/claude-code/plans/universal.jsonl` and `five-minute.jsonl` are the same plans without the commits.
- Every arm pins the cache lifetime: `all5m` uses 5 minutes and the others use 1 hour, whatever your own settings say.
  The chats get the benchmark's fixed tool list, and the hidden checks run on your machine, outside the chats.
- `--report` prints each arm against its base, with the saving, its lower bound and any lost exercise.
- **It will not give the same numbers.** The published chats ran as Claude Code cloud sessions in an environment with
  many connectors. A Claude Code session started them, with its own session tools, and that orchestration is not a
  script in this repository. The bench runs `claude -p` on your machine instead, so your start-up block (your MCP
  servers, plugins and skills) sets how much `long` saves. The `lean` arm stands in for a setup with nothing unused.

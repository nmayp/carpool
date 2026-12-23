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
| three families as shipped (long v5, lean v6) | | $12.62 → $8.88 | **29.6%** | 25.9% | |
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
  4.87% by v6 alone, and **0.92%** pooled with the full run (325 exercise pairs).
- **Why the lean setups needed the 5-minute cache:** a lean setup has little unused text to cut, and about half its
  bill is cache writes. Writing them for 5 minutes ($2.50 a million) instead of 1 hour ($4.00) is most of v6's
  saving. Five-minute writes lose only when a chat pauses 5 to 60 minutes and must write its context again. `carpool
  code` and `carpool install` learn that from your past chats and then switch it off.
- **List price, charges and quota:** every chat ran on a Claude subscription, so no money was charged per token.
  Measured steps came to $22.93 at list price in v5 and $11.37 in v6. Grading turns (about $0.10 to $0.19 each) and a
  $0.18 smoke check are not in those sums. Plan quota was not read from the account.

## Verdict per goal

| goal | result |
|---|---|
| lower bound ≥ 15% on total spend, overall and per family | **met**: overall 25.9%, long 31.4%, lean-long 16.4%, lean-short 22.4% |
| lower bound ≥ 15% on cost per pass, overall and per family | **met**: the same figures |
| no lost baseline pass | **met**: 0 of 170 |
| any-loss upper bound ≤ 2% | **met pooled** (0.92% over 325); not by either test alone (2.69%, 4.87%) |
| interactive and queued apart | measured: queued 25.0%, interactive 23.1% overall; lean-long interactive alone 8.2% (4 pairs) |
| a consistent 15 to 25% | at least 15% on every family's lower bound; the point savings are 23% to 36% |
| independent reproduction | **pending** until someone unaffiliated runs it |

## Limits

- **Pauses of 5 to 60 minutes are the gap.** There, 5-minute writes cost more. Locally, Carpool switches them off
  once your history shows such pauses, and a lean setup then saves what v5 measured (1 to 4%). Keeping the 5-minute
  cache alive through the pause was tested and lost: 17.5% dearer over a 30-minute pause in 10 lean pairs
  ([keep-warm](../keep-warm/README.md)). Through such a pause the 1-hour cache is the cheapest, so no cache setting
  closes this gap.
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

From the saved chats, free, in a few seconds, with no network or model calls:

```bash
python3 results/claude-code-universal/analyze.py
```

It checks both designs' hashes against `frozen/` (each design, plan and build script byte for byte as frozen), checks
every chat's tokens against its reported cost, recomputes every figure above by the frozen rule, and exits 1 if any
differs. `chats-v5.jsonl` and `chats-v6.jsonl` hold one line a chat, with session ids removed. Earlier versions of
this page printed two figures rounded twice (32.6% for 32.5%, and $12.61 → $8.87 for $12.62 → $8.88); the script
caught both.

To run the chats again:

The two frozen plans are in `bench/claude-code/plans` (`universal.jsonl` for v5, `five-minute.jsonl` for v6). Each
line is one chat, with its prompts, arm, mode and the exercises it is graded on. To replay one on your own machine
(it asks before spending, about $14 at list price for v6, and interactive chats wait 65 minutes):

```bash
carpool code-bench --plan bench/claude-code/plans/five-minute.jsonl --out five-minute.jsonl
```

Every arm pins the cache lifetime: `all5m` uses 5 minutes and the others use 1 hour, whatever your own settings say.
The chats get the benchmark's fixed tool list, and the hidden checks run outside them. `--report` prints each arm against its base, with savings, bounds and lost
exercises.

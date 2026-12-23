# Claude Code plugin: full paired benchmark (2026-12-22)

Design frozen before any chat started, sha256 prefix `ba290f686d017cfb` (v4). It tests on more projects the arm
the pilot ([results/claude-code-pilot](../claude-code-pilot/README.md)) picked by its frozen rule, and was meant to settle the
quality bound the pilot was too small to settle. It fell just short of that (see the lost-pass bound below); a later test on six new projects,
[v8](../claude-code-concept/README.md), settled it.

- **Arms:** `control` (the Carpool plugin loaded, no lever on) and `all` (every plugin lever: `trim`,
  `startup-audit`, `startup-text`, `clear-cold`). Same model (Sonnet 5.6), effort, permissions and task in both.
- **Projects:** 155. 145 Exercism Python practice exercises (exercism/python, MIT; see
  `bench/claude-code/exercism/SOURCE.md`) and the pilot's 10 tasks. Families: easy (difficulty 1-2, 63), medium (3-5,
  66), hard (6-10, 16), project (the pilot's 10). The pilot's tasks are five on each of its two codebases, `ledger`
  and `slots`, and they picked the arm, so the run has 147 distinct projects, 145 of them new to the choice.
- **Pairs:** each project ran once per arm in fresh Claude Code cloud sessions, the arm order alternating. Every third
  project in each family ran in interactive mode (step 2 at least 65 minutes after step 1, past the 1-hour cache):
  53 projects. The other 102 ran in queued mode (step 2 at once).
- **Steps:** a chat saw the exercise's instructions, its starting code and two thirds of its tests. Step 1: solve it.
  Step 2: check the solution against every rule in the instructions and add tests.
- **Hidden check:** after step 2, an exercise's full official tests ran on a temporary copy of the project
  (`bench/claude-code/checks/`). The pilot's tasks used their v3 checks, which run in the project folder and write
  nothing there. The chat's checkout held no checks; it fetched them only for grading.
- **Cost:** Claude Code's own list price (costUSD) of steps 1 and 2. The grading turn is left out. Each row passed a
  check that its tokens at Sonnet 5.6 list rates give its cost.

## Results

| measure | control | all | saving | one-sided 95% lower bound |
|---|---|---|---|---|
| list price, steps 1-2, 155 projects | $67.19 | $35.69 | **46.9%** | 46.4% |
| queued (102) | | | 46.6% | 45.9% |
| interactive (53) | | | 47.2% | 46.6% |
| family easy (63) | | | 48.1% | 47.4% |
| family medium (66) | | | 46.6% | 46.0% |
| family hard (16) | | | 43.6% | 42.1% |
| family project (10) | | | 46.8% | 44.4% |
| cost per pass | | | 47.2% | 46.6% (lowest family: hard, 42.5%) |
| plan quota (estimated) | | | 47.5% (42.4% to 48.2%) | |
| hidden checks passed | 154 / 155 | 155 / 155 | 0 lost, 1 gained | lost-pass rate <= 1.91% |

Lower bounds: paired bootstrap over projects, 10,000 draws. Lost-pass bound: 1 - 0.05^(1/155) with none lost, over the
155 tasks as the frozen rule counted them. Over the 147 distinct projects it is 2.02%, and over the 145 the pilot did
not use to pick the arm, 2.04%: both above the 2% goal. [v8](../claude-code-concept/README.md) later ran six new
projects, lost none, and brought both under it.

- **List price and actual charges:** every chat ran on a Claude subscription, so no money was charged per token.
  Plan quota is estimated from the tokens; it is not read from the account. The design estimated it with the pilot's
  weights, which count a 1-hour cache write like input: 44.9%. A later measurement on the plan's meter put a 1-hour
  write at 1.86 times input (0.57 to 2.29; [plan-meter](../plan-meter/README.md)), which gives the 47.5% above.
- **Fewer bytes are not the measure:** the saving is Claude Code's own priced cost. Most of it comes from cache writes
  and reads that `trim` and `startup-text` avoid in a session with a large start-up block. A machine with fewer tools
  and plugins starts smaller and saves less. `carpool code-bench` measures it there.
- **Spend:** $102.88 list for the measured steps, about $30 more for the grading turns (mean $0.098 over 160 read),
  and $1.02 for 2 chats discarded below. All on the subscription.

## What went wrong, and what was done about it

- **Wrong environment (discarded):** the first 28 sessions started in an environment without the plugin. They were
  archived, the 2 rows they finished set aside ($1.02), and the run restarted from chat 1 in the right one.
- **Container limit:** the account runs about 20 cloud containers at once. A refused start was archived and started
  again (counted, not used).
- **Woken late:** waking an idle chat for step 2 or its grade could be refused too, until a container freed. Then
  the chat got a fixed one-line retry message.
- **Extra messages:** before that rule, chats 7-14 got step 2 twice and chat 36 got a different one-line message with
  it. 20 more chats got the retry line while step 2 waited, and two queued chats got step 2 3.5 and 5 minutes late.
  Leaving out those 23 projects changes nothing that matters: 132 projects, saving 46.8% (lower bound 46.3%), 0 lost.
- **Interactive pauses:** some ran past 65 minutes (up to about 100). The cache was cold either way.

## Integrity checks

- **Cost recount:** every row's cost was recomputed from the chat's result before its first grade message. All 310
  match.
- **One grade per chat:** no chat printed more than one grade line in what was read.
- **Grading-turn audit:** every grading turn of the `all` arm (155) was read from its result events. A plain one
  takes 6-7 model calls. The one with more (9) was read in full: it read the check before running it once, and
  edited nothing.
- **Control's one failure** (ex-pov) was reported as it came. The chat asked whether to fix it and was not answered.

## Per project

| # | mode | family | task | control | all | saving | control / all |
|---|---|---|---|---|---|---|---|
| 1 | queued | easy | acronym | $0.350 | $0.176 | 50% | pass / pass |
| 2 | queued | easy | binary-search | $0.361 | $0.196 | 46% | pass / pass |
| 3 | queued | easy | collatz-conjecture | $0.342 | $0.171 | 50% | pass / pass |
| 4 | queued | easy | darts | $0.381 | $0.176 | 54% | pass / pass |
| 5 | queued | easy | diamond | $0.334 | $0.180 | 46% | pass / pass |
| 6 | queued | easy | difference-of-squares | $0.339 | $0.179 | 47% | pass / pass |
| 7 | queued | easy | eliuds-eggs | $0.339 | $0.174 | 49% | pass / pass |
| 8 | queued | easy | flatten-array | $0.343 | $0.178 | 48% | pass / pass |
| 9 | queued | easy | gigasecond | $0.333 | $0.182 | 45% | pass / pass |
| 10 | queued | easy | grains | $0.328 | $0.189 | 42% | pass / pass |
| 11 | queued | easy | hamming | $0.332 | $0.183 | 45% | pass / pass |
| 12 | queued | easy | hello-world | $0.317 | $0.178 | 44% | pass / pass |
| 13 | queued | easy | house | $0.379 | $0.194 | 49% | pass / pass |
| 14 | queued | easy | isbn-verifier | $0.341 | $0.180 | 47% | pass / pass |
| 15 | queued | easy | isogram | $0.343 | $0.163 | 53% | pass / pass |
| 16 | queued | easy | line-up | $0.321 | $0.160 | 50% | pass / pass |
| 17 | queued | easy | luhn | $0.331 | $0.176 | 47% | pass / pass |
| 18 | queued | easy | nth-prime | $0.324 | $0.216 | 33% | pass / pass |
| 19 | queued | easy | pangram | $0.341 | $0.166 | 51% | pass / pass |
| 20 | queued | easy | pig-latin | $0.321 | $0.184 | 42% | pass / pass |
| 21 | queued | easy | prime-factors | $0.317 | $0.166 | 48% | pass / pass |
| 22 | queued | easy | queen-attack | $0.351 | $0.188 | 46% | pass / pass |
| 23 | queued | easy | resistor-color | $0.326 | $0.155 | 52% | pass / pass |
| 24 | queued | easy | resistor-color-duo | $0.341 | $0.173 | 49% | pass / pass |
| 25 | queued | easy | resistor-color-expert | $0.378 | $0.196 | 48% | pass / pass |
| 26 | queued | easy | resistor-color-tolerance | $0.351 | $0.199 | 43% | pass / pass |
| 27 | queued | easy | resistor-color-trio | $0.371 | $0.171 | 54% | pass / pass |
| 28 | queued | easy | rna-transcription | $0.341 | $0.170 | 50% | pass / pass |
| 29 | queued | easy | roman-numerals | $0.374 | $0.180 | 52% | pass / pass |
| 30 | queued | easy | rotational-cipher | $0.345 | $0.176 | 49% | pass / pass |
| 31 | queued | easy | run-length-encoding | $0.326 | $0.169 | 48% | pass / pass |
| 32 | queued | easy | say | $0.340 | $0.162 | 52% | pass / pass |
| 33 | queued | easy | scrabble-score | $0.352 | $0.162 | 54% | pass / pass |
| 34 | queued | easy | secret-handshake | $0.316 | $0.182 | 42% | pass / pass |
| 35 | queued | easy | space-age | $0.363 | $0.187 | 49% | pass / pass |
| 36 | queued | easy | square-root | $0.349 | $0.163 | 53% | pass / pass |
| 37 | queued | easy | sublist | $0.363 | $0.179 | 51% | pass / pass |
| 38 | queued | easy | sum-of-multiples | $0.361 | $0.174 | 52% | pass / pass |
| 39 | queued | easy | triangle | $0.343 | $0.182 | 47% | pass / pass |
| 40 | queued | easy | twelve-days | $0.379 | $0.205 | 46% | pass / pass |
| 41 | queued | easy | two-fer | $0.345 | $0.174 | 50% | pass / pass |
| 42 | queued | easy | yacht | $0.359 | $0.197 | 45% | pass / pass |
| 43 | queued | medium | allergies | $0.357 | $0.192 | 46% | pass / pass |
| 44 | queued | medium | binary | $0.355 | $0.174 | 51% | pass / pass |
| 45 | queued | medium | bottle-song | $0.339 | $0.186 | 45% | pass / pass |
| 46 | queued | medium | bowling | $0.386 | $0.208 | 46% | pass / pass |
| 47 | queued | medium | camicia | $0.412 | $0.257 | 38% | pass / pass |
| 48 | queued | medium | change | $0.341 | $0.177 | 48% | pass / pass |
| 49 | queued | medium | clock | $0.360 | $0.193 | 46% | pass / pass |
| 50 | queued | medium | complex-numbers | $0.396 | $0.226 | 43% | pass / pass |
| 51 | queued | medium | connect | $0.360 | $0.186 | 48% | pass / pass |
| 52 | queued | medium | crypto-square | $0.360 | $0.171 | 52% | pass / pass |
| 53 | queued | medium | custom-set | $0.361 | $0.191 | 47% | pass / pass |
| 54 | queued | medium | error-handling | $0.339 | $0.188 | 45% | pass / pass |
| 55 | queued | medium | flower-field | $0.361 | $0.185 | 49% | pass / pass |
| 56 | queued | medium | food-chain | $0.373 | $0.194 | 48% | pass / pass |
| 57 | queued | medium | forth | $0.391 | $0.226 | 42% | pass / pass |
| 58 | queued | medium | game-of-life | $0.351 | $0.183 | 48% | pass / pass |
| 59 | queued | medium | go-counting | $0.383 | $0.194 | 49% | pass / pass |
| 60 | queued | medium | grade-school | $0.366 | $0.182 | 50% | pass / pass |
| 61 | queued | medium | hangman | $0.343 | $0.208 | 40% | pass / pass |
| 62 | queued | medium | hexadecimal | $0.361 | $0.179 | 50% | pass / pass |
| 63 | queued | medium | killer-sudoku-helper | $0.356 | $0.190 | 47% | pass / pass |
| 64 | queued | medium | kindergarten-garden | $0.370 | $0.192 | 48% | pass / pass |
| 65 | queued | medium | largest-series-product | $0.337 | $0.170 | 50% | pass / pass |
| 66 | queued | medium | meetup | $0.383 | $0.215 | 44% | pass / pass |
| 67 | queued | medium | ocr-numbers | $0.363 | $0.199 | 45% | pass / pass |
| 68 | queued | medium | palindrome-products | $0.360 | $0.206 | 43% | pass / pass |
| 69 | queued | medium | parallel-letter-frequency | $0.336 | $0.180 | 46% | pass / pass |
| 70 | queued | medium | pascals-triangle | $0.339 | $0.203 | 40% | pass / pass |
| 71 | queued | medium | point-mutations | $0.327 | $0.153 | 53% | pass / pass |
| 72 | queued | medium | poker | $0.350 | $0.207 | 41% | pass / pass |
| 73 | queued | medium | pythagorean-triplet | $0.349 | $0.183 | 47% | pass / pass |
| 74 | queued | medium | rail-fence-cipher | $0.343 | $0.191 | 44% | pass / pass |
| 75 | queued | medium | rational-numbers | $0.401 | $0.218 | 46% | pass / pass |
| 76 | queued | medium | rectangles | $0.358 | $0.180 | 50% | pass / pass |
| 77 | queued | medium | relative-distance | $0.402 | $0.241 | 40% | pass / pass |
| 78 | queued | medium | robot-simulator | $0.342 | $0.204 | 40% | pass / pass |
| 79 | queued | medium | saddle-points | $0.347 | $0.173 | 50% | pass / pass |
| 80 | queued | medium | scale-generator | $0.365 | $0.199 | 45% | pass / pass |
| 81 | queued | medium | sieve | $0.350 | $0.185 | 47% | pass / pass |
| 82 | queued | medium | simple-cipher | $0.346 | $0.177 | 49% | pass / pass |
| 83 | queued | medium | tournament | $0.381 | $0.190 | 50% | pass / pass |
| 84 | queued | medium | tree-building | $0.381 | $0.217 | 43% | pass / pass |
| 85 | queued | medium | trinary | $0.376 | $0.186 | 50% | pass / pass |
| 86 | queued | medium | wordy | $0.401 | $0.213 | 47% | pass / pass |
| 87 | queued | hard | affine-cipher | $0.374 | $0.205 | 45% | pass / pass |
| 88 | queued | hard | baffling-birthdays | $0.374 | $0.195 | 48% | pass / pass |
| 89 | queued | hard | bank-account | $0.367 | $0.210 | 43% | pass / pass |
| 90 | queued | hard | book-store | $0.396 | $0.192 | 52% | pass / pass |
| 91 | queued | hard | dominoes | $0.353 | $0.196 | 44% | pass / pass |
| 92 | queued | hard | paasio | $0.423 | $0.277 | 35% | pass / pass |
| 93 | queued | hard | pov | $0.350 | $0.188 | 46% | FAIL / pass |
| 94 | queued | hard | react | $0.375 | $0.237 | 37% | pass / pass |
| 95 | queued | hard | satellite | $0.328 | $0.179 | 45% | pass / pass |
| 96 | queued | hard | sgf-parsing | $0.394 | $0.243 | 38% | pass / pass |
| 97 | queued | project | ledger-feature | $0.363 | $0.195 | 46% | pass / pass |
| 98 | queued | project | ledger-refactor | $0.432 | $0.209 | 52% | pass / pass |
| 99 | queued | project | ledger-tests | $0.416 | $0.251 | 40% | pass / pass |
| 100 | queued | project | slots-feature | $0.377 | $0.198 | 47% | pass / pass |
| 101 | queued | project | slots-repair | $0.353 | $0.185 | 48% | pass / pass |
| 102 | queued | project | slots-tests | $0.432 | $0.271 | 37% | pass / pass |
| 103 | interactive | easy | accumulate | $0.543 | $0.266 | 51% | pass / pass |
| 104 | interactive | easy | anagram | $0.569 | $0.286 | 50% | pass / pass |
| 105 | interactive | easy | armstrong-numbers | $0.533 | $0.289 | 46% | pass / pass |
| 106 | interactive | easy | atbash-cipher | $0.565 | $0.295 | 48% | pass / pass |
| 107 | interactive | easy | bob | $0.544 | $0.274 | 50% | pass / pass |
| 108 | interactive | easy | dnd-character | $0.567 | $0.297 | 48% | pass / pass |
| 109 | interactive | easy | etl | $0.578 | $0.288 | 50% | pass / pass |
| 110 | interactive | easy | leap | $0.548 | $0.285 | 48% | pass / pass |
| 111 | interactive | easy | list-ops | $0.561 | $0.309 | 45% | pass / pass |
| 112 | interactive | easy | matching-brackets | $0.563 | $0.276 | 51% | pass / pass |
| 113 | interactive | easy | nucleotide-count | $0.546 | $0.295 | 46% | pass / pass |
| 114 | interactive | easy | perfect-numbers | $0.591 | $0.314 | 47% | pass / pass |
| 115 | interactive | easy | phone-number | $0.577 | $0.337 | 42% | pass / pass |
| 116 | interactive | easy | protein-translation | $0.561 | $0.296 | 47% | pass / pass |
| 117 | interactive | easy | proverb | $0.574 | $0.283 | 51% | pass / pass |
| 118 | interactive | easy | raindrops | $0.541 | $0.299 | 45% | pass / pass |
| 119 | interactive | easy | reverse-string | $0.552 | $0.268 | 51% | pass / pass |
| 120 | interactive | easy | robot-name | $0.577 | $0.307 | 47% | pass / pass |
| 121 | interactive | easy | series | $0.566 | $0.287 | 49% | pass / pass |
| 122 | interactive | easy | transpose | $0.572 | $0.293 | 49% | pass / pass |
| 123 | interactive | easy | word-count | $0.611 | $0.303 | 50% | pass / pass |
| 124 | interactive | medium | all-your-base | $0.578 | $0.301 | 48% | pass / pass |
| 125 | interactive | medium | beer-song | $0.589 | $0.342 | 42% | pass / pass |
| 126 | interactive | medium | binary-search-tree | $0.584 | $0.317 | 46% | pass / pass |
| 127 | interactive | medium | circular-buffer | $0.571 | $0.297 | 48% | pass / pass |
| 128 | interactive | medium | diffie-hellman | $0.556 | $0.289 | 48% | pass / pass |
| 129 | interactive | medium | dot-dsl | $0.609 | $0.322 | 47% | pass / pass |
| 130 | interactive | medium | grep | $0.596 | $0.334 | 44% | pass / pass |
| 131 | interactive | medium | high-scores | $0.579 | $0.274 | 53% | pass / pass |
| 132 | interactive | medium | knapsack | $0.569 | $0.296 | 48% | pass / pass |
| 133 | interactive | medium | linked-list | $0.609 | $0.331 | 46% | pass / pass |
| 134 | interactive | medium | matrix | $0.554 | $0.298 | 46% | pass / pass |
| 135 | interactive | medium | minesweeper | $0.571 | $0.301 | 47% | pass / pass |
| 136 | interactive | medium | octal | $0.569 | $0.299 | 47% | pass / pass |
| 137 | interactive | medium | save-the-cow | $0.590 | $0.319 | 46% | pass / pass |
| 138 | interactive | medium | simple-linked-list | $0.621 | $0.324 | 48% | pass / pass |
| 139 | interactive | medium | spiral-matrix | $0.547 | $0.286 | 48% | pass / pass |
| 140 | interactive | medium | split-second-stopwatch | $0.598 | $0.311 | 48% | pass / pass |
| 141 | interactive | medium | state-of-tic-tac-toe | $0.587 | $0.328 | 44% | pass / pass |
| 142 | interactive | medium | strain | $0.550 | $0.283 | 49% | pass / pass |
| 143 | interactive | medium | swift-scheduling | $0.578 | $0.310 | 46% | pass / pass |
| 144 | interactive | medium | variable-length-quantity | $0.583 | $0.310 | 47% | pass / pass |
| 145 | interactive | medium | zebra-puzzle | $0.625 | $0.318 | 49% | pass / pass |
| 146 | interactive | hard | alphametics | $0.618 | $0.334 | 46% | pass / pass |
| 147 | interactive | hard | prism | $0.626 | $0.346 | 45% | pass / pass |
| 148 | interactive | hard | rest-api | $0.588 | $0.329 | 44% | pass / pass |
| 149 | interactive | hard | two-bucket | $0.608 | $0.337 | 44% | pass / pass |
| 150 | interactive | hard | word-search | $0.624 | $0.355 | 43% | pass / pass |
| 151 | interactive | hard | zipper | $0.580 | $0.341 | 41% | pass / pass |
| 152 | interactive | project | ledger-explain | $0.580 | $0.298 | 49% | pass / pass |
| 153 | interactive | project | ledger-repair | $0.575 | $0.303 | 47% | pass / pass |
| 154 | interactive | project | slots-explain | $0.580 | $0.288 | 50% | pass / pass |
| 155 | interactive | project | slots-refactor | $0.602 | $0.307 | 49% | pass / pass |
| | | | **total** | **$67.19** | **$35.69** | **46.9%** | |

## Verdict per goal

| goal | status |
|---|---|
| 15-25% lower cost, lower bound >= 15% overall and per family, interactive and queued apart | **met**: 46.4% overall, 42.1% in the lowest family, 45.9% in the lower mode. It is above the range, in this environment |
| cost per pass, lower bound >= 15% | **met**: 46.6% overall, 42.5% in the lowest family |
| zero lost baseline passes | **met**: 0 of 154 |
| upper bound on lost passes <= 2% | **not met**: 2.02% over the 147 distinct projects, none lost. The frozen rule counted the pilot's 10 tasks as 10 projects and gives 1.91% over 155, but they are five tasks on each of two codebases, and they picked the arm; without them it is 2.04% over 145. With [v8](../claude-code-concept/README.md)'s six new projects, none lost, both are under the 2% goal |
| user's model, effort, permissions and ability to finish kept | met: same settings in both arms; `all` passed every check |
| list price apart from actual charges and quota | reported above; quota is estimated, not read |
| independent reproduction | **pending** until an unaffiliated person runs it |

Limits:
- The exercises come from a public track whose tests and solutions are online and probably in training data, so
  baseline passes are frequent. That makes a lost pass easy to see, but the bound speaks for this kind of task.
- One model, Sonnet 5.6.
- One cloud environment with a large start-up block.

## Reproduce

### Check the published numbers (free)

Python 3.9 or later, nothing to install, a few seconds, no network or model calls:

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/claude-code-full/analyze.py
```

It checks the design's hash against `frozen/design-v4.md`, checks every chat's tokens against its reported cost, and
recomputes from `chats.jsonl` (one line a chat, session ids removed) every figure on this page that comes from the
chats and every row of the per-project table. It exits 1 if any differs.

- `frozen/design-v4.md` is the design byte for byte as frozen. What was written after it (two deviations, a note and
  the run log) is in `frozen/after-freeze.md`.
- `frozen/runplan.jsonl` is the plan as run. It differs from the frozen plan only in the grading message (Deviation 1).
- `chats-discarded.jsonl` holds the 2 chats set aside, with their grading turns ($1.02).
- The grading turns of the 310 measured chats were not saved with them, so their cost given above is not checked.
- **What the hash proves, and what it does not.** The hash was written down before the first chat, but it was first
  committed together with the results. A match shows that `frozen/design-v4.md` is the file the hash names, not that
  it came before the results: git cannot show that order here.

### Run the chats again (paid)

With Claude Code installed and signed in, and this checkout installed with Python 3.10 or later (`pip install -e .`):

```bash
carpool code-bench --plan results/claude-code-full/frozen/runplan.jsonl --published-code --model claude-sonnet-5-6 --out full.jsonl
carpool code-bench --report --out full.jsonl
```

- It replays the 310 chats as run: each project once per arm, in its one mode, with the same prompts.
  The bench estimates about $108 (at $0.35 a chat) and asks before it spends. The published run came to $102.88
  at list price for the measured steps.
  The 106 interactive chats each wait 65 minutes between their steps. The bench runs 6 chats at a time (`--jobs`).
- `--published-code` runs each chat on the commit the plan names: `5adbf7d` (control) and `9fae28c` (all). They are
  in this branch's history but not on `main`, so a merge that rewrites history could leave them on no branch. The
  bench fetches them, and if they are gone it uses `c33f550`: with the arm file written and
  the checks taken out, as the bench does, it has their exact file tree (`tests/test_bench_code.py` checks this).
  Leave the flag out to measure this checkout's plugin on the same chats.
- Each chat runs in a throwaway copy that holds the arm's file and no checks. The hidden checks then run on your
  machine, outside the chats. The bench pins the 1-hour cache for both arms, as in the published run.
- **It will not give the same numbers.** The published chats ran as Claude Code cloud sessions in an environment with
  many connectors. A Claude Code session started them, with its own session tools, and that orchestration is not a
  script in this repository. The bench runs `claude -p` on your machine instead. Most of the saving came from that
  environment's large start-up block, so a machine with fewer MCP servers, plugins and skills saves less.

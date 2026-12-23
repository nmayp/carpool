# Claude Code plugin: paired test on new projects (v8, 2026-12-23)

Design frozen before any chat started, sha256 begins `7ba9838425f22ef6` ([frozen/design-v8.md](frozen/design-v8.md)).
It was committed and pushed (`dda6e81`, 12:48 UTC) before the first chat started (12:49 UTC). A commit's time is
written by whoever makes it, so git alone cannot prove that order. Later that day the branch history was rewritten
to take private details out of two frozen files (below), and that commit is now `7d72f50`; its design file did not
change. The arm commits `4553bb8` and `6da9432` came before it and kept their ids.

The [full run](../claude-code-full/README.md) lost no pass over its 147 distinct projects, but with that many the
lost-pass bound is 2.02%, above the 2% goal, and the tests after it reran its exercises. This test runs the same two
arms on six projects no earlier test used, to see whether the bound over all distinct projects falls to 2% or below.

- **Arms:** the full run's, on its own code. `control` (the plugin loaded, no lever on) runs on `4553bb8` and `all`
  (every plugin lever) on `6da9432`. Each is the full run's tree with the six exercises added and nothing else.
- **Projects:** six Exercism Python concept exercises (exercism/python at `09b1577f459f`, MIT), picked before any
  chat by a fixed random draw from the 17 whose track status is beta: guidos-gorgeous-lasagna, locomotive-engineer,
  ghost-gobble-arcade-game, cater-waiter, chaitanas-colossal-coaster and plane-tickets. Before the run, each one's
  starting code failed its official tests and its example solution passed them. Family: concept.
- **Pairs and modes:** each project once per arm in fresh Claude Code cloud sessions (Sonnet 5.6, the same
  environment as the full run, Claude Code 2.1.357). The first three projects ran interactive (step 2 at least
  65 minutes after step 1, past the 1-hour cache) and the last three queued (step 2 at once).
- **Steps and hidden check:** the full run's. A chat saw the exercise's instructions, its starting code and two
  thirds of its tests. Step 1: solve it. Step 2: check it against every rule in the instructions and add tests. Then
  the full official tests ran on a temporary copy of the project; the chat's checkout held no checks.
- **Cost:** Claude Code's own list price (costUSD) of steps 1 and 2, from the chat's last result before its grade
  message. The grading turn is left out. Each row passed a check that its tokens at Sonnet 5.6 list rates give its cost.

## Results

| measure | control | all | saving | one-sided 95% lower bound |
|---|---|---|---|---|
| list price, steps 1-2, 6 projects | $3.30 | $2.01 | **38.9%** | 33.4% |
| interactive (3) | | | 42.4% | 40.3% |
| queued (3) | | | 34.2% | 28.1% |
| cost per pass | | | 38.9% | 33.4% |
| plan quota (estimated) | | | 38.4% (37.4% to 38.5%) | |
| hidden checks passed | 6 / 6 | 6 / 6 | 0 lost, 0 gained | |

Lower bounds: paired bootstrap over projects, 10,000 draws, seed 7. Six pairs are too few for the bootstrap to be
trusted far; every pair saved, from 24% to 45%.

**Lost-pass bound.** No project lost a pass here or in the full run. Counting each distinct project once, as the
frozen design set, over the 153 distinct projects of the two runs it is **1.94%**, and over the 151 new to the arm
choice **1.96%** (the pilot's two codebases picked the arm). Both are under the 2% goal.

- **List price and actual charges:** the chats ran on a Claude subscription, so no money was charged per token. Plan
  quota is estimated from the tokens with a 1-hour cache write at 1.86 times input (0.57 to 2.29 in the
  [plan-meter](../plan-meter/README.md) range); it is not read from the account.
- **Smaller than the full run's 46.9%:** these chats did more work, 4.0k output tokens a chat against 3.2k, so the
  fixed start-up saving is a smaller share of each chat, and the client was newer. This test cannot tell those apart.
- **Spend:** $5.31 at list price for the measured steps, on the subscription. The grading turns were not read.

## Integrity checks

- **Cost recount:** every row's cost was recomputed from the chat's own result events in the run's log. All match.
- **Messages:** each chat got step 1, step 2 and its grade message, nothing else; no start was refused and
  0 projects had an extra message.
- **Pauses:** the interactive chats got step 2 65.4 to 65.6 minutes after step 1 ended.
- **Commits:** each chat's session ran on its arm's commit, at clone depth 1.

## Per project

| # | mode | task | control | all | saving | control / all |
|---|---|---|---|---|---|---|
| 1 | interactive | ghost-gobble-arcade-game | $0.595 | $0.327 | 45% | pass / pass |
| 2 | interactive | guidos-gorgeous-lasagna | $0.646 | $0.363 | 44% | pass / pass |
| 3 | interactive | locomotive-engineer | $0.651 | $0.401 | 38% | pass / pass |
| 4 | queued | cater-waiter | $0.594 | $0.449 | 24% | pass / pass |
| 5 | queued | chaitanas-colossal-coaster | $0.416 | $0.254 | 39% | pass / pass |
| 6 | queued | plane-tickets | $0.394 | $0.220 | 44% | pass / pass |
| | | **total** | **$3.30** | **$2.01** | **38.9%** | |

## Verdict per goal

| goal | status |
|---|---|
| lower bound ≥ 15% on total spend | **met**: 33.4% overall and in its one family; queued 28.1%, interactive 40.3% |
| lower bound ≥ 15% on cost per pass | **met**: 33.4% |
| no lost baseline pass | **met**: 0 of 6 |
| any-loss upper bound ≤ 2% | **met**, pooled with the full run as the design set: 1.94% over 153 distinct projects, 1.96% over the 151 new to the arm choice |
| independent reproduction | **pending** until an unaffiliated person runs it |

## Limits

- Pooling treats the full run and this test as one test of the same arms on different days, with a newer client
  here and a different kind of exercise. The design set the pooling before any chat; it does not make them one run.
- Concept exercises are short and teach one idea each. They are public, with solutions online and probably in
  training data, so passes are frequent: a lost pass would be easy to see, but the bound speaks for this kind of task.
- One model, Sonnet 5.6. One cloud environment with a large start-up block; a machine with fewer tools and plugins
  starts smaller and saves less ([universality](../claude-code-universal/README.md)).

## Reproduce

### Check the published numbers (free)

Python 3.9 or later, nothing to install, a few seconds, no network or model calls:

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/claude-code-concept/analyze.py
```

It checks every frozen file against `frozen/SHA256SUMS`, every chat's tokens against its reported cost and every
chat against the frozen plan. It recomputes from `chats.jsonl` (one line a chat, session ids removed) every figure on
this page that comes from the chats, and the pooled bound from the full run's `chats.jsonl`. It exits 1 if any differs.

- `frozen/` holds the design, the plan as run (`runplan-v8.jsonl`), the script that built the exercises and the plan
  (`build_v8.py`), and the brief and recorder of the helper that ran the chats. In the brief and the recorder a folder
  path, a session folder id and an environment id were later replaced with placeholders, so their hashes in
  `SHA256SUMS` are of the redacted files; the design's hash is unchanged.
- The chats' raw results are not published, only the costs and tokens recorded from them.

### Run the chats again (paid)

With Claude Code installed and signed in, and this checkout installed with Python 3.10 or later (`pip install -e .`):

```bash
carpool code-bench --plan results/claude-code-concept/frozen/runplan-v8.jsonl --published-code --model claude-sonnet-5-6 --out v8.jsonl
carpool code-bench --report --out v8.jsonl
```

- It replays the 12 chats as planned, each on its arm's commit, with the same prompts. It estimates
  about $4 (at $0.35 a chat) and asks before it spends. The 6 interactive chats each wait 65 minutes between steps.
- `4553bb8` and `6da9432` are in this branch's history. If a merge rewrites it and they are gone, the bench stops
  and says so; no other commit has their trees.
- Each chat runs in a throwaway copy with no checks; the hidden checks then run on your machine. **It will not give
  the same numbers:** the published chats ran as cloud sessions in an environment with many connectors, started by
  another Claude Code session; your machine's start-up block sets how much the levers can cut.

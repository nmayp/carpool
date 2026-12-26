# Claude Code plugin: a fresh chat with no history (v9 and v10)

Every earlier paired test gave the plugin a fixed record of use, which kept two connectors loaded. A new user's first
chat has no record. These tests run that day-one path against plain Claude Code, on v8's six projects. v9 found that
the start-up text cut did nothing without a record. v10 lets it run from the first chat and runs v9 again.

## v10: the start-up text cut from the first chat (2026-12-24)

Design frozen before any chat started, sha256 begins `d8af991d7471f478` ([frozen/design-v10.md](frozen/design-v10.md)).
It was committed as `c136128` at 00:39:03 UTC and pushed at 00:39:06 UTC; the first chat started at 00:39:35 UTC. The
push time is this clone's own record of the push, and a commit's time is written by whoever makes it, so git alone
cannot prove that order.

- **What changed since v9:** commit `275e15c` lets the start-up text cut run from a chat's first turn. With an empty
  record, every connector counts as unused until a chat reaches for it, and then its notes come back.
- **Arms:** both on this branch's code at `c3b462c`, which holds `275e15c`, with the hidden checks taken out.
  `control` runs on `11526d8` and `fresh` on `17596c4`. `fresh` gets the plan a new chat starts with, from its own
  empty record: trim, the start-up audit, the start-up text cut and clearing old tool results on a cold cache, set as
  in v9. `control` gets no lever.
- **Projects, pairs, modes, steps and hidden check:** v9's, with v9's texts. `build_v10.py` changed only each chat's
  commit, its title and the commit its grade fetches the hidden checks from. Fresh Claude Code cloud sessions,
  Sonnet 5.6, the same environment, Claude Code 2.1.357, clone depth 1. Interactive chats got step 2 at least
  65 minutes after step 1 ended.
- **Cost:** as in v9, Claude Code's own list price of steps 1 and 2, from the chat's last result before its grade
  message. The grading turn is left out.

### Results (v10)

| measure | control | fresh | saving | one-sided 95% lower bound |
|---|---|---|---|---|
| list price, steps 1-2, 6 projects | $3.11 | $1.83 | **41.1%** | 33.6% |
| interactive (3) | | | 44.5% | 39.1% |
| queued (3) | | | 36.4% | 28.8% |
| cost per pass | | | 41.1% | 33.6% |
| plan quota (estimated) | | | 39.9% (39.8% to 40.0%) | |
| hidden checks passed | 6 / 6 | 6 / 6 | 0 lost, 0 gained | |

Lower bounds: paired bootstrap over projects, 10,000 draws, seed 7. Every pair saved, from 23% to 53%.

- **Levers as designed:** 12 of 12 chats. Each fresh chat had trim, the start-up audit, the start-up text cut and
  clearing old tool results on a cold cache from its start; each control chat had none.
- **Where the saving came from:** in v10 cache writes are 67% of the control arm's cost, cache reads 26% and output 7%.
  Against control, the fresh arm cut writes 26.6 points, reads 15.0 and output -0.5. With the start-up text cut on,
  each chat writes a smaller start-up block to the cache, which v9's arm could not do.
- **List price and actual charges:** the chats ran on a Claude subscription, so no money was charged per token. Plan
  quota is estimated from the tokens as in v9; it is not read from the account.
- **Spend:** $4.94 at list price for the measured steps, on the subscription. The grading turns are not counted.

### Integrity checks (v10)

- **Cost recount:** every row's tokens, at Sonnet 5.6 list rates, give the cost it reports.
- **Messages:** each chat got step 1, step 2 and its grade message, nothing else; no start was refused and
  0 projects had an extra message. As in v9, the cloud's stop hook asked each chat to commit and push when a turn
  ended, and every chat, in both arms, declined, as its task said.
- **Pauses:** the interactive chats started step 2 66.4 to 66.5 minutes after step 1 ended. Both times are the chat's
  own: the end of its step-1 turn and the start of its step-2 turn.
- **Order:** chat 7 and chat 8 ran first, through grading, as the design's smoke check; the other ten then started
  together.
- **Late grading:** the interactive chats' grade messages went out a day and a half after their step 2 ended, because
  the session sending them sat idle. The grade runs fixed tests on the chat's files, and the cost is taken from before
  it, so the delay changes neither.
- **Two chats read the hidden checks while grading:** chat 4 (control) and chat 6 (fresh) printed the grading script
  and the full test files before running it, in their grading turn, after step 2 had ended. Neither changed a file in
  that turn: it held a notifications read, that read, the grade run and the reply.
- **Recorder fix:** the frozen recorder (`frozen/rec_v10.py`) keyed a chat's events by time alone. Two of chat 12's
  events had the same time, so it missed that chat's grade line. The rows were read with a copy that keys them by time
  and event id. The frozen file is unchanged and its hash still checks, and every recorded cost equals the chat's last
  result before its grade.
- **Client:** v10's control arm cost -4.8% against v9's on the same projects; both ran the same client.

### Per project (v10)

| # | mode | task | control | fresh | saving | v9 saving | control / fresh |
|---|---|---|---|---|---|---|---|
| 1 | interactive | ghost-gobble-arcade-game | $0.537 | $0.252 | 53% | 10% | pass / pass |
| 2 | interactive | guidos-gorgeous-lasagna | $0.631 | $0.408 | 35% | 7% | pass / pass |
| 3 | interactive | locomotive-engineer | $0.629 | $0.337 | 46% | 8% | pass / pass |
| 4 | queued | cater-waiter | $0.538 | $0.416 | 23% | 7% | pass / pass |
| 5 | queued | chaitanas-colossal-coaster | $0.410 | $0.225 | 45% | 6% | pass / pass |
| 6 | queued | plane-tickets | $0.364 | $0.194 | 47% | 12% | pass / pass |
| | | **total** | **$3.11** | **$1.83** | **41.1%** | 8.0% | |

### Verdict per goal (v10)

| goal | status |
|---|---|
| lower bound ≥ 15% on total spend | **met**: 33.6% |
| lower bound ≥ 15% on cost per pass | **met**: 33.6% |
| no lost baseline pass | **met**: 0 of 6 |
| any-loss upper bound ≤ 2% | **not tested** here: six projects bound the lost-pass rate at 39.3% only, and v10 is not pooled with the earlier tests, whose policy arm differs |
| independent reproduction | **pending** until an unaffiliated person runs it |

### Limits (v10)

- Six short public exercises, likely in the model's training data, used by v8 and v9 too. One model, Sonnet 5.6.
- One cloud environment with many connectors, so its start-up block is large and the cut has much to remove. A setup
  with few connectors has less to cut on day one; the lean-setup rows on the front page measure that case.
- Three pairs a mode give wide bounds, so the per-mode figures are descriptive, as the design says.

## v9: no record, no start-up text cut (2026-12-23)

Design frozen before any chat started, sha256 begins `9ccbe13341d51685` ([frozen/design-v9.md](frozen/design-v9.md)).
It was committed and pushed as `8286cb4` at 18:30 UTC, before the first chat started (18:31 UTC); after the run the
branch history was rewritten and that commit is now `54500e3`, with the same files ([below](#history-rewrite)). A
commit's time is written by whoever makes it, so git alone cannot prove that order.

- **Arms:** both on this branch's code at `901fefc`, with the hidden checks taken out. `control` runs on `e22f4d0`
  and `fresh` on `077464a` (the design names them by their ids before the rewrite). `fresh` gets the plan a new chat
  starts with, from its own empty record: trim (4 rarely used tools left out, skill descriptions cut to 150
  characters), the start-up audit (connector tools it never used behind tool search), the start-up text cut (unused
  connectors' notes left out, skill descriptions cut to 60 characters; it did nothing here, below) and clearing old tool results on a cold cache
  (past 60,000 tokens, keeping the last 3). `control` gets no lever.
- **Projects:** v8's six Exercism Python concept exercises: guidos-gorgeous-lasagna, locomotive-engineer,
  ghost-gobble-arcade-game, cater-waiter, chaitanas-colossal-coaster and plane-tickets. Family: concept.
- **Pairs and modes:** v8's. Each project once per arm in fresh Claude Code cloud sessions (Sonnet 5.6, the same
  environment, Claude Code 2.1.357, clone depth 1). The first three projects ran interactive (step 2 at least
  65 minutes after step 1 ended, past the 1-hour cache) and the last three queued (step 2 at once).
- **Steps and hidden check:** v8's. Step 1: solve it. Step 2: check it against every rule in the instructions and add
  tests. Then the grade message ran the full official tests on a temporary copy of the project and printed the levers
  the plugin recorded for the chat.
- **Cost:** Claude Code's own list price (costUSD) of steps 1 and 2, from the chat's last result before its grade
  message. The grading turn is left out. Each row passed a check that its tokens at Sonnet 5.6 list rates give its cost.

### Results (v9)

| measure | control | fresh | saving | one-sided 95% lower bound |
|---|---|---|---|---|
| list price, steps 1-2, 6 projects | $3.27 | $3.00 | **8.0%** | 6.9% |
| interactive (3) | | | 8.1% | 7.2% |
| queued (3) | | | 7.9% | 6.1% |
| cost per pass | | | 8.0% | 6.9% |
| plan quota (estimated) | | | 5.6% (4.7% to 12.2%) | |
| hidden checks passed | 6 / 6 | 6 / 6 | 0 lost, 0 gained | |

Lower bounds: paired bootstrap over projects, 10,000 draws, seed 7. Every pair saved, from 6% to 12%.

- **Levers as designed:** 12 of 12 chats. Each fresh chat had trim, the start-up audit and clearing old tool results
  on a cold cache from its start; each control chat had none.
- **Why so much less than v8:** the start-up text cut, which ran in v8's arm, did not run here. It needs a record
  that lists which connectors and skills a user has used; the record a new chat starts with has no such list yet, so
  the cut is skipped and every note stays in. The design named this gap before the run; the test measured it.
  In this environment cache writes are 66% of the control arm's cost, cache reads 26% and output 8%.
  Against control, the fresh arm cut writes -0.4 points, reads 8.4 and output 0.1: its cache writes did not shrink at all. v8's arm also ran older
  code on a fixed record, so this test cannot say how much of the gap the cut alone explains.
- **Next:** let the start-up text cut work from the first chat. Built in `275e15c` and tested as v10, above.
- **List price and actual charges:** the chats ran on a Claude subscription, so no money was charged per token. Plan
  quota is estimated from the tokens with a 1-hour cache write at 1.86 times input (0.57 to 2.29 in the
  [plan-meter](../plan-meter/README.md) range); it is not read from the account.
- **Spend:** $6.27 at list price for the measured steps, on the subscription. The grading turns are not counted.

### Integrity checks (v9)

- **Cost recount:** every row's tokens, at Sonnet 5.6 list rates, give the cost it reports.
- **Messages:** each chat got step 1, step 2 and its grade message, nothing else; no start was refused and
  0 projects had an extra message. The cloud's own stop hook asks a chat to commit and push when a turn ends; every
  chat, in both arms, declined, as its task said, and those short replies are in the measured cost.
- **Pauses:** the interactive chats got step 2 65.3 to 65.4 minutes after step 1 ended.
- **Commits:** each chat's session ran on its arm's commit, at clone depth 1.
- **Client:** v9's control arm cost -0.9% against v8's on the same projects, so plain Claude Code did not move between
  the two tests.

### Per project (v9)

| # | mode | task | control | fresh | saving | v8 saving | control / fresh |
|---|---|---|---|---|---|---|---|
| 1 | interactive | ghost-gobble-arcade-game | $0.577 | $0.522 | 10% | 45% | pass / pass |
| 2 | interactive | guidos-gorgeous-lasagna | $0.630 | $0.589 | 7% | 44% | pass / pass |
| 3 | interactive | locomotive-engineer | $0.670 | $0.613 | 8% | 38% | pass / pass |
| 4 | queued | cater-waiter | $0.604 | $0.565 | 7% | 24% | pass / pass |
| 5 | queued | chaitanas-colossal-coaster | $0.405 | $0.382 | 6% | 39% | pass / pass |
| 6 | queued | plane-tickets | $0.382 | $0.334 | 12% | 44% | pass / pass |
| | | **total** | **$3.27** | **$3.00** | **8.0%** | 38.9% | |

### Verdict per goal (v9)

| goal | status |
|---|---|
| lower bound ≥ 15% on total spend | **not met**: 6.9% |
| lower bound ≥ 15% on cost per pass | **not met**: 6.9% |
| no lost baseline pass | **met**: 0 of 6 |
| any-loss upper bound ≤ 2% | **not tested**: six projects bound the lost-pass rate at 39.3% only, and v9 is not pooled with the earlier tests, whose policy arm differs |
| independent reproduction | **pending** until an unaffiliated person runs it |

### Limits (v9)

- Six short public exercises, likely in the model's training data, already used by v8. One model, Sonnet 5.6.
- One cloud environment with many connectors, so its start-up block is large; a setup with few connectors has less to
  cut, on day one and later.

### History rewrite

After the run, on 2026-12-23, this branch's history was rewritten to take a folder path, a session folder id and an
environment id out of two frozen v8 files. Every commit from v8's freeze on got a new id. Each v9 commit kept its
files exactly (`git rev-parse <id>^{tree}` gives the same tree for the old and the new id):

| the design and plan say | now | what it is |
|---|---|---|
| `f7a6d31` | `901fefc` | the code both arms start from |
| `a3eb9cb` | `e22f4d0` | the control arm |
| `dd96329` | `077464a` | the fresh arm |
| `8286cb4` | `54500e3` | the freeze |

GitHub can still serve the old commits by id until it cleans them up; the branch no longer holds them.

## Reproduce

### Check the published numbers (free)

Python 3.9 or later, nothing to install, a few seconds, no network or model calls:

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/claude-code-fresh/analyze.py
```

It checks every frozen file against `frozen/SHA256SUMS` (v9) and `frozen/SHA256SUMS-v10`, every chat's tokens against its reported cost, every chat
against the frozen plan and every chat's levers against the design. It recomputes from `chats.jsonl` (v9) and `chats-v10.jsonl` (v10) (one line a chat,
session ids removed) every figure on this page that comes from the chats, and the v8 comparison from v8's
`chats.jsonl`. It exits 1 if any differs.

- `frozen/` holds each design, the plan as run (`runplan-v9.jsonl`, `runplan-v10.jsonl`), the script that
  built it (`build_v9.py` from v8's, `build_v10.py` from v9's) and the recorder that read the chats (`rec_v9.py`,
  `rec_v10.py`; v10's rows were read with the fix described above).
- The chats' raw results are not published, only the costs and tokens recorded from them.

### Run the chats again (paid)

`carpool code-bench` cannot rerun this test yet: its chats use your own Carpool record, and this test is about a chat
with none. The frozen plan holds every message, so the chats can be run by hand in fresh Claude Code cloud sessions
on each test's two arm commits above, with the environment's setup script installing the checkout as this one did.

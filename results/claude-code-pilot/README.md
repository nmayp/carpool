# Claude Code plugin: paired pilot (2026-12-22)

Design frozen before the run, sha256 prefix `ad7cd5fd8d5d99ca` (v3; v1 and v2 stopped after one project each, which found a
lever import bug and a replay error, both fixed before v3). Claude Code cloud sessions with the Carpool plugin, model
Sonnet 5.6, 21 triples of fresh chats. Each triple ran one task in one mode three times, the arms in an order that
rotates over every permutation:

- **control**: the plugin loaded, no lever on.
- **text**: `startup-text` and `clear-cold` (the start-up text that follows the tool list is cut; old tool results
  are cleared once the cache has gone cold).
- **all**: every plugin lever, also `trim` and `startup-audit` (tools the history never used are dropped).

Tasks: 10, two small Python projects (ledger, slots) x 5 families (repair, feature, tests, refactor, explain), each in
two steps; in queued mode step 2 follows at once, in interactive mode at least 65 minutes later, past the 1-hour cache.
After step 2 a hidden check, which the chat had not seen, graded the project. Cost is Claude Code's own list price
(costUSD) of steps 1 and 2; the grading turn is left out. Each row passed a check that its tokens at Sonnet 5.6 list
rates give its cost.

| # | mode | task | control | text | all | text saves | all saves | graded: control / text / all |
|---|---|---|---|---|---|---|---|---|
| 1 | queued | ledger-repair | $0.360 | $0.228 | $0.178 | 37% | 51% | not graded / not graded / pass |
| 2 | queued | ledger-feature | $0.360 | $0.239 | $0.195 | 33% | 46% | pass / not graded / pass |
| 3 | queued | ledger-tests | $0.422 | $0.252 | $0.255 | 40% | 40% | pass / pass / not graded |
| 4 | queued | ledger-refactor | $0.351 | $0.221 | $0.201 | 37% | 43% | pass / pass / not graded |
| 5 | queued | ledger-explain | $0.356 | $0.221 | $0.168 | 38% | 53% | not graded / not graded / pass |
| 6 | queued | slots-repair | $0.337 | $0.212 | $0.176 | 37% | 48% | pass / pass / pass |
| 7 | queued | slots-feature | $0.357 | $0.219 | $0.181 | 39% | 49% | pass / pass / pass |
| 8 | queued | slots-tests | $0.425 | $0.253 | $0.250 | 41% | 41% | pass / pass / pass |
| 9 | queued | slots-refactor | $0.351 | $0.212 | $0.197 | 40% | 44% | pass / pass / pass |
| 10 | queued | slots-explain | $0.347 | $0.232 | $0.204 | 33% | 41% | pass / pass / pass |
| 11 | queued | ledger-repair | $0.364 | $0.221 | $0.199 | 39% | 45% | pass / pass / pass |
| 12 | queued | ledger-feature | $0.376 | $0.250 | $0.228 | 33% | 39% | pass / pass / pass |
| 13 | queued | ledger-tests | $0.448 | $0.324 | $0.255 | 28% | 43% | pass / pass / pass |
| 14 | queued | ledger-refactor | $0.414 | $0.262 | $0.212 | 37% | 49% | pass / pass / pass |
| 15 | queued | ledger-explain | $0.365 | $0.212 | $0.184 | 42% | 50% | pass / pass / pass |
| 16 | interactive | ledger-repair | $0.582 | $0.373 | $0.314 | 36% | 46% | pass / pass / pass |
| 17 | interactive | ledger-feature | $0.594 | $0.388 | $0.318 | 35% | 46% | pass / pass / pass |
| 18 | interactive | ledger-tests | $0.650 | $0.451 | $0.384 | 31% | 41% | pass / pass / pass |
| 19 | interactive | ledger-refactor | $0.607 | $0.418 | $0.328 | 31% | 46% | pass / pass / pass |
| 20 | interactive | ledger-explain | $0.595 | $0.350 | $0.311 | 41% | 48% | pass / pass / pass |
| 21 | interactive | slots-repair | $0.592 | $0.391 | $0.276 | 34% | 53% | pass / pass / pass |
| | | **total** | **$9.25** | **$5.93** | **$5.01** | **35.9%** | **45.8%** | |


## Results

| | text vs control | all vs control |
|---|---|---|
| list-price saving, overall (21 triples) | 35.9%, one-sided 95% lower bound 34.5% | 45.8%, lower bound 44.4% |
| queued (15) / interactive (6) | 36.8% / 34.5% | 45.3% / 46.6% |
| lowest family lower bound (4-5 triples each) | 30.1% (tests) | 40.4% (tests) |
| cost per pass | 35.9%, lower bound 34.3% | 45.8%, lower bound 44.3% |
| plan-quota estimate (weights, not measured) | 33.3% | 43.6% |
| passes, both arms graded | 18 of 18 vs 18 of 18; 0 lost | 17 of 17 vs 17 of 17; 0 lost |
| upper bound on the rate of lost passes | 15.3% | 16.2% |

Bounds come from a paired bootstrap over triples (10,000 draws). The bound on lost passes is 1 - 0.05^(1/n), with
0 lost in n graded pairs.

- **Where the saving comes from.** The first request of a control chat was about 108k tokens, with 67 tools; about
  64.5k of it was read from the shared cache that other chats with the same start had written. `text` cut the
  start-up text after that shared part (skill listings, deferred tool names and server instructions for connectors
  never used here), so the first request fell to 79k and kept the shared read. `all` also dropped 34 never-used
  tools, so the request fell to 51k, and it read 36k from the cache because the all-arm chats share that cut start.
- **all depends on that sharing.** In v2, the first all-arm chat with a new cut read 0 from the cache and saved 3%.
  A person whose other sessions do not run the same cut pays that write each time the cache is cold. The replay
  (`carpool plan`) now prices this and turns `trim` off on histories whose chats start warm.
- **This environment is heavy.** These cloud sessions carry many connectors and skills. A lean local install has less
  start-up text to cut, so it saves less; it was not measured here. `carpool code-bench` measures it on your machine.
- **Charges.** List price is what the API would bill. On a subscription the marginal charge is 0, and use counts
  against plan limits. The plan-quota line weighs tokens by assumed limit weights; it is an estimate, not a reading.
- **Gaps.** 7 queued chats (rows 1-5) were archived before they were graded. Those triples count for cost only and
  were run again as rows 11-15, which count for both. 12 interactive chats were refused at session start for a session
  limit, so interactive has 6 triples, not 10. Every chat that was graded passed.

## Verdict per goal

| goal | status |
|---|---|
| 15-25% lower cost, lower bound >= 15% overall and per family, interactive and queued separately | met in this pilot, in this environment: all 44.4% overall, 40.4% in the lowest family |
| cost per pass, lower bound >= 15% | met: 44.3% |
| zero lost baseline passes | 0 of 17, too few to show |
| upper bound on lost passes <= 2% | **not met**: 16.2%; needs >= 149 distinct projects with 0 lost in this pilot. The [full run](../claude-code-full/README.md) did not settle it either: 2.02% over its 147 distinct projects (1.91% over its 155 tasks as its frozen rule counted them, these 10 among them); [v8](../claude-code-concept/README.md) did, with six new projects and none lost |
| list price apart from actual charges and quota | reported above; quota is estimated, not read |
| independent reproduction | pending until an unaffiliated person runs it |

Under the frozen rule `all` is the arm that ships: both arms meet the pilot's gate, and `all` has the higher
lower bound and lost no pass the other kept. The pilot cannot certify the goal by itself: 10 tasks, two projects, one
model.

## Reproduce

On your own machine, with Claude Code signed in (it spends plan quota or money; it asks first):

    carpool code-bench --model sonnet

It runs every task in each arm and mode in a throwaway copy of this repository that holds the arm's file and no
checks. It then grades the results here and prints the same comparison. `--modes queued` skips the 65-minute pauses,
and `--report` prints the saved results again.

The pilot's chats are not kept here, only the table of costs above, each rounded to a tenth of a cent. Its totals and
savings can be summed from that table: interactive `all` comes to 46.7% from the rounded costs, 46.6% from the exact
ones. The bounds, the grading and the plan estimate cannot be recomputed from the repository. The full run, which
includes the pilot's 10 tasks, keeps its chats and checks every figure for free (`results/claude-code-full/analyze.py`).

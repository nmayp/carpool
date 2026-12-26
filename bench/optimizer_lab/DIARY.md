# Experiment record

This summary preserves the decisions behind the reported comparisons. Dates are UTC.
See the [research protocol](PROTOCOL.md) for the quality criteria and
[lab results](RESULTS.md) for offline experiments.

## December 8, 2026

- [Code evidence](WORD_EVIDENCE.md) tested whether a second representation recovered
  missed CoSQA pairs. No candidate qualified for deployment.
  [Transfer results](results/evidence-transfer-dev.jsonl) · [Ceilings](results/evidence-ceilings-dev.jsonl)
- [Check reuse](CHECK_REUSE.md) found that small edits can change test outcomes.
  The first repeated-failure detector incorrectly treated a changed failure as
  unchanged. Two revisions followed. The third passed the held-out check, but
  the simulated loop cannot establish token savings in real sessions.

## December 9, 2026

Claude Code 2.1.340 and Opus 5.5 ran the fixture experiments.
[Scorecard](results/claude-code-scorecard.json) · [Pricing assumptions](results/price-weighted.json)

### Initial pilot

The pilot stopped after six of 48 planned runs. Three small fixes per effort level
averaged 65,736 cache-write tokens at default effort and 65,402 at low effort.
Output fell from 623 to 380 tokens on average, yet the fixed cost of launching
each helper dominated the comparison. This pilot cannot establish a general saving.

### Warm-cache adjustment

For the [large fixes](results/live-effort-confirm-bugfix_large.json), the default
arm started cold. The [scorecard calculation](claude_code_scorecard.py) substitutes
the warm launch write from the default repeat for this comparison. Launch-turn
cache reads were unavailable. There was only one session per arm, so the
adjustment does not establish a confidence interval.
[Implementation tasks](results/live-effort-confirm-implement.json) used the same effort comparison.

### Stopped batching trial

The six-fix trial stopped at the usage limit. Its rerun covered task one in
eight sessions and part of task two. There is no complete six-task estimate.
The [implementation batch](results/seq-sessions-implement.json) was a separate trial.

## December 10, 2026

The public trials used Claude Code 2.1.341 with Opus 5.5. Grading used virtual
environments. The [plugin test results](results/public-plugin-test.json) hold the
checks and the 25% cost threshold, fixed before any session ran.

- [Plugin on and off](results/public-plugin-test.json). Neither arm launched a
  helper. Both resolved 40/48 and the 0.3% cost difference missed the threshold.
- 10:18 UTC · [One task at a time](results/public-helper-schedule.json).
  Compared with one helper per issue, sharing one helper reduced estimated cost
  per resolution by 22.5%, below the threshold.
- 11:14 UTC · [All tasks at launch](results/public-helper-v2.json). The next
  test used 12 held-out Django issues. The comparison against one helper per
  issue passed the original gate with 54.7% lower cost per resolution.
- 21:30 UTC · [Direct work](results/public-own-arm.json). This arm was added
  after the helper trials. Before running it, the prediction was at least
  40/48 resolved at $0.035–0.065 per resolution. A shared-helper advantage
  of at least 10% with a positive lower bound and no lost issues would have
  contradicted that prediction. Direct work cost $0.0435 per resolution.
  All arms resolved 44/48. The shared helper cost 50.2% more than direct work.

The third comparison used the same tasks at a later time. These small fixes
do not establish what happens on long or parallel tasks.
[Reproduction guide](../../docs/guides/reproduce-public-test.md)

## Session estimates

The [33-round study](FINDINGS-session-savings.md) separates the grouping
estimate, average savings from randomized holdouts and the unresolved problem
of estimating a single session's savings.

On December 15, a later test estimated one session's saving in API dollars and
plan usage from that session's own log, against one fresh helper per task. The
rule and the predictions were fixed before eight new sessions (Claude Sonnet 5.5
helpers, 12 small bug fixes each) ran on four packages the calibration had not
seen. All eight fell inside the 90% range: median ±5.5 points for dollars and
±10.4 for plan usage. Four of 14 predictions were wrong. The plan meter check
failed because other sessions shared the account's usage window, so the plan
weights, fit after the fact, stay unconfirmed. The run cost about $48 at list
price, above its $42 stop line. Calls and total tokens still have no range.
[Held-out test](../../results/savings/r54-held-out.json) ·
[Shipped convention](../../results/savings/r55-deploy-check.json) ·
[Summary](../../results/savings/README.md)

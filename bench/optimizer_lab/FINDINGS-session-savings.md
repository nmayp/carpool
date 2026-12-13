# Can Carpool tell one session's saving? A 33-round study

**Question.** From a single session, with no extra model call, can Carpool tell a developer how much that session saved
compared with doing the same work without Carpool?

**Answer.** Not yet. Three things work, and none of them is a per-session saving:

1. **A grouping receipt.** For the items Carpool groups into one call, the run's own record gives what one call per
   item would have cost, in total tokens, to within 0.4% on the Claude Code backend (round 7).
2. **An average saving from a randomized holdout.** If a known random share of sessions runs without Carpool, the
   ratio of the two arms gives the average saving with an honest 90% range. It says nothing about one session
   (rounds 5, 6, 27 and 29, `carpool/saving_holdout.py`).
3. **Measured usage on its own lines:** output, cached input read, uncached input and dollars. These are measurements,
   not comparisons.

A per-session "(S ± u)%" with a 90% range for dollars, total tokens and calls, printed before the no-Carpool runs
exist, was tried for 33 rounds and did not pass its gates. This file has the result, every round, what failed and why,
and what Carpool can show today. Every number points to a file in `bench/optimizer_lab/results/`.

## Contents

- [How the study was judged](#how-the-study-was-judged)
- [The final test (round 33)](#the-final-test-round-33)
- [Every round](#every-round)
- [What passed](#what-passed)
- [What failed, and why](#what-failed-and-why)
- [What Carpool can show today](#what-carpool-can-show-today)
- [Limits](#limits)
- [What is in this repository, and how to check it](#what-is-in-this-repository-and-how-to-check-it)
- [Where help would move this](#where-help-would-move-this)

## How the study was judged

**The saving.** For a session of several tasks, the saving is `1 - (cost with Carpool) / (cost of the same tasks run
one per session without Carpool)`. The second term is the truth: "solo runs", measured, never estimated. A negative
saving means Carpool cost more. It is stated in three currencies:

| Currency | What it counts |
|---|---|
| Dollars | The usage record priced at list prices (a list-price equivalent, not a cash charge on subscription plans) |
| Total tokens | Every input token, cache reads included, plus output (how `carpool session compare` counts) |
| Calls | Model calls made |

**The method.** Each round was registered before it was scored: estimators, data, splits, interval and pass gates were
written down first, the round was scored once, and failures were kept. Whole tasks or whole packages were held out of
every training pool. "Do nothing" cases (Carpool never engaged, or a repeat of the same run) were scored on purpose,
because a rule that prints a saving there is reporting noise. No gate was moved after a result.

**The goal G** (rounds 30 to 33): a statement "(S ± u)%" with a 90% range for each of the three currencies, printed
before the session's solo runs are known. To pass it had to hold on at least 8 sessions from at least 4 packages the
method had never seen, with coverage of at least 85% and a median half-width of at most 15 points for dollars, 25 for
total tokens and 20 for calls (`results/confirm-r33.json`, key `constants`; the total-token limit is in
`results/floor-r30.json`). The live budget was USD 20 at list-price equivalent.

## The final test (round 33)

Round 33 used 8 sessions in four packages never used before (parsimonious, pyflakes, transaction, zict), on
`claude-sonnet-5-5`. USD 18.67 was spent (`results/confirm-r33-runs.json`, key `spend_usd`). Results are in
`results/confirm-r33.json`:

| Currency | Sessions inside the range | Median half-width | Limit | Verdict |
|---|---|---|---|---|
| Calls | 7 of 8 | 21.0 points | 20 | NO GO: too wide |
| Dollars | 4 of 8 | 14.2 points | 15 | NO GO: coverage |
| Total tokens | no candidate reached a confirmation | | 25 | none |

- **Dollars.** The estimate over-claimed the saving in 6 of 8 sessions. Its bias depended on the package: coverage was
  2 of 2 sessions in parsimonious and 0 of 2 in transaction.
- **What the sessions saved, measured (descriptive).** Dollars −2.7% to +26.8%, and 5 of 8 sessions saved money.
  Calls −41.2% to +8.0%. Total tokens −52.6% to −110.0%: every grouped session used more total tokens than the solo
  runs of the same tasks, because each later call re-reads the earlier tasks' context (key `descriptive`).
- **Round 32 is invalid and was never scored.** The workspace was prepared with a relative root, so every prompt
  named a folder that did not exist from the agent's working directory (`results/confirm-r32.json`).
- **Noise does not rule the goal out.** A floor check compared the error that comes from the solo-run truth alone with
  each limit, on three task sets, and ruled out no currency (`results/floor-r30.json`, `impossible_by_floor` is empty).

## Every round

Verdicts are the ones registered for each round. "Candidate" means it passed its main gates but not all of them, or
passed on data that had been seen. Rounds 1 and 2 (242 saved runs) are summarized here; their large case-level files
are not stored in this repository.

| Round | Question | Data | Verdict | File |
|---|---|---|---|---|
| 1–2 | Can the median of earlier runs, a paired ratio, a task-feature regression, a blend of them or call-count variants tell a session's saving? | 242 saved runs, 38 groups (tasks or repositories held out) | **No.** All ten estimator-by-currency verdicts failed in round 1. The closest, a blend on the bill, missed on three gates: savings error 10.3 points against 8, range 45 points wide against 30, raw p 0.022 against 0.0033. Round 2's call-count estimators did not change that. | not stored (size) |
| 3 | The same, on 24 new tasks, live | 144 runs of Claude Code subagents of one parent session, USD 23.25 list-price equivalent, no cash | Bill: NOT REPLICATED (a floor shown on 2 of 24 do-nothing runs, 8.3%, against 5%). Total tokens: CANDIDATE. The plain median was the most accurate estimator on the bill (baseline error 5.1%). | `baseline-estimate-r3.json` |
| 4 | Do methods from papers (jackknife+, hierarchical intervals, a shrinkage estimator derived from a model) help? | the same 386 runs, offline | Bill: NOT SUPPORTED (misses by 0.2 and 0.3 points). Total tokens: CANDIDATE (3 of 42 do-nothing runs showed a floor, 7.1%, against 5%). | `baseline-estimate-r4.json` |
| 5 | Does a randomized holdout give an honest average saving? | 386 saved runs, resampled | **SUPPORTED AND USABLE AT 24 TASKS.** Range covered 93.2% (bill) and 93.3% (total tokens); false saving 3.4% and 3.5% | `baseline-estimate-r5.json` |
| 6 | Does the holdout survive stress? | resamples with drift, overrides, varied tasks | Holds if read at announced session counts and if overrides are recorded and shown; coverage drops when a session's cost spread is high. Coverage 91.7–92.0%, false savings 3.4–3.6% | `baseline-estimate-r6.json` |
| 7 | Can the counterfactual for grouped items be read from the run itself? | 33 saved runs in ten call-level files | In-run route CANDIDATE (median error 0.3%, max 6.1%); borrowed-constant route SUPPORTED (median 0.1%, max 7.6%) | `baseline-estimate-r7.json` |
| 8 | Can a session's first task give the cost of the other tasks run one per session? | coding sessions, one fixture | CANDIDATE, not a pass. Uncached tokens off by 7.9% median (13.1% max). Nothing-shared pseudo-sessions printed a false saving in 15.5% of draws and the range covered 62% | `baseline-estimate-r8.json` |
| 9 | Can a model trained on many public runs predict a task's cost before the run? | 6,055 public coding-agent trajectories, 2,438 issues, 11 repositories | NOT SUPPORTED. Worse than the training median on repositories it never saw. The same issue costs about 3 times more or less from one run to the next; only 8% and 14% of the variance lies between issues | `baseline-estimate-r9.json`, `baseline-estimate-r9-aa.json` |
| 10 | Do eight stronger model families do better on real Claude Code transcripts? | 1,017 public sessions, 10 task categories, 4 held out | NOT SUPPORTED. The registered pick was worse than the median on unseen categories; the best of the eight misses by a median 62% (total) to 73% (output) | `baseline-estimate-r10.json` |
| 11 | Is there public paired data on a Claude model? | a public 36-run study (12 tasks, six session lengths) | CANDIDATE, and the first confirmation of the mechanism on Claude. Two runs of the same work differ by a median 8.2% in dollars (10.7% in total tokens) | `baseline-estimate-r11.json` |
| 12 | Can a grouped session's own per-step counters give the no-grouping cost? | two public Claude Code studies | NOT SUPPORTED on both: a per-task net saving cannot be printed from one run | `baseline-estimate-r12.json` |
| 13 | Live paired test: six tasks per session against the one-task runs | 4 sessions, 24 task-turns | NOT SUPPORTED. Uncached tokens and dollars passed their gates; cache reads and total tokens did not. Grouping saved 78.7% of uncached input, 56.2% of dollars and 10.0% of total tokens | `baseline-estimate-r13.json` |
| 14 | Where does the round-13 miss come from? | offline, development only, no gate | The call count. A later task in a grouped session makes 0.69 to 0.91 times the calls of a one-task session in four datasets. One session cannot tell this part, which limits it to about 12–14% on total tokens | `baseline-estimate-r14.json` |
| 15 | Take the call level from history (E9), on a sealed batch | 4 sessions, 20 task cases | SUPPORTED on this fixture; the pass rests on one number | `baseline-estimate-r15.json` |
| 16 | The same on a third batch with strict stop rules | 4 sessions, 20 task cases | SUPPORTED again; no gate failed and no false saving was printed | `baseline-estimate-r16.json` |
| 17 | Does it carry to real users' work? | 26 sealed users, 31,985 tasks, 3,305 sessions (public) | The fixture's constant does not carry. Calls per task have a median of 2 and a 90th percentile of 13. A user's earlier median misses a task's total tokens by a median 58%. A holdout inside one user's sessions needs thousands of sessions | `baseline-estimate-r17.json` |
| 18 | How noisy is one run of one task? | 300 cells of three runs (public, five Claude models) | One run is a noisy copy of its expectation: a median 19.5% off its siblings' mean on total tokens (90th percentile 69.0%; limit 20%). In 29.2% of pairs of runs of the same task, the second is at least 15% cheaper | `baseline-estimate-r18.json` |
| 19 | Do the mechanism estimators hold on mixed real-code tasks? | 24 tasks, 24 runs | NOT INFORMATIVE: stopped by its own heterogeneity gate (cv 0.26, needed 0.40) | `baseline-estimate-r19-stage1.json` |
| 20 | Do they hold when the call count varies by construction? | 24 tasks with 1 to 8 injected faults | NOT SUPPORTED: the call ratio is 1.08 here, not the 0.72 they assume | `baseline-estimate-r20.json` |
| 21 | Can a call-count estimator be derived from the papers? | four stored batches, offline | NOT SUPPORTED. The derivation's error formula holds on one fixture and fails on the other | `baseline-estimate-r21.json`, `prior-art-call-count.json` |
| 22 | Can a session's call count be read from carried edits (K5)? | 12 new live sessions | NOT SUPPORTED. Call count estimated to about 10% | `baseline-estimate-r22.json` |
| 23 | The carried-turn rule K6 (one constant, 1.30) | 12 new live sessions | CANDIDATE. Session call count off by a median 7.1% | `baseline-estimate-r23.json` |
| 24 | Does K6 hold in 12-task sessions? | 6 new live sessions | NOT SUPPORTED. Median error 6.7%, but the worst session was 21.5% off (limit 20%) and 9 of 24 low-saving turns printed a saving of 15% or more | `baseline-estimate-r24.json` |
| 25 | Does K6 hold on real packages it has never seen? | 18 tasks in joblib, jsonschema, mpmath; 6 live sessions | NOT INFORMATIVE: invalid on a registered launch check, so no verdict on K6 follows | `baseline-estimate-r25.json` |
| 26 | Does the holdout's range hold on real users' sessions? | 30 users' stored session costs | FAILED for all sessions with a percentile bootstrap: coverage 82.3%, false savings 13.0% at 480 sessions | `baseline-estimate-r26-holdout.json` |
| 27 | A range from a randomization test instead | the same users | **SUPPORTED**, no gate failed. Coverage 88.0% (all sessions) and 91.0% (6+ tasks) at 480 sessions; false savings 5.0% and 3.7% | `baseline-estimate-r27-exact.json` |
| 28 | Does the range hold when the saving depends on cost? | | registered, never run | none |
| 26 (example) | One real six-task session with two solo runs per task | jsonschema, six bug-fix tasks | Demonstration, nothing gated. One session fell outside the average range | `worked-example-r26.json` |
| 29 | Does the holdout's range hold when the saving varies by session? | real stored sessions, 24 cells | Randomization range SUPPORTED (86.0–93.3% coverage). A range for one session built from the two arms is NOT SUPPORTED (under 80% in 5 of 9 cells) | `baseline-estimate-r29-real.json` |
| 30 | The per-session goal G: floor, then candidates A to D | stored sessions, then 12 live sessions in 4 new packages | The floor rules out no currency. A (holdout average plus a borrowed spread): rejected, 11 of 18 checks failed. B (the session's own record replayed with K6, plus a borrowed error range): dollars 83.3% (one session short), total tokens GO, calls too wide; confirmed once on 12 new sessions, NOT SUPPORTED (calls 10, total tokens 8, dollars 7 of 12 inside). C (calls, shrunk toward the package's solo level): 86.1%, half-width 19.7, GO to a confirmation. D (total tokens, dollars): NO GO | `floor-r30.json`, `cycle1-a-r30.json`, `cycle2-b-r30.json`, `confirm-r30.json`, `cycle3-c-r30.json`, `cycle4-d-r30.json`, `pooled-r30.json`, `review-r30.json` |
| 31 | Confirm C on calls | 8 sessions, 4 new packages | Invalid batch: descriptive only (5 of 8 inside, half-width 21.3). Candidate F for dollars passed its free test; total tokens did not | `confirm-r31.json`, `cycle5-e-r31.json`, `cycle6-f-r31.json` |
| 32 | Confirm C and F | | Invalid, never scored (relative root) | `confirm-r32.json` |
| 33 | Confirm C and F | 8 sessions, 4 new packages | **NO GO on calls and dollars** (table above) | `confirm-r33.json`, `confirm-r33-runs.json` |

## What passed

### Round 7: what the grouped items would have cost at one call each

A grouped call pays the fixed per-call input once; one call per item would pay it once per item. That fixed input can
be read from the run's own record, or borrowed from earlier runs on the same backend, so the counterfactual in total
tokens needs no model call. On 33 saved runs in ten call-level files, with each file's measured baseline as the truth
(`results/baseline-estimate-r7.json`):

- **In-run route.** Median error 0.3%, at most 6.1%. On the Claude Code backend it was at most 0.4%. One cell of four
  (claude-lean, 6.1%) is over its 5% gate, so the registered verdict is CANDIDATE.
- **Borrowed-constant route.** On 18 runs, median error 0.1%, at most 7.6%. On the Claude Code backend it was at most
  0.1%. Registered verdict: SUPPORTED.
- **No false savings.** On the in-run route, the two runs where grouping cost more kept their sign (key `H1c`).

It is a number for the items Carpool groups, in total tokens. It is not the bill, not the cached and uncached split,
and not what an agent would have done otherwise. The code is in this repository and rebuilds the file byte for byte
from results already stored here:

```bash
PYTHONPATH=. python -m bench.optimizer_lab.baseline_estimate_r7 --out bench/optimizer_lab/results/baseline-estimate-r7.json
```

### Rounds 5 and 6: the average saving from a randomized holdout

If a known, random share of sessions runs without Carpool, the ratio of the two arms' mean costs gives the average
saving with a range. The simulated holdouts were drawn from saved runs:

- **Round 5** (`results/baseline-estimate-r5.json`). The 90% range covered the truth in 93.2% of experiments on the
  bill and 93.3% on total tokens, across 30 non-null cells. It printed a false saving in 3.4% and 3.5% of do-nothing
  experiments. Registered verdict: SUPPORTED AND USABLE AT 24 TASKS, for tasks as alike as the fixtures'.
- **Round 6** (`results/baseline-estimate-r6.json`). Against the population truth, the range covered 91.7% to 92.0%,
  with 3.4% to 3.6% false savings. It holds only if the number is read at announced points rather than after every
  session, and if sessions where the user overrides the coin are recorded and shown.

### `carpool/saving_holdout.py`

This module puts the holdout into code. A deterministic coin assigns each session to an arm. The module then
estimates the average saving per task, with a range from a randomization test (round 27: coverage 88.0% to 92.0%,
false savings 3.7% to 5.0%, against 82.3% and 13.0% for the bootstrap it replaced, in
`results/baseline-estimate-r26-holdout.json` and `results/baseline-estimate-r27-exact.json`). On real stored sessions
whose saving varies by session, the range covered 86.0% to 93.3% of cases at a nominal 90% in 24 cells
(`results/baseline-estimate-r29-real.json`).

The range is for the average over a user's sessions, not for one session. A range for one session built from the two
arms covered under 80% in 5 of 9 cells (same file), and one worked example fell outside the average range
(`results/worked-example-r26.json`). The module is not wired into the CLI and needs numpy.

## What failed, and why

1. **Total tokens is the wrong headline.** Cache reads dominate it, and they move against output. With 12 tasks in one
   session, total tokens rose 17% while the bill fell 18% (round 11). In the live paired batch, grouping saved 56.2%
   of dollars and 10.0% of total tokens (round 13). In the final test, every grouped session used more total tokens
   than its solo runs (round 33). A rule that reports total-token savings can get the sign wrong even when it knows
   the baseline exactly.
2. **One run is a noisy copy of its expectation.** Two runs of the same work differ by a median 8.2% in dollars
   (round 11) and 19.5% in total tokens on mixed tasks (round 18). In 29.2% of pairs with nothing changed, the second
   run is at least 15% cheaper. An A/B of one run against one run cannot show a saving smaller than that.
3. **A model cannot predict a task's cost before the run.** On public coding-agent runs, text models were worse than a
   median on repositories they never saw, because the same task costs about 3 times more or less from one run to the
   next (rounds 9 and 10).
4. **The call count is the hidden variable.** A grouped session makes 0.69 to 0.91 times the calls per later task of a
   one-task session (round 14), and the ratio is 1.08 on a different fixture (round 20). Replaying a session's own
   record is accurate when the call count is known (1.6% median error with the same call count, round 14), and the
   call count is the part one session cannot report. Rules fitted on one fixture (rounds 15, 16 and 23) passed there
   and did not carry to long sessions or new packages (rounds 24 to 33).
5. **Bias is package-specific.** In the round-30 confirmation, the saving in calls by package ran from −16.3% to
   +12.2% in einops, −18.8% to −6.3% in jeepney, +7.5% to +31.4% in networkx and +4.8% to +13.6% in referencing
   (`results/confirm-r30.json`, `currencies.calls.rows`). In round 33 the dollars estimate over-claimed the saving in
   6 of 8 sessions, by package.
6. **Real users' work is far more spread out than fixtures.** Calls per task have a median of 2 and a 90th percentile
   of 13 (round 17). A user's earlier median misses a task's total tokens by a median 58%, and a holdout inside one
   user's sessions needs thousands of sessions per user.
7. **Nothing beat the plain median by a margin that survives correction** in rounds 1 to 4, and more history did not
   fix it.

Noise alone does not make the goal impossible (`results/floor-r30.json`). What the data say is that the per-session
number needs either a randomized control for the user's own work or an estimator whose package-level bias is known
in advance, and neither was reached within the budget.

## What Carpool can show today

| Situation | Show | Evidence |
|---|---|---|
| Any session | Measured usage: output, cached input read, uncached input and dollars, each on its own line. If a sum is shown, call it "total tokens (includes cache reads)" | rounds 11, 13, 33 |
| Carpool grouped independent items in one call | "One call per item would have used about X total tokens (range a to b); this run used Z", for the grouped items only | round 7 |
| The project keeps a randomized holdout | An aggregate: "over k sessions, the bill was X% lower (90% range a to b)", read at announced session counts, with the width and the override share shown | rounds 5, 6, 27, 29 |
| One session, a "you saved N%" headline | **Do not.** The honest width is 45 points or more, and no estimator passed on new packages | rounds 1–4, 33 |
| A baseline predicted from the prompt, or a saving from one A/B pair | **Do not** | rounds 9, 10, 18 |
| Total tokens as the headline for grouping | **Do not**; show dollars and uncached input on their own lines | rounds 11, 13, 33 |
| Carpool did not act, fewer than 3 comparable earlier sessions, or the work failed its checks | Measured usage only. No comparison | rounds 1–3 |

## Limits

- **One model family, one tool.** Everything here is Claude Code on Sonnet or Opus models and one set of price
  weights. Other agents, models and cache settings are untested.
- **Fixtures are alike.** Most live rounds use generated or mutated tasks with a similar shape. Rounds 5 and 6 resample
  386 saved runs; their drift, override and hard-task rules are invented. Real work spreads more (round 17).
- **No failed runs.** The saved runs all passed their tests. The estimators have never been tested on a session that
  failed its checks or stopped early, where a savings number would mislead most.
- **List-price equivalents.** Dollars are the usage record priced at list prices. Subscription users do not pay that.
- **Gates are the author's.** They were set before each result. A reader who thinks one is wrong should say which.
- **Some rounds were declared invalid.** Rounds 19 and 25 were stopped by their own checks, and round 32 never scored.
  Round 31 is descriptive only. Round 28 was registered and never run.
- **Rounds 1 and 2 are summarized, not stored.** Their case-level files are about 1.2 MB each and are not here.

## What is in this repository, and how to check it

| What | Where |
|---|---|
| This summary and every round's result | this file and `bench/optimizer_lab/results/` (the files named in the table) |
| The round-7 estimator and its tests | `bench/optimizer_lab/baseline_estimate_r7.py`, `tests/test_baseline_estimate_r7.py` |
| The holdout module and its tests | `carpool/saving_holdout.py`, `tests/test_saving_holdout.py` |
| Prior-art notes (what others have measured) | `bench/optimizer_lab/PRIOR-ART-real-user-savings.md`, `bench/optimizer_lab/PRIOR-ART-agent-call-count.md` |

Check it:

```bash
pip install -e ".[dev]"
python -m pytest -q -o pythonpath=. tests/test_baseline_estimate_r7.py tests/test_saving_holdout.py
PYTHONPATH=. python -m bench.optimizer_lab.baseline_estimate_r7 --out /tmp/r7.json
cmp /tmp/r7.json bench/optimizer_lab/results/baseline-estimate-r7.json
```

The result files are the saved output of each round: they hold every number the table quotes. The scoring scripts of
rounds 8 to 33, their task fixtures and the per-run rows of the live rounds are not stored in this repository, so
those rounds can be read but not re-scored from here. These result files are stored without indentation (their
content is unchanged): `baseline-estimate-r3.json`, `-r4.json`, `-r5.json`, `-r6.json`, `-r8.json`, `-r11.json` to
`-r18.json`, `-r20.json` to `-r23.json`, `cycle2-b-r30.json`, `cycle3-c-r30.json`, `cycle4-d-r30.json` and
`confirm-r33-runs.json`.

## Where help would move this

- **A real randomized holdout.** Users who let a known share of their sessions run without Carpool would give the
  first real with-and-without data. `carpool/saving_holdout.py` is ready for it.
- **A dollars estimator whose bias carries across packages.**
- **A narrower calls range.** It missed the width limit by 1 point.
- **Pointers to related work** on estimating what an agent session would have cost without the tool. The two prior-art
  notes list what was found.

# Prior art: has anyone already found how many calls the work would have taken without the tool?

Read on 2026-12-11 (public papers and pages only; no model call, no spend). Every source row, with its URL, the baseline it uses, the sentence I rely
on and what it says about calls, is in `bench/optimizer_lab/results/prior-art-call-count.json` (13 sources, 25 call-ratio entries). No query contained
the project name or any personal detail.

## The answer

Partly. The quantity is named, and its size has been measured many times, by others. I found no published estimator of it for one session, and none
checked against paired fresh runs of work it was not built on.

What others have shown:

1. **Calls are the cost.** Turn count alone explains 84% of the variance in log trajectory cost across 600 public trajectories, against 4% for mean
   observation size (turncost-2610-15093). Log turns and log cost correlate at r = 0.953 over 2,390 solved runs (smekal-2608-25399). This is the
   diagnosis of rounds 13, 14 and 20 of this study, reached independently.
2. **A task's call count cannot be read off the task or the model before it runs.** The agent exploring the repository and then predicting its own usage
   reaches a Pearson correlation of 0.61 on input tokens, at 13% of the task's tokens (bai-2604-22750). With no measurement the median error is 161%
   (smekal-2608-25399). At Task Start TokenCast is 2.2% worse than that self-prediction on average, and its 90% intervals cover 82.0%
   (tokencast-2609-35760). A task-side signal does exist: one more code-health point goes with 3.5% to 6.1% fewer total tokens (codehealth-2610-21914), small per unit.
   Rounds 9 and 10 of this study found the same for text and history signals.
3. **One fresh run of the same task is the best published single-run predictor.** One probe run brings the median error to 36% and ten probes to 25%
   (smekal-2608-25399). The mean of a task's three other runs errs by 22 to 26% (median) against a single run (bai-2604-22750). Round 18 here found 19.5%
   for one run against the mean of its two siblings (`results/baseline-estimate-r18.json`, primary S1 total median 0.195).
4. **A tool, a session policy or a harness changes the call count, by an amount that is not a constant.** The table below.

## The measured call ratios

Calls with the treatment divided by calls without it, same work. "Session" means a persistent or grouped session against one fresh session per task.
All values are in the JSON; those of this study are read from its stored results.

| kind | setting | ratio |
|---|---|---|
| session | No Reset, SWE-Bench Pro, persistent against independent: Opus 4.6, GPT-5.4, DeepSeek v4 Pro | 0.57, 0.74, 0.49 |
| session | Arsentev, 12 tasks in one session against one per session, claude-sonnet-5 (whole run; later tasks only, round 14) | 0.67 (0.69) |
| session | codeunlimited, 8 tasks, one session against eight, boots included, one run | 0.62 |
| session | m-peker and kenseii public rows, later tasks (round 14) | 0.86, 0.91 |
| session | this study, batch B and batch C (rounds 15, 16) | 0.67, 0.78 |
| session | this study, round 20 (spread20, 24 tasks, 1 to 8 faults) | **1.08** |
| policy | preloaded evidence against search; with history compaction (localization) | 0.64, 0.73 |
| policy | preloaded evidence against native agent; keep last five observations (patching, 32-call cap) | 0.98, 1.03 |
| policy | LLM summary and observation masking against raw agent (Gemini 2.5 Flash) | 1.04, 0.88 |
| policy | step-triggered compression against full context | 1.10 to 1.27 |
| policy | Claude Code, 103 tasks: RTK, RTK-ML, Headroom against baseline | 0.97, 1.05, 0.94 |
| harness | same model and tasks, mini-SWE-agent against OpenHands: four models | 0.30 to 0.65 |

Two things in it matter for this study.

- **The ratio is not a constant, and the sources say so.** It differs by model inside one paper (0.49 to 0.74 in No Reset, where on GAIA2 one model loses 5.9
  points of accuracy on average under persistence and the other two stay near their baselines), by task family inside another (0.64 against 0.98 in the same paper), and by sign:
  summaries lengthen the trajectory of one model and masking that of another (complexity-trap-2508-21433). Context Has a Price shows that a replay with
  the actions held fixed predicts a saving that the online runs do not deliver, because the agent takes more steps (context-has-a-price-2611-22238).
  That is the replay estimator of this study failing for the reason found here.
- **Round 20 is the only session ratio above 1.** The five public datasets give 0.49 to 0.91, and my batches B and C 0.67 and 0.78; the outside ratio
  of 0.72 that E8 and E10 used sits in the middle of the public range and was wrong on round 20 all the same. The sources that report 0.49 to 0.74 run
  their sequences inside one repository (No Reset) or one suite (Arsentev); round 20 spread its tasks over six different standard-library modules. That
  may be why later tasks did not get cheaper there. It is a reading, not a test.

## The nearest method

Smekal (smekal-2608-25399) fixes the level of a held-out task with k probe runs and adds a shape learned on other tasks: the estimate is the probe
mean minus the shape of the probe's setting, plus the shape of the target setting, in logs. Taking the grouped session as the probe, the fresh run as the
target and the call ratio as the shape, that is E8 to E10 of this study with one probe. Its error with one probe is 36%, and its authors state the same
limit: "task-specific prompt sensitivity" is omitted from the shape, and the effect of one change runs from 13% to 115% across five tasks.

What the literature adds to that form: the shape has to be measured for the model and the kind of work, not carried over; and one grouped session is
a probe of the grouped arm only, so the fresh arm's level has to come from somewhere. A random holdout of fresh runs on the user's own work is the one
source I found for it (rounds 5 and 6 of this study); its cost in tasks is derived, not tested, in the round 20 notes.

## What I did not verify

- The quotes are verbatim from the paper text as extracted by alphaXiv; I did not open the PDFs. The vendor experiment (Sunny Code) is run and reported
  by the vendor; codeunlimited is one author-reported run on eight tasks, and its per-task file was not retrievable by the path I tried.
- No Reset releases its code and sequence definitions, not per-run turn counts, so its ratios cannot be re-scored offline here.
- The query strings of the earlier searches were not kept; the JSON lists the three of this note and the six topics of the others.
- A paper's own numbers are rounded as printed (the Gemini means are whole turns).

## The sources

Row ids as in the JSON, where each row also has its URL, the baseline it uses, the quoted sentence and its finding on calls.

| id | what it is |
|---|---|
| bai-2604-22750 | cost spread and self-prediction of agent token use, four models |
| smekal-2608-25399 | probe run plus a learned shape, per-task cost prediction |
| turncost-2610-15093 | turns against observations as the cost driver, 600 trajectories |
| tokencast-2609-35760 | forecasting token use during execution, with intervals |
| codehealth-2610-21914 | code quality as a predictor of turns in code review |
| noreset-2611-41417 | persistent agents on task sequences against independent runs |
| physical-cost-2610-34763 | context policies for localization and patching, call counts per policy |
| context-has-a-price-2611-22238 | replay with fixed actions against online runs |
| beyond-token-savings-2609-32961 | compression triggers and their effect on steps |
| complexity-trap-2508-21433 | summary and masking against a raw agent, turns per instance |
| arsentev-u-curve | calls per run when a session is cleared every n tasks |
| codeunlimited-experiment | one session against one per task, requests counted, eight tasks |
| sunnycode-handoff | continue, compact or start fresh, 120 runs, vendor-run |

## What is not in any of them

1. An estimate of how many calls one session's work would have taken without the tool, checked against paired fresh runs of work it was not built on.
2. A rule for the grouped-to-fresh call ratio. The measured values depend on model, task family, harness and task position.
3. Paired persistent-against-fresh call counts that can be downloaded and re-scored.

Item 3 is the one a free offline round would need.

# Prior art: has anyone already estimated what a real user's session would have cost without the tool?

Read on 2026-12-11 (public pages and public repositories only; no model call, no spend). Every source row, with its URL, the baseline it uses and the
sentence I rely on, is in `bench/optimizer_lab/results/prior-art-r17.json` (21 sources, 24 search queries). No query contained the project name or any
personal detail.

## The answer

No. I found no repository, product or paper that estimates one session's no-tool total for arbitrary user work and checks that estimate against paired
runs. What exists falls in five families, and each one matches something this study already tried.

| family | what the "saved" figure is | sources (ids in the JSON) | what the study already has on it |
|---|---|---|---|
| Content ratio | raw size of one item against its size after the tool (bytes divided by 4); no session, no bill | rtk, token-saver, context-mode-engine | Not a session estimate. rtk's own page says the percentage is "not a share of your bill". JetBrains measured the gap: rtk logged 96.2 million tokens saved while the paired bill rose by a median 7.6 percent per task (jetbrains-rtk) |
| Re-price or replay | the recorded session priced again (other model, cache mix, price) or replayed offline, with the agent's calls held fixed | headroom-pricing, context-mode-gateway, litellm-auto-router, truefoundry, token-defrag, token-economy, turncost | Rounds 7, 8 and 12. It holds when the tool leaves the number of calls alone. Carpool changes it: later tasks of a grouped session made 0.67 to 0.78 of a fresh task's calls, depending on the batch (rounds 13, 15 and 16), and the public-data replay was not supported per task (round 12). LiteLLM and TrueFoundry say the same about their own method: "a model, not an A/B test" and "the baseline model might have used a different number of tokens" |
| Random holdout | part of live traffic is left without the tool and used as the control; "measured", with a 95 percent band | headroom-output | Rounds 5 and 6: the randomized-holdout aggregate passed. It gives an aggregate for arbitrary real work, not a per-session number. Headroom also offers an "estimated" mode (a baseline learned per stratum from earlier traffic); I found no comparison of that mode with its own holdout. Rounds 1 to 4 tried history-based per-session baselines and they failed |
| Paired benchmark | the same fixed tasks with and without the tool; measured, aggregate | jetbrains-rtk, arxiv-2607-12161, caveman, trust-me-bro, tokentrial, sessionbench, context-mode-gateway | Rounds 3, 13, 15, 16 (this study's fixture). All of these use fixed tasks, not user work. Their noise matches ours: identical attempts of one task differ by a median 22 percent in cost (JetBrains), an A/A arm showed about 5 percent on 10 tasks times 2 repeats (trust-me-bro), per-run cost swings 40 to 60 percent (SessionBench). Our fresh-task floor is 8.5 percent median, 26.9 percent p90 for total tokens |
| Labels | measured, estimated and unknown kept apart | caveman, headroom-output, context-mode-gateway | Caveman's session command prints savings as unknown "because that transcript has no measured comparison without Caveman". Context-mode prints a dollar figure only when its reconstructed prompt count is within 5 percent of the provider's. Both are the same stance as this study's gates |

One more neighbour: METR reads a compressed transcript with a model and asks it to guess the time without AI (metr-transcripts). It is validated on 34
human labels, lands within 2 to 3 times of them, and its author calls the result a soft upper bound. It measures time, needs a model call per session, and
rounds 9 and 10 found learned or text-based predictors of this kind not supported here.

## What is not in any of them

1. A per-session estimate of the no-tool total for arbitrary work, checked against paired runs.
2. A comparison of a learned-baseline estimate with the holdout it stands in for.
3. A with-and-without pair for a tool that changes the number of model calls, on user work.

Item 3 is the reason the re-pricing family cannot be borrowed as it is. Item 1 is what this study's E9 does on one fixture of 24 similar tasks.

## Public data that exists and that this study had not used

| data | what it has | what it can test offline | what it cannot |
|---|---|---|---|
| TraceLab (tracelab) | 8,058 real Claude Code and Codex sessions, 52 users, 665,453 model calls, per-call uncached, cached and output tokens, tool calls | how many calls a task makes in real work and how much that varies within a user, which is the quantity E9 treated as a constant (4.625 calls on the fixture) | no with-and-without arms, so no saving can be scored |
| trust-me-bro, tokentrial | paired arms with and without a saver tool on diverse tasks, per-run usage, repeats, A/A or no-op arms; Apache-2.0 and MIT | the noise floor on diverse tasks; how turns and cache reads move with a tool | the tools shorten tool output; they do not group tasks, so Carpool's call ratio is not in them |
| HarnessTax (harnesstax) | 11,887 runs, four harnesses, eight models, replicates, recorded cost | the run-to-run spread of cost and calls for one task on real benchmarks | no tool arms |

I have not downloaded any of them yet.

## What this changes for the study

The question "is it already solved" has a clear answer, so the study keeps its own estimator and its own gates. The check adds one thing to test, with no
spend: E9 passed because every later task of a session made the same number of calls, and that is a property of the fixture. TraceLab can show how far
real sessions are from that. If calls per task vary a lot inside a user's history, a constant call level will not hold on real work, and the missing piece
is a way to predict a task's no-tool call count. The gate for that test must be written into the plan before any of the data is scored.

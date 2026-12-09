# WildChat: a replay of public chat traffic through carpool's production tools

**This is a replay of public traffic, not production.** The conversations are WildChat-1M (allenai, ODC-BY 1.0,
Zhao et al. 2024): real ChatGPT conversations collected with consent and published with personal data masked.
They were sent to a gpt-3.5/gpt-4 chatbot, not to an application with a system prompt, a stable workload or
feedback. The text is user-written, so **none of it is committed**: `bench/suite/data/wildchat/manifest.json`
holds the sampling rules, counts and SHA-256 hashes of the exact files, and `bench/suite/real_wildchat.py`
rebuilds them from the Hugging Face datasets server. Filters: English, no turn flagged toxic or redacted, at most
8,000 characters, ending in an assistant turn; country, state, IP hash and headers are never copied. 6,000 rows
were read, 2,821 conversations kept. Every file in this directory was checked to hold no conversation text.

## 1. Audit (`audit.json`, offline, $0)

`carpool audit` on a usage log built from all 2,821 kept conversations (4,103 assistant turns; tokens are
chars/4 estimates; cost unknown because carpool ships no prices for those models, so no USD figure exists):

| workflow | calls | input tok | output tok | exact duplicate calls | shared prefix |
|---|---|---|---|---|---|
| wildchat-single-turn | 2,200 | 833,106 | 1,047,422 | 241 (143 distinct prompts repeated) | 174 tokens in 29% of calls |
| wildchat-multi-turn | 1,903 | 732,711 | 478,836 | 24 (17 distinct) | 53 tokens in 1% |

It ranked three candidates, all with unknown USD: exact duplicates in single-turn (~189k tokens, medium
confidence), duplicates in multi-turn (~3k tokens), and model routing for multi-turn (low confidence: 6 models
in the log, median output 173 tokens). It did **not** flag prefix caching or fan-out grouping: the shared prefix
(174 tokens) is below its 256-token threshold, and there is no system prompt. Duplicates are repeats of identical
prompts, which in a public sample may be different people sending the same template; whether a cached answer
would have been acceptable is untested.

## 2. Conversation replay (`convo-replay.json`)

40 multi-turn conversations (cut at a user turn, prior assistant turns kept from the dataset), all held out
(`--holdout 1.0`), answered by Sonnet 5.5 (baseline), judged by Sonnet 5.5 in both orders, noise floor from a
baseline rerun. Plans `model:cheap` (Haiku 5.5), `history:2`, `cache`.

| plan | cost of answers | saving | as good as baseline [95%] | win / tie / loss |
|---|---|---|---|---|
| baseline | $0.489 | — | — | — |
| baseline (rerun, the noise floor) | $0.477 | +2.4% | 88% [74%, 95%] | 10 / 25 / 5 |
| model:cheap (Haiku 5.5) | $0.026 | +94.7% | **20% [10%, 35%]** | 1 / 7 / 32 |
| history:2 | $0.481 | +1.6% | 72% [57%, 84%] | 13 / 16 / 11 |
| cache (cold) | $0.476 | +2.6% | 75% [60%, 86%] | 6 / 24 / 10 |
| cache (warm) | $0.474 | +3.0% | 82% [68%, 91%] | 14 / 19 / 7 |

**Decision: keep the baseline.** Needed 82% (noise floor 88% minus 5 points). Haiku 5.5 lost to Sonnet 5.5 in
32 of 40 conversations: on real chat traffic routing the answer to the cheap model was a clear loss, unlike the
structured tasks. `history:2` and `cache` saved under 5% (`cache` does nothing here: no system prompt, and a
repeated prefix this short is under the provider's caching minimum), and `history:2` was below the bar.

Caveats, stated plainly. (a) The judge is Sonnet 5.5 judging Sonnet 5.5's answers against Haiku's; we did not
measure self-preference. (b) The calibration file (`results/convo-live/judge-calibration-sonnet-5-5.json`)
was made with the Claude Code harness (`claude-lean:`), not the raw API judge used here; the tool accepted it,
and it reports 84% agreement with MT-Bench humans on the planner's question, but WildChat is a different
domain from MT-Bench. (c) 40 conversations, one run. (d) **Spend:** the answers cost $2.42 (sum of the rows).
The report's `judge_cost_usd` is 0.0 only because the raw API backend does not report cost for judge calls; the
judge's 400 calls (~3.1k input and ~100 output tokens each, from the answer token counts) cost about $2.9 by our
estimate, not a measured figure.

## 3. Triage workload: replay, rollout, drift check

A record workload from 220 first user prompts (`wildchat-triage`): return `category` (10 values, `one_of`) and a
verbatim `quote` (`grounded`). There are no gold labels, so **quality is the check pass rate, not accuracy**.

Replay (`triage-replay.json`, 136 held out, $0.72):

| plan | passed checks | unresolved | requests | retry requests | cost | cost per passed vs direct |
|---|---|---|---|---|---|---|
| direct | 134/136 | 2 | 143 | 7 | $0.302 | — |
| grouped (10) | 136/136 | 0 | 37 | 23 | $0.209 | −31.7% |
| grouped+dedup | 136/136 | 0 | 35 | 21 | $0.195 | −36.3% |
| routed (Haiku first) | 136/136 | 0 | 14 | 0 | $0.017 | −94.6% |

The planner recommended `routed`. Because there are no labels, "passed" means the reply parsed, matched the
schema and the quote appeared in the prompt; it does not show that Haiku's categories agree with Sonnet's.
Treat this as a demonstration of the machinery, not as evidence that routing is safe for triage.

Validation and retries fired here, more than on any other real dataset: 7 retry requests and 2 unresolved
records in `direct`, 23 retry requests in `grouped`, all recovered. A per-record rerun of direct
(`triage-diagnostic-direct-sonnet.json`, redacted, $0.29, a second run: 7 records retried, 6 recovered, 1
unresolved) says what was rejected: 9 rejections, all "unparseable reply", none a `grounded` failure. Of 144
raw replies, 130 were clean JSON arrays, 5 fenced code blocks, 8 started like JSON but did not parse (median 133
output tokens against 55), 1 was prose. We did not read the malformed replies, so we cannot name the cause; it is
consistent with the model copying quotes that contain characters JSON must escape, but that is not shown.

Rollout (`policies.json`, `realized.jsonl`, `rollout-report.json`): policy `routed` at 50% (chosen from the
replay), all 220 prompts, control arm `direct`.

| arm | records | resolved | unresolved | check pass | requests | retry requests | tokens in / out |
|---|---|---|---|---|---|---|---|
| control (direct) | 111 | 110 | 1 | 99.1% | 116 | 5 | 63,584 / 9,953 |
| policy (routed) | 109 | 109 | 0 | 100% | 11 | 0 | 21,615 / 21,108 |

The report's cost per resolved record is `$0.000000 (some costs unreported)`: the raw API backend reports no cost
and `carpool rollout` takes no price table, so realized cost is **not** available from carpool. From the tokens
and the price table, the control arm cost $0.227; the policy arm is at most $0.254 (all tokens at Sonnet prices)
and about $0.013 if all were Haiku, so the rollout cost roughly $0.24–0.48 in all.

`carpool drift check` returned **OK** (exit 0): policy 0% unresolved against control 0.9%, with no earlier
window. That result is weak: the whole log is one run on one day, so the 28-day baseline is empty and the check
only compared the two arms, and quality is a check pass rate. It shows the commands run on realistic inputs; it
does not show drift detection working.

## Other observations

- carpool's JSONL readers use `str.splitlines()`, which also splits on U+2028/U+2029, characters that WildChat
  text contains. A log written with raw such characters lost 2 of 4,105 lines in `carpool audit` (and the same
  pattern is in the workload, conversation and drift readers). The WildChat files are written with ASCII-escaped
  JSON to avoid it; we did not change the readers.

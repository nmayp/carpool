# Benchmark everyday developer traffic

This benchmark compares native Anthropic SDK calls made directly and through Carpool's `--cache-system` mode.
It uses recorded requests from ordinary work, with their original model, settings, tools, messages, existing
cache policy and request spacing. Pick a time window or workflow before examining its cache rates. Capture the
whole window so quick questions, one-off prompts, tool calls and repeated prefixes all count toward total cost.

## Capture a work session

Run these commands from the repository root in an environment with the optional Anthropic SDK installed.

```bash
python -m pip install -e '.[anthropic]'
traffic_dir=$(mktemp -d)
python -I bench/suite/dev_traffic.py capture "$traffic_dir/requests.jsonl" --port 4020
```

Point your existing Anthropic SDK app at `http://127.0.0.1:4020` using `ANTHROPIC_BASE_URL`. Keep this
setting scoped to the app you want to measure. The capture forwards requests to Anthropic with the client's
credentials and cache policy, so the app's normal provider charges apply. Stop the capture with Ctrl-C at
the end of the session.

The trace is a new permission-restricted local file. It retains request bodies, which can include private
source code, tool results and identifiers. Keep it outside the repository. The capture excludes credential
headers and retains the Anthropic version and beta headers. Review the data before any replay. A team can
also supply an existing authorized export, with one JSON object per Messages request in the same format:

```json
{"offset_ms":0,"body":{"model":"claude-sonnet-5-5","max_tokens":256,"messages":[{"role":"user","content":"..."}]},"headers":{"anthropic-version":"2023-06-01"}}
```

`offset_ms` records original request start times relative to the session. A `query` object can carry the
Anthropic `beta` flag. Keep the original request bodies and spacing when preparing the trace.

## Inspect and estimate

```bash
python -I bench/suite/dev_traffic.py replay "$traffic_dir/requests.jsonl"
python -I bench/suite/dev_traffic.py replay "$traffic_dir/requests.jsonl" \
  --prices bench/suite/prices.anthropic.json --estimate
```

The first command runs locally and shows the traffic mix, planned calls, cache-policy groups and number of
quality checks. `--estimate` sends the reviewed inputs to Anthropic's free token-count endpoint under
`ANTHROPIC_API_KEY`. It uses the supplied model prices, possible cache-write rates and each request's original
output limit. Supply current prices for the test account. The estimate includes a token margin and is based on
list rates. It also shows how much traffic has fewer total input tokens than the model's cache minimum. A
request above that minimum can still have a cacheable prefix that is too short.

## Compare cost and quality

Use a test workspace without concurrent traffic on the same prefixes. After reviewing the estimate, authorize
both arms with `--yes --max-usd` and the amount you approve. A trace of N requests schedules N direct and N
Carpool calls. The benchmark checks its estimate against the approved amount before any generation. It waits
for the cache TTL before each arm, then uses the captured interarrival times. The schedule can therefore take
twice the capture's duration plus both cooldowns. Start-delay metrics show if worker availability changes the
replayed timing.

For requests with known answers, add an `expect` object to those trace rows after capture. It supports `text`
for an exact expected text answer, `json` for an expected JSON value, and `tool_calls` for an ordered list of
expected `{"name": "...", "input": {}}` calls. Tool identifiers are generated per request and excluded from
the comparison. Use `--review "$traffic_dir/review.jsonl"` on the paid run to save paired responses for local
assessment on open-ended work. Check coding outputs against the same task tests or review criteria in each arm.

The report includes both arms' total estimated cost from provider usage, observed cache hits, misses and writes,
request errors, latency, and paired quality regressions. It also breaks cost down by workload type, cache policy
and input length. A quality result covers only requests with checks or separate review. An incomplete arm has
unknown total cost.

Replay measures individual requests with their recorded conversation histories and recorded tool results. The
benchmark never invokes client tools. Provider-executed tools, remote MCP, server containers, and fast mode
require a separate benchmark that accounts for their side effects and pricing.

## Compare completed developer workflows

`dev_workflows.py` runs two independent sessions per task. The baseline uses Anthropic directly and the
candidate uses the native Messages endpoint through the proxy with `tool-context:0.65`. The model can ask
to read files in either order, see the results and continue until it answers. Both arms require any listed
reads before accepting a final answer. The benchmark reads only the listed Python files at pinned Git commits
and checks both answers against the same criteria. Both arms explicitly disable
Anthropic thinking because signed thinking blocks depend on the exact conversation. The supplied tasks cover
diagnosis, code inspection, change review and quick help across Carpool and Click. They exercise read-only
work. Applying code changes or running a developer's test suite requires a separate evaluation.
`data/dev-workflows-holdout.json` exercises the same categories on Flask and Requests.

Clone [Click](https://github.com/pallets/click) with the pinned commit in `data/dev-workflows.json` available
locally. Run from the Carpool checkout. Without `--yes`, the script verifies the local files and shows what
it would run, with no key or network required.

```bash
python -I bench/suite/dev_workflows.py bench/suite/data/dev-workflows.json \
  --repo carpool=. --repo click=../click
```

For a live comparison, use `ANTHROPIC_API_KEY` from the test workspace and current model rates. Add
`--yes --max-usd "$approved_budget" --prices bench/suite/prices.anthropic.json --out "$report"`.
Set `--model` to select the same model for both arms. The runner checks estimated cost before each generation
and reports observed usage across all calls. A run interrupted by its spending limit cannot qualify a policy.
Keep the optional `--review` file of answers and provider errors outside the repository.

Cost per completed task divides total cost, including failed attempts, by the number of tasks that pass
the answer checks. To qualify, a run needs at least 12 paired tasks, at least six optimized tasks with passing
baselines, and coverage across two repositories and three workflow categories. Checked optimization cases
must span both repositories and at least two categories. Both arms must complete at least 90% of all tasks,
every task passed by the baseline must also pass with the policy, and the lower bound of the paired 95%
bootstrap interval must show savings of at least 5%. The report also shows uncertainty in the observed
regression rate. A qualifying report supports a rollout for the tested workflow and model. Measure different
clients, task mixes and tool use separately.

In the first 30-task comparison on Carpool, Click, Flask and Requests, Haiku 5.5 completed 29 tasks in each arm
with no observed paired regressions. Cost per completed task was 14.3% lower at the supplied list prices.
A Flask task incurred an extra model call and raised the uncertainty in aggregate savings. The lower bound
was −15.1%, so the report leaves the policy inactive. The run interleaved the two manifests and omitted two
whole-file controls (`range-change-review` and `flask-hook-review`) to fit the budget.
[Paired results](../../results/dev-workflows/haiku-thinking-disabled.json)

A rerun with range reads on the same tasks completed 29 baseline tasks and all 30 candidate tasks. There
were no observed paired regressions. Haiku 5.5 cost 29.4% less per completed task, with a 95% lower savings
bound of 15.2%. The result qualifies `tool-context:0.65` for the tested read-only workflow and request
settings. [Range-read results](../../results/dev-workflows/haiku-file-ranges.json)

### Run repairs and local verification

Set `--plan cache-conversation` to compare a growing native tool conversation using adaptive thinking.
The repair suites start with one planted literal regression in a temporary copy of a pinned public package.
The model reads numbered source, changes a literal, and runs an offline behavioral check. Those checks
cover the requested behavior and adjacent cases. The benchmark restricts edits to literal substitutions and
runs the listed checks with a credential-free environment. The verification suite runs behavioral checks on
the original public source. Both arms use the same tools and completion criteria.

Alongside repairs and verification, the suites include standalone inspection, diagnosis and quick-help
requests and cases where the client supplies its own cache policy. The proxy uses that policy as sent.
Use local checkouts of Click, Requests and HTTPX with the pinned commits available. The following command
previews the full 32-task comparison. Add the live flags described above only for an approved budget.
Install the SDK and the dependencies of the local test packages in the benchmark environment. Installing
Requests supplies dependencies such as urllib3, while the tests load Requests itself from its pinned checkout.

```bash
python -m pip install -e '.[dev,anthropic]' requests
```

```bash
python -I bench/suite/dev_workflows.py \
  bench/suite/data/dev-repairs.json bench/suite/data/dev-repairs-holdout.json \
  bench/suite/data/dev-verification.json \
  --repo carpool=. --repo click=../click --repo requests=../requests --repo httpx=../httpx \
  --model claude-sonnet-5-5 --plan cache-conversation
```

Read, Edit and Test are local benchmark tools. Each provider response may call them in sequence or in
parallel. The benchmark counts all model calls, failed checks and tool follow-ups in the total cost. The
report also counts requests that replay signed thinking. These tasks measure targeted maintenance with
local checks and a cold cache at the start of each session.

| Model | Baseline completed | Carpool completed | Saving per completed task | 95% lower savings bound |
| --- | ---: | ---: | ---: | ---: |
| Sonnet 5.5 | 32/32 | 32/32 | 36.1% | 17.6% |
| Haiku 5.5 | 31/32 | 31/32 | 23.3% | 9.2% |

Both arms repaired all 15 planted regressions on each model. Both Haiku arms reached the output limit on
the same verification task. Candidate requests successfully replayed signed thinking 16 times on Sonnet
and 30 times on Haiku. All four cases with a client cache policy passed through unchanged. Both reports
qualify the standalone cache policy for their tested workflow and model. The same-model comparisons
include cache writes, unchanged requests, and failed attempts at the supplied list prices.
[Sonnet results](../../results/dev-workflows/sonnet-conversation-cache.json) · [Haiku results](../../results/dev-workflows/haiku-conversation-cache.json)

### Check clients that already cache

Add `--client-cache automatic` to start both arms with Anthropic's top-level cache marker. Use
`--client-cache breakpoints` to set a system breakpoint and move the most recent user breakpoint after each
tool round. The latter mirrors the moving breakpoint pattern observed in a Claude Code capture. The runner
records actual proxy rewrites and forwarded calls, plus cache hits, writes, output tokens and completion.

Across 78 paired SDK tasks, the proxy rewrote zero of the 220 forwarded requests. Haiku completed 30/32
direct and 31/32 through Carpool with automatic caching. Both arms completed all 32 with explicit
breakpoints. Sonnet completed all 14 in both breakpoint arms. Raw cost varied in both directions as
independent model runs took different tool paths and produced different amounts of output. There was no
request change to explain a saving.

Two live Claude Code reviews on pinned public source also passed their answer checks. Each session read
three files and issued four cache-marked requests. Carpool preserved all eight requests. Anthropic reported
51,569 cache-read input tokens across the two sessions. A local replay of an earlier capture verified exact
request bytes, beta headers and query strings for both proxy policies.

A separate probe kept native caching on for two long, read-heavy Haiku conversations. The three settings
each answered 9 of 10 questions. Anthropic confirmed that it cleared older content in both experimental
arms. Keeping only the latest thinking turn increased total cost by 53.9%. Clearing older repeated read
results increased it by 7.0%. Both changes reduced cache reuse and increased cache writes in the probe.
The probe used a three-tool-use trigger and kept the two latest uses for clearing reads. These results
support preserving existing client cache and context-management settings.
[Already-cached checks](../../results/dev-workflows/existing-cache.json)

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

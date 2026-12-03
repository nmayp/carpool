# LLM proxy (`carpool serve`)

Point your OpenAI-compatible Chat Completions client at `carpool serve` to measure usage on your existing
calls. By default it forwards each request body as sent, including the model, messages, tools and settings.
It relays upstream responses and errors, and forwards server-sent events as they arrive, including tool call
deltas and usage events.

```bash
carpool serve --upstream https://api.openai.com/v1 --port 4020 --log serve.jsonl
export OPENAI_BASE_URL=http://localhost:4020/v1      # your OpenAI client now goes through carpool
```

`--upstream` is any OpenAI-compatible base URL: a provider, a LiteLLM proxy, vLLM, Ollama's OpenAI endpoint.
The caller's `Authorization` header is forwarded. `--backend <carpool spec>` uses any carpool backend
instead (for example `claude-lean:claude-sonnet-5-5`).

## Cache repeated Anthropic system prompts

For native Anthropic SDKs and clients, point their base URL at carpool and enable provider prompt caching.

```bash
carpool serve --api anthropic --upstream https://api.anthropic.com/v1 --cache-system --log serve.jsonl
export ANTHROPIC_BASE_URL=http://127.0.0.1:4020
```

carpool adds an ephemeral cache marker at the end of the system prompt. The model, tool definitions,
system text, conversation history and generation settings stay the same. Anthropic generates a fresh
response for each request and can charge a lower input price when it reads the same cached prefix.
Applications that set their own cache policy keep it. The client's `x-api-key` or `Authorization` and
Anthropic API headers are forwarded. Use `--upstream-key-env` to name an environment variable that
provides a key to clients without provider credentials.

This helps when calls share a sufficiently long system prompt and tool definitions within the provider's
five-minute cache window. A cache write costs more than uncached input, so unique prefixes may cost more.
Compare traffic with and without `--cache-system` using `upstream_cached_input_tokens` and
`upstream_cache_write_tokens` in `/carpool/stats`. Apply your provider prices to the reported tokens to
compare cost. `CARPOOL_KILL_SWITCH=1` bypasses carpool's cache marker.
[Anthropic prompt caching documentation](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)

## Opt in to grouping

Set `--max-batch` above 1 to group compatible per-item requests. carpool holds them briefly, sends one
request with stable IDs, checks each answer, and returns an ordinary `chat.completion` to each caller. An
item whose grouped answer fails is retried using the caller's original request payload.

```bash
carpool serve --upstream https://api.openai.com/v1 --port 4020 --max-batch 16 --max-wait-ms 200
```

### Behind LiteLLM

Point a LiteLLM model at the same endpoint to send its clients' traffic through carpool:

```yaml
model_list:
  - model_name: extract-model
    litellm_params: {model: openai/<upstream model>, api_base: http://127.0.0.1:4020/v1, api_key: <key>}
```

Full config: `integrations/litellm/config.serve.yaml`. Offline check (client → LiteLLM proxy → carpool
serve → mock gateway): `bash integrations/litellm/serve_smoke.sh bench/suite/data/tickets/workload.json`.

## What is grouped, and what is not

A request joins a group only if all of these are true:

- it has one user message, optionally after system or developer messages, and all of it is text;
- it has no tools, functions, logprobs, audio or `n > 1`;
- its `response_format` is text, or `json_schema` with an object schema;
- it shares with the rest of the group the model, the system prompt, the `response_format`, the sampling
  parameters (temperature, top_p, seed, stop and the like) and the caller's credentials.

Requests from different callers are never placed in the same prompt. With `--upstream`, streaming, tools
and multi-turn requests pass straight through even when grouping is enabled. Prompt-only `--backend`
adapters return a complete answer before emitting SSE.

A group goes out when it reaches `--max-batch` requests or its first request has waited `--max-wait-ms`. A
request that is still alone after the wait is passed through unchanged. Set `CARPOOL_KILL_SWITCH=1` to pass
everything through.

## Answers and accounting

- **Checks.** Each answer must come back under its own ID, exactly once. With a JSON-schema
  `response_format`, it must also match the schema. Anything that fails is retried as the caller's original
  request.
- **Per-item usage.** Each caller gets a usage share of the grouped call: input by its text length, output by
  its answer length, cost in proportion. The response's `carpool` field marks it `grouped` and gives
  `group_size`.
- **Monitoring.** `GET /carpool/stats` counts requests, groups, fallbacks and upstream calls. The proxy
  records reported input, output and cache tokens and reported cost. Use `upstream_usage_calls` and
  `upstream_costed_calls` to see which share of calls the totals cover. For streaming, set
  `stream_options.include_usage` in the client if supported by your upstream. Usage metering reads
  uncompressed JSON responses and SSE events up to 1 MiB each. `--log` writes JSONL for `carpool audit`
  without storing prompts, responses or credentials. Set `x-carpool-workflow` to label a workflow.

## Measured

Live through Claude Code, Claude Sonnet 5.5: 30 concurrent invoice requests, each a plain chat request with
a JSON-schema `response_format`, scored against known answers
([`results/suite-live/serve-invoices/report.json`](../results/suite-live/serve-invoices/report.json)):

| | upstream calls | correct | cost | wall time |
|---|---|---|---|---|
| passthrough (max_batch 1) | 30 | 30/30 | $0.346 | 14.7 s |
| grouped (max_batch 10, wait ≤ 1.5 s) | 3 | 30/30 | $0.066 | 7.2 s |

That is −80.9% cost with no quality change on easy synthetic records. Grouping changes the context each
request is answered in, so measure on your own traffic (`carpool replay`) before relying on it.

## Limits

- **API coverage.** OpenAI-compatible mode handles Chat Completions. Anthropic mode handles Messages and
  Messages token counting. Both modes use a `Content-Length` request body.
- **Added latency.** Each request can wait up to `--max-wait-ms`. The wait only pays off under concurrency;
  a request that ends up alone gains nothing.
- **Multi-turn conversations and tool calls are never grouped.**
- **Not built for production scale.** It is one process with in-memory buckets. Run several behind a load
  balancer only if one caller's traffic always reaches the same instance.

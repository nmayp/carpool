# Grouping without code changes (`carpool serve`)

`carpool serve` is an OpenAI-compatible endpoint that sits between your application and the model. Your
code keeps sending one chat request per item. carpool holds compatible requests briefly, sends them as one
grouped request with stable IDs, checks every answer, and returns an ordinary `chat.completion` to each
caller. An item whose grouped answer fails is sent upstream again exactly as your code wrote it.

```bash
carpool serve --upstream https://api.openai.com/v1 --port 4020 --max-batch 16 --max-wait-ms 200 --log serve.jsonl
export OPENAI_BASE_URL=http://localhost:4020/v1      # your OpenAI client now goes through carpool
```

`--upstream` is any OpenAI-compatible base URL: a provider, a LiteLLM proxy, vLLM, Ollama's OpenAI endpoint.
The caller's `Authorization` header is forwarded. `--backend <carpool spec>` uses any carpool backend
instead (for example `claude-lean:claude-sonnet-5-5`).

## Behind LiteLLM

Point a LiteLLM model at carpool serve, and every client of that LiteLLM model is grouped:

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

Requests from different callers are never placed in the same prompt. Everything else passes straight
through. Streaming requests are answered in full upstream and returned as a single SSE chunk.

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
- **Monitoring.** `GET /carpool/stats` counts requests, groups, grouped items, fallbacks, passthroughs,
  upstream calls, tokens and cost. `--log` writes one usage line per upstream call, with `carpool_kind` and
  `carpool_items` (set the `x-carpool-workflow` header to name the workflow), and `carpool audit` reads it.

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

- **Added latency.** Each request can wait up to `--max-wait-ms`. The wait only pays off under concurrency;
  a request that ends up alone gains nothing.
- **Multi-turn conversations and tool calls are never grouped.**
- **Not built for production scale.** It is one process with in-memory buckets. Run several behind a load
  balancer only if one caller's traffic always reaches the same instance.

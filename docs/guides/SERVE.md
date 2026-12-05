# LLM proxy (`carpool serve`)

Point your OpenAI-compatible Chat Completions or Responses client at `carpool serve` to measure usage on your existing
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

## Deploy an optimization policy

`--policies FILE` lets the same proxy apply a conversation plan or a checked extraction plan to a named
workflow. It works with OpenAI Chat Completions and Responses, native Anthropic Messages, and the text
backend adapter. By default the proxy forwards the original request when a configured plan lacks qualifying
evidence. Set `trial: true` in a dedicated config to evaluate plans on your own workflows. Use `rollout_pct`
to choose how much trial traffic can receive the plan.

```bash
carpool serve --api anthropic --upstream https://api.anthropic.com/v1 --policies proxy-policies.json
```

Set `x-carpool-workflow` in your client's default headers, or set `default_workflow` in the proxy file for
clients configured solely through a base URL. Each policy matches the caller's `model`. The optional
`x-carpool-item-id` header makes the rollout split stable for a workload item. By default the split is based
on the request body. `enabled: false` disables one policy, and `CARPOOL_KILL_SWITCH=1` disables all policies.
The server reads the policy file at startup.

```json
{
  "trial": true,
  "default_workflow": "dev-review",
  "policies": {
    "dev-review": {
      "kind": "conversation",
      "model": "claude-sonnet-5-5",
      "plan": "tool-context:0.65",
      "rollout_pct": 10
    },
    "invoice-extract": {
      "kind": "records",
      "model": "claude-sonnet-5-5",
      "workload": "invoices/workload.json",
      "plan": "grouped:k=8,retries=1+dedup+cache+compiled",
      "compiled": "invoices/solve.py",
      "rollout_pct": 10
    }
  }
}
```

| Request | Applicable plans |
|---|---|
| Native chat, tool calls and streams | `model:<alias>` and `effort:<level>` use the provider's own fields. `cache` adds an Anthropic system cache marker when the caller has no cache policy. On OpenAI-compatible endpoints set `cache_key` in the policy to use the provider's `prompt_cache_key`. |
| Conversation history | `history:<k>` keeps the current exchange and the previous k exchanges. For supported tool protocols, an exchange includes tool calls and their results. Server-held conversation state passes through. |
| System text and RAG | `trim-system:<n>` or `trim-system:file=<path>` applies to readable system text. `compress-context:<ratio>` applies to the passage between the configured `context_tags` in the final user turn. |
| Native file-read results | `tool-context:<ratio>` applies to numbered, complete Python reads in the current tool-return request. It keeps matching source lines, their line numbers, nearby context and declarations. The original tool-call IDs, cache markers and streaming settings are preserved. |
| Growing Anthropic tool conversations | `cache-conversation` lets Anthropic move its ephemeral cache breakpoint as the tool history grows. The client keeps its messages, tools, signed thinking, and generation settings. |
| Independent records | `grouped`, `dedup`, `cache`, `compiled`, `compress`, `routed`, `routed:threshold`, `routed:agree`, `shots` and named `backend` levers run through the same checked extraction planner as replay. This entry point accepts non-streaming requests matching the workload's instructions and JSON schema. The one-field `answer` contract also supports plain text. Responses must specify `store: false` for local or grouped answers. |
| Asynchronous provider Batch API | `carpool extract --plan ...+batch` or `carpool rollout run` with a `+batch` policy uses `--batch-backend`. Batch jobs can outlive a synchronous HTTP request. |

Map aliases in `models`, such as `{"cheap": "claude-haiku-5-5"}`. With `--backend`, mapping values are
Carpool backend specs and effort changes depend on that backend's support. Paths for workloads and compiled
code are relative to the policy file. Use trusted compiled code and use a tuning-only records file for
`shots`. Set `compressor` to `extractive` or `llmlingua` and `compress_ratio` as measured. For calibrated record
plans supply `threshold` for `routed:threshold` or `calibrated_k` for `grouped:k=auto`. `queue_size` controls
how many matching requests can share the same record run, including deduplication for `direct+dedup`.

A failed record check falls back to the original request. Successful synthesized record answers carry
`x-carpool-route`; their usage is allocated across the model-backed answers. `GET /carpool/stats` and the usage
log count the actual model calls. An unmatched request, a request in the control arm, or a request whose shape
cannot support its plan follows the regular passthrough. Conversation edits can affect quality and need a
comparison on the intended workflow, including actual tool results for agent traffic.

Policies define their own grouping and caching. The standalone flags below are for use without a policy file.

### Reduce file-read context

For focused code inspection, set a conversation policy to `"plan": "tool-context:0.65"`. The ratio sets the
maximum fraction of each file result's original characters after excerpting. The policy matches the native
tool-result ID with a preceding `Read(file_path=...)` or `read_file(path=...)` call. Excerpts keep exact
numbered source lines and mark omitted ranges. Short files, partial reads, ambiguous queries, unsupported
formats, edits, and requests asking for the entire file retain their original content. A repeat read of the
same file in one exchange returns the complete tool result. If the Anthropic tool declares `offset` and
`limit`, an excerpt prompts the model to request only the missing range. A partial read passes through.

For native Anthropic Messages, the client must send `"thinking": {"type": "disabled"}` to use this policy.
Thinking blocks can be signed against the exact conversation sent to Anthropic. The policy forwards sessions
that use thinking or rely on the provider default with the complete original tool result.

The policy applies to the current tool-return request. Later requests carry the history supplied by the
client, which can include the full file and change cache reuse. Use representative code-inspection tasks
to compare costs and correctness before increasing the rollout percentage.

In a config that omits `trial`, set `evidence` in the workflow to the path to its paired report, relative to
the policy file. The proxy checks the report at startup. Automatic qualification currently applies to a
standalone file-read policy on native Anthropic Messages with `output_config.effort` set to `medium`. The
client's request must also explicitly disable thinking. The workflow name, model, provider URL, plan and
file excerpt implementation must match. Use a report from
a trusted benchmark on the workflow you plan to serve. Startup logs show the qualification outcome.
[Developer workflow benchmark](DEV-TRAFFIC.md#compare-completed-developer-workflows)

### Cache growing tool conversations

For native Anthropic SDK applications without their own cache policy, set the standalone plan to
`"cache-conversation"`. After substantial tool output accumulates, the proxy can add a top-level ephemeral
cache marker. Anthropic moves the breakpoint forward as the client adds tool calls and results. The proxy
keeps the original message and tool blocks, including signed thinking from earlier turns. A request with
existing cache marks, provider-managed tool results or a context-management policy passes through. The policy also
skips the cache write after a single tool round if the caller requests a structured answer or disables tools.

Use the `evidence` field in the workflow to point to a matching paired report. The verified policy requires
native Messages, `thinking.type` of `adaptive`, `output_config.effort` of `medium`, and the tested provider
URL and model. Keep `trial` for experiments on other workflows. The initial cache write can increase a
request's cost. Savings depend on later requests reusing the prefix before its five-minute cache expires.

For a repository checkout, save this configuration as `dev-agent.json` in the root. The evidence path is
relative to the configuration file.

```json
{
  "default_workflow": "dev-agent",
  "policies": {
    "dev-agent": {
      "model": "claude-haiku-5-5",
      "plan": "cache-conversation",
      "evidence": "results/dev-workflows/haiku-conversation-cache.json"
    }
  }
}
```

```bash
carpool serve --api anthropic --upstream https://api.anthropic.com/v1 --port 4020 --policies dev-agent.json
```

In the shell that launches the SDK client, point its base URL at the proxy.

```bash
export ANTHROPIC_BASE_URL=http://127.0.0.1:4020
```

For `claude-sonnet-5-5`, change `model` to that value and use
`results/dev-workflows/sonnet-conversation-cache.json` for `evidence`.
[Paired repairs and verification](DEV-TRAFFIC.md#run-repairs-and-local-verification)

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
  identity or gzip JSON responses and SSE events up to 1 MiB each. `--log` writes JSONL for `carpool audit`
  without storing prompts, responses or credentials. Set `x-carpool-workflow` to label a workflow.

## Measured

Live through Claude Code, Claude Sonnet 5.5: 30 concurrent invoice requests, each a plain chat request with
a JSON-schema `response_format`, scored against known answers
([`results/suite-live/serve-invoices/report.json`](../../results/suite-live/serve-invoices/report.json)):

| | upstream calls | correct | cost | wall time |
|---|---|---|---|---|
| passthrough (max_batch 1) | 30 | 30/30 | $0.346 | 14.7 s |
| grouped (max_batch 10, wait ≤ 1.5 s) | 3 | 30/30 | $0.066 | 7.2 s |

That is −80.9% cost with no quality change on easy synthetic records. Grouping changes the context each
request is answered in, so measure on your own traffic (`carpool replay`) before relying on it.

## Limits

- **API coverage.** OpenAI-compatible mode handles Chat Completions and Responses generation. Anthropic mode
  handles Messages and Messages token counting. Both modes use a `Content-Length` request body.
- **Added latency.** Each request can wait up to `--max-wait-ms`. The wait only pays off under concurrency;
  a request that ends up alone gains nothing.
- **Multi-turn conversations and tool calls are never grouped.**
- **Not built for production scale.** It is one process with in-memory buckets. Run several behind a load
  balancer only if one caller's traffic always reaches the same instance.

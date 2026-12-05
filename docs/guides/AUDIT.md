# Spend audit (`carpool audit`)

`carpool audit` reads usage logs or traces and tells you where the money goes and which savings are worth
testing. It is read-only and offline: it opens the files you name, writes only the outputs you ask for, and
sends nothing anywhere.

```bash
python examples/logs/make_sample_logs.py                      # synthetic logs to try it on
carpool audit examples/logs/usage-sample.jsonl examples/logs/litellm-sample.jsonl \
    --prices examples/prices.example.json --json audit.json
```

## What it reports

Per workflow: calls, input / cached / output tokens, known cost, calls with unknown cost, p50 and p95
latency, retries, errors, exact duplicate calls, and the shared prompt prefix (its size and the share of
calls that carry it). Fields a log does not have are shown as `-` or `unknown`, never filled in.

Then a ranked list of candidate savings. Each one says:

| field | meaning |
|---|---|
| `usd`, `tokens` | the estimate; `usd` is `null` when it would need a price the logs and price file do not give |
| `basis` | how the number was computed |
| `assumptions` | what has to be true for it to hold |
| `evidence` | the counts it rests on |
| `confidence` | high / medium / low |
| `next_step` | the replay that measures it (`carpool replay`, see [REPLAY.md](REPLAY.md)) |

The detectors:

| kind | flagged when | estimate |
|---|---|---|
| exact duplicates | identical model + prompt sent more than once (retries are counted separately) | cost of every repeat after the first |
| uncached repeated prefix | ≥ 30% of a workflow's calls share a prefix of ≥ 256 tokens with no cache hit | prefix tokens × 0.9 per cache read, minus one 1.25× write per 5-minute window |
| costly retries | retry attempts are ≥ 5% of calls | their total cost: an upper bound |
| per-item fan-out | ≥ 50% of calls share a prefix, one item each, arriving in bursts of ≥ 3 | (1 − 1/k) of the shared prefix per item, k = `--group-size` (default 10), before retries and quality loss |
| model routing | ≥ 20 calls with a median output ≤ 200 tokens | none: only a replay can say how often a smaller model is right |

Estimates for the same workflow can overlap (fan-out and prefix caching both remove prefix tokens), and the
report says so. They are hypotheses to replay, not savings.

## Unknown costs

A call's cost comes from the log (`cost_usd`, LiteLLM's `response_cost`), else from a price file
(`--prices`, format in `carpool/pricing.py`), else it is unknown. The header says how many calls have
unknown cost and every USD total leaves them out. carpool ships no real price list; the example price file
covers only the fictional models in the examples.

## Privacy

Prompts and responses are read into memory to hash them and to measure shared prefixes, and never written
to a report. `--show-snippets` adds the first 120 characters of each shared prefix, after redacting things
that look like API keys, bearer tokens, JWTs, cloud keys, long opaque strings and email addresses.
`--export-workload` is the one option that writes prompt text (see below), and it says so.

## Input formats

Each line is detected on its own, so files can be mixed.

**carpool usage log** (one JSON object per line; every field optional except what you want measured):

```json
{"ts": "2026-11-02T10:00:00Z", "workflow": "invoice-extract", "model": "my-model",
 "input_tokens": 2510, "cached_input_tokens": 0, "cache_write_tokens": 0, "output_tokens": 20,
 "cost_usd": 0.0078, "latency_ms": 1400, "status": "ok", "attempt": 1, "retry_of": null,
 "trace_id": "job-7", "item_id": "inv-42", "batch": false,
 "prompt": "...",              // or "prompt_hash" (+ "prefix_hash", "prefix_tokens") if you cannot keep text
 "response": "..."}
```

`input_tokens` includes cached tokens. Without `prompt` or `prompt_hash`, duplicates cannot be found;
without `prompt` or `prefix_hash` + `prefix_tokens`, shared prefixes cannot be measured.

**OpenAI-style** `{"request": {"model", "messages", "metadata": {"workflow"}}, "response": {"usage":
{"prompt_tokens", "completion_tokens", "prompt_tokens_details": {"cached_tokens"}}, "choices": [...]}}`.

**Anthropic-style** `{"workflow", "request": {"model", "system", "messages"}, "response": {"usage":
{"input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"}, "content": [...]}}`.

**LiteLLM** `StandardLoggingPayload` (the object LiteLLM callbacks receive as
`kwargs["standard_logging_object"]`): `model`, `prompt_tokens`, `completion_tokens`, `response_cost`,
`startTime`, `endTime`, `status`, `messages`, `metadata.requester_metadata.carpool_workflow` (or the first
request tag) for the workflow. `carpool.gateway.CarpoolUsageLogger` writes carpool usage logs from LiteLLM
directly ([GATEWAY.md](GATEWAY.md)).

**Exports from tracing tools**, read directly (whole JSON files or JSONL) or converted with
`carpool import <files> --out usage.jsonl [--keep-text]`:

| source | what to export | workflow name taken from |
|---|---|---|
| OpenTelemetry GenAI spans | an OTLP/JSON traces file (`resourceSpans`), e.g. from the collector's file exporter | span attribute `carpool.workflow`, else resource `service.name`, else the span name |
| Langfuse | `GET /api/public/v2/observations` responses (or a list of observations) | `metadata.carpool_workflow`, else `traceName`, else `name` |
| Helicone | `POST /v1/request/query-clickhouse` responses, or `npx @helicone/export` output | custom property `carpool-workflow` or `workflow` |
| LangSmith | run objects (list or JSONL) | `extra.metadata.carpool_workflow`, else the first tag, else `name` |

Field mapping and caveats are in `carpool/importers.py`:

- OpenTelemetry spans carry no cost, so their costs stay unknown unless you pass a price file.
- Langfuse's usage buckets exclude cached tokens; carpool adds them back.
- Helicone does not state the unit of `cost`; it is read as USD.
- LangSmith documents no model field; carpool reads `ls_model_name` when it is there.

These importers are tested on records built to each project's published schema, not on real exports
from those services.

## From observation to experiment

`--export-workload WORKFLOW --out-dir DIR` turns one workflow's logged calls into a replay workload: the
shared prefix becomes the instructions, the rest of each prompt a record, the logged JSON output its
reference answer, and a schema is inferred from those outputs. Replaying against logged outputs measures
agreement with what production returned, not accuracy; the workload's provenance says so. Add checks and,
if you can, verified answers before trusting a replay.

```bash
carpool audit usage.jsonl --export-workload invoice-extract --out-dir replay/invoice
carpool replay replay/invoice/workload.json --backend mock --plans direct,grouped,grouped+cache
```

Compared with an observability gateway such as [Helicone](https://github.com/Helicone/helicone), which
shows cost and latency per request, the audit's job is narrower: point at the patterns that cost money and
produce the experiment that tests a fix.

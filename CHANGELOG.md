# Changelog

Changelog started 27 November 2026.

## Unreleased

- A summary of a 33-round study of whether Carpool can tell a developer, from one session, how much that session
  saved (`bench/optimizer_lab/FINDINGS-session-savings.md`). The
  per-session goal was not met within its USD 20 live budget. The goal was a 90% range for the saving in dollars,
  total tokens and calls, printed before the solo runs are known. On four packages never used before, the calls range
  held 7 of 8 sessions but was 21.0 points wide against a 20-point limit, and the dollars range held 4 of 8
  (`bench/optimizer_lab/results/confirm-r33.json`). What passed: the per-run grouping counterfactual in total tokens
  (round 7, `bench/optimizer_lab/baseline_estimate_r7.py`) and the average saving from a randomized holdout (rounds 5
  and 6). New module `carpool/saving_holdout.py` assigns sessions to a holdout and estimates the average saving with a
  range. It is not wired into the CLI.
- The README opens with a measured result and its scope, a figure built from `public-own-arm.json`, and the two
  plugin install commands. A new guide, `docs/guides/reproduce-public-test.md`, reruns the public test (three arms,
  about $11 at list price), and an issue form collects the results of reruns. The social preview card is rebuilt from
  the same results file (`docs/assets/make_social_preview.py`); GitHub requires uploading it by hand under
  Settings > General.
- New `own` arm in `bench/optimizer_lab/swebench_sessions.py`: Claude Code does the issues itself, with no plugin
  and no helpers, and `report` compares every arm with it. On 12 held-out SWE-bench Verified issues (Claude Code
  2.1.341, every call counted) it cost $0.0435 per resolved issue. One subagent per issue cost 3.3 times as much;
  `/carpool:helper` cost 1.5 times as much (50.2% more, 41.8% to 59.2%). The same 44 of 48 issues were resolved in
  every arm (`bench/optimizer_lab/results/public-own-arm.json`).
- `/carpool:helper` and section 6 of the skill give every task to one low-effort helper in its launch prompt, instead
  of sending the tasks one at a time. This cost 54.7% less per resolved issue than one subagent per issue on those 12
  issues, but not less than doing the issues without helpers. The skill and the two hook notes now say that small
  coding tasks are cheaper to do yourself and that a helper should get all of them in one launch; the new hook wording
  has not been measured. The one-at-a-time version saved 12.2% against one subagent per issue
  (`bench/optimizer_lab/results/public-helper-v2.json`).
- Optional paired accuracy checks in `carpool replay` and offline rescoring with `carpool certify`. Both require complete
  held-out labels and consistent paired outcomes. See [the replay guide](docs/guides/REPLAY.md) and
  [saved study summaries](results/theory-checks/README.md).
- `cache-conversation` uses Anthropic's moving cache breakpoint for growing tool conversations. It preserves
  signed thinking, model settings and existing client cache policy. The paired developer benchmark can now
  apply small repairs and run local behavioral checks (`docs/guides/DEV-TRAFFIC.md`).
- The file-read policy can direct follow-up reads to omitted line ranges when the native `Read` tool supports
  offsets and limits (`docs/guides/SERVE.md`).
- `carpool serve --policies` keeps the original request for plans without qualifying live evidence. Trial mode lets
  developers compare a plan before enabling it. The paired developer workflow runner counts every model
  call and checks task completion across both arms (`docs/guides/DEV-TRAFFIC.md`).
- The `tool-context` proxy policy can send exact, line-numbered excerpts from native Python file-read results
  for focused code inspection. It preserves tool IDs, the caller's cache markers and streaming settings.
- `carpool serve --policies` deploys conversation and checked record plans across Chat Completions, Responses
  and Messages. The proxy preserves native streams and tool payloads and falls back to the original request
  when a record plan cannot validate an answer (`docs/guides/SERVE.md`).
- `carpool serve --api anthropic --cache-system` adds native Anthropic prompt caching for repeated system
  prompts while preserving model, content and generation settings. The proxy reports cache writes and reads
  for regular and streaming Messages responses (`docs/guides/SERVE.md`).
- `carpool serve --upstream` defaults to Chat Completions passthrough, including native SSE, tool-call
  deltas and upstream errors. Stats show how many calls reported usage and cost. Set `--max-batch` above 1
  to enable grouping (`docs/guides/SERVE.md`).
- `shots:k` plan modifier: the k nearest labelled tuning-split records (TF-IDF) go into each request as examples; Haiku 5.5 with `shots:4` was within
  2 records of Sonnet direct on 3 of 4 real-data sets at 81-93% lower cost (`results/real-api/routing-modifier/`). A backend spec can name its effort:
  `anthropic:claude-haiku-5-5,effort=low`.
- `routed:agree` plan modifier: a cheap model answers twice in different contexts and only disagreements go to the
  strong model, because a cheap model's wrong answers almost never fail a schema or check (`docs/guides/REPLAY.md`).
  `carpool audit` shows its per-item fan-out estimate as a share of the workflow's spend, using the model in
  `docs/reference/SAVINGS-MODEL.md` (tested against the recorded live replays: mean absolute error 7.4 points blind on real
  workloads).
- `carpool rollout run --prices`: arms on a raw API (no reported price) are costed from a price table, so the
  realized log and `drift check` see cost. JSONL files are split on `\n` only (`carpool/jsonl.py`):
  `splitlines()` cut records containing U+2028/U+2029, which are legal inside JSON strings.
- `carpool convo-replay`: logged chat, RAG and agent turns rerun under conversation levers (`model:`, `effort:`,
  `cache`, `trim-system:`, `compress-context:`, `history:`), judged pairwise against the baseline on the same
  held-out conversations, against a noise floor (the baseline rerun), with a recommendation or the baseline.
  `carpool convo-decide` re-decides a saved report. Real workloads: MT-Bench multi-turn chat (CC BY 4.0) and
  SQuAD RAG (`docs/guides/CONVERSATIONS.md`).
- `carpool.judge` and `carpool judge-calibrate`: a pairwise model judge run in both orders, calibrated against
  human labels (MT-Bench human judgments by default) with agreement intervals and kappa.
- `carpool drift check` (realized numbers, free) and `carpool drift replay` (re-measure on fresh traffic),
  exit 3 on drift, `--disable-on-drift`; weekly GitHub Actions example (`docs/guides/DRIFT.md`).
- Levers are plugins (`carpool/levers.py`): dedup, cache, batch, routing, compression, compiled code and a
  new `backend:<name>` lever are registered levers; teams add their own with `@lever` and load them with
  `--levers`, `CARPOOL_LEVERS` or the `carpool.levers` entry-point group. `carpool levers` lists them.
- A real-data workload: Banking77 (PolyAI, CC BY 4.0, 77 intents), measured live through Claude Code.
- Results board: `carpool submit` makes a shareable submission from a replay report (no record IDs or paths),
  `carpool board` builds `docs/BOARD.md` and validates submissions in CI; seeded with this project's live runs.
- Replay reports carry 95% intervals: quality (Wilson), the regression rate's upper bound, and the saving per
  correct record (paired bootstrap); `--use-bounds` and `--max-regression-rate` decide on them.
- `carpool suggest-checks`: a model proposes per-record checks; carpool keeps only those that reject no known
  correct answer and catch some corrupted ones.
- Trace importers: `carpool audit` reads OpenTelemetry GenAI spans (OTLP/JSON), Langfuse observations,
  Helicone requests and LangSmith runs directly; `carpool import` converts them to usage logs.
- `carpool serve`: an OpenAI-compatible endpoint that groups concurrent per-item chat requests on the way
  upstream, never mixing callers, checks each answer and falls back to the original request; a LiteLLM
  config and offline smoke test put it behind a LiteLLM proxy (`docs/guides/SERVE.md`). Measured live: −81% cost
  on 30 concurrent invoice requests, 30/30 correct either way.
- `carpool.map`, `carpool.amap` and the `@carpool.task` decorator: one-line adoption for code that loops over
  items, on top of `carpool.extract`.
- `carpool.extract` and `carpool extract`: bulk structured extraction. Records with stable IDs, shared
  instructions, a JSON Schema or Pydantic schema and per-record checks; compatible records are grouped, every
  result is validated, only failures are retried (with the rejection reason), and unresolved records are
  reported. `max_batch=1` is the per-record baseline with the same rules; `plain=True` is positional batch
  prompting. Options for dedup, prompt caching, compression, compiled code and model escalation
  (`docs/guides/EXTRACT.md`).
- `carpool audit`: read-only spend audit of usage logs or traces (carpool, OpenAI-style, Anthropic-style and
  LiteLLM payloads). Spend by workflow with calls, tokens, cache use, latency, retries and errors; flags exact
  duplicates, uncached repeated prefixes, costly retries, per-item fan-out and routing candidates; ranks
  estimated savings with their basis, assumptions and evidence; keeps unknown costs unknown; writes no prompts,
  responses or secrets by default. `--export-workload` turns a workflow's logs into a replay workload
  (`docs/guides/AUDIT.md`).
- `carpool replay`: compares execution plans on the same held-out records: direct calls, unchecked direct
  calls, plain positional batching, verified grouping (fixed or learned group size), exact dedup, provider
  prompt caching (cold and warm rows), async batch APIs, cascade and threshold model routing, extractive or
  LLMLingua compression and compiled code. Direct and grouped plans share one validation and retry policy.
  Costs include retries, cache operations, every routed model and optional local time. Recommends the cheapest
  plan per correct record that meets quality, regression, unresolved and latency thresholds, else direct calls.
  Prints a cost estimate and waits for `--yes` before real calls (`docs/guides/REPLAY.md`).
- LiteLLM integration (`carpool.gateway`, optional `litellm` extra): `LiteLLMBackend` / `--backend litellm:<model>`
  for the SDK and the proxy, with workflow metadata, explicit `cache_control` and LiteLLM-reported cost;
  `CarpoolUsageLogger`, a LiteLLM callback that writes hash-only usage lines for `carpool audit`; a proxy
  config and an offline proxy smoke test (`integrations/litellm/`).
- Rollout (`carpool policy`, `carpool rollout`): per-workflow policies with a rollout share, stable hash
  assignment to a policy arm and a direct-call control arm, realized cost, unresolved, check-pass, latency
  and feedback-accuracy reports per arm, a guard that disables a policy that does worse, `policy disable`
  and `CARPOOL_KILL_SWITCH` to return to direct calls.
- `carpool mock-gateway`: a local OpenAI-compatible endpoint backed by the simulated model, and
  `examples/gateway/end_to_end.py`, which runs audit, replay, rollout and switch-off through it
  (`docs/guides/GATEWAY.md`). OpenAI-compatible responses that report `usage.cost` now carry that cost.
- Prompt caching in the Anthropic backends (`cache_control` on the shared prefix, cache writes reported) and
  a separate system message for the shared prefix in OpenAI-compatible calls.
- Benchmark suite (`bench/suite/`): five synthetic workloads with known answers (bulk extraction,
  classification with duplicates, long-context extraction, agent fan-out, and a little-to-share control),
  a runner for fixture and budget-capped live runs, fixture results in `results/suite-fixture/` (simulated,
  labelled as such), the paid comparisons still to run with their estimates (`docs/reference/BENCHMARKS.md`), and a
  guide for evaluating carpool on your own application (`docs/guides/EVALUATE.md`).
- First live measurements of the suite, compression, compiled code and the LiteLLM proxy through Claude Code
  (`results/suite-live/`, `docs/reference/BENCHMARKS.md`). `carpool replay` isolates each plan's prompts from a
  provider's own prompt cache, after the first live run showed plans reading each other's cache.
- `--compressor llmlingua` for `carpool replay`; a LiteLLM custom provider for the Claude Code CLI
  (`integrations/litellm/claude_code_provider.py`).
- `carpool.mockllm`: a deterministic simulated model for extraction workloads, with every error and cost
  assumption as a parameter. Fixture results from it are labelled as simulated.

## 0.3.0 — 27 Nov 2026

- `carpool compile`: a model reads logged calls and writes a plain function that may abstain; it is kept only if it
  passes a gate on held-out calls (`--held-out` takes calls kept apart from the start; `--match loose` treats "7" and
  "7 days" as the same answer). `Cascade` sends what the function abstains on to the model. On HDFS log lines it
  replaced every call at the same accuracy; on banking intents and open-ended questions it did not, and the gate
  said so (`docs/RESULTS.md` §12).
- Compiled code in front of carpool: `carpool run --compiled FILE`, `carpool bench --compiled FILE`, and
  `compiled=` on `run_carpool` and `run_adaptive`. `carpool compile --answers` learns from a tasks file and the
  answers `carpool run` printed. Where code answered two thirds of the tasks, total tokens fell 52% against carpool
  alone; where it answered 22% there was no measurable saving (`docs/RESULTS.md` §13).
- README: a Related work section crediting batch prompting and explaining what carpool adds.
- Fair baseline: one lean call per task (`--backend claude-lean`). carpool still cut cost per accepted answer by
  78–83% on the first run, with 0 regressions; the README now leads with that figure.
- README, figures, demo and social card restyled: Latin Modern type, black, white and one blue.
- Prompt-time hook (`UserPromptSubmit`): when a request covers several independent items and doesn't ask for
  subagents, adds one note suggesting a single pass. Explicit requests for subagents are left alone.
- Experiments on whether the hooks change agent behaviour (`docs/RESULTS.md` §8–§9).
- README: badges, animated demo, how-it-works diagram, results charts.
- Community files: contributing guide, code of conduct, security policy, issue forms, PR template, citation file.

## 0.2.0 — 27 Nov 2026

- `carpool run --adaptive`: learns how much crowding hurts from observed retries and sizes groups with
  b* = √(H/(φ(H+E))).
- `--backend anthropic-batch`: Anthropic Message Batches API at 50% of the price, for work that isn't urgent.
- `carpool stats`: summary table of a saved benchmark run.
- Launch-time hook (`PreToolUse`): notes subagent fan-out at the 3rd launch.
- Stricter checks: a grouped answer that cites a draft source, or doesn't appear in the source it cites, is redone.
- Ollama backend sets a 32k context window; results on Qwen2.5-1.5B published, failures included.

## 0.1.0 — 26–27 Nov 2026

- First release: grouped requests with stable IDs, preflight for compact evidence, per-answer checks and
  individual retries, exact lookups as code.
- Backends that report real usage: Claude Code, Codex, Gemini CLI, Anthropic, OpenAI-compatible, Gemini API,
  Ollama, plus any CLI via `cmd:`.
- MCP server (`carpool-mcp`) with prompt, verify, run and lookup tools.
- Measured on Claude Code: 93–96% lower cost per accepted answer than one agent call per task, with 0 regressions on two task sets.

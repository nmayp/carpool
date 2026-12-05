# Gateway integration and rollout

carpool works with [LiteLLM](https://github.com/BerriAI/litellm), as an SDK or as a proxy, and the core
library still runs without it. This page covers the integration and the full path from audit to rollout.

```bash
pip install litellm            # SDK only; 'litellm[proxy]' for the proxy
python examples/gateway/end_to_end.py
```

The example runs the whole workflow offline against a local mock gateway: no provider key and no cost.

## Pieces

| piece | what it does |
|---|---|
| `carpool.gateway.LiteLLMBackend(model, workflow=...)` | a carpool backend that calls `litellm.completion`. Usage, cache reads and writes, and LiteLLM's cost come back in every `Completion`. The workflow name travels as metadata (`carpool_workflow`, and as a tag). `cache_control=True` marks the shared prefix for explicit prompt caching (Anthropic, Bedrock, Vertex). With `litellm_proxy/<name>` models, metadata goes in the request body, where the proxy expects it |
| `--backend litellm:<model>` | the same from the CLI; `CARPOOL_LITELLM_API_BASE`, `CARPOOL_LITELLM_API_KEY`, `CARPOOL_WORKFLOW` configure it |
| `carpool.gateway.CarpoolUsageLogger(path)` | a LiteLLM callback that writes one carpool usage line per call (hashes, not prompts) for `carpool audit`. Works in the SDK (`litellm.callbacks = [...]`) and the proxy (`integrations/litellm/config.yaml`) |
| `carpool mock-gateway workload.json` | a local OpenAI-compatible endpoint answering from a workload's known answers with the simulated model. It caches a system prompt only when it carries `cache_control` (explicit caching), or always with `auto_cache=True` |
| `carpool policy ...` | per-workflow policies: plan, rollout share, guard limits, on/off |
| `carpool rollout run / report / feedback` | runs a workflow under its policy, logs realized numbers per arm, reports them (`--prices` costs calls on backends that report no price) |

Portkey's [gateway](https://github.com/Portkey-AI/gateway) and other OpenAI-compatible gateways work through
`--backend openai:<model>` with `OPENAI_BASE_URL` pointing at them; only LiteLLM has the logger and the
metadata handling above.

## The workflow, end to end

**1. Log what production does.** Register the logger with LiteLLM, or have your gateway write usage logs
in one of the formats `carpool audit` reads ([AUDIT.md](AUDIT.md)). Tag calls with their workflow.

```python
import litellm
from carpool.gateway import CarpoolUsageLogger
litellm.callbacks = [CarpoolUsageLogger("usage.jsonl")]
litellm.completion(model=..., messages=..., metadata={"carpool_workflow": "invoice-extract"})
```

For the proxy: `integrations/litellm/config.yaml` registers `integrations/litellm/carpool_callback.py`, and
clients send `"metadata": {"carpool_workflow": "..."}` in the request body.

**2. Audit.** `carpool audit usage.jsonl --prices prices.json` ranks candidate savings per workflow.

**3. Build a workload for the candidate.** Either `carpool audit ... --export-workload invoice-extract
--out-dir replay/invoice` (needs prompt text in the logs: `CarpoolUsageLogger(path, keep_text=True)`) or
write the workload file by hand with real records and, ideally, verified answers.

**4. Replay.** Through the gateway, so the comparison sees the same routing, caching and pricing as
production:

```bash
export CARPOOL_LITELLM_API_BASE=http://localhost:4000 CARPOOL_LITELLM_API_KEY=$LITELLM_MASTER_KEY
carpool replay replay/invoice/workload.json --backend litellm:litellm_proxy/main-model \
    --cheap-backend litellm:litellm_proxy/small-model --plans direct,grouped,grouped+cache,routed \
    --max-elapsed-ratio 2 --prices prices.json --json replay.json          # prints the cost, then --yes
```

**5. Roll out to a share of traffic.**

```bash
carpool policy set invoice-extract --plan grouped+cache --rollout 10 --source replay.json --store policies.json
```

Your code calls the rollout runner instead of its per-record loop:

```python
from carpool.rollout import PolicyStore, run_workflow
out = run_workflow("invoice-extract", workload, backends, PolicyStore("policies.json"), "realized.jsonl",
                   records=todays_records)
for r in out.results.values():
    ...                                  # r.status, r.data, r.errors, as from carpool.extract
```

Records are assigned to the policy arm or the direct-call control arm by a hash of (workflow, record id),
so assignment is stable and independent of order. Both arms validate and retry the same way.

**6. Measure what it really saves.** `carpool rollout report realized.jsonl` gives, per arm: records,
unresolved rate, check pass rate, requests and retries, tokens, cost per resolved record, latency per
record, and accuracy if you send feedback (`carpool rollout feedback verdicts.jsonl --log realized.jsonl`,
lines of `{"workflow", "id", "correct"}`).

The example [policy file](../../examples/gateway/rollout-policy.example.json) and [rollout log](../../examples/gateway/rollout-log.example.jsonl) show what these files look like.

**7. Widen, or stop.** Raise `--rollout` when the report holds up. A guard disables the policy by itself
when the policy arm's unresolved rate rises above `--max-unresolved`, or its check pass rate (or feedback
accuracy) falls more than `--max-check-pass-drop` below the control arm's, once `--min-records-for-guard`
records have gone through it. It counts only runs under the policy's current version: every
`policy set` or `policy enable` starts a new version, so an earlier plan's record does not count against it.
To stop by hand:

```bash
carpool policy disable invoice-extract --reason "quality dip" --store policies.json
CARPOOL_KILL_SWITCH=1 ...          # every workflow, immediately, without touching the policy file
```

With the policy off, every record goes to direct calls and the log says why.

## Checked offline

- `tests/test_gateway_rollout.py`: request shapes, usage mapping, the usage logger, the mock gateway over
  HTTP, policies, stable assignment, reporting, the guard, the kill switch. With LiteLLM installed it also
  runs the real LiteLLM SDK against the mock gateway (skipped otherwise).
- `integrations/litellm/proxy_smoke.sh <workload.json>`: carpool → LiteLLM proxy → mock gateway, with the
  proxy callback writing usage lines that `carpool audit` reads.
- `examples/gateway/end_to_end.py`: the seven steps above.

Checked live: carpool → LiteLLM proxy → a real Claude model, using `integrations/litellm/claude_code_provider.py`
(a LiteLLM custom provider that answers through the Claude Code CLI) with `config.claude-code.yaml`; run it
with `bash integrations/litellm/proxy_live_claude_code.sh <workload.json> 30 --yes`. Results:
[BENCHMARKS.md](../reference/BENCHMARKS.md#live-measurements-28-nov-2026). Not checked: the proxy in front of a provider
API (Anthropic, OpenAI, Bedrock); commands in [BENCHMARKS.md](../reference/BENCHMARKS.md#still-to-run).

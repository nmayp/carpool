# Replaying conversations (`carpool convo-replay`)

Chat, RAG and agent turns have no single correct answer, so they need a different test from records.
`carpool convo-replay` reruns logged conversations under cheaper configurations. A model judge then
compares each answer with the baseline's answer, on the same held-out conversations. The judge is
checked against human labels first, and its verdicts are compared with a noise floor (the baseline judged
against its own rerun).

```bash
# 1. check the judge against human labels (once per judge model; MT-Bench human judgments by default)
carpool judge-calibrate --judge-backend claude-lean:claude-sonnet-5-5 --n 80 --out judge-cal.json --yes

# 2. replay
carpool convo-replay convos.json --backend claude-lean:claude-sonnet-5-5 --cheap-backend claude-lean:claude-haiku-5-5 \
    --judge-backend claude-lean:claude-sonnet-5-5 --calibration judge-cal.json \
    --plans model:cheap,effort:low,cache,trim-system:800,compress-context:0.5,history:2 --json replay.json --yes

# 3. try other thresholds on the saved report, with no model calls
carpool convo-decide replay.json --max-gap-to-noise-floor 0.03
```

## Conversation files

The workload is a JSON file, `{"name", "conversations": "convos.jsonl", "provenance"}`. Each line of the
JSONL is one conversation, ending with the user turn to answer:

```json
{"id": "c1", "system": "...", "messages": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."},
 {"role": "user", "content": "..."}], "context": ["retrieved passage", "..."], "reference": "optional good answer"}
```

`context` (retrieved passages, for RAG) is shown to the model after the system prompt. `reference` is shown
only to the judge.

## Configurations (conversation levers)

| plan | changes |
|---|---|
| `baseline` | nothing; always run, and by default run twice (the rerun is the noise floor) |
| `model:cheap` / `model:<name>` | the backend (`--cheap-backend`, `--extra-backend name=spec`) |
| `effort:low` | reasoning effort (Claude Code CLI and Anthropic API backends) |
| `cache` | marks the stable prefix for provider prompt caching; cold and warm rows |
| `trim-system:<n>` / `trim-system:file=<path>` | keeps the first n characters of the system prompt, or replaces it |
| `compress-context:<r>` | query-aware extractive compression of retrieved passages to about r of their length |
| `history:<k>` | keeps only the last k exchanges before the current turn |

Levers combine with `+` (`model:cheap+history:4`). Teams add their own with
`@lever(name, kind="conversation")`; see [REPLAY.md](REPLAY.md#levers-are-plugins).

## The judge

`carpool.judge.Judge` asks which of two answers serves the user better (correctness, then doing what was
asked, then clarity; length is not quality), **in both orders**. A verdict stands only if both orders agree;
otherwise it is a tie, so position bias cancels instead of deciding the result. Each row reports how often
the orders disagreed.

`carpool judge-calibrate` runs the judge on pairs that humans labelled and reports:
- three-way agreement and agreement on the planner's question ("is B at least as good as A?"), each with a
  Wilson 95% interval;
- agreement without ties, Cohen's kappa, and a confusion matrix.

The default labelled set is MT-Bench human judgments (lmsys/mt_bench_human_judgments, CC BY 4.0). Your own
set is JSONL of `{context, answer_a, answer_b, human: "A"|"B"|"tie"}`; 50–100 pairs from your own domain is
better than any public set.

## How a configuration is chosen

A configuration qualifies when all of these hold:

| rule | default |
|---|---|
| the judge was calibrated and the lower bound of its non-inferiority agreement with humans is ≥ `--min-judge-agreement` | 70% |
| at least `--min-conversations` held-out conversations | 30 |
| its answer is as good as the baseline's (win or tie) in ≥ the noise floor minus `--max-gap-to-noise-floor`, and in ≥ `--min-noninferior` | 5 points, 80% |
| it saves ≥ `--min-saving` | 5% |
| elapsed time ≤ `--max-elapsed-ratio` × the baseline's | off |
| it is not a warm-cache row, unless `--allow-warm` | |

The bar is relative to the noise floor because a model is not even "as good as itself" every time. Live on
RAG, the baseline judged against its own rerun was as good only 92% of the time
(`results/convo-live/squad-rag-claude-code.json`). A fixed 90% bar would therefore be nearly a coin flip.
The recommendation is the qualifying configuration with the largest saving, or the baseline.

Answers cost money and so does judging: every report gives the judge's spend separately
(`provenance.judge_cost_usd`). That spend is evaluation cost, not production cost.

## Measured

See [BENCHMARKS.md](../reference/BENCHMARKS.md#conversations-live) for the live results on MT-Bench multi-turn chat and
SQuAD RAG, and for the judge's calibration.

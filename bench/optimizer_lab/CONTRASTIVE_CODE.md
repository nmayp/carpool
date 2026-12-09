# Source evidence that distinguishes nearby questions

A line of code can be relevant to many similar questions and do little to settle
which one a function answers. Under independent line evidence and two candidate
questions with equal prior odds, the posterior log odds are the sum of the line
log-likelihood ratios. This suggests subtracting a competing question's score
before selecting lines. BM25 scores approximate lexical support and have no
calibrated likelihood interpretation. The nearest competing question can even
be a paraphrase. The hypothesis is specifically about which evidence to send,
with an ordinary relevance selector as a direct ablation.

Use the public CoSQA development file. Hash-sort its IDs, store the first quarter
of questions as an unlabeled reference bank, test the first 16 unique queries of
the second quarter with Python functions of 8 to 60 nonblank lines, and reserve
the final half. Use original yes/no relevance judgments. Choose the most similar
distinct bank query by BM25. For each function keep its signature and three other
lines in their original order. Compare full function, signature alone, top lines by
query BM25, and top lines by query BM25 minus the rival's line score. Include
the always-yes and always-no controls. Use one local call per task per arm and
a Boolean response schema. Primary checks are per-pair judgments with lost
correct judgments visible. Deduplicate by exact code as well as query inside
the evaluation sample. Use original code as text only.

## Two-sided contrast and a placebo

The lexical and contrast selectors picked identical lines in nine of the 16
tasks. Keep the sample fixed for a diagnostic. A one-sided difference may hide
code that reveals the function answers the rival question. For the same three
body lines select one favoring each side, then one of highest direct relevance
among the remainder. If neither line has positive support for its favored side,
fall back to direct relevance for that slot. Use an unrelated, deterministic
reference-bank query as a placebo for the original one-sided selector. No task
labels are used for line selection. These controls are exploratory. Require the
specificity model to improve over both ordinary lexical selection and the
placebo before promoting it.

## Independent scoring control and selective fallback

Add an MS MARCO cross-encoder trained for passage relevance. It reads the
question and the full function (up to 512 encoder tokens). Fit a scalar cutoff
for balanced accuracy on eligible pairs in the first quarter only, excluding
any query or code duplicated in an evaluation pair. Resolve ties toward the
cutoff nearest zero. Compare this local zero-generation baseline against Qwen.
Model the cost of a selective cascade by admitting each possible class using
its class-conditional conformal p-value with alpha 0.1. Commit a local answer
when exactly one class is admitted. Otherwise replay the *same query's* measured
standalone full-function Qwen call. Charge the full encoder run to the cascade.
Also test fallback to signature-only Qwen as a cheaper comparator. Conditional
coverage assumes exchangeability, which this selected coding sample does not
establish. Measure actual correctness and the number of fallbacks.

Fit on the eligible calibration quarter, score all eligible deduplicated
development pairs, and compare matched generative calls only on the first 16.
The additional rows measure encoder generalization within the development pool.
Do not select a new cutoff from the evaluation labels.

## A falsifiable refinement of the gate

The first 16 rows had seven local commitments and all seven passed. Across all
61 eligible development rows the same gate committed on 23 with five errors.
An evidence disagreement might explain these errors. Construct two views from
the source alone: function header with leading docstring, and source with the
leading docstring removed. For a missing docstring the first view is just the
header. Retain comments in the executable view and fall back to a header and
full source on parse failure. Fit each view's cutoff using the same calibration
pairs. Accept an existing local commitment only when both views vote for its
class. It can filter existing commitments and cannot introduce a new one.
Compare with retaining the same number of the original decisions ranked by the
difference between their two calibration p-values. This uses no evaluation
labels to choose individual decisions. An improvement from merely abstaining
more does not establish the value of the second view. This is an exploratory
revision using the same development set.

## Exact regression audit

Write S for the cases where the policy commits locally, e_i for its answer,
y_i for the independent reference, and f_i for the full-source model answer.
Assume a deterministic fallback on the same request. Then the entire regression
set relative to that fallback is

    {i in S : e_i != y_i and f_i == y_i}.

On a labeled development set, run the fallback only on the local mistakes in S
to identify every regression exactly. No stochastic independence assumption
is needed. This is an evaluation shortcut; production routing still has no
access to the reference. The audit alone cannot recover the total baseline
tokens or the number of gains. Run the baseline on the other rows for those
quantities. Carpool already has related disagreement-based certification.

Five full-source calls sufficed to audit all 61 checked pairs. They identified
two regressions, code-22 and code-31. On code-32, code-33 and code-58 both paths
were wrong. None of the first 16 pairs exposed the regressions. Requiring two
views to agree kept 20 of the 23 commitments, including all five mistakes.
Confidence at matched coverage kept 20 commitments including four mistakes.
Both retained the two regressions. These controls rule out interpreting smaller
coverage as better detection of dangerous errors.

## Sources and reproducibility

OpenAlex searches on December 7, 2026 used “contrastive information retrieval
query biased summarization negative pseudo relevance feedback passage selection”
and “code search query focused source code summarization discriminative lines
distractors contrastive learning CoSQA”. The CoSQA paper describes annotated
web search queries paired with Python code. CoCoSoDa studies learned contrastive
representations. A recent code-search benchmark highlights label noise and the
limited scope of binary relevance. This pilot uses existing labels and measures
relevance judgments, which are a proxy for one step of a coding workflow.
A class-conditional conformal gate and multi-view agreement both have established
precedents. This search and the experiment cannot establish publication priority.
[CoSQA](https://arxiv.org/abs/2105.13239) ·
[CoCoSoDa](https://doi.org/10.1109/icse48619.2023.00185) ·
[Beyond Retrieval](https://arxiv.org/abs/2605.04615) ·
[Conformal prediction](https://arxiv.org/abs/2107.07511)

Use the pinned development file (SHA-256
`247d48d6072f122cdd16b38974d50bc3253d80d42c3ca89790df3a7a28627cad`) and
the MS MARCO MiniLM checkpoint at revision
`233902d25c440f23af6f7d6e94d2946bac0bee0a`. The Qwen server uses the settings
in PROTOCOL.md on port 19092. The first attempts compared integer labels with a
string and therefore mis-scored the references. All retained generative rows
were run again with type-checked integer references and explicit predictions.
No scores from the faulty runs contribute to this report.
[Data](https://huggingface.co/datasets/gonglinyuan/CoSQA/tree/a5772f61e33ef938bcd28df338f2258558d53f22) ·
[Cross-encoder](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/tree/233902d25c440f23af6f7d6e94d2946bac0bee0a)

```sh
python -m bench.optimizer_lab.contrastive_code cosqa-dev.json > initial.jsonl
python -m bench.optimizer_lab.contrastive_code cosqa-dev.json --ablation > ablation.jsonl
python -m bench.optimizer_lab.contrastive_code cosqa-dev.json --full-after 16 --count 151 > expansion.jsonl
python -m bench.optimizer_lab.relevance_cascade cosqa-dev.json /path/to/msmarco --views > encoder.jsonl
python -m bench.optimizer_lab.contrastive_code cosqa-dev.json --count 151 --regression-audit encoder.jsonl
cat initial.jsonl expansion.jsonl > expanded.jsonl
python -m bench.optimizer_lab.cascade_report expanded.jsonl encoder.jsonl --arms full
```

## Removing query and source propensities

The split-view gate retained every local mistake. Agreement can survive a shared
bias toward generic questions or code. An alternative hypothesis models the
cross-encoder logit as f(q,s)=a(q)+b(s)+h(q,s). A four-term difference against
fixed neutral inputs cancels both additive terms identically. The remaining
interaction is h(q,s)−h(q,s0)−h(q0,s)+h(q0,s0), so the neutral inputs can still
distort it. Use q0="python" and s0="def function(): pass", chosen before scoring
the neutral pairs. The constant cancels when calibrating a cutoff or p-values.
Compare subtracting query propensity, source propensity, both or neither.
Recalibrate each on the original 51 pairs. Count encoder input separately for
each required pass. Use the complete measured generator fallback for comparing
regression sets and generative tokens on the same 61 development rows. This is
a diagnostic of an additive-bias assumption, with no causal claim about the
model internals.

The code-focused Qwen2.5-Coder 1.5B Q4 agreed with the reference on three of the
five local mistakes, adding code-33 to the regression set. The audit covers all
possible regressions for these 61 pairs under deterministic fallback. Only those
five coding-model judgments were measured, so coding-model accuracy and token
savings across the 61 pairs are unknown.
[General model audit](results/relevance-regression-qwen.jsonl) ·
[Coding model audit](results/relevance-regression-coder.jsonl)

All six source selections use the same short binary prompt. The full view preserves
nonblank lines in order. The 16-pair pilot contained ten positive references.
Always saying yes passed ten, and always saying no passed six. Per-pair differences
matter even when two arms have the same number correct. The first 16 included
only functions with a detectable docstring. All 61 eligible development functions
also had a detectable docstring. Performance on undocumented functions, other
languages, developer time saved, and frontier subscriptions is unmeasured.

The first 16 full-source requests used 2,749 tokens and passed ten checks.
With the local commitment rule and the same fallback, the cascade used 1,436
generative tokens plus 2,080 encoder input tokens and passed 12. There were
no lost full-source checks in those 16. Signature fallback by itself passed
nine at 1,273 tokens. With the cascade it passed 13 at 713 generative tokens
plus the encoder work. The always-local encoder also passed 13 without
generation. This pilot misses the 90% quality floor in every case and its
zero-regression result reversed on expansion.

The full-source encoder also processed 6,046 tokens in 51 calibration examples,
19 positive and 32 negative. This one-time labeled setup is additional to per-task
inference. The full expanded run processed 7,687 encoder tokens in deployment
before any generative fallback. Extra docstring/body passes have their own
calibration and inference costs. Timing was affected by concurrent benchmarks.
[Encoder measurements](results/relevance-views-dev.jsonl)

Run the interaction ablation with the same encoder and data. To report a
single interaction policy over the complete matched baseline use:
```sh
python -m bench.optimizer_lab.relevance_interaction cosqa-dev.json /path/to/msmarco > interactions.jsonl
python -m bench.optimizer_lab.cascade_report expanded.jsonl interactions.jsonl --arms full --encoder-arm both
```

The source-only subtraction isolated the more promising term. The original
gate committed on 23/61, with five wrong local decisions. Subtracting the
neutral query's response to the actual code let the gate commit on 24/61,
with two wrong. Both errors had already been replayed through the two Qwen
models. The general model correctly answered one of them, code-22. The coding
model correctly answered both, code-22 and code-33. Subtracting the query-only
score instead left four errors among 21 commitments. Subtracting both terms
gave the same two errors as source-only at the same coverage and raised
encoder use to 15,984 tokens from 14,966. These are development ablations.
The reduction in wrong local commitments was measured on the same dataset
that motivated the hypothesis. [Per-query interaction rows](results/relevance-interactions-dev.jsonl)

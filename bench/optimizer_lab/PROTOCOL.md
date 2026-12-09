# optimizer research loop

## acceptance bar

A candidate must reduce uncached input plus output tokens per accepted task by at least 25%
against the strongest affordable comparison that preserves the required quality on a separate
final set. Require a positive paired 95% interval and zero observed checked regressions against
every comparison that passed the same checks. Require the candidate to pass the quality floor in
each workload family, with no more than 5% overhead in unaffected families and no material latency
regression. Report total tokens, cache hits, calls, latency, failures, retries, and accepted tasks.
Use task or document blocks for resampling. When observations are too few, report per-block
results and defer the claim. An observed regression-free run establishes a result on that sample.

The broader claim needs independent workload families, including grounded QA, checked coding
tasks and dependent work or no-overlap controls, plus different model families. Compare against
unmodified Carpool, independent calls, and applicable and reproducible external methods. Keep
warm-cache execution separate from a cold run. Record exclusion reasons, comparable
implementations, and what still needs calibration on frontier clients. The bar is relative to
the tested workloads and baselines.

## candidate cards before evaluation

- **Whole-window deduplication.** If the same context is copied into several tasks, send it once.
  This is a strong simple baseline on aligned windows and should save little on distinct windows.
  Test the shared-context prompt against current Carpool on the same passages.
- **Ordered passage sharing.** If distinct task windows overlap, transmit the union of complete
  passages and attach an ordered list of passage references to each task. The original task
  window can be reconstructed from the map. A reference-scope or retrieval error would still
  reduce quality. Test on staggered windows, with independent windows as a control.
- **Passage ranking.** If a question rarely uses more than one passage, select the two passages
  with the highest lexical overlap. This can save more even when windows do not overlap, and
  should fail when lexical evidence picks a distractor. Test against the full-window methods
  with the same checks and count retries.
- **Prefix caching.** If repeated attention work is the issue, share cache state between calls.
  This can reduce execution cost with the same visible prompt. Test warm caching separately
  and count cache reads rather than treating reuse as lower total token use.

## first pilot

Use the public SQuAD 1.1 development sources with three controlled window layouts. The
questions and gold answer annotations are original. The windows are synthesized from neighboring
article paragraphs. Each block contains four questions with the original answer paragraph
present. Select disjoint article pools before running either split. Use a single local model with
deterministic decoding and cache disabled. Use exact normalized match, include verifier-triggered
fallbacks, and report any model failure even if the answer appears in an input passage.
Treat this small pass as a mechanism test. It cannot satisfy the broad acceptance bar.

## related evidence consulted on 2026-12-07

Searches used OpenAlex for recent related work and arXiv for original papers. The four initial
queries were “large language models batch prompting shared context multi question”, “large
language model approximate prompt deduplication overlapping context compression”, “large language
model serving shared context cache RadixAttention CacheBlend”, and “LLM batching accuracy multi
question independent tasks”. OpenAlex was filtered from 2024 onward and limited to the first
five records per query. Followed primary records for known foundational papers separately.

- Batch prompting reduces repeated per-request material, and the number of tasks per prompt
  affects quality. Shared-context QA has also been directly evaluated. [Batch Prompting](https://arxiv.org/abs/2301.08721) · [Multi-question QA](https://arxiv.org/abs/2509.21732)
- Merlin implements byte-exact prompt chunk deduplication. Its paper describes a set over
  complete chunks as an equivalent reference primitive. Exact deduplication is prior work and
  will serve as a comparison. [Merlin, sections 3 and 4](https://arxiv.org/abs/2605.09990)
- Prompt Cache, CacheBlend, and Hydragen reuse inference computation. Their latency results
  cannot be treated as token savings from a rewritten prompt. [Prompt Cache](https://arxiv.org/abs/2311.04934) · [CacheBlend](https://arxiv.org/abs/2405.16444) · [Hydragen](https://arxiv.org/abs/2402.05099)
- LLMLingua-2 learns what content to discard. The first pilot uses lightweight lexical ranking
  as a baseline for this mechanism. An LLMLingua-2 comparison remains outstanding. [LLMLingua-2](https://arxiv.org/abs/2403.12968)

## second search and revisions

A second OpenAlex search used these queries from 2025 onward, limited to five results each.
“lossless prompt compression overlapping passages shared evidence multi query language models”,
“prompt compression recover on demand context retrieval language model verifier adaptive”,
“LLM batch prompting response verification adaptive grouping accuracy optimization”, and
“performance regression independent tasks paired benchmarking LLM prompt optimization”.
The titles came from the index. The sources below were checked against their primary pages;
the routing and grouping comparison remains to be reproduced.

- CliqueParcel is directly relevant to grouping for efficiency and faithfulness. RoBatch
  jointly chooses batch size and model through a predicted cost-utility trade-off.
  Scheduling heuristics and adaptive group size are therefore comparisons in their own right.
  [CliqueParcel](https://arxiv.org/abs/2402.14833) · [RoBatch](https://arxiv.org/abs/2605.28268)
- SARA studies selective adaptive retrieval with compression. Retrieval-and-recovery
  needs a comparison when evaluating whether a compact answer can be repaired.
  [SARA](https://aclanthology.org/2026.acl-long.661/)

The final quality floor for any claim is at least 90% acceptance in each scoped family and zero
new failures on checks passed by the corresponding strong comparison. A model that gets zero
accepted answers cannot establish economy from its token totals. The pilot results below can
guide choice of mechanism but cannot qualify a policy.

### Pilot reproducibility

Use SQuAD 1.1 development data (SHA-256
`95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9`).
Use llama.cpp b13045 with one slot and the same thread, context, seed, and decoding settings for
each arm. The runtime and model weights can be obtained from their primary repositories.
[SQuAD data](https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json) ·
[llama.cpp b13045](https://github.com/ggml-org/llama.cpp/releases/tag/b13045) ·
[Qwen2.5 0.5B Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) ·
[Qwen2.5 1.5B Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9)

```bash
llama-server -m model.gguf --host 127.0.0.1 --port 19091 \
  --threads 2 --threads-batch 2 --ctx-size 8192 --parallel 1
python -m bench.optimizer_lab.shared_context dev-v1.1.json \
  --blocks 1 --constrained --short --arms individual grouped dedup guarded lexical > dev.jsonl
python -m bench.optimizer_lab.score dev.jsonl --against dedup --layout overlap
```

The unconstrained 0.5B development run was stopped after its first aligned block. All five arms
accepted zero of four answers, and every batch arm needed four fallbacks. For the next development
run, use the larger 1.5B model, prefer questions with short annotated answers, and apply the same
schema-constrained decoding to every arm, including the individual fallback. These three changes
move together in the pilot. They do not identify which change caused the quality difference.

## response to the first pilot

The identical-window result matched whole-window deduplication. On the staggered window,
simple lexical passage selection was cheaper than preserving every passage, at the same observed
acceptance. The next comparison replaces term overlap with BM25 and tests a fixed score-margin
rule that keeps one passage when the first scores at least 1.0 and leads the second by at least
50%, or retains two otherwise. The comparison uses the same checks and full-window fallback.
A wrong grounded substring can still pass a first-stage check. Compare against paired gold
and do not tune the score margin on the final set.

Matched coding tests use three existing pinned Carpool literal-repair fixtures.
Each arm receives the same numbered source windows and repair locations. Model proposals
are limited to one typed literal per task and must pass the original behavioral check.
A successful outcome qualifies only the scoped repair, with no inference about arbitrary edits.

Compare a cold and warm individual prefix on identical prompts. Reset the sole llama-server
slot at the start of each arm. The difference in reported cached tokens distinguishes reused
computation from fewer submitted tokens.

## packing oracle

With groups of at most four tasks, enumerate feasible subsets and minimize their combined
rendered prompt size. For remaining tasks `R`, consider each group `G` that contains the first
task in `R`, then charge `bytes(G) + optimum(R - G)`. This enumerates each partition up to group
ordering. Weighted union of evidence is a submodular surrogate, but this test uses actual
rendered bytes in the partition objective, including markup and references. The byte optimum
is conditional on the renderer, available group sizes, and the known independence of the tasks.
It says nothing about model quality, latency, or tokenization. [Submodular costs and constraints](https://arxiv.org/abs/1311.2106)

In the development set, the exact oracle used 79,720 prompt bytes across 36 tasks, versus
97,906 for contiguous groups and 88,286 for one greedy pass. Greedy with 24 deterministic
restarts reached the same optimum in all three cohorts. That removes exact partition search
as the next promising source of gain on these inputs.

## staged repair hypothesis

Give the model a small slice around the declared edit location, apply only a typed literal
proposal, and accept it only if the independent behavioral check passes. For each unresolved
task use the same full prompt and decode settings as the individual control. With deterministic
decoding, isolated edits, stable fixtures, and identical checks, every task solved by the
individual control also passes the measured check in this cascade. The proof covers the
specified checks. Defects outside those checks and nondeterminism remain empirical questions.

Let the first call cost `u` tokens, the individual full call for task `i` cost `c_i`, and the
probability its first attempt clears the gate be `p_i`. Expected token savings under fixed
full-call costs are `sum_i(p_i * c_i) - u`. The probabilities need no independence assumption
for this expectation. Latency and risk of accepting an incomplete repair require separate
measurements. The worst token overhead if every speculative answer fails is `u`, which
gives a way to cap the exploratory call. Before promoting a gate, measure its false accepts
and feasibility on a larger independent set. Scoped retries and test verification are prior
mechanisms. This pilot measures their interaction with the shared layout.

## interpreting sparse or repeatedly inspected results

If independent evaluation cohorts each offer a meaningful chance to observe a regression,
zero events in `n` such cohorts gives the one-sided 95% upper bound
`1 - 0.05 ** (1 / n)` for the chance of any regression in a cohort. It takes 299 such
cohorts with zero observed events to bring that bound below 1%. A single article or
a set of highly correlated variants cannot support a claim at that resolution.

The fixed-sample interval in the lab is descriptive for development runs. If future
evaluation stops when a bound crosses the target, use an analysis designed for repeated
looks and keep model and candidate selection outside the evaluation stream.
[Time-uniform confidence sequences](https://arxiv.org/abs/1810.08240)

The five invalid edits in the first staged run suggest isolating representation failure.
For the next matched coding trial, use `--typed` in both arms. Expose the type of the planted
literal and constrain the model to emit a JSON scalar of that type. Convert it back to a
Python literal before running the existing edit gate. This is a separate condition from
the original string-valued schema. It changes neither the requested behavior nor the
checks. If validity improves while behavioral checks still fail, treat that as a model
or task difficulty problem and keep cost per accepted repair undefined.

Structured output can itself affect model accuracy. Apply any output constraint to both
arms of the same experiment and report it with the model settings.
[Study of format restrictions](https://arxiv.org/abs/2408.02442)

To reproduce the warm prefix check, start llama-server with one slot and
`--slot-save-path /path/to/private/slots` so its reset endpoint is enabled.
Then run `python -m bench.optimizer_lab.prefix_cache dev-v1.1.json --port 19091`
with the same model. Keep the warm rows separate from a cold deployment estimate.

A different mechanism to test next is selective field repair. Existing extraction retries
resend a record after a validation failure. Guardrails has field-level reasks, so that
mechanism belongs in the comparison. A candidate would need to show whether independent
field certificates and a dependency graph let it skip more work while still passing
record-level checks and preserving cross-field consistency.
[Guardrails reask implementation](https://github.com/guardrails-ai/guardrails/blob/main/guardrails/actions/reask.py)

## cache-aware evidence selection

A query-specific short context can reduce total tokens and still prevent prefix reuse.
For identical input windows, take the union of each query's ranked passages and preserve
the original order. Test that common shortened prefix against warm reuse of the full
context, with the same four queries and checks. The cost hypothesis is that shrinking
the common prefix reduces the one cold prefill while retaining warm prefix hits across
the remaining requests. Check every answer against the same key. Losing relevant
evidence for even one query defeats the same-quality claim. This first mechanism test
does not apply across projects or to requests with different source windows.

For the local LLMLingua-2 comparison, install `llmlingua==0.2.2`, CPU PyTorch, and the
checkpoint specified in the results in an isolated environment. Keep the upstream
`bert-base-multilingual-cased` substring in the checkpoint directory name. The package
uses it to select WordPiece handling. Use `--llmlingua-model` with that local directory
and select the `llmlingua` arm. Count compressor latency alongside requests and
retries. Main-model tokens are distinct from compressor work.

## tool definition projection

When the decoder already enforces a tool's output schema, compare transmitting its definition
as pretty JSON, minified JSON, concise typed prose, or prose with structural types kept
only in the decoder. Keep the same function and field descriptions, names, order, and
defaults in every arm. Reconstruct the function name from the single known tool and apply
the same output schema in every arm. Score each argument against the original annotation.
No benchmark tools are executed.

Use the repository's BFCL simple subset, restricted to one tool and scalar required parameters.
The repo's dataset omits optional arguments from the annotations. The final protocol therefore
asks for required arguments only and uses the same restricted decoder schema in every arm.
The exploration run with optional arguments allowed is separate evidence. Whole schema
constrained generation and compact schema instructions have related prior work. The test
asks how much payload can be removed while keeping given argument quality.
[BFCL](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard) ·
[XGrammar](https://arxiv.org/abs/2411.15100) ·
[Efficient Guided Generation](https://arxiv.org/abs/2307.09702)

## scheduling without rewriting prompts

The next candidate changes the dispatch order of ready stages under a one-slot cache.
It ranks a bounded set of paths by cumulative uncached prompt tokens. For consecutive
requests with token sequences `a` and `b`, charge `len(b) - lcp(a, b)`, where `lcp`
is the length of their longest common prefix. This is a cache-work proxy under exact
single-slot reuse. The beam explores five steps with width 24. Compare with arrival
order, longest-prefix-first, shortest uncached work first, a two-step lookahead, and an exact dynamic-programming
oracle for small cohorts. For the oracle, a completed-stage set and the most recent
stage suffice to determine all future costs under this simulator.

Use the same inputs, dependency graph, and dispatch-lag cap of eight in every arm.
Only ready stages can be sent, and a stage cannot be delayed more than eight
dispatch positions past its arrival index. Test independent, cross-family, and
within-family dependencies. Track prefill work and a P95 completion-work proxy, with
32 fixed decode units per stage. The first run uses controlled generated DAGs and
does not measure real latency or model quality. Only promote an arm to local inference
if it substantially beats practical prefix-aware comparators in development. A
serving backend that keeps several prefixes can erase the opportunity.

On 2026-12-07 an OpenAlex search used “large language model prefix cache scheduling task
dependency DAG request ordering affinity”, “large language model prefix reuse cache aware
agent workflows dependent requests Preble”, and “precedence constrained scheduling minimum
setup family change topological ordering”. Checked primary abstracts for FATE, SAGA,
Fairway, SGLang, and Preble. Cache affinity, workflow-aware planning, downstream lookahead,
and fairness all have prior work. Longest-prefix-first and two-step lookahead here are
local comparison policies. They do not reproduce the distributed systems in those papers.
[FATE](https://arxiv.org/abs/2605.07238) · [SAGA](https://arxiv.org/abs/2605.00528) ·
[Fairway](https://arxiv.org/abs/2611.02082) · [SGLang](https://arxiv.org/abs/2312.07104) ·
[Preble](https://arxiv.org/abs/2407.00023)

## Literal bindings and residual fields

Test whether a model can focus on the residual arguments after a deterministic binder
recognizes explicitly named scalar values. The binder requires an exact field label
with one occurrence, then a colon, equals sign, “is”, or “of” followed by a scalar.
Repeated or unrecognized labels go to the model. This is a conservative syntactic
heuristic applied to natural language. It carries no guarantee about whether the
literal is intended as the supplied argument. Check witnesses against the independent
BFCL annotations without feeding those annotations to either route.

Compare the concise typed tool prompt with two further arms. An exact-first arm skips
generation when all fields are bound and calls the usual full prompt for a partial
binding. A residual arm makes the same complete bypass and asks for only unbound
arguments in partial cases. Reassemble and validate the full record, with full
generation if the residual is invalid. No tools are executed. Include cases without
usable bindings and measure the binder's full-population coverage before interpreting
savings on the enriched comparison. Whole-record exact extraction is an existing
technique. Partial field retries are also prior work. This pilot probes the different
decision to project independently recognized literals out before a first model call.

## Warm revisions as document references

A warm prefix can make earlier snapshot tokens cheap while leaving the entire current
snapshot in the uncached suffix. Test whether a typed list of live passage references
and new text can keep that prefix warm and shorten the suffix. Reconstruct the
latest document byte-for-byte from ordered references. Explicitly exclude withdrawn
passages in the prompt. Recovery by the host is exact, but correct interpretation
by an LLM is empirical.

Use existing SQuAD questions and answers from a short three-paragraph snapshot. The
first step primes the actual cache with a stored document and a minimal acknowledgment.
The second asks one question about a current document. Keep both steps in token and
latency totals. The revision is controlled by replacing a paragraph, and the question
asks about either the new or an unchanged paragraph. Repeated and unrelated documents
act as controls. Use the same strongest comparators in each arm, including sending
only the latest document, exact deduplication, and a standard unified diff. The
candidate bypasses the reference layout for fully unrelated documents. Use only a
development cohort to triage this hypothesis before touching the reserved pool.

On 2026-12-07 an OpenAlex search used “large language model temporal document revision
prompt cache snapshot diff conversation”, “LLM agent incremental context compression
tool output diff reference document version KV cache”, and “delta encoding changed long
document prompt context language model inference”, reviewing the first six records each.
Leyline proposes inference-cache operations for edited agent histories. Self-GC handles
explicitly managed agent context. ContextPipe treats request assembly as a query-plan
problem and accounts for the byte-sensitive cache. Delta Tokenizer reduces CPU work when
tokenizing a session suffix. These comparisons establish prior work on edited histories,
cache reuse and context assembly. The test here is limited to textual references for
versioned documents and uses an unmodified local inference backend.
[Leyline](https://arxiv.org/abs/2606.01065) · [Self-GC](https://arxiv.org/abs/2607.00692) ·
[ContextPipe](https://arxiv.org/abs/2609.00749) · [Delta Tokenizer](https://arxiv.org/abs/2610.19801)

For the development expansion, compare references with the whole latest snapshot
and two-passage BM25 from that snapshot. Include both controls in the full-session
totals for every arm. This tests whether references continue to pay off when a
practical baseline can drop passages from the current revision. Use three
development cohorts and keep the disjoint final articles untouched. Use a second
local model where possible to separate model failures from layout-specific losses.

## Behavior probes for choosing a repair

Generate a finite set of single-site Python edits and run each against the public
examples. Record enumeration coverage before involving a model. Among cases with
several surviving behaviors, let the model evaluate a short concrete input from
the problem specification. Choose inputs by how well their outputs partition the
surviving patches. Only the problem description and the input are needed for this
model call. Compare with test-only selection, model selection given the edit
options, and ordinary repair. The model must never see the independent checks.

For `n` surviving patches, a probe splits them into cells of sizes `n_i`. Order
probes by worst-case residual size `max(n_i)`, then by `sum(n_i**2) / n`, the
expected residual size under a uniform patch prior. Repeated probes can identify
a patch only within the tested observations. Agreement with a prediction gives
no proof that the patch satisfies the original contract. Count probe execution,
unresolved choices, and any fallback in the end-to-end comparison.

Use the Python HumanEvalFix examples as visible tests and its separate test
field for the initial enumeration audit. Partition by stable task-ID hash,
with the reserved half excluded from development. Include benchmark rows where
the buggy program already passes the examples in the coverage counts. That
case cannot supply a failure signal for an example-driven repair route. Use
WASI for running edits with a fuel budget, a bounded memory store, and a
read-only standard library. The official EvalPlus extensions are an additional
quality comparison for later experiments.

On 2026-12-07 OpenAlex searches used “automatic program repair oracle guided active
query selection candidate patches distinguishing inputs behavior”, “large language
model automatic program repair differential tests candidate patch selection oracle
overfitting”, and “program synthesis active learning distinguishing input output
examples version space information gain”. Reviewed the first five results per
query and checked primary records. Prior work covers interactive repair, automatic
test generation, patch overfitting, input reduction, and selecting informative
inputs. The experiment asks whether asking a model for isolated behavior can save
calls or tokens on checked repairs. The general query-selection idea is established.
[Human-in-the-loop repair](https://doi.org/10.1109/tse.2023.3305052) ·
[Poracle](https://doi.org/10.1145/3625293) · [Input reduction](https://doi.org/10.1145/3744916.3787760) ·
[Significant inputs](https://arxiv.org/abs/2006.12638) ·
[Neural Program Synthesis with Query](https://arxiv.org/abs/2205.07857) ·
[HumanEvalFix](https://arxiv.org/abs/2308.07124)

For reproducibility, the Python dataset is from HumanEvalPack revision
`9a41762f73a8cb23bb5811b73d5aab164efcf378`. Export the `python` test split
as JSONL in original row order, using sorted keys and UTF-8 preserving non-ASCII
characters. The pilot used the two Hugging Face dataset viewer pages at offsets 0
and 100. The runner checks SHA-256
`71e2b6b09e2bac6e8b5f5b2786deb782c71650b8c43589beda942b8fc5e56f26`.
Use the CPython WASI archive `python-3.15.2-wasi_sdk-33.zip` with SHA-256
`b8a63559c56760bbdc310dedb74fd69d10bcbafae26b705bea0ad353ad256888`
and the optional `wasmtime==46.0.1` Python package. Point `--runtime` at
the extracted archive. Code runs inside that runtime with no writable
preopens or host environment inherited. The lab restricts model output to
choosing from bounded deterministic patches.
[HumanEvalPack](https://huggingface.co/datasets/bigcode/humanevalpack/tree/9a41762f73a8cb23bb5811b73d5aab164efcf378) ·
[CPython WASI archive](https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.15.2) ·
[EvalPlus extensions](https://github.com/evalplus/humanevalplus_release/releases/tag/v0.1.10)

```bash
python -m bench.optimizer_lab.repair_probes humanevalfix-python-viewer.jsonl \
  --runtime python-wasi --limit 12 > repair-coverage.jsonl
python -m bench.optimizer_lab.repair_probes humanevalfix-python-viewer.jsonl \
  --runtime python-wasi --limit 4 --port 19092 > repair-probe-pilot.jsonl
```

The next development ablation adds `--boundaries`. It tries numeric values
implied by the other arguments, such as a sequence length or two numeric
elements' distance. It also lets the model abstain on a probe outside the
documented domain. Keep the patch menu, test oracle and enumeration unchanged.
Charge a second request if the predicted output does not select exactly one
patch. The existing final pool remains untouched.

```bash
python -m bench.optimizer_lab.repair_probes humanevalfix-python-viewer.jsonl \
  --runtime python-wasi --limit 4 --port 19092 --boundaries > repair-boundary.jsonl
```

# development results

The first cycle located two failure modes and established comparison code. No tested proposal
has passed the research goal in the [protocol](PROTOCOL.md). These are development results.
The held-back article pool remains unused.

## Cold QA pilot

Qwen2.5 1.5B Q4_K_M ran locally with constrained structured output in every arm.
Each table cell shows accepted answers out of four, followed by tokens including retries.
No prefix reads were reported. The four questions differ between layouts.

| layout | individual | repeated-context grouping | whole-window references | guarded passage references | lexical top two |
| --- | ---: | ---: | ---: | ---: | ---: |
| identical windows | 3, 3466 | 3, 4182 | 3, 1056 | 3, 1056 | 3, 1080 |
| overlapping windows | 3, 3904 | 2, 5675 | 3, 4695 | 3, 2666 | 3, 2027 |
| disjoint windows | 3, 3492 | 2, 5251 | 4, 4977 | 2, 5251 | 2, 2475 |

- Identical windows. Guarded references used 74.7% fewer tokens than repeated-context
  grouping and matched whole-window references exactly. The stronger alternative eliminates
  the apparent advantage.
- Overlapping windows. Guarded references used 43.2% fewer tokens than whole-window
  references at identical acceptance. Lexical top two passed the same three cases with
  2,027 tokens, 24.0% fewer than guarded references.
- Disjoint windows. Lexical top two used fewer tokens and failed two items that
  whole-window references answered correctly. Guarded references chose the original
  grouped encoding and had the same checked outcome as that arm. Whole-window references
  changed where the evidence appeared even though there were no exact duplicate windows.

The earlier off-the-shelf 0.5B format pilot finished only the identical-window block.
It got zero accepted answers in five arms, so resource per accepted task was undefined.
The 1.5B rerun also changed the answer format and preferred short answers. It therefore
does not isolate differences caused by model size.

Aggregate rows: [0.5B](results/qa-qwen05.jsonl) · [1.5B](results/qa-qwen15.jsonl).

## Packing by shared evidence

An exact byte-minimizing partition used 79,720 bytes across three 12-task development
cohorts. This was 18.6% below contiguous groups and 9.7% below one greedy pass. A
multi-start greedy baseline reached the same optimum in all three cohorts. This is a
rendering result without inference or quality measurements. It points away from
larger search budgets as the main target here. Simulated annealing from statistical
physics is another way to search difficult partitions. It cannot beat the exact
byte objective on these same cohorts. [Aggregate rows](results/packing.jsonl) ·
[Optimization by Simulated Annealing](https://doi.org/10.1126/science.220.4598.671)

## Next experiments already prepared

- Run the same evidence layouts on pinned coding-repair fixtures.
- Measure cold versus warm prefix reuse with the same model input and external checks.
- Compare lexical ranking and shared term coverage against the published LLMLingua-2
  compressor. Selection based on fewer bytes is a hypothesis. Qualification depends on
  checked model results, retries, and measured end-to-end usage.

## Literal repair baseline

The three planted bugs failed their behavioral checks. Restoring each reference literal passed
the corresponding check. Qwen2.5 1.5B then accepted zero repairs in every arm, including the
individual control. The small-slice cascade attempted six edits across its first and recovery
passes. Five proposals did not satisfy the allowed edit format and the one allowed edit failed
its behavioral check. It used 3,787 tokens versus 3,008 for individual calls. With zero accepted
repairs in both arms, cost per accepted repair is undefined. Retest both arms on a different
model before attributing this to the choice of evidence layout.
[Aggregate rows](results/repair-qwen15.jsonl)

The first warm-cache attempt needed llama-server's `--slot-save-path` option to use the reset
endpoint. In the first LLMLingua-2 attempt the package's public tokenizer download was denied by
the network proxy. The retry uses the exact artifact reconstructed from a public tokenizer
mirror and validated against the SHA-256 embedded in tiktoken before setting up the local
compressor.

The same repair comparison on SmolLM2 1.7B Q4_K_M also solved zero tasks in both arms.
The staged run made three valid edits across both passes, and all failed the checks.
The result separates a syntactically valid edit from a correct repair. A typed-output
comparison is specified separately to test the representation hypothesis.
[SmolLM2 aggregate rows](results/repair-smol.jsonl) ·
[SmolLM2 checkpoint](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF/tree/2d4a76a30b4af41ecd395c35725ac11688d4cfe4)

Qwen2.5-Coder 1.5B Q4_K_M likewise solved zero repairs with the string-valued output
schema. The individual and small-slice cascades used 3,008 and 3,777 tokens respectively.
The next diagnostic keeps this model fixed and constrains the scalar type in both arms
before drawing conclusions about the repair mechanism.
[Aggregate rows](results/repair-qwencoder.jsonl) ·
[Qwen2.5-Coder checkpoint](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/tree/f86cb2c1fa58255f8052cc32aeede1b7482d4361)

## Warm prefix comparison

The same four individual prompts and the same three accepted answers yielded 3,466
total tokens in both runs. The warm arm reported 2,470 cached input tokens and 996
uncached input plus output tokens. The cold arm reported 3,466 uncached input plus
output tokens. Observed wall time was 13.4 versus 39.5 seconds on this local setup.
The previously best shared-window layout used 1,056 uncached input plus output tokens.
It sent fewer total tokens but was 6.0% above the warm individual arm on the primary
resource count. This is local cache accounting, with no inference about provider prices.
[Aggregate rows](results/prefix-cache-qwen15.jsonl)

## Typed coding follow-up

With Qwen2.5-Coder and the scalar type constrained in both arms, the individual route
produced three valid edits and passed one repair. The staged route passed the same
repair on its small first call, then retried the other two. Usage fell from 3,005 to
2,758 tokens, or 8.2%. Both arms missed two of three tasks, so neither met the quality
floor. Constraining the format made the outputs usable by the test harness and did
not make the remaining repairs pass.
[Aggregate rows](results/repair-qwencoder-typed.jsonl)

## Retrieval follow-up

On the staggered development block, two-passage BM25 accepted three answers using
2,027 tokens, including its retry. Shared term coverage accepted the same three
answers using 2,021 tokens. The margin rule used 1,019 tokens and lost an answer
BM25 got right. At this scale, term coverage saved 0.3% against BM25. The margin
rule saved effort by taking a larger quality risk and failed the paired quality gate.
[Aggregate rows](results/retrieval-qwen15.jsonl)

The published LLMLingua-2 multilingual BERT checkpoint at rate 0.5 used
4,001 main-model tokens with two full-window retries. Compression took 5.8 seconds
on this CPU. It accepted the same three answers as BM25 and shared term coverage.
Coverage used 49.5% fewer main-model tokens than this specific compression arm.
Plain BM25 was much closer and remains the strongest of those three on this
development block. This comparison covers one checkpoint, compression rate,
source representation, and model. [Aggregate rows](results/llmlingua-qwen15.jsonl) ·
[LLMLingua-2 checkpoint](https://huggingface.co/microsoft/llmlingua-2-bert-base-multilingual-cased-meetingbank/tree/5f0c82792b7ea14c6484e015b6a072009496b7f2)

## Shortening a warm shared prefix

The ranked prefix preserved three of the five shared passages. It reduced uncached
input plus output from 996 to 640 tokens, but lost one of the three answers the
full warm prefix got right. The resource reduction was 35.7% in absolute terms and
3.6% per accepted answer. The paired quality gate rejected it.
[Aggregate rows](results/ranked-cache-qwen15.jsonl)

## Exact extraction control

The existing mock compiled invoice extractor matched 92 of 120 synthetic records.
A template-matched extractor anchored the invoice or credit-note number, vendor,
and amount-due fields and matched all 120 with no model calls. This audit used the
observed template and therefore says nothing about unseen invoice formats. It does
show why comparisons on these fixtures must include an exact parser and why they
cannot establish that a model call optimizer beats the best available method.

## Tool definition projection

On eight BFCL development examples, each of the four required-only arms produced
all eight checked argument objects. Moving type information into the decoder
used 1,342 tokens versus 2,020 for pretty JSON, 1,627 for minified JSON, and 1,362
for concise typed prose. The improvement against typed prose was 1.5%. The earlier
optional-arguments exploration gave a similar token count for the projected and
typed prose arms, but minified JSON missed a case under that protocol. Keep these
runs separate. [Required-only rows](results/tool-schema-qwen15.jsonl) ·
[Optional-arguments exploration](results/tool-schema-optional-qwen15.jsonl)

## Cache scheduling in simulation

The 24-stage development set used 20 cohorts for each of three dependency layouts.
The five-step beam reduced prefill work against FIFO and two-step lookahead in all
three layouts. Against longest-prefix-first it used more prefill work in every
layout. The independent, crossing, and within-family totals were respectively
74,603 vs 64,977, 86,531 vs 83,441, and 61,960 vs 58,252. For the crossing layout,
the 8.9% gain against two-step lookahead did not survive the stronger comparison.
On the 12-stage set with an exact oracle, longest-prefix-first matched the oracle
on the independent layout and used 4.8% and 2.2% more work on the two dependent
layouts. These estimated workloads did not justify a real-model scheduling run.
Run `python -m bench.optimizer_lab.cache_schedule` to replay the simulation.
[Development rows](results/scheduling-dev.jsonl) · [Oracle rows](results/scheduling-oracle.jsonl)

## Residual tool arguments

The development audit found no usable literal binding in 51 of 61 cases, partial
bindings in six, and full bindings in four. The enriched 14-case pilot included
all cases with bindings and four without them. Qwen2.5 1.5B Q4 passed all cases in
all three arms. The concise prompt used 2,588 tokens. Exact-first bypass used
1,917, and field projection used 1,763, an 8.0% gain over exact-first. On the six
partial cases the gain was 13.0%, with the four selected no-binding controls using
736 tokens in all arms. Both exact arms avoided the four fully bound calls. No
residual retry occurred. This enrichment does not estimate deployment prevalence.
[Aggregate rows](results/field-projection-qwen15.jsonl)

## Document references with a warm prefix

On one development cohort with Qwen2.5 1.5B Q4, the reference layout passed three
of four checks versus two for all other arms, with no lost checks. It used 3,019
uncached input plus output tokens across both calls, 12.7% below the strongest
baseline at 3,460. The second calls alone used 919 vs 1,360 tokens. On the two
replacement cases, the best baseline by absolute cost was unified diff at 1,680
tokens vs 1,394 for references, with one and two correct answers respectively.
The reference arm failed the repeated-document check that every comparator also
missed. It used 1,055 tokens on the unrelated control, matching latest-only with
the same accepted answer. Observed total latency was 39.9 seconds for references
and 47.8 seconds for latest-only. The sample is too small to infer a timing gain.
The 75% acceptance rate misses the quality floor. The documents were controlled
revisions of public paragraphs, so ordinary editing workflows remain untested.
[Aggregate rows](results/document-revision-qwen15.jsonl)

On three development cohorts with the LFM2.5 1.2B Q4 checkpoint, references
passed 8 of 12 checks, matching two-passage BM25 in aggregate. References lost
the second start-replacement check and gained the third unrelated check.
Sending the latest snapshot passed 9 of 12. References used 14,089 uncached
input plus output tokens across both calls, 24.3% more than the 11,332 for BM25.
Latest-only used 13,140. The runtime reported only 453 cached input tokens for
references across all 12 cases, versus 302 for latest-only and 80 for BM25.
The LFM execution therefore did not reproduce the cache reuse of the Qwen pilot.
This run establishes a regression against both comparators on the same tasks.
[Aggregate rows](results/document-revision-lfm-dev.jsonl) ·
[LFM2.5 checkpoint](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct-GGUF/tree/8ed288026e23958ad9dfa92d53ed773a8eee7125)

A same-model Qwen follow-up used the two replacement layouts in each of two
development cohorts. Both controls passed one of four checks. References passed
three and retained the control's accepted check. Absolute end-to-end usage was
3,156 versus 3,616 uncached input plus output tokens for BM25, a 12.7% reduction.
The second calls alone used 790 versus 1,250 tokens. Savings per accepted answer
are sensitive to these small acceptance counts. The reference arm's 75%
acceptance still misses the floor. The cohorts include the original pilot's
replacement cases and the run covers neither held-out data nor a second model.
[Aggregate rows](results/document-revision-qwen-expanded-dev.jsonl)

## Behavior probes for choosing a repair

The first 12 Python HumanEvalFix development tasks produced 119 distinct
single-site edits. Six tasks had at least one patch pass the public examples,
and all six had at least one patch that also passed the independent tests.
That is 50% coverage on this sample before choice errors. The search did not
recover any of the four variable-misuse repairs in these tasks. The patched
variants are bounded by the enumerator, so results do not describe an arbitrary
repair model. These cases are separate from the existing Carpool literal fixtures.
[Aggregate rows](results/repair-probe-coverage-dev.jsonl)

The first probe attempts exposed two harness failures. The output callback failed
during runtime shutdown. Replacing it with temporary files resolved shutdown,
and a separate fuel trap still prevented some behavior captures. The runner now
uses a lighter observation format and checks the capture path at startup. The
initial all-fallback rows were harness diagnostics and are excluded from the
mechanism comparison.

On the four-case Qwen2.5 1.5B Q4 choice pilot with working capture, patch choice
passed three checks at 1,504 tokens. The zero-call route also passed three with
a different failed check. The behavior probe used 1,311 tokens, a reduction of
12.8% in total, but passed only two checks. Cost per accepted task rose from
501.3 to 655.5 tokens relative to patch choice. One case needed a second request,
and the first case regressed after the model chose the wrong behavior. A separate
prompt on that case asked whether order must be irrelevant. The model abstained
after 204 tokens, so that single diagnostic could not recover the case.
[Aggregate rows](results/repair-probe-qwen15-dev.jsonl)

Adding cross-argument boundary values and the domain-abstention option used
1,355 tokens for the same two accepted repairs. This was 9.9% below edit choice
in total and 35.1% above it per accepted task. The first independent check
still regressed. Neither probe variant cleared the quality gate, and the 12-case
audit establishes a separate coverage constraint.
[Boundary ablation rows](results/repair-boundary-qwen15-dev.jsonl)

With Qwen2.5-Coder 1.5B Q4 on the same four tasks, all three routes passed the
same three independent checks. The route that selected the first passing patch
used zero calls, edit choice used 1,508 tokens across four calls, and boundary
probes used 1,830 across six calls. The probes used 21.4% more tokens than edit
choice after charging the two additional requests. This result rules out a gain
from this boundary policy on either small model in the development sample.
[Coder ablation rows](results/repair-boundary-coder-dev.jsonl) ·
[Qwen2.5-Coder checkpoint](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/tree/f86cb2c1fa58255f8052cc32aeede1b7482d4361)

## Sparse decisions and label geometry

On 24 intent queries, predicting edits to a nearest-neighbor answer passed 4
checks at 1,225 tokens. Predicting every restricted answer passed 11 at 1,218
tokens. The full-catalog decoder with per-query hints passed 15 at 1,130
tokens. Pooling those hints lost three correct judgments. A separate, frozen
encoder graph experiment on 88 queries failed to outperform a random
permutation of label relationships. The strongest family-specific local controls
remained well below the 90% acceptance floor. [Protocol and results](RESIDUAL_LABELS.md)

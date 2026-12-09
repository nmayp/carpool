# Which decisions need a model?

A batch classifier often spends one answer per row even though its caller already
has a cheap prediction for each row. Suppose a batch has n rows, k prediction
errors, and at most m candidate labels per row. Given the predictions and k,
identifying the error positions and their alternatives takes at least
log2(binomial(n,k)) + k log2(m−1) bits in the worst case when all such patterns
are feasible. This counts information in an ideal code, not actual tokens.
For m=3, local top-three retrieval can also make the correct answer impossible.
Measure this quality ceiling before spending inference on compact encodings.

## Decisions fixed before the run

Use Banking77 and CLINC150. Sort records by SHA-256 of their public IDs. Reserve
the final half, use the first quarter as a reviewed example index, and the second
quarter as development queries. Candidate labels come from the closest three
distinct labeled examples using Carpool's existing TF-IDF index. Report the
fraction of development labels in the shortlist, top-one accuracy and label
coverage in the entire reviewed bank. Cases whose correct answer is absent stay
in the denominator. This is a local benchmark-specific split.

Run the first two six-row development batches per workload. Compare the zero-call
first neighbor, an ordinary full-catalog batch, a dense three-choice batch and
a residual batch that returns only corrections to the first option. Use the same
shortlists and row order for both restricted arms. Count parse failures and all
input and output. If a candidate misses the 90% acceptance floor, keep the final
half sealed. Inspect which correct answers the model changes and which wrong
answers it repairs. A high abstention rate alone can make the format look cheap.

A competing proposal is to skip a row if its nearest three examples all have the
same label. The oracle assuming every unskipped row is correct gives a bound for
this routing policy. Test it across the whole development quarter. It can reduce
input while sparse output alone cannot. A second bound tests the maximum savings
obtainable by deleting all generated output while leaving the dense input intact.

## Revision before the second local run

The top-three coverage audit yielded 32/38 for Banking77 and 11/50 for CLINC150.
For CLINC150 only 20/50 labels even occurred in the reviewed bank. Decouple
the visible suggestions from the allowed answers. Keep the same full catalog
grammar in three arms. Compare the full printed catalog against a grammar-only
prompt, and against three advisory labels per row. In the revised advisory arm
include both (a) the closest reviewed example's label and (b) labels ranked
by BM25 of the words in their public names. This permits suggestions unseen
in the bank. Always permit every catalog label. A deterministic retrieval-only
control and per-row hint coverage diagnose how much semantic work remains.
Avoid quoting a token win against the printed catalog until the grammar-only
control passes the same checks. Local llama.cpp does not charge the separately
transmitted grammar as prompt tokens. Record serialized schema bytes for the
new arms. The full-catalog grammar is identical across those three arms.

## Batch as a shared dictionary

Consider a different information channel. Expose one *unordered* dictionary of
labels proposed for the entire batch. The grammar still permits all labels.
This removes the association between each suggestion and the row that proposed
it. A row can borrow a label retrieved for another row. Let H_i be its own
suggestions. The shared dictionary contains union(H_i). Its exact coverage gain
is the number of rows whose correct label belongs to that union but falls
outside H_i. This is purely an opportunity bound. Unrelated hints could distract
the model, and a larger dictionary could lose the savings from eliminating
repetition. Compare with row-specific suggestions and the grammar-only control.
Use the same four development batches and catalog grammar. Score hints for the
entire development quarter as a diagnostic, with the last partial batch kept.

## A displacement field on the label graph

The union of all six model arms and the first-neighbor control solves at most
19 of the 24 pilot queries. Change the source of evidence. Use frozen MiniLM
sentence embeddings for readable catalog names and the reviewed example texts.
Let z_j be a normalized label vector. For a reviewed pair (x,y), its observed
displacement is x−z_y. Estimate one displacement d_j per label by minimizing

    sum_i ||z_y(i) + d_y(i) − x_i||² + sum_j ||d_j||²
      + sum_{j<k} w_jk ||d_j − d_k||².

The normal equations are (N+I+L)d=B, where N is the diagonal label count, L
is the graph Laplacian and B sums the observed displacements by label. The
identity term makes the solution unique. On an unobserved label this gives
d_j = sum_k w_jk d_k / (1+sum_k w_jk). If the mismatch between label names
and natural messages varies smoothly across nearby meanings, this lets a
reviewed label inform another. Opposite shifts at adjacent labels defeat it.

Fix the graph to four nearest other label names with nonnegative cosine weights,
symmetrized by maximum. Score by cosine to the corrected normalized centroids.
Compare label-name retrieval, nearest reviewed sentence, the mean of name score
and best same-label example score (unseen classes use name score), shrinkage
without a graph, and identical diffusion on a randomly permuted graph with seed
418. Include the documented 'oos' label as 'out of scope' in all embedding arms.
Evaluate all development queries without fitting to their outcomes. Report seen
and unseen labels separately. Every embedding arm uses local encoder inference
and zero generative calls. Measure encoder input and time separately. This is
a mechanism and accuracy comparison, with no generative-token savings claim
against a zero-call competitor. Reserve the final split as before.

## Measured results

On Qwen2.5 1.5B Q4, two six-query batches per family yielded the following
totals. Each model arm made four cold calls. The repeated printed-catalog
control reproduced the same answers and counts. Latencies include contention
between local jobs and are unsuitable for comparing arms.

| Method | Banking77 correct | CLINC150 correct | Uncached input + output |
| --- | ---: | ---: | ---: |
| First reviewed neighbor | 9/12 | 4/12 | 0 |
| Three choices per row | 9/12 | 2/12 | 1,218 |
| Corrections only | 4/12 | 0/12 | 1,225 |
| Printed catalog | 6/12 | 0/12 | 2,460 |
| Catalog in grammar only | 3/12 | 0/12 | 775 |
| Row-specific hints, open catalog | 7/12 | 8/12 | 1,130 |
| Batch dictionary, open catalog | 5/12 | 7/12 | 1,035 |

The dense three-choice arm spent 196 of its 1,218 tokens on output. Even a free
output channel could only cut 16.1% at fixed inputs, short of the 25% target.
Sparse corrections saved 21 output tokens but added 28 input tokens and
spoiled ten previously correct first-neighbor labels. The advisory arm corrected
four and spoiled two. Pooling the hints lost three judgments that per-row hints
got right and gained none. Across all six model methods plus the first neighbor,
five tasks were wrong on every route. This makes 19/24 an upper bound for an
oracle picking a route for each existing answer on these four fixed batches.
New batch compositions or other models could produce other answers.

On the full development quarters the top-three-examples unanimity rule fired
only once in 88 rows. It passed that one case. The batch dictionary covered
three extra gold labels on Banking77 and two on CLINC150, showing that presence
in a prompt and the ability to select a label are different constraints.

[Restricted rows](results/residual-labels-dev.jsonl) ·
[Open-catalog rows](results/residual-labels-open.jsonl) ·
[Pooled rows](results/residual-labels-pooled.jsonl) ·
[Coverage audit](results/residual-labels-hints.jsonl)

## Graph experiment

All 38 Banking77 query labels were represented in the reviewed bank. On CLINC150
only 20 of 50 were represented. Scores below are counts of correct predictions.

| Local encoder method | Banking77 | CLINC150 seen | CLINC150 unseen |
| --- | ---: | ---: | ---: |
| Label names | 16/38 | 9/20 | 18/30 |
| Nearest reviewed text | 28/38 | 11/20 | 0/30 |
| Name and example score mixture | 20/38 | 8/20 | 19/30 |
| Independent shrinkage | 26/38 | 9/20 | 17/30 |
| Label graph displacement | 23/38 | 10/20 | 17/30 |
| Permuted label graph | 24/38 | 10/20 | 17/30 |

The semantic graph added no correct predictions in aggregate over the shuffled
control. In particular it did not improve unseen-label accuracy over shrinkage.
A single permutation and these small topic-specific samples cannot identify
the underlying distribution of displacements. The frozen encoder processed 1,233 query tokens, 1,229 reviewed-text tokens and 1,043
label-name tokens across both datasets. Encoder tokens and generative tokens
are separate resource measurements. [Per-query rows](results/label-displacement-dev.jsonl) ·
[MiniLM checkpoint](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41)

## Research coverage and reproduction

OpenAlex searches on December 7, 2026 covered semantic SQL cascades, extreme
classification with label shortlists, zero-shot prototype refinement and
graph-Laplacian semi-supervised learning. Recent primary abstracts describe
proxy filtering, streaming accuracy controls and reuse of model judgments.
Their quality objectives and compute units differ from per-query exact match
here. Graph propagation and prototype completion have extensive prior work.
The mathematical contribution here is a testable displacement model and its
ablation on these workloads. Publication priority is unverified.
[LOTUS](https://doi.org/10.14778/3749646.3749685) ·
[Streaming Model Cascades](https://arxiv.org/abs/2604.00660) ·
[OCTOPUS](https://arxiv.org/abs/2610.32586) ·
[Prototype Completion](https://doi.org/10.1109/tpami.2023.3277881)

From the repository root, run the commands below with the benchmark data and
local server described in PROTOCOL.md. Graph evaluation needs CPU PyTorch,
NumPy and Transformers, plus the pinned local encoder checkpoint.

```sh
python -m bench.optimizer_lab.residual_labels --audit
python -m bench.optimizer_lab.residual_labels
python -m bench.optimizer_lab.residual_labels --open-catalog
python -m bench.optimizer_lab.residual_labels --pooled
OPENBLAS_NUM_THREADS=1 python -m bench.optimizer_lab.label_displacement /path/to/minilm
```

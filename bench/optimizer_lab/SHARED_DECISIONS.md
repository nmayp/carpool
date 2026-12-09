# Can different tasks share a decision?

The earlier repair probe asked a model for the correct behavior of one program.
A different possibility is that the expensive information is a preference over
local alternatives. Several tasks could reuse that preference while producing
different patches. This experiment measures the opportunity before paying for
a model to infer the preference.

## Three competing hypotheses fixed before the audit

1. **Side information at the decoder.** Let each task compute its own candidate
   patches using public examples. A common selector chooses a different patch
   from each menu. Write A_i for the selectors whose decoded patch passes task
   i's independent tests. One shared selector suffices for a block exactly when
   the intersection of its A_i is nonempty. Covering all repairable tasks with
   the fewest selectors is set cover. Pairwise compatibility alone can fail:
   {a,b}, {b,c}, {a,c} have no triple intersection. An encoder that knows the
   accepted sets is an oracle. In deployment neither the sets nor the assignment
   are free. Compare with first surviving edit, every fixed selector, and an
   oracle allowed a different patch per task. A single fixed selector matching
   the oracle leaves no role for a model in choosing it on that sample.
2. **Disorder between tasks.** A compact codebook can fit data even if every
   task's good selector is accidental. As a null, independently permute which
   selectors win in each row while preserving each row's number of wins. Test
   whether the best fixed selector generalizes from a chronological development
   prefix to fresh development rows. The permutation null destroys correlations
   between similar selectors, so it is a diagnostic rather than a calibrated
   population significance test. This borrows quenched-disorder reasoning from
   statistical physics, with the success matrix held fixed inside each solve.
3. **Order effects masquerading as meaning.** Compare arbitrary first/last with
   shortest/longest textual edit and earliest/latest changed line. Equal scores
   use original enumeration order. If swapping the public menu order changes
   the conclusion, any reusable preference may be an enumerator artifact.
   Reverse the menus as an ablation.

Use the first 12 existing HumanEvalFix development rows as discovery and the
next 12 as a fresh development check. Fix the vocabulary and tie breaks now.
Count tasks without passing candidates in the denominator. Quality must survive
without access to the recipient's independent tests. Token savings and transfer
to production require an end-to-end inference run.

## Other mechanisms worth falsifying independently

- **Error correction across answers.** Ask for joint relations between outputs
  when a local verifier can locate a wrong answer more cheaply than regenerating
  them all. For a block with at most one wrong binary answer, distinct nonzero
  parity-check columns identify its position from the syndrome. With k answers,
  r checks can distinguish at most 2^r cases, so 2^r must reach k+1. If relation
  errors correlate with answer errors, the correction can introduce a regression.
  First test with real saved answer errors and compare against selective retries.
- **Counterfactual invalidation.** Record which parts of a tool result an answer
  actually depended on. Reuse an answer across edits only if a verified dependency
  certificate excludes all changed inputs. Dynamic dependence on the executed
  path must include branch conditions and external reads. A changed untracked
  branch predicate is a counterexample. Compare with whole-input memoization
  and a conventional incremental build on deterministic workloads before using
  the idea for model outputs.

## Parity pilot fixed before inference

Use two blocks of seven generated, small Python predicate evaluations, where a
local interpreter gives an exact zero-call control. Obtain seven individual bits
in a single batched request, then three separate parity judgments covering
subsets determined by the binary task index. Each parity prompt sees only its
four expressions. Flip the bit indexed by the nonzero syndrome. Compare the
batched predictions, corrected predictions and exact control. Count all four
requests for correction. This is a feasibility test of the speculative mechanism,
with a strong expectation that exact evaluation dominates this workload. Treat
two or more wrong data bits and unreliable parity as explicit negative controls.

## Third mechanism control

Use every development cohort supported by the existing revision generator.
Ask the same SQuAD question before and after each edit. Recompute the exact
two-passage retriever at both versions. If ordered retrieved text is identical,
generation from a stateless, fixed prompt has an identical request key. Compare
the number of reusable requests with whole-document equality and with ordinary
memoization after retrieval. This control tests whether a dependency-based
design has any incremental call-count opportunity beyond caching the actual
request. Exclude stochastic resampling workflows. Skip inference because the
identity comparison is exact. This test assumes a populated local answer cache.

## Prior art and limits of the derivation

On December 7, 2026 the discovery search used OpenAlex, up to five records per
query. Initial search strings were “distributed functional compression characteristic
graph coloring side information”, “statistical physics graph coloring survey
propagation constraint satisfaction”, and “large language model amortizing inference
reuse latent programs across inputs batch prompting program synthesis”. Searches
from 2024 onward included “graph entropy computing functions side information zero
error”, “statistical mechanics planted constraint satisfaction inference overlap gap”,
“large language model inference error correcting codes joint decoding multiple
predictions”, and “incremental computation provenance language model caching”.
The broad inference queries returned surveys and unrelated systems. This search
does not establish priority or comparative performance against all published tools.

*Side Information Design in Zero-Error Coding for Computing* studies deterministic
function recovery with decoder information. Algorithms 1 and 2 in the full text
coarsen or refine a partition using the slope of a rate-versus-entropy trade-off. Carpool's local patch menu supplies decoder
information. Its unknown acceptance predicate breaks the assumptions needed to
claim zero error. Our set-intersection criterion follows directly from defining a
selector and can be evaluated without assuming the encoder knows the predicate
in production. [2024 paper](https://doi.org/10.3390/e26040338)

The 2026 *Finding the right path* publisher abstract studies connected solution
sets and local entropy in a perceptron constraint problem. This inspired asking
whether apparent common solutions survive a disorder control. The finite
permutation experiment here does not reproduce that paper's ensemble or show a
phase transition. [2026 physics paper](https://doi.org/10.1088/1742-5468/ae8990)

## What the parity decoder can and cannot recover

Write p for the independent probability of a wrong data bit and q for a wrong
parity judgment. Assume independence across all ten judgments for this calculation.
A correct final block needs the original seven bits to have at most one error
and all three parity judgments to be correct. Exhaustive enumeration of the
1,024 binary error patterns verifies the condition. The probability of a correct
block is therefore (1−p)^6 (1+6p) (1−q)^3. Direct batching gives (1−p)^7.
At p=0.1, parity needs q below about 0.175 just to improve whole-block quality.
This is a classical syndrome-decoding calculation. Asking a language model to
supply the parity channel is the speculative step. Correlated errors invalidate
the independent-channel prediction.

On the two local Qwen2.5 1.5B Q4 batches, direct answers passed 9 of 14 predicate
checks. Correction passed 7 of 14, introducing one wrong answer in each batch.
Four of six parity judgments were wrong. Correction used 2,046 uncached input
plus output tokens across eight calls, versus 748 across two direct calls.
The exact local evaluator solved all 14 without inference. This benchmark
isolates the channel failure and gives no evidence for coding-agent savings.
[Rows](results/parity-pilot.jsonl)

The revision control found 17 exact request-key hits across 48 pairs, including
the 12 identical documents and five middle replacements. Plain memoization of
the final retrieved prompt captures all 17. There is no incremental call-count
advantage for a dependency certificate in this experiment. Reducing the work
of retrieval itself would be a different objective. [Rows](results/revision-reuse-dev.json)

Replay with the Python environment, WASI interpreter, local model, and data
versions in PROTOCOL.md. Local inference needs the same localhost server used
for the Qwen experiments.

```bash
python -m bench.optimizer_lab.shared_decisions humanevalfix-python-viewer.jsonl --runtime python-wasi
python -m bench.optimizer_lab.parity_pilot --port 19092
python -m bench.optimizer_lab.revision_reuse squad-dev.json
```

## The common selector that appeared to generalize

There were 22 evaluated tasks and two failed fixture controls. Ten tasks had
an independently passing patch. A selector chosen using all outcomes (prefer
the longest textual change) solved all ten in the original enumeration order.
The discovery-only choice was the last surviving edit. On the next 12 tasks it
passed three, while choosing the first edit passed four. It lost row 23. Both
failed fixture controls are among those 12 and stay in the denominator.

The apparent ten-task common rule prompted a second derivation. For K selectors,
task i excludes K−|A_i| selectors. On tasks with a reachable solution, the
number of selectors that pass every task is at least

    max(0, K − sum_i (K − |A_i|)).

This is the union bound on the excluded sets. Here the ten rows had sizes
3,6,6,6,6,6,6,6,6,4. With six selectors and just five exclusions, **some
perfect rule is guaranteed even if selector identities are randomized
independently on every row**. A perfect retrospective fit on these ten
examples cannot distinguish learned structure from coincidental overlap.

A finite null can be calculated exactly. If m selectors survive so far and the
next row admits n randomly chosen selectors out of K, the new intersection
size is hypergeometric with parameters K, m, n. Propagate this distribution
across the rows. The probability of a shared selector is 1 in original order
and 0.875 for the reversed-menu row sizes. The reversed menus actually needed
two selectors. These are probabilities under the stated null, not a population
estimate for coding tasks. The useful change to the exploration loop is to
check whether retrospective success was forced by menu overlap before spending
inference on learning it. [Aggregate rows](results/shared-decisions-dev.jsonl)

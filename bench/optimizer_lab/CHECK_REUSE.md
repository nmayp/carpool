# Reusing check results after code edits

Question: after an agent edits code, which earlier check results can be reused
without rerunning the check, and how many bad edits does each reuse rule let through?
Everything here is offline and deterministic. No model is called and no live provider
was used. Only repo-owned code is executed (see "Fixture").

Code: [`check_reuse.py`](check_reuse.py), [`check_reuse_worker.py`](check_reuse_worker.py).
Aggregate evidence: `results/check-reuse-*.jsonl`. Operating history: [DIARY.md](DIARY.md).

## Fixture

The Carpool tree at pinned commit `b1979367c85b68e4bb87c9634f484a7571fb7ca1` (in this
repository's history) and its own 257 tests (255 pass, 2 skip at that commit). A check is
a test. Checks are split by `sha256(node id)` parity into **visible** checks (the ones an
agent would run, whose old results are candidates for reuse) and **independent** checks
(never used for any decision; they only grade the final edit). Modules are split by
`sha256("module:" + path)` parity into **dev** and **held-out**; held-out is untouched until
the arms are frozen.

Third-party packages from PyPI were deliberately not executed in this check (the
harness refused to run downloaded code and no sandbox exists here). One codebase is a narrow
fixture: any claim of generality needs another repository.

## Edits

Single-site edits inside one function that is entered by at least one visible and one
independent check and has recorded call arguments from visible checks:

* **mutant**: operator swap, comparison swap, boolean swap, constant +-1/0/1, negated `if`,
  `return None`, statement deletion.
* **safe**: rewrites intended to preserve behavior: comment only, reformat only, rename a
  local, swap comparison operands, De Morgan, `if/else` with negated test.
* **hazard**: rewrites that preserve behavior only for some types or evaluation orders:
  commute `+`/`*`, swap `and`/`or` operands, `len(x) == 0` -> `not x`, `sorted(x)` ->
  `sorted(x, reverse=True)[::-1]` (loses stability).

The class mixture of real agent edits is unknown, so classes are never pooled into one rate.

## Arms

| arm | skips a visible check when | sound? |
| --- | --- | --- |
| A0 rerun | never | reference |
| A1 bytes | the file is byte-identical | yes |
| A1n AST | the module AST is identical (comments/format) | yes |
| A1c canonical | the function AST is identical after local renaming, `>` -> `<`, De Morgan, `if not t/else` unwrap | built-in ordered types only |
| A2 function | the check never entered the edited function at V0 (Ekstazi/testmon style) | yes under determinism |
| A2f file | the check never entered any function of the edited file | yes under determinism |
| A2L line | the check never executed the edited statements at V0 | yes under determinism |
| A3 probes | the edited function agrees with V0 on <=8 recorded visible-check argument sets | no |
| A3p perturbed | same plus perturbed arguments | no |
| A3c transcript | every call this check made to the function replays identically (return value and post-call argument state), transcript provably complete | no (unobserved effects) |
| A5/A7 stacks | combinations of the above | mixed |

Metrics per arm and edit class: visible and *relevant* checks skipped (relevant = visible
checks that entered the edited function), **reuse regressions** (arm accepts, but rerunning
the visible checks would fail), **bad accepts** (arm accepts while an independent check
regresses; A0's own count is the floor). A ground-truth run executes every test that
entered the edited file at V0, plus a full-suite audit on every 12th edit to test whether
that pruning missed failures elsewhere. A hang or crash counts as every check in the file
failing.

## Where each idea came from

| lead | where the best existing method fails | source | what was changed or combined | observation that distinguishes it |
| --- | --- | --- | --- | --- |
| dependency tracking | every check that touched the function must rerun, and those are the checks that matter | Ekstazi, Gligoric, Eloussi, Marinov, ISSTA 2015 (file-level dynamic dependencies, checksums) | granularity moved to the statement (A2L) | relevant checks skipped > 0 with no regressions |
| normalise before comparing | byte and AST equality miss renames and operand flips | compilers' canonical forms; the lab's own rewrite classes | a small deterministic normal form (A1c); no probes | matches on safe rewrites, none on mutants or hazards |
| agree on inputs, not on all behaviour | exact match is too strict, full proofs are unavailable | Le, Afshari, Su, "Compiler validation via equivalence modulo inputs", PLDI 2014 (variants need only agree on a chosen input set) | the "chosen input set" becomes recorded call arguments (A3), then each check's own calls (A3c) | reuse regressions fall when the transcript is per check and provably complete |
| a contract only as strong as the caller needs | a global probe set can miss the one check that matters | Partial Contracts Suffice: Sound, LLM-Inferred Regression Verification, arXiv 2607.10291 (caller-sufficient partial contracts) | contract = observed call/return pairs of that check instead of an inferred formula | transcripts agree but a visible check fails => the function boundary is not a sufficient contract |
| counterexample search is incomplete | agreement on probes does not imply equivalence | Xin, Reiss, "Identifying test-suite-overfitted patches through test case generation", ISSTA 2017 (the DiffTGen tool); PatchDiff / "Are Solved Issues in SWE-bench Really Solved Correctly?", arXiv 2503.15223 (differentiating tests expose divergence but cannot prove equivalence) | perturbed arguments (A3p) as the cheap differentiating-input search | bad accepts that perturbation removes vs those that survive |
| learned skipping | a classifier gives no soundness | Predictive Test Selection, Machalica et al., arXiv 1810.05286 | not implemented; listed for the next session as an edit-kind prior | would need held-out kinds |
| equivalence of versions by symbolic summaries | needs a verifier, not available offline | Differential Symbolic Execution (Person et al.); regression verification | not attempted | n/a |

Token relevance is bounded separately in the diary: `pytest -q` prints about 126 bytes
for a passing run and about 2.4 KB for a failing one in these rows, while the saved
real-provider repairs in `results/dev-workflows/` average 12k-34k input tokens over 1.8-3.0
calls. Skipping a passing check therefore removes tens of tokens, not thousands, and hiding
a failure removes the diagnosis the agent needs.

## Results (offline, one codebase)

Counts are edits. *R* = the arm accepts an edit although rerunning the visible checks fails.
*Relevant* = visible checks that entered the edited function. Dev was used to design the
guard, held-out (16 unseen modules) to test frozen arms. Per-edit flags:
`results/check-reuse-{dev,held}-edits.jsonl`; per arm and class totals:
`results/check-reuse-{dev,held}-phase2.jsonl`.

| arm | dev mutants (583): relevant skipped / R | held-out mutants (377): relevant skipped / R | held-out safe rewrites (166): skipped / R |
| --- | --- | --- | --- |
| A1n AST-identical | 0 / 0 | 0 / 0 | 886 of 1,303 / 0 |
| A1c canonical form | 0 / 0 | 0 / 0 | 1,301 / 0 |
| A2x function dependency (fixture-aware) | 0 / 0 | 0 / 0 | 0 / 0 |
| A2xL line dependency | 661 of 3,859 / 0 | 284 of 2,765 / 0 | 910 / 0 |
| A6 canonical, then line | 661 / 0 | 284 / 0 | 1,301 / 0 |
| A3 8 recorded probes | 1,218 / **32** | 525 / **12** | 982 / 0 |
| A3p + perturbed arguments | 924 / **24** | 389 / **8** | 979 / 0 |
| A3c per-check complete transcripts | 1,002 / **4** | 503 / **2** | 719 / 0 |
| A3cg A3c + guard written after dev | 775 / 0 | 456 / **2** | 682 / 0 |

Conclusions that the data support:

1. Sound, deterministic rules (canonical form, then line-level dependency) never accepted
   an edit that a rerun would reject: 0 of 960 mutant, 180 hazard and 413 safe edits.
   They skip about 14% of the relevant checks on behavior-changing edits and about 99% on
   intended-safe rewrites. They are sound only for in-process execution: 1 of 130 full-suite
   audits found an independent check failing outside the tracked set (it starts a subprocess).
2. Replaying recorded inputs is not a safe reuse rule. Eight recorded probes accept 44 of 960
   mutants (4.6%); per-check, provably complete transcripts still accept 6 of 960 (0.6%).
   Each fresh split exposed a new input channel the replay cannot see: default arguments,
   ambient environment state, opaque returned objects (closures).
3. A post-hoc guard fixes only the channels already seen. It reached 0 on dev, where it was
   designed, and failed on held-out.
4. Per-test dependency tracking has a real hole: state built by a module-scoped fixture inside
   a sibling test. Attributing fixture execution to every test that requests it fixed it here.

Not shown: any token saving. See the token relevance paragraph above; a passing run
printed 132.6 bytes on average. Limits: one codebase; synthetic edit classes; 2 of 5 hazard
rewrite kinds absent in held-out; hangs count as all checks failing; the ground truth only
re-ran the tests that enter the edited file (plus a 130-run full-suite audit).

## Related studies from the same fixture

- `failure_digest.py` (DIARY, "failure-output digest"): clusters a failing check's output; results in
  `results/failure-digest-dev.jsonl`. Failing output is about 50 times the size of a passing run, which is why
  the token question moved there.
- `repeat_failure.py` (DIARY, "repeat-failure v3"): whether an unchanged failing check can be reported as one
  line after an edit. Sound on held-out (0 of 546); byte shares are an upper bound for a made-up loop and
  say nothing about real loops. Results: `results/repeat-failure-{dev,held}-v3.jsonl`; the dev/held `.jsonl`
  without a suffix and `-v2` are the registered run and an intermediate re-score, kept for the record.

## Reference check (metadata only)

Looked up on 2026-12-08 against OpenAlex and arXiv. This confirms that each work exists with the cited title, first
author, year and venue. It does **not** confirm what the paper says: no full text was read, so the "what we took from it"
column rests on abstracts and search summaries, and a claim about a paper's contents stays unverified until its text is read.

| work | result |
| --- | --- |
| Le, Afshari, Su, "Compiler validation via equivalence modulo inputs", PLDI 2014, doi 10.1145/2594291.2594334 | verified |
| Gligoric, Eloussi, Marinov, "Practical regression test selection with dynamic file dependencies" (Ekstazi), ISSTA 2015, doi 10.1145/2771783.2771784 | verified |
| Machalica, Samylkin, Porth, Chandra, "Predictive Test Selection", arXiv 1810.05286; ICSE-SEIP 2019, doi 10.1109/icse-seip.2019.00018 | verified |
| Person, Dwyer, Elbaum, Pasareanu, "Differential symbolic execution", FSE 2008, doi 10.1145/1453101.1453131 | verified (checked by title and first author) |
| Xin, Reiss, "Identifying test-suite-overfitted patches through test case generation", ISSTA 2017, doi 10.1145/3092703.3092718 | exists; the lookup flagged a mismatch only because OpenAlex lists the first author as "Xin Qi". The earlier note named the tool (DiffTGen), not the paper |
| Wang, Pradel, Liu, "Are \"Solved Issues\" in SWE-bench Really Solved Correctly? An Empirical Study", arXiv 2503.15223 (2025), doi 10.1145/3744916.3764576 | verified |
| Charalambous, Menezes, Sun, Cordeiro, "Partial Contracts Suffice: Sound, LLM-Inferred Regression Verification", arXiv 2607.10291 (2026) | exists with this title and these authors |

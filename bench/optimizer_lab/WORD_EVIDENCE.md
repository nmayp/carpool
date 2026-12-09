# Quick tests of complementary code evidence

The question was whether a new representation could solve some of the eleven
CoSQA pairs jointly missed by a small generator and a local cross-encoder,
without losing previously correct answers. These tests use no generator calls.
Both encoders still require CPU inference. Accuracy and complementarity screen
the ideas before a token or latency evaluation. None qualifies for promotion.

## Sources and assumptions

- Sentence-BERT provides the independent-encoding baseline. We use the existing
  frozen all-MiniLM-L6-v2 checkpoint. ColBERT inspired the tokenwise maximum.
  It normally learns representations for late interaction. This experiment
  uses the same frozen weights for all pooling comparisons and does not
  reproduce a trained ColBERT system.
  [Sentence-BERT](https://arxiv.org/abs/1908.10084) ·
  [ColBERT](https://arxiv.org/abs/2004.12832) · [MiniLM](https://arxiv.org/abs/2002.10957)
- Entropic optimal transport inspired balancing token assignments. Per-query
  softmax permits repeated use of one code token. The capped version
  iteratively rescales rows and clips the dual column weights, giving each
  query token equal mass and limiting the total assigned to each code token.
  This is a capacity constraint rather than an equality on column mass.
  [Sinkhorn Distances](https://arxiv.org/abs/1306.0895)
- GraphCodeBERT studies data flow in pretrained code representations. Our
  syntax projection uses return expressions and local assignments to provide
  a smaller input to the frozen text encoder. It ignores control dependence,
  calls' side effects, nested scopes and alias resolution. The prefix control
  matches the projected word budget (up to available text). The rotated
  control pairs each question with the next source slice within the same split.
  [GraphCodeBERT](https://arxiv.org/abs/2009.08366)

## Replay

Set LAB to the local public research assets directory. Use CPU PyTorch,
Transformers and NumPy as in RESIDUAL_LABELS.md. Original CoSQA development
data and the MS MARCO checkpoint are pinned in CONTRASTIVE_CODE.md. The new
64 queries use the official training file from the same pinned CoSQA snapshot,
with digest checked by the runner. They were unused by this research loop;
pretraining overlap with public benchmarks is unknown. The reserved original
final split was excluded from scoring. Identifiers/text from the original file
were used for duplicate exclusion. Each score's cutoff is fit only on the same
51 calibration pairs. Cosine features omit special tokens; this differs from
the standard sentence-transformers mean pooling recipe. Special tokens and
256-token truncation are identical across the pooling ablations.

```sh
export OPENBLAS_NUM_THREADS=1
python -m bench.optimizer_lab.word_evidence "$LAB/cosqa-dev.json" "$LAB/minilm-l6-v2" --transport
python -m bench.optimizer_lab.word_evidence "$LAB/cosqa-dev.json" "$LAB/minilm-l6-v2" --structure
python -m bench.optimizer_lab.paired_leads bench/optimizer_lab/results/structure-evidence-dev.jsonl
python -m bench.optimizer_lab.recovery_null
python -m bench.optimizer_lab.evidence_transfer "$LAB/cosqa-dev.json" "$LAB/cosqa-train.json" "$LAB/minilm-l6-v2" "$LAB/msmarco-l6"
```

Append `--rank-ceiling` to the final command to inspect the retrospective
upper bound on threshold accuracy. Outcomes and the next open question are
in [the research diary](DIARY.md). [Additional CoSQA data](https://huggingface.co/datasets/gonglinyuan/CoSQA/tree/a5772f61e33ef938bcd28df338f2258558d53f22)

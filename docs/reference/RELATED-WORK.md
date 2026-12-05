# related work

Carpool builds on a few ideas that make model calls cheaper.

- **Batch prompting.** Cheng et al. measured the cost and accuracy of putting several samples in one prompt. Carpool adds stable IDs, per-answer checks, and retries for failed checks. [Paper](https://arxiv.org/abs/2301.08721) · [Code](https://github.com/hkunlp/batch-prompting)
- **Many questions in one prompt.** Adding questions can hurt accuracy. Carpool reports paired regressions and keeps individual fallback available. [Evaluating LLMs with Multiple Problems at Once](https://arxiv.org/abs/2406.10786) · [How Accurate Are LLMs at Multi-Question Answering?](https://arxiv.org/abs/2509.21732)
- **Provider batch APIs.** These can lower the price of an individual request. Carpool can send grouped requests through Anthropic's Message Batches API. [Replay guide](../guides/REPLAY.md#plans) · [LiteLLM batching](https://docs.litellm.ai/docs/completion/batching)
- **Prompt caching and compression.** Caching gives a discount on repeated input, and compression reduces how much input goes in. Carpool measures both with the other settings held fixed. [LLMLingua](https://arxiv.org/abs/2310.05736) · [Ablation results](../RESULTS.md#2-squad-48-first-run-ablation-and-group-size-sweep)
- **Answers with citations.** Attributed-answer research informs the source checks. Carpool uses rules for exact text, units, and names. [ALCE](https://arxiv.org/abs/2305.14627)

Other inspirations include [caveman](https://github.com/JuliusBrussee/caveman), Pomerado, The Token Company,
and Confident AI. The [original write-up](PAPER.md) gives the early motivation and benchmarks.

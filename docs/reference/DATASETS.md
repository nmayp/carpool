# Benchmark datasets

Carpool's MIT license covers its code. The source datasets and their adapted records retain their respective licenses.

| Dataset | Attribution and license | Use in carpool |
|---|---|---|
| [CUAD v1](https://huggingface.co/datasets/theatticusproject/cuad) | Hendrycks, Burns, Chen, and Ball, *CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review* (2021). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). | A seeded sample of excerpts from SEC-filed contracts with selected annotated spans. Raw excerpts are generated locally. The workload and its hashes are included. |
| [CLINC150](https://github.com/clinc/oos-eval) | Larson et al., *An Evaluation Dataset for Intent Classification and Out-of-Scope Prediction* (2019). [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). | Sampled from the plus configuration and rewrapped as intent classification records. The few-shot workload adds 30 examples from the tuning split. |
| [BFCL v3](https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard) | Patil et al., *The Berkeley Function Calling Leaderboard* (2025). [Apache 2.0 license text](../../bench/suite/data/bfcl-simple/APACHE-2.0.txt). | Adapted from the simple function-call category. Records with ambiguous gold answers were removed and optional parameters were dropped from gold outputs. |
| [Banking77](https://huggingface.co/datasets/PolyAI/banking77) | Casanueva et al., *Efficient Intent Detection with Dual Sentence Encoders* (2020). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). | A seeded sample of test messages rewrapped as intent classification records. |
| [MT-Bench human judgments](https://huggingface.co/datasets/lmsys/mt_bench_human_judgments) | Zheng et al., *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena* (2023). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). | Selected two-turn conversations repackaged for replay with benchmark-specific system instructions. |
| [SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/) | Rajpurkar, Zhang, Lopyrev, and Liang, *SQuAD: 100,000+ Questions for Machine Comprehension of Text* (2016). [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). | Sampled development questions and passages repackaged as source-grounded tasks and RAG conversations. The adapted SQuAD records are shared under CC BY-SA 4.0. |
| [WildChat-1M](https://huggingface.co/datasets/allenai/WildChat-1M) | Zhao et al., *WildChat: 1M ChatGPT Interaction Logs in the Wild* (2024). [ODC-BY 1.0](https://opendatacommons.org/licenses/by/1-0/). | The generator, selection hashes, and result reports are included. The raw conversation and triage inputs are generated locally. |

To regenerate the CUAD excerpts from a local copy of the source JSON:

```bash
python bench/suite/real_cuad.py path/to/CUAD_v1.json
```

Compare the resulting source and records SHA-256 values with the committed workload metadata before using the files to reproduce a run. The saved measurements use the original excerpts.

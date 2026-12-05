# Saved certification studies

These aggregate reports come from the November 30, 2026 study. The live comparisons used Anthropic Sonnet 5.5 and Haiku 5.5. The summaries describe the recorded runs. Carpool's current planner adjusts its error budget across candidate plans, so its recommendations can differ from these retrospective comparisons.

| Study | Recorded result | Limit |
|---|---|---|
| [Larger structured workloads](scale/summary.json) | Haiku with four retrieved examples met a 3-point accuracy margin in both runs on MASSIVE, Banking77, and CLINC150. The measured savings there were 83–94% relative to the Sonnet runs. APIGen missed the margin in one run. | Each dataset had 900 records overall, with roughly 620–645 held out. Sonnet ran without the retrieved examples. |
| [Passage QA](qa/summary.json) | Haiku with four retrieved examples met a 5-point accuracy margin in both runs, at about 85% lower cost. | There were 659 held-out SQuAD records. The 3-point margin was inconclusive across the two runs. |
| [Disagreement-only labeling](solve/disagreement.json) | Labeling all answer disagreements and applying Tango's fixed-sample bound reproduced the full-label verdict on all 20 recorded comparisons, using 5–33% of the labels. | This depends on a consistent grading rule for identical answers. The sequential variant matched the fixed-sample verdict on only 10 of 20 comparisons. |
| [WildChat pilot](chat/summary.json) | The judged Haiku plan fell short of the Sonnet baseline on the 93 scored pairs. | This was a single-turn pilot. The Sonnet-family judge was evaluating a comparison that included Sonnet answers. |
| [Routing signal](open/signal.json) | A cross-fitted score met the study's AUROC criterion on four of five public datasets. | The score learned from labeled examples. The study measured how it ranked errors. Routing by it was untested. |

The branch carries aggregate evidence. These reports do not contain the underlying input or answer text. The original study used [MASSIVE](https://huggingface.co/datasets/AmazonScience/massive) and [APIGen](https://huggingface.co/datasets/argilla/apigen-function-calling), both identified as CC BY 4.0 in the study, alongside [the datasets already documented for carpool](../../docs/reference/DATASETS.md).

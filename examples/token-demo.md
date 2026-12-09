# token demo script

The clip uses the same 24 short tasks and the same mock model each time. The mock estimates tokens and adds a fixed 1,200 tokens per request.

[![Offline Carpool walkthrough showing both token counts](../docs/assets/carpool-demo.gif)](../docs/assets/carpool-demo.mp4)

| Time | On screen |
| --- | --- |
| 0–4s | Without Carpool, send one request per task. The terminal shows 24 calls, 33,557 estimated tokens, and 24/24 answers accepted. |
| 4–6s | A text-face table flip appears beside the baseline. |
| 8–11s | With Carpool, group the same tasks and check the answers. The terminal shows one call, 3,450 estimated tokens, and 24/24 accepted. |
| 11–15s | A smiling text face puts the table back beside the grouped run. |
| 15–20s | Hold both token counts and the zero paired regressions result on screen. |

Run both routes from the checkout with `carpool-agents` installed.

```bash
python examples/token_demo.py direct
python examples/token_demo.py grouped
carpool bench --overhead 1200
```

The last command checks the two runs together. For measured provider results, see the [saved benchmarks](../results/README.md).

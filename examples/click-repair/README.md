# a coding task with and without carpool

In this saved live comparison, Claude Sonnet 5.5 fixed the same planted regression in two copies of [Click at a pinned commit](https://github.com/pallets/click/tree/08b803cf32ceb2ae6a772c62d5da42757a897d44). The fix restores `--` as the end of options. The behavioral check expects `--literal` to be treated as an argument after `--` and rejected as an unknown option on its own.

| What the benchmark recorded | Without Carpool | With Carpool |
| --- | ---: | ---: |
| Model calls | 5 | 3 |
| Input tokens | 36,366 | 18,397 |
| Cache-read input tokens | 0 | 8,704 |
| Cache-write input tokens | 0 | 8,900 |
| Behavioral checks | Passed | Passed |

Both runs started cold with the same model, medium effort, adaptive thinking, and the same check. The candidate used Carpool's conversation-cache policy. The two independent runs took different tool paths, so the drop in total input includes the effect of fewer calls in this pair. Cache reads and writes are included in input tokens. [Saved report](../../results/dev-workflows/sonnet-conversation-cache.json) · [Benchmark method and full suite](../../docs/guides/DEV-TRAFFIC.md#run-repairs-and-local-verification)

Replay the recorded counts locally from the Carpool checkout.

```bash
python -I examples/click-repair/show.py baseline
python -I examples/click-repair/show.py candidate
```

[Watch the terminal replay](../../docs/assets/carpool-click-repair.mp4) · [Try a paired comparison in Claude Code](../session-comparison/README.md)

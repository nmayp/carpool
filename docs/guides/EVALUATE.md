# Evaluate carpool on your own application

A half-day procedure for a team that wants to know whether carpool saves money on its workload, without
trusting anyone's benchmark, including ours. Budget: the replay prints its cost before it spends anything;
most teams can answer the question for under $10.

## 1. Find out where the money goes (free)

Export a week of usage logs (your gateway's, your provider's, or LiteLLM's via `CarpoolUsageLogger`) and run:

```bash
carpool audit usage.jsonl --prices prices.json --json audit.json
```

Pick one workflow from the top of the ranked list. If the top candidates are all `model routing` or the
list is empty, carpool probably has little to offer: stop here. If the costs are mostly unknown, add a
price file before going on.

## 2. Build a fair test set

- 100–300 real records from that workflow, sampled across the period, not hand-picked.
- Known answers for as many as you can afford to label (or production outputs a human has checked). Without
  them, replay can only report how many results passed your checks, and it will say so.
- The checks you would want in production: `grounded` for extracted values, `one_of` for labels, ranges and
  patterns for numbers and IDs. Write them before you look at any replay result.
- Hold some records back. `carpool replay` holds out 70% by default and tunes on the rest; if you change
  your checks or prompts after a run, test the change on records it has not seen (a second sample, or a
  new `--seed`).

`carpool audit --export-workload <workflow> --out-dir w/` drafts the workload file from your logs; replace
its reference answers with checked ones where you can.

## 3. Replay against strong baselines

```bash
carpool replay w/workload.json --backend <your model> --cheap-backend <a smaller model> \
    --plans direct,direct-unchecked,plain,grouped,grouped:k=auto,grouped+dedup,grouped+cache,routed \
    --prices prices.json --max-elapsed-ratio 2 --json replay.json      # read the estimate, then add --yes
```

Compare against the strongest baseline you would really run, not the weakest:

- `direct` is your loop with carpool's validation and retries. It is the reference for regressions.
- `direct-unchecked` is your loop as it probably is today.
- `plain` is grouping without IDs or validation. If it already matches `grouped`, the value is in the
  grouping, not in carpool's checks.
- If your application already sends several items per request (many interactive agents do), add a
  `grouped` run with your current group size as the baseline. Our earlier measurements found no benefit
  from carpool for an agent that already worked this way (RESULTS.md §8–10).
- Use the same model, settings, prompt and checks across plans. Prices and settings go into the report.

## 4. Read the result honestly

- The cold row is the one to quote. Use a warm-cache row only if your production traffic keeps that cache
  warm (`--allow-warm`).
- Look at regressions, not only at quality totals. A plan that fixes 5 records and breaks 5 others is not
  neutral for the people who own the broken ones.
- Zero regressions in n records bounds the true regression rate at about 3/n (95%), not at zero.
- If the recommendation is `direct`, the answer is "not on this workload": report that too.
- Run twice on different days if the provider's behaviour or prices vary.

## 5. Try it on real traffic, reversibly

```bash
carpool policy set <workflow> --plan <recommended plan> --rollout 5 --source replay.json
```

Call `carpool.rollout.run_workflow` where your loop was, send correctness feedback for a sample, read
`carpool rollout report`, and widen the rollout only when the policy arm holds up against the control arm.
`carpool policy disable <workflow>` or `CARPOOL_KILL_SWITCH=1` returns everything to direct calls.

## 6. Share what you found

Results from other teams' workloads are the most useful thing carpool can get, failures included:

```bash
carpool submit replay.json --task "support-ticket triage" --kind classification --data "real, internal" --by "@you"
```

This writes `results/community/<date>-<task>.json`. It keeps plans, quality, cost per correct record and
its interval, regression counts and bounds, models and settings. It drops record IDs and file paths.
Read it before you share it. Open a pull request with the file, or paste it into the "Replay result"
issue form. `carpool board` turns all submissions into [BOARD.md](../BOARD.md).

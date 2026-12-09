# Run-to-run noise: CUAD and BFCL repeated

The same workloads, plans, held-out records and settings, rerun on the raw Anthropic API on 28 Nov 2026
(CUAD twice more, BFCL twice more; spend $1.78 + $1.86 and $0.67 + $0.67). Files: `cuad/cuad.json`,
`cuad/cuad-repeat1.json`, `cuad/cuad-repeat2.json`, `bfcl-simple/bfcl-simple.json`, `bfcl-simple/bfcl-simple-repeat1.json`,
`bfcl-simple/bfcl-simple-repeat2.json`. Few runs, so these are ranges, not confidence intervals.

## Correct records per plan, by run

| plan | CUAD (of 102): runs 1, 2, 3 (mean, sd) | BFCL (of 105): runs 1, 2, 3 |
|---|---|---|
| direct | 62, 61, 63 (62.0, 1.0); a fourth direct run, `cuad/diagnostic-direct-sonnet.json`: 59 | 100, 100, 99 |
| direct-unchecked | 56, 60, 57 (57.7, 2.1) | 100, 100, 99 |
| grouped | 61, 65, 63 (63.0, 2.0) | 101, 102, 102 |
| grouped+dedup | 63, 60, 62 (61.7, 1.5) | 102, 102, 100 |
| routed (Haiku first) | 59, 59, 56 (58.0, 1.7) | 92, 92, 92 |

Difference to direct in the same run, `grouped`: CUAD −1, +4, 0; BFCL +1, +2, +3. `grouped+dedup`: CUAD +1, −1,
−1; BFCL +2, +2, +1. `routed`: CUAD −3, −2, −7; BFCL −8, −8, −7.

## What the planner picked

- **CUAD: `grouped+dedup` (−9.9%), `grouped` (−15.7%), `grouped` (−6.9%).** The pick changed between runs, and
  the cost saving ranged 7–16% because output length varies. Grouping's quality difference to direct was −1, +4,
  0: no detectable difference. Grouping saves roughly 7–21% on CUAD and is level with direct; the exact pick and
  percentage are not reproducible.
- **CUAD routing scored below the same run's direct in 3 of 3 runs** (−3, −2, −7), but direct itself ranged 56–63 over
  five runs (below), so the loss is not established. Its saving is stable at 92–93%.
- **CUAD `direct-unchecked` was below `direct` in 3 of 3 runs** (−6, −1, −6), then above it in 2 further runs (+9, +1): noise (see below).
- **BFCL: `grouped` all three times (−37.7%, −38.5%, −40.0%).** Grouping was above direct by 1–3 records every
  run. Routing lost 7–8 records every run (92 each time), so that loss is real, not noise.

## Size of the noise

On the same 102 CUAD records, one plan's score had a standard deviation of 1.0–2.1 records over three runs and
a range of 2–5 over three runs (but over ten runs of direct and direct-unchecked, which send the same prompts, 56–65, sd 3.0). So a CUAD difference of 1–2 records between plans is
noise, and so, it turned out, is a gap of 6 (see the section on direct-unchecked below). On BFCL the
range was 0–2 records. Cost per plan moved by under 15% on CUAD (`grouped+dedup` $0.373 to $0.428, `grouped`
$0.400 to $0.446, from varying output length) and under 8% on BFCL, so cost differences under about 10% between
plans are not reliable either.

## Validation and retries, again

CUAD `direct`: 1, 2 and 2 retry requests, with 0, 1 and 0 unresolved records, so a record can still be lost
after retries. `direct-unchecked`: 1, 1 and 0 unresolved. `routed`: 1 retry request each run. BFCL: `routed` 2, 1
and 2 retry requests; `direct` 0, 0 and 1; 0 unresolved in every run. Retries fire at a similar low rate each
time. As before, we did not itemise the rejection reasons in the repeats.

## Why was `direct-unchecked` below `direct` on CUAD? Settled: noise

Three replays gave `direct` − `direct-unchecked` = +6, +1, +6. Two more identical replays (`direct,direct-unchecked`,
same 102 held-out records, same harness, $0.917 + $0.944 = $1.86; `cuad/direct-vs-unchecked-1.json`,
`cuad/direct-vs-unchecked-2.json`) gave **−9 and −1**. Rule fixed before the new runs: "real" only if all five gaps
were positive and the 95% t interval of their mean excluded 0. Result (`cuad/direct-vs-unchecked-summary.json`,
made by `bench/suite/gap_stats.py`):

| replay | direct | direct-unchecked | gap |
|---|---|---|---|
| `cuad.json` | 62 | 56 | +6 |
| `cuad-repeat1.json` | 61 | 60 | +1 |
| `cuad-repeat2.json` | 63 | 57 | +6 |
| `direct-vs-unchecked-1.json` | 56 | 65 | −9 |
| `direct-vs-unchecked-2.json` | 59 | 60 | −1 |

Mean gap +0.6 records, sd 6.2, 95% interval [−7.1, +8.3]; 3 positive, 2 negative. **Verdict: noise.** The gap
has no sign. No mechanism is needed, and none was found:

1. **Same prompts.** Printing both plans' prompt for a held-out record: identical except for the per-plan
   cache-isolation tag (a random-looking hex string on the first line). Same records, same order, same held-out
   set (`split` hashes the id, not the plan), one request per record, same `max_tokens`, same workers.
2. **Retries explain at most one record.** `direct` needed 1–2 retry requests per run and left 0–1 records
   unresolved; `direct-unchecked` left 0–2 unresolved. The paired measurement on identical first attempts
   (`paired-retry-1.json`, `paired-retry-2.json`, $0.42 each) found retries rescue 0–1 records and no check or
   schema failure.
3. **The sampling noise is much larger than we had written.** Over these five replays a single plan's score ran
   from 56 to 65 of 102 (sd 3.0; direct 62, 61, 63, 56, 59; direct-unchecked 56, 60, 57, 65, 60), so the gap between
   two runs of the *same* prompts has sd of about 4–6 records. Which records flip is spread out: of the 23 records
   that differed between the plans in at least one run, `cuad-124` (5 runs), `cuad-112` (4) and a handful more
   flip repeatedly, and these are the span-boundary cases a model answers differently from one sample to the next.

Corrections to what this file and the earlier docs said: "sd of 1–2 records, range 2–5" was an underestimate from
three runs; with ten draws the range is 9. Consequently the CUAD routing loss (−3, −2, −7 vs the same run's
direct) is **not established** either: routed scored 59, 59, 56 against direct's 62, 61, 63, 56, 59 over five runs
(means 58.0 and 60.2). BFCL's range is 0–2 records and its conclusions (grouping up 1–3, routing −7 to −8) are
unaffected. No carpool code was changed: the scoring of unresolved and unparseable records is the same in both
plans (an unresolved record is scored wrong in each), so no earlier result is affected by a bug.

## Conclusion

Single replays of 100 records cannot rank plans that differ by a few records, as the first CUAD run did. They can
establish large effects (routing's 7–8 point loss on BFCL, grouping's 7–38% saving) and a plan's direction when
it repeats (BFCL grouping held quality 3 out of 3). Replay at least three times before acting on a close call; on CUAD even three runs left the planner's pick unstable.

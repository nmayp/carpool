# Run-to-run noise: CUAD and BFCL repeated

The same workloads, plans, held-out records and settings, rerun on the raw Anthropic API on 28 Nov 2026
(CUAD once more, BFCL twice more; spend $1.78 and $0.67 + $0.67). Files: `cuad/cuad.json`,
`cuad/cuad-repeat1.json`, `bfcl-simple/bfcl-simple.json`, `bfcl-simple/bfcl-simple-repeat1.json`,
`bfcl-simple/bfcl-simple-repeat2.json`. Few runs, so these are ranges, not confidence intervals.

## Correct records per plan, by run

| plan | CUAD (of 102): run 1, run 2 | BFCL (of 105): run 1, 2, 3 |
|---|---|---|
| direct | 62, 61 (a third direct run, `cuad/diagnostic-direct-sonnet.json`: 59) | 100, 100, 99 |
| direct-unchecked | 56, 60 | 100, 100, 99 |
| grouped | 61, 65 | 101, 102, 102 |
| grouped+dedup | 63, 60 | 102, 102, 100 |
| routed (Haiku first) | 59, 59 | 92, 92, 92 |

Difference to direct in the same run, `grouped`: CUAD −1, +4; BFCL +1, +2, +3. `grouped+dedup`: CUAD +1, −1;
BFCL +2, +2, +1. `routed`: CUAD −3, −2; BFCL −8, −8, −7.

## What the planner picked

- **CUAD: `grouped+dedup` (−9.9%), then `grouped` (−15.7%).** The pick changed between runs, and the quality
  edge it rests on changes sign: the same plan was 1 record above direct, then 1 below (it then failed the
  quality rule). The CUAD recommendation is not reproducible; the stable facts are that grouped plans save
  10–21% and score within about ±4 records of direct, and that routing saves 92–93% and loses 2–3 records.
- **BFCL: `grouped` all three times (−37.7%, −38.5%, −40.0%).** Grouping was above direct by 1–3 records every
  run. Routing lost 7–8 records every run (92 each time), so that loss is real, not noise.

## Size of the noise

On the same 102 CUAD records, a plan's score moved by 0–4 records between runs (direct alone: 59–62 over three
runs). Direct-unchecked varied by 4, grouped by 4. That is up to about 4 points, as large as every difference
between CUAD plans except routing. On BFCL the range was 0–2 records. Cost per plan moved by under 15% on CUAD
(`grouped+dedup` $0.417 to $0.373, from varying output length) and under 8% on BFCL, so cost differences under
about 10% between plans are not reliable either.

## Validation and retries, again

CUAD `direct`: 1 and 2 retry requests; the second run still ended with 1 unresolved record (the first had 0), so
recovery is not guaranteed. `direct-unchecked` had 1 unresolved both times. `routed`: 1 retry request each run.
BFCL: `routed` 2, 1 and 2 retry requests; `direct` 0, 0 and 1; 0 unresolved in every run. Retries fire at a
similar low rate each time. As before, I did not itemise the rejection reasons in these repeats.

## Conclusion

Single replays of 100 records cannot rank plans that differ by a few records, as the first CUAD run did. They can
establish large effects (routing's 7–8 point loss on BFCL, grouping's 10–38% saving) and a plan's direction when
it repeats (BFCL grouping held quality 3 out of 3). Replay at least twice before acting on a close call.

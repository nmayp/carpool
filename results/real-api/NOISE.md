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
- **CUAD routing loses records in 3 of 3 runs** (−3, −2, −7; mean 58.0 against direct's 62.0). With a standard
  deviation of 1–2 records per plan, that is a small but probably real loss, not the noise I called it after one
  run. Its saving is stable at 92–93%.
- **CUAD `direct-unchecked` was below `direct` in 3 of 3 runs** (−6, −1, −6; mean 57.7 against 62.0), but retries explain only 0–1 records of that (see below).
- **BFCL: `grouped` all three times (−37.7%, −38.5%, −40.0%).** Grouping was above direct by 1–3 records every
  run. Routing lost 7–8 records every run (92 each time), so that loss is real, not noise.

## Size of the noise

On the same 102 CUAD records, one plan's score had a standard deviation of 1.0–2.1 records over three runs and
a range of 2–5 (direct alone: 59–63 over four runs). So a CUAD difference of 1–2 records between plans is
noise, 4 or more is probably not (grouped vs direct: no; routed and direct-unchecked vs direct: yes). On BFCL the
range was 0–2 records. Cost per plan moved by under 15% on CUAD (`grouped+dedup` $0.373 to $0.428, `grouped`
$0.400 to $0.446, from varying output length) and under 8% on BFCL, so cost differences under about 10% between
plans are not reliable either.

## Validation and retries, again

CUAD `direct`: 1, 2 and 2 retry requests, with 0, 1 and 0 unresolved records, so a record can still be lost
after retries. `direct-unchecked`: 1, 1 and 0 unresolved. `routed`: 1 retry request each run. BFCL: `routed` 2, 1
and 2 retry requests; `direct` 0, 0 and 1; 0 unresolved in every run. Retries fire at a similar low rate each
time. As before, I did not itemise the rejection reasons in the repeats.

## Why was `direct-unchecked` below `direct` on CUAD?

In the three replays `direct` beat `direct-unchecked` by +6, +1, +6 records. Investigation:

1. **What differs in the code.** The two plans send identical prompts (apart from a per-plan cache-isolation tag).
   `direct` additionally retries a record whose reply did not parse or failed the schema or a check
   (`carpool/extract.py`, `validate`); `direct-unchecked` accepts whatever parses. So only records whose first
   attempt failed can differ.
2. **How many first attempts fail.** In the repeats `direct` needed 1, 2 and 2 retry requests and
   `direct-unchecked` ended with 1, 1 and 0 unresolved records. In the per-record diagnostic
   (`cuad/diagnostic-direct-sonnet.json`) every rejection was an unparseable reply.
3. **A paired measurement with no sampling noise** (`bench/suite/paired_retry.py`; `cuad/paired-retry-1.json`,
   `cuad/paired-retry-2.json`; $0.42 each). One set of first attempts serves both arms; the records whose first
   attempt failed are re-asked through the checked path, which is what `direct` does. Result, 102 held-out records:

   | pass | unchecked (first attempts) | direct (after retries) | rescued by retries | first attempts that failed |
   |---|---|---|---|---|
   | 1 | 59 | 60 | 1 | 1 (unparseable) |
   | 2 | 59 | 59 | 0 | 0 |

   No first attempt failed the schema or a check in either pass, so the checks (`grounded`) rejected nothing.
   **Validation and retries are worth 0–1 records per run here, nowhere near the 4-record mean gap.**
4. **So the rest of the gap is not caused by validation.** Nothing else in the code path differs. Pooling the draws
   of this one-request-per-record procedure on the same 102 records: replay `direct` 62, 61, 63; replay
   `direct-unchecked` 56, 60, 57; the paired first attempts 59, 59; the diagnostic direct run 59; paired retried
   arms 60, 59. The three replay `direct` runs are the top three of the six replay draws, which by chance alone
   would happen about 1 time in 20 (one-sided; 1 in 10 two-sided), and the untagged runs fall inside the
   `direct-unchecked` range. That is weak evidence of anything at all, and I could not find a mechanism.
   I rate it most likely sampling noise with a small chance of an unidentified effect specific to the replay
   harness; resolving it would take several more replay runs of just these two plans (about $0.94 each), which
   I did not run because the budget left was too small to settle it.

## Conclusion

Single replays of 100 records cannot rank plans that differ by a few records, as the first CUAD run did. They can
establish large effects (routing's 7–8 point loss on BFCL, grouping's 7–38% saving) and a plan's direction when
it repeats (BFCL grouping held quality 3 out of 3). Replay at least three times before acting on a close call; on CUAD even three runs left the planner's pick unstable.

# BFCL v3 "simple": real function calls (Sonnet 5.5 direct API, Haiku 5.5 cheap)

Workload: `bench/suite/data/bfcl-simple/` (`bench/suite/real_bfcl.py`; Apache 2.0, Patil et al., Berkeley
Function Calling Leaderboard; SHA-256 of both source files in `workload.json`). Each record: one function spec
and one user request; the answer is `{name, arguments}`. The leaderboard's gold allows several values per
parameter and optional parameters, which exact match cannot represent, so the converter keeps only the 173 of
400 records whose gold is unambiguous (scalar single values; optional parameters dropped from the gold and
the instruction says to omit them) and samples 150. A call is correct when the name and the arguments equal
the gold (strings ignore case and spacing). That is **stricter than the leaderboard** (no string
normalisation, no alternative values) and identical for every plan. Check: `tool_call` (new in
`carpool/extract.py`, tested in `tests/test_tool_call_check.py`): the function exists, required parameters are
present, no unknown parameters, declared types. 105 held out, 45 tuning.

Files: `bfcl-simple.json` (replay, run 2026-11-28), `diagnostic-direct-sonnet.json` and
`diagnostic-direct-haiku.json` (per-record direct runs, `bench/suite/diagnose.py`).

## Replay (`bfcl-simple.json`), cost $0.66 (estimate $0.57)

| plan | correct | unresolved | requests | retry requests | cost | cost per correct vs direct [95%] | regressions / improvements vs direct |
|---|---|---|---|---|---|---|---|
| direct | 100/105 (95.2%) | 0 | 105 | 0 | $0.198 | — | — |
| direct-unchecked | 100/105 | 0 | 105 | 0 | $0.198 | −0.1% | 0 / 0 |
| grouped (10) | 101/105 | 0 | 11 | 0 | $0.125 | −37.7% [−40%, −36%] | 1 / 2 |
| grouped+dedup | 102/105 | 0 | 11 | 0 | $0.129 | −36.2% [−38%, −35%] | 0 / 2 |
| routed (Haiku first) | 92/105 (87.6%) | 0 | 13 | 2 | $0.0136 | −92.6% [−93%, −92%] | 9 / 1 |

**Recommendation: `grouped`** (−37.7% cost per correct record, quality 101 vs 100 of 105, no quality loss).
Grouping kept call accuracy on agent-style requests (1 regression, 2 improvements; the 95% upper bound on the
regression rate is 5%). **Routing hurt:** −7.6 points (92 vs 100, 9 regressions against 1 improvement). The
planner rejected it. Haiku 5.5 alone (`diagnostic-direct-haiku.json`) got 93/105, so most of the routing
loss is Haiku's, not grouping's; Haiku's misses are non-gold currency/place names ("Japanese Yen" for
`JPY`, "New York" for "New York, NY"), percentages given as 5 instead of 0.05, and added optional
parameters. Sonnet's 5 misses are of the same kinds (`diagnostic-direct-sonnet.json`: "Beef Lasagna Recipe"
for "Beef Lasagna", 3 instead of 0.03, "Japanese Yen", a dropped `detail`, an added `units`). Several are arguably
fair answers the leaderboard's normalisation or alternative values would also reject or accept; we did not
re-score them.

## Validation and retries

Fired only in the routed plan: 2 retry requests (the report does not itemise why: a `tool_call` rejection or an
unparseable reply, and we did not capture which), 0 unresolved. None in `direct`, `grouped`, `grouped+dedup`, and none in the two direct
diagnostic runs. Sonnet and Haiku produced calls that fit the spec almost every time, so the check cannot
help with what actually went wrong: values that are valid for the spec but not the gold (wrong normalisation,
wrong scale). Whether retries recovered those 2 records is not separable from the report; the 9 regressions
show that the routed plan's other failures were accepted by the check.

## Cost and a discarded run

Final run $0.66 + diagnostics $0.21 = $0.88. An earlier run of this workload ($0.73 + $0.23 diagnostics) is
**not reported**: its converter let nested-object arguments through, whose gold leaves are lists of
alternatives, so no model answer could match one record (`simple_260`). It was fixed (nested-object gold is
now skipped), the sample regenerated and everything rerun. That run's results were not used.

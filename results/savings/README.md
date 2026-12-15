# how much one session saved: `carpool savings`

`carpool savings LOG` reads one Claude Code transcript and estimates how much grouping the tasks into that one
conversation saved, with a 90% range, without running anything again. It reports two currencies: API dollars at list
price, and plan (subscription) usage.

```bash
carpool savings ~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl
carpool savings agent-<id>.jsonl --json
```

**The baseline is one fresh conversation per task**: the same tasks given to one helper each. It is not a saving
against doing the tasks yourself in the main conversation, which the public SWE-bench check found cheaper than any way
of delegating ([`public-own-arm.json`](../../bench/optimizer_lab/results/public-own-arm.json)). The first task costs
the same either way and is not counted.

## what was tested

| Check | Sessions | Dollars: covered | Dollars: median ± (max) | Plan %: covered at every weight | Plan %: median ± (max) | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Held-out live test (R54): 4 packages the calibration never saw | 8 | **8/8** | 5.5 (5.9) points | **8/8** | 10.4 (10.9) points | [`r54-held-out.json`](r54-held-out.json) `fresh` |
| Same rule, every calibration session left out by package | 22 | 21/22 | 5.5 (7.1) | 20/22 | 10.2 (11.4) | [`r54-held-out.json`](r54-held-out.json) `all_subagent` |
| What ships (R55): first-task constants, 22 sessions left out by package | 22 | 21/22 | 5.3 (6.8) | 20/22 | 10.2 (11.3) | [`r55-deploy-check.json`](r55-deploy-check.json) |

The goal was a range that holds at least 85% of the time with a median half-width of at most 15 points. Mean saving
in the 8 held-out sessions: 59.8% of dollars and 65.7% of plan usage at the central plan weights.

**How R54 ran.** The plan, predictions and scoring code were written and hashed before any session. 8 Claude Code
subagent sessions (Claude Sonnet 5.5) each fixed 12 small bugs one after another in one conversation, two sessions per
package (glom, pint, simplejson, toolz). Every task was also run alone twice: 96 solo runs, all accepted, and all 96
grouped turns accepted. The truth for a session is its grouped cost against the mean of those solo runs. The rule was
fixed before the four packages were run, on 14 earlier sessions in 7 other packages (joblib, jsonschema, mpmath,
parsimonious, pyflakes, transaction, zict). Each session's range was then computed without its own package (from the
other 10) and scored once.

**What R55 changed.** R54 took two setup constants (a fresh conversation's first-call context and cache write) from
the solo runs, which a user does not have. The command takes them from the session's own first task, which starts a
fresh conversation. When that first call read nothing from cache (4 of the 22 sessions), the write is estimated as
0.369 × its context. This was registered before it was scored, on saved data only (no model calls). It is a
cross-validation on the same 22 sessions, not a second held-out test.

## how it works

For each task after the first, the transcript gives the task's calls and their token counts. The replay prices those
calls as in a fresh conversation: the context carried over from earlier tasks comes off every cache read, and a fresh
first-call cache write is put back. A factor fit on the 22 calibration sessions turns the replay into the solo cost.
The range is split-conformal by package: its half-width is the largest error of any calibration package against the
other packages. Per-session calibration values (no text): [`carpool/data/savings_calibration.json`](../../carpool/data/savings_calibration.json).
[`tests/test_savings.py`](../../tests/test_savings.py) recomputes the R55 row from that file.

## limits and failures

- **Only one setup is tested:** Claude Code subagent sessions on Claude Sonnet 5.5, 6 to 12 small bug fixes in Python
  packages, tasks sent one message at a time. The command adds a note when a log has other models or another task count.
- **A helper given every task in one launch prompt cannot be measured yet.** The transcript then has one prompt, so
  there are no task boundaries; the command stops with an error. This is how `/carpool:helper` works now.
- **8 held-out sessions cannot prove 90%.** With 8 of 8 covered, the 95% lower bound on coverage is about 69%.
- **Plan weights were fit after the fact** from plan-meter readings on earlier rounds (read weight 0.02 to 0.04,
  output 3 to 5); the plan range is the union over that set. The live meter check during R54 could not confirm them:
  other sessions on the same account used the same 5-hour window, so none of its 35 readings was clean.
- **Dollar percentages assume Anthropic's current price ratios** (cache write 1.25× input, cache read 0.05×, output 5×,
  as for Claude Opus 5.5 and Sonnet 5.5). At other ratios they are not calibrated.
- **No range for tool calls or total tokens.** Grouping used more calls and tokens than one helper per task, yet cost
  less, because cached context is cheap. No per-session method reached the targets set for calls (±20) and total
  tokens (±25) in the form a user has, so the command does not report them.
- R54 cost about $48 at list price: $21.31 for the helper sessions and $26.82 for the session that handed out the tasks.

# The band's saving range: does it hold on tasks it has never seen? (Test 2b, 2026-12-18)

**Result: 9 of 10 real savings fell inside the range the band would show, and over all 10 it predicted 9.5% where the
real saving was 10.0%.** The frozen rule needed 8 of 10.

## The test

- **What the band predicts.** From a chat's own requests, the share of plan units Carpool's levers took out. Its range
  spans the 9 plan-meter weight pairs, the size of the cut text within 10%, and 2 points more on each side for Claude
  doing slightly different work from one run to the next. The 2 points were declared in the design, from the residuals of
  an earlier test (Test 2) whose runs are not published, so they cannot be checked here.
- **Tasks:** the first 10, sorted by name, of `bench/optimizer_lab/fixtures/bugfix_large2` and `bugfix_large3`. None
  was used to fit the rule. Each ran once with Carpool's levers (`policy`) and once without (`control`): `claude -p`,
  Sonnet, the same prompt and tools, the arm order alternating, hidden tests after each run. One warm-up pair, not
  scored, ran first so both arms started with the start-up text cached.
- **Real saving:** 1 − the policy run's plan units / the control run's, at the point weights (cache read 0.03, output
  4, input and cache writes 1).
- **Frozen first:** `frozen/DESIGN-2b.md` and the two scripts that ran and scored the test were hashed at 22:51:30Z, 13
  seconds before the first run (`frozen/SHA256SUMS`). The scripts name this container's paths, so only their hashes are
  public. The hashes were not committed before the test; they are published here only after its result, so git cannot
  show that the design came first.

## Result

| task | predicted | band range | real | inside | requests (policy / control) |
| --- | ---: | --- | ---: | --- | --- |
| capwords | 9.4% | 7.9% to 11.1% | 9.3% | yes | 5 / 5 |
| dedupe | 9.6% | 8.1% to 11.1% | 8.7% | yes | 4 / 4 |
| fizzbuzz | 9.3% | 7.8% to 10.8% | 7.5% | yes, with the 2 points | 4 / 4 |
| flatten | 9.4% | 7.9% to 10.9% | 19.1% | **no** | 4 / 5 |
| leapyear | 9.6% | 8.1% to 11.1% | 8.2% | yes | 4 / 4 |
| parsekv | 9.3% | 7.9% to 10.6% | 7.5% | yes, with the 2 points | 3 / 3 |
| prime | 9.5% | 8.0% to 11.0% | 9.8% | yes | 4 / 4 |
| rotate | 9.6% | 8.1% to 11.1% | 8.8% | yes | 4 / 4 |
| safediv | 9.4% | 7.9% to 10.9% | 8.5% | yes | 4 / 4 |
| second | 9.5% | 8.1% to 10.9% | 11.5% | yes, with the 2 points | 3 / 3 |

- 6 of 10 fell inside the range without the 2 points, 9 of 10 with them.
- The miss, flatten, is a task where the run without Carpool took one more request.
- Every run passed its hidden tests (10 / 10 in each arm). The 22 runs cost $1.65 at list price.

## Limits

- Ten short bug-fix tasks, one model, one machine. The band's figure for a long chat rests on the same counting, not
  on this test.
- The weights are those of the time, which counted a 1-hour cache write like input. The band has since weighed a
  1-hour write at 1.86 on a plan ([plan-meter](../plan-meter/README.md)); this test does not cover that change.
- Independent reproduction is pending until someone unaffiliated runs it.

## Reproduce

Free, in under a second (Python 3.9 or later, nothing to install):

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/band-range/analyze.py
```

It checks the design's hash (its sha256 begins `a94dfc0f823bac5f`) and recomputes the table and every figure above from `runs.jsonl` (each run's hidden
check, list price and every request's token counts; session ids removed), by the frozen score copied without its
paths. It exits 1 if any differs.

Running the test again needs Claude Code signed in and about $2 at list price. The runner is not published: it names
this container's paths. The design says what it did.

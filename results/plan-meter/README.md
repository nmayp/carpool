# How a claude.ai plan's limits count 1-hour cache writes

**Question.** Claude Code writes the main conversation's cache for 1 hour and a helper agent's for 5 minutes. At list
price a 1-hour write costs 2× input and a 5-minute one 1.25×, a ratio of 1.6. Nothing official says how a
plan's usage limits count the two. The 5-minute cache lever's plan saving depends on that ratio.

**Answer (one block, design frozen before it ran).** A 1-hour write counts about **1.8×** a 5-minute one. If a
5-minute write counts the same in every chat, the range is **1.75 to 1.95**. Without that assumption it is **1.4 to
1.95**. **Equal counting fits no reading**, whatever the other weights, the timing lag or the account's other use.
Carpool now uses 1.8 and carries the 1.4 to 1.95 range in every plan figure it shows.

## Why it is hard, and what the test does about it

- **One meter for the whole account.** It shows whole percents, about 600k plan units a point here, and it counts
  every chat on the account.
  - The test logs every request that ran in this session, with its exact token counts.
  - It fits a steady rate for any use it did not log.
- **A ruler.** A helper agent (Sonnet 5.6, Read only) read a fresh file of random words at each step. Its next
  request wrote that file to the 5-minute cache. The limit's reading arrives with each reply, so the ruler both
  spends at a known rate and reads the meter, every few seconds.
  - The plugin's own model calls were not used as the ruler. The reading does not refresh on their replies, so they
    cannot be timed against it.
- **The paired chats.** Three fresh Claude Code chats (Sonnet 5.6) each made the same six Reads of about 25.7k
  tokens, at a set time:
  - A2 wrote its cache for 5 minutes.
  - B2 and C2 wrote theirs for 1 hour.
  - Each chat sent two requests. Their exact counts come from the chats' own transcripts.
- **The fit** (`fit.py`). Each candidate weight prices every request in units. A weight fits when one size of a
  percent meets every reading:
  - The input token and the 5-minute write count 1.
  - The read weight runs 0.02 to 0.04 and the output weight 3 to 5.
  - An Opus token counts 1, 1.67 or 2.5× a Sonnet one.
  - The meter's lag runs 0 to 20 s.
  - Unlogged use runs 0 to 80k units a minute.

The frozen design is in [`design.txt`](design.txt). It was written before the block started, and its sha256 begins
`84d26fab5cd4a4e2`. The snapshot commits it names are on this branch's history.

## Result

245 requests and 234 readings. The 5-hour limit went from 38% to 44% (six crossings).

| Unlogged use (units a minute) | 1-hour write weights that fit (5-minute write 1) |
| --- | --- |
| 0 to 35,000 | none |
| 40,000 | 1.80 to 1.95 |
| 45,000 | 1.75 to 1.95 |
| 50,000 and up | none |

With the 5-minute chat's own write weight `q` free:

| Unlogged use | 1-hour weight | q |
| --- | --- | --- |
| 45,000 | 1.70 to 1.95 | 0.85 to 1.05 |
| 50,000 | 1.60 to 1.90 | 0.80 to 0.95 |
| 55,000 | 1.55 to 1.85 | 0.65 to 0.85 |
| 60,000 | 1.45 to 1.75 | 0.60 to 0.70 |
| 65,000 | 1.40 to 1.65 | 0.50 to 0.60 |

A 1-hour weight of 1, equal counting, fits at no rate of unlogged use and no setting of the other weights.

**Cost of the block.** At list price it came to about $8.30: the ruler $5.83, the three chats $1.96 and this chat
$0.50. It used 6 points of the 5-hour limit, and the weekly limit ended at 77%.

## Caveats

- **One block.** No second block was run. The weekly limit was near the test's 80% stop rule.
- **Unexplained use.** About 40k to 65k units a minute of use this session did not log was needed to fit any weight.
  - No other cloud chat of the account was running then. The source is not known.
  - A steady rate is the simplest model, and a bursty one could shift the range.
- **Whole percents.** The reading resolves about 600k units. The chats' writes were about 155k each, so each chat
  moved the meter by about a quarter of a point. The fit rests on where the crossings fell.

## What changed in Carpool

- `carpool/data/savings_calibration.json` has `plan_write_1h: [1.8, 1.4, 1.95]`, the point and its range.
- The band (`hooks/register.tsx`) counts a 1-hour write at 1.8 plan units and gives every plan figure the range
  over 1.4 to 1.95.
  - The 5-minute cache lever's own saving is now counted request by request. A pause between 5 minutes and an hour
    counts against it, and each keep-warm refresh is paid out of it.
  - Counts made under the old rule start over.
- `carpool savings` and the replay (`carpool/session_sim.py`) price 1-hour writes on the plan at 1.8 too.

## Reproduce

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/plan-meter/fit.py
```

It reads `requests.csv` and `readings.csv` (times in seconds from the block's start; no ids or paths), prints both
tables in a few seconds, checks them, the counts and the design's hash against this page, and exits 1 if any
differs. Python 3.9 or later, nothing to install. The hash was first committed with the result, so git cannot show
that the design came first. Running a block again needs a claude.ai plan, about $8 of usage at list price, and a
quiet account. That run is the independent reproduction still pending.

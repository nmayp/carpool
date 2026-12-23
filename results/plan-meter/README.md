# How a claude.ai plan's limits count 1-hour cache writes

**Question.** Claude Code writes the main conversation's cache for 1 hour and a helper agent's for 5 minutes. At list
price a 1-hour write costs 2× input and a 5-minute one 1.25×, a ratio of 1.6. Nothing official says how a
plan's usage limits count the two. The 5-minute cache lever's plan saving depends on that ratio.

**Answer (one block, design frozen before it ran).** This block does not settle the weight by itself. To fit at
all it needs use that it did not log, 18% to 22% of what moved the meter, from a source it could not name, and the
answer depends on how that use ran:

- **If it ran at one steady rate,** a 1-hour write counts about **1.86×** a 5-minute one: the weight, in steps of
  0.01, that the most settings of the fit meet. If a 5-minute write counts the same in every chat, the range is
  **1.72 to 2.01**. If the 5-minute chat's own writes may count anywhere from 0.5 to 2 times the ruler's, it is
  **1.35 to 2.28**. Equal counting fits at no steady rate and no setting of the other weights or the timing lag,
  unless the 5-minute chat's own writes count for nothing.
- **If its rate changed once,** at any half minute of the block, every weight from **0.57 to 2.29** fits, equal
  counting included (0.39 to 2.38 with the 5-minute chat's writes free from 0.5 to 2 as well).
- **With no limit on how it ran,** the readings fit any weight: use that is not logged can fill any gap.

Carpool uses 1.86 and carries the 0.57 to 2.29 range in every plan figure it shows.

**Corrected 2026-12-23.** The first version of this page gave 1.8, 1.75 to 1.95 and 1.4 to 1.95. Its fit tried
the account's unlogged use only in steps of 5,000 units a minute, from 0 to 80,000, and with `q` free only from
45,000 to 65,000, a window it gave no reason for. `fit.py` now solves for every rate that fits, exactly. The design named no rule for
picking one weight. The same version put this chat at $0.50 and the block at about $8.30, pricing Opus 5.5's
cache reads at 0.1 of input where its list price is 0.05.

**Corrected again the same day,** after a review. The fit stepped the weight by 0.05, which gave 1.85, 1.75 to 2.0
and 1.35 to 2.25; it now steps by 0.01. It now also uses the two ends of the record: the first reading's level was
already passed, and the level above the last reading was not yet. In steps of 0.05 it still gives those values. Its check
that the exact solve agrees with a direct test of each rate had tested only 2 settings that fit. It now tests every
setting that fits at five weights, 2 units a minute inside and outside each end of its rates.

**Corrected a third time the same day,** after another review. The page said equal counting fits at no rate of the
account's other use. That holds for a steady rate only: if the rate changes once, equal counting fits. The range
Carpool carries was 1.35 to 2.28, from a steady rate; it is now 0.57 to 2.29, which a rate that changes once allows.

## Why it is hard, and what the test does about it

- **One meter for the whole account.** It shows whole percents, 600k to 690k plan units a point here at the fitted
  weights, and it counts every chat on the account.
  - The test logs every request that ran in this session, with its exact token counts.
  - It fits a steady rate for any use it did not log, and then a rate that changes once (`one_change.py`).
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
  - That makes 135 settings. For each one and each 1-hour weight from 1.0 to 3.0 in steps of 0.01, `fit.py` solves
    for the steady rates of unlogged use, 0 or more units a minute, that meet every reading.
  - The design named the size of a percent, the 1-hour weight and the lag. The other weights and the unlogged use
    were added in the analysis, after the readings were in.

The frozen design is in [`design.txt`](design.txt). It was written before the block started, and its sha256 begins
`84d26fab5cd4a4e2`. The snapshot commits it names are on this branch's history.

## Result

245 requests and 234 readings. The 5-hour limit went from 38% to 44% (six crossings).

| 1-hour write weight (5-minute write 1) | Settings that fit (of 135) | Unlogged use that fits (units a minute) |
| --- | --- | --- |
| 1.72 | 2 | 43,589 to 44,821 |
| 1.75 | 8 | 42,060 to 48,969 |
| 1.80 | 19 | 38,148 to 48,082 |
| 1.85 | 27 | 37,162 to 49,279 |
| 1.90 | 21 | 37,014 to 48,654 |
| 1.95 | 14 | 38,989 to 48,586 |
| 2.00 | 4 | 39,237 to 44,703 |
| 2.01 | 1 | 43,975 to 44,351 |

Every weight from 1.72 to 2.01 fits some setting; the table shows each 0.05 and the two ends. No other weight
from 1.0 to 3.0 fits any setting at any steady rate. Some rates inside the spans of 1.75, 1.85, 1.90 and 2.00 fit no setting.

With the 5-minute chat's own write weight `q` free from 0.5 to 2:

| 1-hour weight | Unlogged use that fits | q |
| --- | --- | --- |
| 1.35 | 66,674 to 67,616 | 0.50 |
| 1.40 | 62,542 to 71,695 | 0.50 to 0.55 |
| 1.45 | 59,366 to 71,576 | 0.50 to 0.60 |
| 1.50 | 56,189 to 71,869 | 0.50 to 0.70 |
| 1.55 | 52,067 to 71,056 | 0.50 to 0.75 |
| 1.60 | 49,117 to 69,005 | 0.50 to 0.80 |
| 1.65 | 46,375 to 66,133 | 0.55 to 0.90 |
| 1.70 | 43,633 to 63,415 | 0.65 to 0.95 |
| 1.75 | 40,890 to 60,779 | 0.70 to 1.00 |
| 1.80 | 37,032 to 58,143 | 0.75 to 1.10 |
| 1.85 | 34,233 to 55,365 | 0.80 to 1.15 |
| 1.90 | 31,107 to 52,286 | 0.90 to 1.20 |
| 1.95 | 27,931 to 49,784 | 0.95 to 1.30 |
| 2.00 | 23,908 to 46,083 | 1.00 to 1.35 |
| 2.05 | 22,170 to 42,208 | 1.05 to 1.45 |
| 2.10 | 20,365 to 39,470 | 1.15 to 1.50 |
| 2.15 | 18,155 to 35,468 | 1.25 to 1.55 |
| 2.20 | 16,064 to 27,738 | 1.40 to 1.60 |
| 2.25 | 16,991 to 19,378 | 1.55 to 1.60 |
| 2.28 | 15,806 to 15,952 | 1.65 |

Every weight from 1.35 to 2.28 fits some setting here too. At 1.35 to 1.61, `q` sits at the bottom of its window: a `q` below 0.5 fits lower weights still, down to
1.00 with `q` from 0 to 3, where the 5-minute chat's writes would count for nothing. Counting the 5-minute chat's
writes at half the ruler's, or less, has no reason behind it; it is there to show how far the answer leans on
`q` = 1.

A 1-hour weight of 1, equal counting, fits at no steady rate of unlogged use and no setting of the other weights,
with `q` fixed at 1 or free from 0.05 to 3. It fits only at `q` = 0.

### If the unlogged use was not steady

`one_change.py` lets that use run at one rate until a half minute of the block and at another after it. With `q` = 1,
every weight from 0.57 to 2.29 fits some setting, and 0.56 and 2.30 fit none. Equal counting fits too: at a read
weight of 0.04, output 5, Opus 2.5 and a lag of 2 s, with the rate going from about 51k to 84k units a minute at
minute 9. With `q` free from 0.5 to 2 as well, every weight from 0.39 to 2.38 fits. A rate that may change more than
once lets more weights fit, and with no limit on how the use ran, every weight does.

**Cost of the block.** At list price it came to $8.08: the ruler $5.83, the three chats $1.96 and this chat $0.29
(4 requests on Opus 5.5). It used 6 points of the 5-hour limit, and the weekly limit ended at 77%.

## Caveats

- **One block measured the weight.** This is block 2. Block 1 tried the plugin's own model calls as the ruler:
  about 650k tokens over three minutes left no trace on the meter beyond what the chat's own requests explain, so
  they were not used, and block 2 uses a helper agent. No third block was run. The weekly limit was near the test's
  80% stop rule.
- **Unexplained use.** About 37k to 49k units a minute of use this session did not log was needed to fit any
  weight (16k to 72k with `q` free).
  - No other cloud chat of the account was running then. The source is not known.
  - It came to 18% to 22% of what moved the meter. The fit assumes it ran at one rate; if that rate changed once,
    0.57 to 2.29 fit, equal counting included (above).
- **Whole percents.** The reading resolves 600k to 690k units. A2 wrote 262,673 tokens, B2 154,589 and C2 155,096:
  at the fitted weights each chat's writes came to 0.4 to 0.5 of a point. The fit rests on where the crossings fell.
- **Choices made after the readings.** The ranges of the read, output and Opus weights, the lag and `q` were set in
  the analysis, and the readings do not pin them. With a steady rate, a read weight of 0.01 to 0.04 fits as well, and any output weight from 0 to 20,
  and the 1-hour weight stays 1.72 to 2.05 over them. The single weight the most
  settings meet moves with the Opus weight: 1.94 at 1, 1.86 at 1.67 and 1.78 at 2.5.

## What changed in Carpool

- `carpool/data/savings_calibration.json` has `plan_write_1h: [1.86, 0.57, 2.29]`, the point and its range.
- The band (`hooks/register.tsx`) counts a 1-hour write at 1.86 plan units and gives every plan figure the range
  over 0.57 to 2.29.
  - The 5-minute cache lever's own saving is counted request by request. A pause between 5 minutes and an hour
    counts against it, and each keep-warm refresh is paid out of it.
  - The band keeps a chat's token counts and applies the plan weights when it draws, so a new weight reaches an
    open chat without starting its count over. The build that first brought a measured weight, 1.85, also priced
    each model's cache reads at its own list price, which changes what the band counts, so it started each open
    chat's count over once. 1.86 came in a build that only changed the weight, and 0.57 to 2.29 in one that only changed the range.
- `carpool savings` and the replay (`carpool/session_sim.py`) price 1-hour writes on the plan at 1.86 too.

## Reproduce

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/plan-meter/fit.py
python3 results/plan-meter/one_change.py
```

It reads `requests.csv` and `readings.csv` (times in seconds from the block's start; no ids or paths), prints both
tables in about a minute, checks every figure on this page, the counts and the design's hash, and exits 1
if any differs. `one_change.py` checks the range with `q` free and a rate that changes once, in three to five minutes. Python 3.9 or later, nothing to install. The hash was first committed with the result, so git cannot show
that the design came first. Running a block again needs a claude.ai plan, about $8 of usage at list price, and a
quiet account. That run is the independent reproduction still pending.

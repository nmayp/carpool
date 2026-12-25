# Paired test on new projects, v8 (frozen before any chat starts)

Purpose: the full run (v4, results/claude-code-full) lost no pass in 147 distinct projects, but its lost-pass bound
over them is 2.02%, above the brief's 2% goal, and v5 to v7 reran its exercises. v8 runs the same two arms on six
projects none of those tests used, to see whether the bound over all distinct projects comes down to 2% or below.

Projects: six Exercism Python concept exercises (exercism/python at 09b1577f459f, MIT), picked before any chat by
random.Random(8).sample of the 17 whose track status is beta (deprecated and wip ones left out): guidos-gorgeous-lasagna,
locomotive-engineer, ghost-gobble-arcade-game, cater-waiter, chaitanas-colossal-coaster, plane-tickets. Each was
checked here first: its starting code fails its official tests and its example solution passes them. They are laid out
by the full run's rule (build_v8.py): a chat sees the exercise's .docs, its starting code and two thirds of its test
methods; the full test files grade it. Family: concept.

Arms: the full run's, on its own code. `control` runs on commit 4553bb8 and `all` (every plugin lever) on 6da9432:
each is the full run's snapshot tree (5adbf7d, 9fae28c) with the six exercises added and nothing else, no checks.
Model Sonnet 5.6, the "carpool" cloud environment, fresh Claude Code cloud sessions, clone depth 1.

Steps and grading: the full run's texts (runplan-v8.jsonl). Step 1: solve it. Step 2: check the solution against every
rule in .docs and add tests. Then the grade message, which fetches the hidden checks from commit a110ef2 and runs the
full official tests on a temporary copy of the project.

Modes and order: in the picked order, the first three projects run interactive (step 2 at least 65 minutes after step 1
ended, past the 1-hour cache) and the last three queued (step 2 at once). Within each mode the arm that starts first
alternates. Chats 7 and 8 (the first queued pair) run first, through grading, as a smoke check that the grade line
comes back; the other ten then start together.

Cost: Claude Code's list price (costUSD) of steps 1 and 2 from its last result before the grade message, checked
against its tokens at Sonnet 5.6 list rates; the grading turn is left out.

Decision rule:
- Quality (the purpose): no lost pass (control passes, all fails) in v8, and the upper bound 1 - 0.05^(1/n) on the
  lost-pass rate is at most 2%, where n counts each distinct project graded in both arms once: the full run's 147
  plus v8's. It must hold both over all of them and over the ones new to the arm choice (the full run's 145 plus
  v8's): with all six graded that is 1.94% and 1.96%; with three or fewer graded the second is above 2%.
- Cost, reported for v8 alone: the one-sided 95% lower bounds (paired bootstrap over projects, 10,000 draws, seed 7)
  of the saving on total spend and on cost per pass. Six pairs give wide bounds; v8 is not sized for them.

Missing data: a chat refused at start is archived and started again; no other reruns and no early stop. A pair with
an ungraded chat counts for cost and not for quality. A chat that gets any message beyond its steps and grade before
step 2 has ended (a fixed one-line retry for a stalled turn) is flagged, and the bound is also reported without it.

Known limits: concept exercises teach one idea each and are short, so both arms are likely to pass; they are public,
with solutions online and probably in training data; one model; one environment with a large start-up block. The
Claude Code client is whatever the cloud runs today, newer than the full run's, and is recorded. Pooling v8 with the
full run treats them as one test of the same arm on different days.

# Full benchmark of the Claude Code plugin, v4 (frozen before any chat starts)

Purpose: confirm on distinct projects the arm the pilot (v3, results/claude-code-pilot) picked by its frozen rule,
`all` (every plugin lever), against `control`, and settle the quality bound the pilot could not.

Projects: 155. 145 Exercism Python practice exercises (exercism/python at 09b1577f459f, MIT; left out: ledger and
markdown, whose starting code passes; micro-blog and reverse-string-unicode-style, whose example solutions do not load
here) and the pilot's 10 tasks. Families: easy (difficulty 1-2, 63), medium (3-5, 66), hard (6-10, 16), project (the
pilot's 10). Before the run every exercise was checked here: its starting code fails its official tests and its
example solution passes them.

What a chat sees: the exercise's .docs, its starting code and two thirds of its test methods (every third method of
each test class is held out, with the links to the shared test data). Step 1: solve it. Step 2: check the solution
against every rule in .docs and add tests. The pilot's tasks keep their v3 steps.

Hidden check, after step 2, sent as the chat's next message, run once from the checkout's top folder: the full official
test files in a temporary copy of the project (bench/claude-code/checks/exercism_run.py, unittest); the pilot's tasks
use their v3 checks. A chat starts from a depth-1 checkout of a commit that holds the arm file and no checks.

Pairs: each project runs once per arm, in fresh Claude Code cloud sessions, model Sonnet 5.6, in one mode. Modes:
within each family, a seeded shuffle (seed 4) puts every third project in interactive mode (step 2 at least 65
minutes after step 1 ended, past the 1-hour cache) and the rest in queued mode (step 2 sent at once). Arm order
alternates from one project to the next within each mode and family.

Cost: list price (costUSD) of steps 1 and 2 from Claude Code's own result after step 2, each row checked against its
tokens at Sonnet 5.6 list rates; the grading turn is left out. Plan quota is estimated with the v3 weights.

Decision rule (from the brief): one-sided 95% lower bounds >= 15% on total spend and on cost per pass, overall, per
family and per mode (paired bootstrap over projects, 10,000 draws, seed 7); zero lost baseline passes (control passed,
all failed); upper bound on the rate of lost passes <= 2% (1 - 0.05^(1/n) over the n projects graded in both arms,
so n >= 149 with none lost).

Missing data: a chat refused at start is started again once; a pair with an ungraded chat counts for cost and not for
quality, and is listed. No early stop, no other reruns. Sessions are archived once their row is recorded, and no more
than 45 run at once.

Known limits: exercises from a public track whose tests and solutions are online and probably in training data, so
baseline passes are frequent; one model; one cloud environment with a large start-up block.

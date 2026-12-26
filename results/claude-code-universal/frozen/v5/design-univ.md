# Universality test of the Claude Code plugin, v5 (frozen before any chat starts)

Purpose: the full run (v4, 155 projects, 46.9%) measured short two-step chats on a setup full of unused connectors.
This test asks whether the saving holds (one-sided 95% lower bound >= 15%) in three other kinds of work.

Families, 10 pairs each, 60 chats (plan: runplan-univ.jsonl, built by build_univ.py, seed 11):
- long: one chat solves five Exercism exercises one after another (step 1), then checks all five against their .docs
  and adds tests (step 2). Arms: control (commit 5adbf7d) vs all (9fae28c), as in v4.
- lean-long: the same ten five-exercise chains. Arms: lean (f7bd608: the plugin's startup-audit and startup-text only,
  so the unused connectors' tools sit behind ToolSearch and their text is cut, as on a setup without them) vs all.
  The difference is what Carpool adds for a person with nothing unused to cut: trim and clear-cold.
- lean-short: ten single exercises, two steps as in v4. Arms: lean vs all.
Exercises: drawn from the 145 of v4 with seed 11; each chain has two easy, two medium and one hard, in shuffled order;
lean-short has four easy, four medium and two hard. 60 distinct exercises.

Modes: a seeded shuffle of the ten pair slots puts slots at positions 0, 3, 6 and 9 in interactive mode (step 2 sent
at least 65 minutes after step 1 ended), the rest queued (step 2 at once); the same slots in every family. Arm order
alternates within each family and mode.

Hidden check, after step 2, sent as the chat's next message: bench/claude-code/checks/exercism_run.py at c33f550 for
each exercise, on a temporary copy of its folder, the full official tests. Each chat starts from a depth-1 checkout of
its arm's commit, which holds no checks. Model Sonnet 5.6 in both arms, the "carpool" cloud environment.

Cost: Claude Code's own list price (costUSD) of steps 1 and 2 from its result after step 2; grading left out. Each row
is checked against its tokens at Sonnet 5.6 list rates.

Decision rule: per family, one-sided 95% lower bound (paired bootstrap over pairs, 10,000 draws, seed 7) >= 15% on
total list spend and on cost per pass (pass = an exercise whose full tests pass); zero lost passes (an exercise the
base arm passed and all failed). The saving is called universal only if every family clears it. Lost-pass bound
reported for this test alone (110 exercise pairs) and pooled with v4 (265).

Missing data: a refused start is started again; a pair with an ungraded chat counts for cost, not quality, and is
listed. No early stop, no reruns. At most 20 chats live at once.

Known limits: lean is an emulation (the cut connectors still leave one line each); long means five exercises in a
chat (expected context about 100k tokens), not a multi-hour session; one model; public exercises likely in training
data.

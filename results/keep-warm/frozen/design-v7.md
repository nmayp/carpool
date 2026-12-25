# keep-warm paired test, v7 (frozen before any chat starts)

Purpose: v5 and v6 found lean setups save little where a chat pauses 5 to 60 minutes: the 5-minute cache is
written again after the pause, and the 1-hour cache costs 2x per write. keep-warm (plugin lever) refreshes the
5-minute cache while a chat is idle, at most 12 times a pause, paid only from what the 5-minute writes saved. This
test asks whether a lean setup with every lever, 5-minute writes and keep-warm costs at least 15% less than the lean
setup on the 1-hour cache over a 30-minute pause, with no lost passes.

Where Claude Code stays open: a cloud session lets its machine go about 5 minutes after a turn, and keep-warm's
timer with it (cloud check, results/keep-warm). A terminal, the desktop app or an IDE keeps it. To measure the open
case, each chat holds its own machine through the pause: after step 1 it is sent HOLD (helper-v7.md, the same text in
both arms), which starts `sleep 1800` as a background task; the chat says "back" when it ends, and step 2 is sent at
once. A probe chat (carpool v7 probe hold, commit bce601e) checked beforehand that the machine and keep-warm's timer
stay while such a task runs: during a 14-minute background task, refreshes at 4.5, 9 and 13.5 minutes each read 52,025 tokens and wrote none, and the turn after it read 52,025 from the cache. This is a measurement harness only; Carpool ships nothing that holds a machine.

Plan: runplan-v7.jsonl, built by build_v7.py from the frozen v6 plan: pairs 0-4 of lean-long and of lean-short (10
pairs, 50 exercise pairs), the same exercises, step 1, step 2 and grade text. Arms: lean (commit f7bd608: startup-audit
and startup-text only, 1-hour cache, as in v5 and v6) vs warm (commit fbc4f2c: v6's all5m tree, every lever and
FORCE_PROMPT_CACHING_5M=1, plus keep-warm as committed in 609f416, its only change). Within a pair the arm started
first alternates. All 20 chats start together. Model: Sonnet 5.6 (the cloud's "sonnet").

Steps per chat: step 1; HOLD; the "back" turn 30 minutes after the HOLD turn; step 2 at once; grade (row.grade);
LOG (prints keep-warm's log; after the measured steps).

Cost of a chat: Claude Code's list price from its last result before the grade message (step 1, HOLD, back, step 2
and the cloud's extra turns after them, the same in both arms), plus keep-warm's refreshes logged before the grade
message, priced at Sonnet 5.6 list rates ($2 a million input, $0.10 cache read, $2.50 5-minute write, $10 output):
Claude Code's result leaves the refreshes out. A refresh after step 2 and before the grade message counts against
keep-warm. Token check as v6 (Claude Code's own cost vs its tokens at list rates, within 1%).

Hidden check as v5 and v6: the grade message runs the benchmark's checks for each exercise.

Decision rule: for lean-long, lean-short and both together, the one-sided 95% lower bound (paired bootstrap over
pairs, 10,000 draws, seed 7) of the saving on total spend and on cost per pass is at least 15%, and no exercise that
passed in the lean arm fails in the warm arm. Lost-pass bound alone (50 exercise pairs) and pooled with v4 to v6 (370).
With 5 pairs a family the bounds are wide; they are reported as they come.

Missing data: a chat that errors stays missing with its pair; no early stop, no reruns. A chat whose hold failed (no
"back" within 40 minutes; step 2 sent then) is kept and flagged.

Known limits: one pause length (30 minutes); two lean families of small Python exercises; one model; the hold
emulates an open terminal in the cloud; the test does not measure plan quota (whether a subscription's limits count
a 5-minute write as cheaper than a 1-hour one); keep-warm's tool-call refreshes do not fire here (the exercises' tool
calls are short).

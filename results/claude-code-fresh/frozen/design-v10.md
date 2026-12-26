# Paired test of a fresh chat with the start-up text cut on day one, v10 (frozen before any chat starts)

Purpose: v9 measured a new user's first chats against plain Claude Code and found 8.0% (lower bound 6.9%), short of
the 15% goal. The start-up text cut did nothing there: it needed a record of which connectors and skills a user has
used, and a new chat has none. Commit 275e15c lets the cut run from the first chat, an empty record counting every
connector as unused until a chat reaches for it (then its notes come back). v10 runs v9 again with that change, to see
whether the day-one path now meets the cost goal.

Projects: v9's (v8's) six Exercism Python concept exercises, as laid out there (guidos-gorgeous-lasagna,
locomotive-engineer, ghost-gobble-arcade-game, cater-waiter, chaitanas-colossal-coaster, plane-tickets). Family:
concept. v10's own comparison is within its pairs; v9 beside it is descriptive (another day, the same client if the
cloud has not moved on).

Arms: both on this branch's code at c3b462c (which holds 275e15c), with the hidden checks removed. `control` runs on
11526d8 (arm file `control plan`) and `fresh` on 17596c4 (arm file `policy plan`). The arm file forces the arm and
nothing else: the levers are the starting plan's (trim, startup-audit, startup-text, clear-cold), delivered from the
chat's own empty history. Model Sonnet 5.6, the "carpool" cloud environment (its setup script installs the checkout and
writes the starting plan), fresh Claude Code cloud sessions, clone depth 1.

Delivery check: the grade message also prints the levers the plugin recorded for the chat
(~/.carpool/mod-sessions). Expected: `fresh` chats trim, startup-audit, startup-text and clear-cold from the chat's
start; `control` chats none. A chat that differs is reported as off design, and the result is also given without it.

Steps and grading: v9's texts (runplan-v10.jsonl, built by build_v10.py from runplan-v9.jsonl, which changes only
each chat's commit, its title and the commit the grade fetches the hidden checks from). v9's grade fetched them from
a110ef2, which the history rewrite after v9 removed from the branch; v10's fetches them from c3b462c, whose
bench/claude-code/checks and bench/claude-code/exercism are the same files as a110ef2's. Step 1: solve it. Step 2:
check the solution against every rule in .docs and add tests. Then the grade message runs the full official tests on a
temporary copy of the project and prints the levers line.

Modes and order: v9's. The first three projects run interactive (step 2 at least 65 minutes after step 1 ended, past
the 1-hour cache) and the last three queued (step 2 at once). Within each mode the arm that starts first alternates.
Chats 7 and 8 run first, through grading, as a smoke check that the grade line and the levers line come back and the
levers are as expected; the other ten then start together.

Cost: Claude Code's list price (costUSD) of steps 1 and 2 from its last result before the grade message, checked
against its tokens at Sonnet 5.6 list rates; the grading turn is left out. The chats run on a subscription, so no money
is charged; plan quota is not read per chat.

Decision rule:
- Cost (the purpose): the one-sided 95% lower bounds (paired bootstrap over projects, 10,000 draws, seed 7) of the
  saving on total spend and on cost per pass. The day-one path meets the brief's cost goal if both are at least 15%.
  Reported overall and for each mode; three pairs a mode give wide bounds, so the per-mode figures are descriptive.
- Quality: no lost pass (control passes, fresh fails). With six projects the upper bound 1 - 0.05^(1/6) on the
  lost-pass rate is 39.3%; v10 is not sized for the 2% goal and is not pooled with the earlier tests, whose policy arm
  differs.

Missing data: a chat refused at start is archived and started again; no other reruns and no early stop. A pair with
an ungraded chat counts for cost and not for quality. A chat that gets any message beyond its steps and grade before
step 2 has ended (a fixed one-line retry for a stalled turn) is flagged, and the result is also reported without it.

Known limits: six short public exercises, likely in the model's training data, already used by v8 and v9; one model;
one environment, whose connectors make the start-up block large, so the saving there is larger than in a setup with
few connectors (a lean setup is not what v10 tests). The Claude Code client is whatever the cloud runs today, and is
recorded.

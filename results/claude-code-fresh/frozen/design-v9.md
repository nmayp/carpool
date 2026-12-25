# Paired test of a fresh chat with no history, v9 (frozen before any chat starts)

Purpose: every earlier paired test gave the policy arm every plugin lever and a fixed usage profile
(bench/claude-code/used.json, which keeps two connectors' tools and notes loaded). A real fresh cloud chat has no
history: its starting plan (`carpool plan --start`, which scripts/cloud-setup.sh writes) moves every connector tool
behind tool search, and the start-up text cut has no record of what is used, so it does nothing yet. v9 measures that
path, the one a new user gets on day one, against plain Claude Code.

Projects: v8's six Exercism Python concept exercises, laid out as v8 laid them out (guidos-gorgeous-lasagna,
locomotive-engineer, ghost-gobble-arcade-game, cater-waiter, chaitanas-colossal-coaster, plane-tickets). Family:
concept. Reusing them lets the page set v9 beside v8 on the same projects; v9's own comparison is within its pairs.

Arms: both on this branch's code at f7a6d31, the commit that adds the arm file's `plan` word, with the hidden checks
removed. `control` runs on a3eb9cb (arm file `control plan`) and `fresh` on dd96329 (arm file `policy plan`). The arm
file forces the arm and nothing else: the levers are the starting plan's (trim, startup-audit, startup-text,
clear-cold), delivered from the chat's own empty history. Model Sonnet 5.6, the "carpool" cloud environment (its setup
script installs the checkout and writes the starting plan), fresh Claude Code cloud sessions, clone depth 1.

Delivery check: the grade message also prints the levers the plugin recorded for the chat
(~/.carpool/mod-sessions). Expected: `fresh` chats trim, startup-audit and clear-cold from the chat's start; `control`
chats none. A chat that differs is reported as off design, and the result is also given without it.

Steps and grading: v8's texts (runplan-v9.jsonl, built by build_v9.py from runplan-v8.jsonl). Step 1: solve it. Step
2: check the solution against every rule in .docs and add tests. Then the grade message, which fetches the hidden
checks from commit a110ef2, runs the full official tests on a temporary copy of the project, and prints the levers
line.

Modes and order: v8's. The first three projects run interactive (step 2 at least 65 minutes after step 1 ended, past
the 1-hour cache) and the last three queued (step 2 at once). Within each mode the arm that starts first alternates.
Chats 7 and 8 run first, through grading, as a smoke check that the grade line and the levers line come back and the
levers are as expected; the other ten then start together.

Cost: Claude Code's list price (costUSD) of steps 1 and 2 from its last result before the grade message, checked
against its tokens at Sonnet 5.6 list rates; the grading turn is left out. The chats run on a subscription, so no money
is charged; plan quota is not read per chat.

Decision rule:
- Cost (the purpose): the one-sided 95% lower bounds (paired bootstrap over projects, 10,000 draws, seed 7) of the
  saving on total spend and on cost per pass. The fresh path meets the brief's cost goal if both are at least 15%.
  Reported overall and for each mode; three pairs a mode give wide bounds, so the per-mode figures are descriptive.
- Quality: no lost pass (control passes, fresh fails). With six projects the upper bound 1 - 0.05^(1/6) on the
  lost-pass rate is 39.3%; v9 is not sized for the 2% goal and is not pooled with the earlier tests, whose policy arm
  differs.

Missing data: a chat refused at start is archived and started again; no other reruns and no early stop. A pair with
an ungraded chat counts for cost and not for quality. A chat that gets any message beyond its steps and grade before
step 2 has ended (a fixed one-line retry for a stalled turn) is flagged, and the result is also reported without it.

Known limits: six short public exercises, likely in the model's training data, already used by v8; one model; one
environment, whose connectors make the start-up block large, so the saving there is larger than in a setup with few
connectors. The Claude Code client is whatever the cloud runs today, and is recorded.

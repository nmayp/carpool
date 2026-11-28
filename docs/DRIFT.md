# Drift checks (`carpool drift`)

A change that passed its replay can stop holding up: inputs change, and providers update models. `carpool
drift` checks rolled-out policies and exits with status 3 when it finds drift, so a scheduled job can alert,
and optionally switch the policy off.

```bash
# free: realized numbers from the rollout log
carpool drift check --log realized.jsonl --store policies.json

# budgeted: re-measure the policy on this week's traffic against the replay that approved it
carpool drift replay fresh-workload.json --workflow invoice-extract --store policies.json \
    --source replay-approved.json --backend anthropic:claude-sonnet-5-5 --sample 60 --yes --disable-on-drift

# conversations
carpool drift replay fresh-convos.json --convo --plan model:cheap --source convo-replay.json \
    --backend claude-lean:claude-sonnet-5-5 --cheap-backend claude-lean:claude-haiku-5-5 --sample 40 --yes
```

**`check`** compares each active policy's last `--window-days` (7) of runs with two references:
- the policy's own previous `--baseline-days` (28);
- the control arm over the same window.

It looks at the unresolved rate, check pass rate, feedback accuracy, and cost per resolved record. A
difference larger than `--tolerance` (3 points) is drift. Windows with fewer than `--min-records` (50)
records are reported as too small, not flagged.

**`replay`** runs the policy's plan and the baseline again on a fresh sample. For records, it compares the
policy's quality minus direct's; for conversations, its "as good as baseline" rate, now against when the
plan was approved. A fresh replay that no longer recommends the plan is also drift. The fresh report is
saved inside the drift report.

To run it weekly, start from `examples/drift-weekly.yml` (GitHub Actions): it runs both checks on Mondays
and keeps the reports as artifacts. A failed job is the alert.

Tested offline: `tests/test_drift.py`. It covers a realized log whose policy arm degrades against both its
history and the control arm, and a fresh replay in which grouping has started to hurt quality, which trips
the check and disables the policy. No live drift run has been made yet: drift needs a policy that has been
in production for a while.

# Paired Claude Code benchmark results

- `design-4cc00646671b.json`: the frozen development design (6 pinned projects, 4 task families, queued and
  interactive, both arms, client 2.1.352, candidate = Git tree of `carpool/` at commit ba846a6, grader hash,
  decision rule). Not yet run live.
- A free end-to-end check of the same pipeline against a local scripted API: `python3 bench/claude_pilot.py run --mock
  --projects 2`. It shows that both arms run, every call is logged, hidden checks are graded and results are scored;
  its dollars and passes are meaningless by construction.
- `r63-offline.json`: which default settings reach the real client, startup sizes in print mode and in the TUI,
  the live-run blocker, estimates and verdicts.

No live paired result exists yet. Both goals (15–25% lower cost, no meaningful quality loss) are **inconclusive**.

Reproduce (Linux, `claude` signed in or `ANTHROPIC_API_KEY` set, from this commit):

```
python3 bench/claude_pilot.py run --dry-run           # free; prints design 4cc00646671b… on Claude Code 2.1.352
python3 bench/claude_pilot.py run --approve-usd 40    # paid: starts no session that could pass $40; a last call may overshoot
```

A different client version, project commit, target choice or candidate tree changes the design hash; the run
also reports anything that changed between freezing and finishing (`changed_since_design`).

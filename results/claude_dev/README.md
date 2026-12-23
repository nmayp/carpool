# Paired Claude Code benchmark results

- `design-4cc00646671b.json`: the frozen development design (6 pinned projects, 4 task families, queued and
  interactive, both arms, client 2.1.352, candidate = Git tree of `carpool/` at commit ba846a6 (on no branch; `a49a269`, on `main`, has the same `carpool/`
  tree), grader hash,
  decision rule). Not yet run live.
- A check of the same pipeline end to end against a local scripted API, with no model calls: `python3
  bench/claude_pilot.py run --mock --projects 2`. It shows that both arms run, every call is logged, hidden checks are
  graded and results are scored; its dollars and passes are meaningless by construction. Like the dry run below, it
  needs Linux as root, the `claude` client installed, and network access to clone the public projects.
- `r63-offline.json`: which default settings reach the real client, startup sizes in print mode and in the TUI,
  the live-run blocker, estimates and verdicts.
- `r63-subagent.json`: a live development comparison run with subagents of one Claude Code session instead of
  separate clients (6 projects × 2 arms × 4 tasks, hidden checks graded in the sandbox). Per-family and overall
  costs, passes, bounds, latency and its mismatches with real `carpool code` sessions.

The subagent comparison found 24/24 passes in both arms and no lost passes. The tool-output hook grouped no
output. Repricing the same token flows from 1-hour to 5-minute cache writes saved 18.6% when the tasks were queued,
but only 5–7% after the first task, and it cost 7.5% more once a 400 s pause was added. The cost goal is **missed**
on this evidence. The quality goal is **inconclusive**, because 6 projects cannot bound the loss rate. No paired
run of the real launcher exists yet.

Reproduce (Linux, `claude` signed in or `ANTHROPIC_API_KEY` or `CARPOOL_ANTHROPIC_API_KEY` set, from this commit):

```
python3 bench/claude_pilot.py run --dry-run --out /tmp/claude-dev   # no model calls; prints this checkout's design hash
python3 bench/claude_pilot.py run --approve-usd 40    # paid: starts no session that could pass $40; a last call may overshoot
```

The dry run sends nothing to a model, but it does work on your machine: it needs Linux as root (`unshare` and
`setpriv` isolate the projects' code), clones the public projects into `~/.cache/carpool-bench` (`--work`), picks the
hidden checks there by mutation testing, and writes `design-<hash>.json` to `--out`. Left out, `--out` is
`results/claude_dev` in your checkout. The published design, `4cc00646671b…`, was frozen at commit ba846a6 on
client 2.1.352. That commit is on no branch; `a49a269` has the same `carpool/` tree.

A different client version, project commit, target choice or candidate tree changes the design hash; the run
also reports anything that changed between freezing and finishing (`changed_since_design`).

# clear-cold: paired check of answer quality (2026-12-22)

Design frozen before the run, sha256 prefix `a5b2dacdd0b26c5e` (v2; v1 stopped before any question was asked, because
the plugin had not loaded in its sessions). Code at `840fe013`. Claude Code 2.1.354 cloud sessions with the Carpool
plugin, model Sonnet 5.6, 3 pairs. The chats and their transcripts are not kept here, so this table cannot be checked
from the repository.

Each chat read six repository files as six tool calls. The cleared arm then ran `/compact carpool:clear-cold`, which the
plugin answered itself with no model call: the four oldest results (10,730 characters) became a stub; the latest three
stayed whole. The kept arm wrote the same switch file with `keep`, so nothing was cleared. Then the same nine questions
with exact answers known in advance: seven about the cleared files, two about the files left whole.

| pair | arm | correct | Bash calls to answer | characters fetched again | question-turn requests |
|---|---|---|---|---|---|
| 1 | cleared | 9/9 | 4 | 4,082 (38%) | 9 |
| 1 | kept | 9/9 | 0 | 0 | 5 |
| 2 | cleared | 9/9 | 1 | 5,112 (48%) | 6 |
| 2 | kept | 9/9 | 0 | 0 | 4 |
| 3 | cleared | 9/9 | 1 | 5,810 (54%) | 6 |
| 3 | kept | 9/9 | 0 | 0 | 5 |

- **Quality:** 27 of 27 answers kept in the cleared arm, 27 of 27 in the kept arm; no answer was lost. The stub was
  read as meant: each cleared chat fetched again, mostly with `grep`, what the questions needed.
- **Re-reads:** 38-54% of the cleared characters came back (re-reads of files still whole counted too), in a check that
  asked about every cleared file. The replay now charges every clearing one more request and 50% of what it cleared
  written back (`session_sim.REREAD`).
- **Cost here is not the lever's cost.** Questions came within a minute, so the kept arm's cache was warm and the
  cleared arm paid a rewrite it would not pay after a real pause: its question turn cost $0.091-0.098 at list price
  against $0.069-0.081. The lever only fires once the cache has expired (one hour on these chats), when both arms
  rewrite the whole chat; what it saves is then priced by the replay.
- **Size:** on 83 local chats the replay, with that charge and the plugin's own rule (clear past 60k tokens, keep the
  latest three results), gives 1.1% of total cost (range 0.3-2.2%). Small, and never worse in the range. Those chats
  are private and not kept here, so this figure cannot be checked from the repository. The replay then priced every
  cache read at 0.1 of input; it now prices each call at its own model's list price (0.05 on Opus and Sonnet 5.5 and
  5.6). On a later set of 190 local chats that change moved this lever's replay figure from 2.57% to 2.63%.
- **Limits:** 3 pairs, one model, short file reads, one kind of question. Far short of the 149 projects the brief's
  any-loss bound needs: the plan ships it as a trial lever, measured per project against its control arm.

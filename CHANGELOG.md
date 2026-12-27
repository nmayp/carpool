# Changelog

Changelog started 27 November 2026.

## Unreleased

- The 10-second video is back in the README, under the install command. Its link now points at `main`, not at a commit the history clean-up removed.
- keep-warm is gone from the plugin. It was off by default, as its tool-call refreshes were only replayed and its idle refreshes lost their paired test (results/keep-warm). An old plan that names it delivers nothing. `junyir keepalive` and the keepalive lever (1-hour cache, opt-in) stay, and keep-warm's frozen v7 plan still replays with `--published-code`.
- The plugin listing, the citation and the PyPI page lead with the measured plugin results (46.9% in 310 paired chats with many unused connectors, 1.4 to 4.4% on a lean setup) instead of "10 to 20%". Install lines install from GitHub until the package is on PyPI.
- Unused code removed: a task-start helper, a mock cache reset, an index build timer, a simulator field and two unused loop names.
- The title and first paragraph of the README and the PyPI page, the package description and the CLI description say what Junyir is for: making LLM calls cheaper while preserving quality, Claude Code first. They had described only the plugin's smaller start. The measured claims are unchanged, and the README says the paired tests are for the Claude Code plugin and the other integrations are not measured.
- Renamed Carpool to Junyir. The package and the command are `junyir`, the plugin and its marketplace entry are `junyir`, environment variables start with `JUNYIR_`, the data folder is `~/.junyir` and the repository is `nmayp/junyir`. Nothing reads the old names: to keep your settings, move `~/.carpool` to `~/.junyir` and rename each `CARPOOL_` variable. Results measured before the rename keep their numbers and their frozen files; see [results/README.md](results/README.md#measured-under-the-old-name).

- The README is about half as long. What the plugin changes in a chat, what it touches, the `junyir code` savings report, sharing and the band moved to [docs/guides/overview.md](docs/guides/overview.md), and the full text on checking every figure moved to `results/README.md`. The paired-test table, the other-tests section and the checks on them are unchanged.
- The front page opens with the headline results (46.9% lower cost over 155 projects, 41.1% on a new user's first chats, no passes lost), a picture of the full run's cost and one install command, `claude plugin install junyir --marketplace nmayp/junyir`, which installed the plugin from an empty Claude Code config folder on 2.1.358. `docs/assets/make_cost_chart.py` draws the picture from the full run's saved chats and stops if its totals differ from the published ones.
- Every clone and setup command now names `main`, since the work of the `claude-code-setup` branch is merged. A copy of Junyir that follows `claude-code-setup` (`scripts/follow.sh`) now follows `main`.
- The band is plainer: only your 5-hour limit, without Junyir and with it, on one line where it fits, in sentence case. The sentence, the weekly limit, the notes and the cars are gone; the saving as a share and its range are in `/junyir:status`, which now opens with them and the band's pair, so a browser chat, where no band is drawn, can see the same figures. Fixed: before its first count the band showed the expected saving even in a session the plan did not reach.
- results/claude-code-fresh: v10 runs v9 again with the start-up text cut on from a chat's first turn (`275e15c`). On the same six projects, 12 cloud chats, Sonnet 5.6, design pushed before the first chat, a new user's first chats saved 41.1% at list price (one-sided 95% lower bound 33.6%), and both arms passed all six hidden checks. `analyze.py` now recomputes v9 and v10.
- results/claude-code-fresh: a paired test of a new user's first chats (v9), on v8's six projects, 12 cloud chats, Sonnet 5.6, design pushed before the first chat. With no record of use, the plugin saved 8.0% at list price (one-sided 95% lower bound 6.9%), short of the 15% goal, and both arms passed all six hidden checks. The start-up text cut needs a record of which connectors and skills you use, so it did not run. `analyze.py` recomputes every figure.
- The `claude-code-setup` branch history was rewritten on 2026-12-23 to take a folder path, a session folder id and an environment id out of two frozen v8 files. Commits from v8's freeze on have new ids with the same files: v8's freeze is now `7d72f50`, and v9's page maps its commits.
- Every new chat gets all four of the plugin's levers: trim, the start-up audit, the start-up text cut, and clearing old tool results on a cold cache. One chat in 20 runs plain, not one in 10, so the saving and the pass rate are still measured and the guard can still turn a plan off. The start-up text cut and the clearing are no longer on trial, which ran them in half of chats: the paired tests passed them, with no baseline pass lost over 153 distinct projects. A lever with no paired test, such as merging subagents into one helper, now runs only with `junyir plan --apply --trial`. Keep-warm stays off until a paired test passes it. The replay still turns a lever off on work where it may cost more. On a machine with no history, the start-up text cut now runs from the first chat, counting every connector and skill as unused; a connector's notes come back the first time a chat reaches for it. Before, it waited for a record of use, and v9 measured a new user's first chats saving only 8.0% without it. A record an older starting plan wrote is mended. This day-one setting has not had its own paired test yet.
- results/claude-code-concept: the helper's brief and recorder no longer carry a folder path, a session folder id or an environment id; `SHA256SUMS` lists the redacted files, and the design's hash is unchanged.
- The plugin makes new chats start about 6,000 tokens smaller right after `/plugin install`. Tools you used in the last 30 days stay, and a tool left out comes back when you ask for it.
- New: `junyir usage` shows which share of your Claude Code cost goes to start-up, subagents and long chats. [Guide](docs/guides/claude-code-token-usage-startup-subagents-long-chats.md)
- New: `junyir share` gives a project's team the smaller start with nothing to install. [Guide](docs/guides/share.md)
- New: `junyir plan --days N` looks only at recent chats.
- New guides: [unused MCP servers and tools](docs/guides/claude-code-unused-mcp-servers-and-tools.md), [usage limits](docs/guides/claude-code-usage-limit.md), [subagent cost](docs/guides/claude-code-subagent-cost.md), [one session or fresh sessions](docs/guides/claude-code-one-session-or-fresh-sessions.md).
- Fixed: `junyir plan` showed too much saving for the smaller start (5.7% instead of 3.4% on our chats).
- Tested, inconclusive: the plugin against one line in `CLAUDE.md` ([results, section 15](docs/RESULTS.md)).
- results/claude-code-concept: a paired test of the full run's two arms on six Exercism concept exercises no earlier test used (v8), 12 cloud chats, Sonnet 5.6, design pushed before the first chat. Every lever saved 38.9% at list price (one-sided 95% lower bound 33.4%; queued 34.2%, interactive 42.4%), and both arms passed all six hidden checks. Pooled with the full run as the design set, none of the 153 distinct projects lost a pass, so the lost-pass bound is 1.94% (1.96% over the 151 new to the arm choice), under the 2% goal. `analyze.py` recomputes every figure and checks the frozen hashes; `junyir code-bench --plan results/claude-code-concept/frozen/runplan-v8.jsonl --published-code` runs the chats again.
- Cache reads are priced at each model's own list price everywhere Junyir counts them: 0.05 of input on Opus and Sonnet 5.5 and 5.6, 0.025 on Fable and Mythos 5.1 and 5.2, 0.1 on every other model (junyir/claude_prices.py, the band's `readRatio`). The band, the replay (`junyir/session_sim.py`), `junyir savings` and `code-bench`'s keep-warm refresh pricing had priced every read at 0.1, which overcharged a Sonnet 5.6 refresh by about half. Each call of the replay is now priced at its own model's prices, so a chat that mixes models is weighed in dollars. The band's count format changed (`COUNT` 2026-12-23.2); an open chat starts its count over once. The band's running count starts over once.
- `junyir savings` priced an uncached input token at 1.25× input; it is 1×. Over the full run's 310 chats that weight added 0.03% of list cost.
- results/plan-meter: the range no longer leans on one assumption. To fit at all, the block needs use it did not log, 18% to 22% of what moved the meter, and the published range assumed that use ran at one steady rate. `one_change.py` lets its rate change once, at any half minute: then every 1-hour weight from 0.57 to 2.29 fits, equal counting included (0.39 to 2.38 with the 5-minute chat's writes free from 0.5 to 2). 1.86 stays the point, at a steady rate; the band, `junyir savings`, the replay and the calibration now carry 0.57 to 2.29, and the full run's plan quota estimate is 47.5% (42.4% to 48.2%). The page also explains block 1, gives the unlogged share, and corrects its sensitivity and run times.
- Fixes from a fifth review: the full run has 147 distinct projects, not 155 (the pilot's 10 tasks are five on each of two codebases), so its lost-pass bound is 2.02%, above the 2% goal, and the later tests reran its exercises; the dev benchmark page names `23e30f7`, whose grader gives the published design hash, and reports its three ways of counting (measured, the Junyir arm cost 6.6% more; paired, 13.6% less queued, lower bound 3.4%; within each arm, 18.6%); the keep-warm page says the refreshes were $0.15 of its $0.66 gap; the universality page no longer says the 1-hour cache is always cheapest through a pause; the SWE-bench guide says its `on` is the saved `on2` and links the gate that arm passed; the band-range page says Test 2's runs are unpublished; the page checks catch ranges, sizes such as 100k and whole numbers before a comma, and fail on a missing frozen file.
- results/plan-meter: corrected. The fit tried the account's unlogged use only from 45,000 to 65,000 units a minute in steps of 5,000; `fit.py` now solves for every rate that fits, exactly, steps the 1-hour weight by 0.01 rather than 0.05, and uses the first and last readings as bounds too. A 1-hour write counts about 1.86× a 5-minute one (1.72 to 2.01 if a 5-minute write counts the same in every chat, 1.35 to 2.28 if the 5-minute chat's own writes count 0.5 to 2 times the ruler's), where the page said 1.8 (1.75 to 1.95; 1.4 to 1.95). Its check that the exact solve agrees with a direct test now tests every setting that fits at five weights, just inside and outside each end. The block cost $8.08 at list price, not about $8.30: Opus 5.5's cache reads had been priced at 0.1 of input. `fit.py` now checks every figure on its page. The band, `junyir savings`, the replay and the calibration use 1.86 and the 1.35 to 2.28 range; the full run's plan quota estimate is 47.5% (46.2% to 48.2%), was 47.3% (46.4% to 47.6%).
- Fixes from a review of the result pages: the SWE-bench guide says a run today tests this checkout's plugin, not the published one (no commit reproduces its hash), and what its unsandboxed sessions can touch; the front page states the 1-hour plan weight, that the lean-setup rows emulate a lean setup, and which figures the free checks cover, and the keep-warm and universality checks now cover their figures on the front page; the keep-warm page says its tested budget priced a refresh at twice list price; the pilot page says the mock run needs root and names `a49a269`, on `main`, for its design's tree; the clear-cold page says its table cannot be checked; `claude-opus-4-0` and `claude-sonnet-4-0` are priced.
- results/pagecheck.py: each result page's check now fails on any figure it neither recomputes nor declares as an input or as unchecked (with the reason). The full run, universality, keep-warm, plan-meter and band-range pages are strict, and band-range also checks the front page's copy of its result. Result pages that keep no chats (pilot, clear-cold, startup-text) now say their figures cannot be checked from the repository.
- Every published test of the plugin can now be checked for free: `results/claude-code-full/analyze.py`, `results/claude-code-universal/analyze.py`, `results/keep-warm/analyze.py` and `results/plan-meter/fit.py` recompute each page's figures from the saved chats (session ids removed), check the frozen designs' hashes, and exit 1 on any difference; a test runs all four. They found six figures rounded twice or taken from the wrong count, now fixed: v5 long queued 32.5% (was 32.6%), the three families as shipped $12.62 → $8.88 (was $12.61 → $8.87), v6's spend $11.38 (was $11.37), keep-warm's refreshes $0.149 (was $0.150), its pooled loss bound 0.84% over 355 (was 0.85% over 350), and the full run's plan quota 47.3% with the measured 1-hour weight (44.9% counted a 1-hour write like input). `fit.py` gives the same tables in 5 seconds instead of 4 minutes.
- results/band-range: the band's range check (Test 2b, 10 unseen bug-fix tasks, 9 of 10 inside, 9.5% predicted against 10.0% real), with its frozen design, hashes and runs, and `analyze.py` to recompute it.
- keep-warm's frozen v7 plan replays with `--published-code` on its arm commits (`pause30` is the open mode, `warm` the `all5m` arm). `code-bench --report` without a results file says so instead of a traceback. Result pages clone the branch the files are on until it is merged, state Python 3.10 for the paid runs, and give the bench's estimate beside each published price.
- `junyir code-bench --plan` reads the full run's frozen plan (one task a line), and `--published-code` runs each chat of a frozen plan on the commit it names, fetching it if a shallow clone lacks it. Two arm commits that are not on `main` fall back to the public commit with the same tree if a fetch cannot find them.
- The pages say what the freeze hashes show: each was first committed with or after its results, so git cannot show the design came first. The universality verdict now separates each test's frozen rule from the mix of the two tests chosen afterwards.
- The band's log and trace name the unit the band draws (plan for a claude.ai login) before the first reading, instead of dollars.
- `junyir code-bench`: the paired benchmark of the Claude Code plugin on your own machine. Each task in bench/claude-code runs once per arm (control; text: startup-text and clear-cold; all: every plugin lever) in a throwaway copy of the repository holding that arm's file and no checks; Claude Code loads the plugin from the copy, two `claude -p` steps share one session (interactive ones 65 minutes apart), and the hidden checks run outside the chat. It asks before spending; `--report` prints savings, cost per pass, lost passes and one-sided 95% bounds.
- bench/claude-code/exercism: 145 Exercism Python exercises (MIT) for the full benchmark. A chat sees two thirds of each test file; the full files in bench/claude-code/checks/exercism grade it (checks/exercism_run.py). `junyir code-bench --tasks exercism` runs them; the default stays the 10 pilot tasks.
- `junyir code` keeps a permission mode set in Claude Code's own settings (user, project or local `permissions.defaultMode`) for queued tasks; acceptEdits is used only when no mode is set anywhere.
- The replay no longer lets a chat with a cut tool list read the start-up block other chats cached: the cut changes that block, so nobody else has it cached (measured: paired cloud chats, both uncut ones read the same 64.5k on their first request, the cut one 0). Cut start-up text (startup-text) comes after the tool list and system prompt, so it keeps that read. On a history of chats that start warm, this turns trim and startup-audit off.
- The Claude Code benchmark ships as bench/claude-code/tasks.json and plain-text checks in bench/claude-code/checks; a chat never has the checks in its copy. Encrypted checks are gone: in cloud sessions, auto mode refused to decrypt and run them.
- keep-warm, a plan lever the plugin delivers: on the 5-minute cache, while the main thread waits on a long tool call (a test run, a helper agent), one fork 30 seconds before the cache expires reads the whole chat, which keeps it cached 5 minutes more. It makes at most 12 a call; a call that ends within 4.5 minutes costs nothing. The replay models it, and the plan turns it on with the 5-minute cache only where it saves. A first version also refreshed idle chats. In a paired test with a 30-minute pause (results/keep-warm, 10 lean pairs, cloud sessions held open), every lever with 5-minute writes and idle refreshes cost 17.5% more than the lean setup on the 1-hour cache (lower bound -25.7%; 0 of 30 exercises lost): its budget ran out mid-pause, and even a full bridge would lose once a terminal is left open. Idle refreshes were removed. code-bench gains an open mode (one Claude Code process through the pause) and bench/claude-code/plans/keep-warm.jsonl to rerun that test.
- results/claude-code-universal: two paired cloud tests of whether the plugin's saving holds on every setup, 60 and 40 chats, Sonnet 5.6. Long chats (five exercises each) on a setup with unused connectors saved 35.6% (one-sided 95% lower bound 31.4%). On a lean setup every lever with 1-hour cache writes saved only 1.4% and 4.4%; with the 5-minute writes that `junyir code` and `junyir install` turn on, 23.2% (16.4%) on long chats and 25.3% (22.4%) on short ones. Over the three families as shipped, a mix of the two tests chosen after both had run: 29.6% (25.9%), queued 25.0%, interactive 23.1%. No pass was lost in 170 exercise pairs; they repeat the full run's exercises, so the lost-pass bound stays the full run's 2.02% over 147 distinct projects. Pauses of 5 to 60 minutes, where 5-minute writes cost more, were not run.
- `junyir code-bench`: arms `lean` (startup-audit and startup-text only) and `all5m` (every lever and a 5-minute cache). Every arm now pins the cache lifetime through `--settings`, so your own settings cannot tip a comparison. `--plan` replays a frozen plan (bench/claude-code/plans: the two tests above), whose chats may each be graded on several exercises; the report counts passes and losses per exercise and compares all and all5m with lean as well as with control.
- results/claude-code-full: the full paired benchmark of the plugin, 155 projects (145 Exercism exercises and the pilot's 10 tasks, which are five on each of two codebases: 147 distinct), Sonnet 5.6, control against every lever. Cost fell 46.9% at list price (one-sided 95% lower bound 46.4%; lowest family 42.1%, queued 45.9%, interactive 46.6%), cost per pass 47.2% (46.6%). No baseline pass was lost (control 154 of 155, every lever 155 of 155), so the lost-pass rate is at most 2.02% over the 147 distinct projects, just above the 2% goal (1.91% over the 155 as the frozen rule counted them). Independent reproduction is still pending.
- results/claude-code-pilot: the paired pilot of the plugin, 21 triples, Sonnet 5.6. With every lever, cost fell 45.8% at list price (one-sided 95% lower bound 44.4%); with startup-text and clear-cold it fell 35.9% (lower bound 34.5%); 0 passes lost. The bound on lost passes is 16%, so the 2% goal still needs >= 149 distinct projects.
- Fix: with clear-cold among a plan's levers, the plugin could not read its plan (`holdout_arm.py` runs as a script, and its clear-cold settings came by a package import that fails there), so a chat in the plan's arm got no lever at all. The settings now live in `holdout_arm.py`; a test runs the file as the plugin does, with every lever.
- Paired benchmark mode for Claude Code: a checkout carrying `bench/claude-code/arm` (only a benchmark's own commits do) runs that arm, read at session start, before any request, as a plan is. The policy arm gets every plugin lever (trim, startup-audit, startup-text, clear-cold) with a fixed usage profile (bench/claude-code/used.json); the control arm gets none; prompts are identical. Ten small fixture projects in bench/claude-code/projects; their hidden checks are committed only once every chat has finished.

- The plugin no longer forces a cache rewrite when it takes up a plan in a session whose cache state it has not read yet (after a reload, or a re-plan mid-session): it waits until the cache is known to be cold, as the prompt-submit path already did. A forced rewrite costs the whole context at the write price, about 133k tokens in a long chat.
- startup-text evidence: a skill-choice probe (results/startup-text): 20 tasks, 117 skills with their names hidden; descriptions cut to 60 characters picked a valid skill as often as full descriptions (20 of 20; one slip in one of two runs of the new cut, not repeated).
- Test fix: `test_apply_writes_rollout_policies_and_a_session_holdout` launched 40 sessions and missed the 10% control arm in about 1.5% of runs; it now launches until both arms are seen.
- startup-text: the notes of an MCP server it left out (your recent chats never used it) are given back to the model the first time a chat reaches for that server, when ToolSearch names it or one of its tools is called, once a thread and again after a compaction. A chat that starts using a new server works with its guidance; the start-up text stays cut.
- trim and startup-text: a skill description they cut drops its opening use-when phrase first ("Use this skill whenever the user wants to"), so the characters kept say what the skill is for. 15 of the 117 skills on a cloud machine open that way; the PDF skill kept "Use this skill whenever the user wants to do anything with P…" and now keeps "Do anything with PDF files. This includes reading or extrac…". Same length, so the saving is unchanged.
- Band: in the app-wide 5-hour row, a side still reading "Counting" is drawn as an empty track, as in this chat's own pair, instead of a bar filled to the reading.
- A plan made under older decision rules is re-planned at the next check instead of up to a day later (`junyir.plan.RULES`), and the plugin checks at each session start, so a fix such as the one below reaches every machine at once. Each band trace line now names the plugin build.
- A lever whose replayed saving has a one-sided 95% lower bound below zero is no longer turned on: it shows "off: may cost more here". Keep-warm was on in a 6-chat history at 1.9% with a range of -2.8% to 20%; its resends cost money, so it waits for evidence that it saves.
- The trace log no longer keeps the first 40 characters of a typed `/compact` instruction; it records only whether a compaction is clear-cold's own.
- startup-audit, the largest lever on a cloud machine (12.5% replayed here: 27.7k of the 43.9k tokens of MCP tools the app loads up front, none of them ever called), no longer waits a day for a new user: the plugin re-plans as soon as it has measured those tools, and `junyir.plan.auto` re-plans whenever that measurement is newer than the last plan. The plugin rewrites the measurement only when it moves by more than 5%, so this happens once.
- The replay no longer overstates keep-warm resends: a pause past their 4 hours now pays for every resend and still finds the cache gone, and the resends after a conversation's last call are charged (nothing tells them it was the last). On 83 local chats keep-warm goes from 0.9% to -0.2% (range -1.4% to 1.0%), so the plan turns it off there.
- clear-cold is now a plan lever the plugin delivers (`deliver.clear_cold`: past 60k tokens, latest three results kept), on trial like startup-text, so each project's control arm measures it. Paired check, 3 pairs on Sonnet (results/clear-cold): 54 of 54 answers kept, the cleared chats fetching back what they needed. The replay now charges every clearing one more request and half of what it cleared written back (`session_sim.REREAD`), and scores the plugin's single rule instead of the best of two picked on the same chats: 1.1% of total cost on 83 local chats, down from 2.7%. The band does not count it yet, so it shows less than is saved.
- Plugin, not yet on for anyone: clear-cold. Once the main conversation's cache has expired (the next request writes the whole context anyway) and it is past 60k tokens, Junyir runs `/compact junyir:clear-cold` and answers that compaction itself, with no model call: every message stays, and tool results older than the latest three (and over 600 characters) become a line saying how to get them again. A plugin's own `$.session.compact` skips that plugin's hooks, hence `/compact`. `~/.junyir/clear-next` holding `clear` forces it at the end of a turn, for the paired check.
- Plugin: one loaded into a chat that has sent nothing yet, or whose cache has gone cold, takes the levers up at once (a `/reload-plugins` before the first message used to read as a turn and wait for a pause). Only a chat with a warm cache waits.
- Band: a draw that sees no limits (the desktop app after a reload drew dollars for minutes while readings had the limits) takes the last limits a reading saved in `~/.junyir/band-limits.json`, until they reset. Each log line names the load of the module that wrote it (`load`), and a draw gives the unit it showed (`shown`).
- Plugin: it brings the SessionEnd hook of `junyir install`, so a chat with the plugin alone is logged for the plan's holdout (its measured saving) and the plan is re-made from your history at most daily. Where `junyir install` added the same hook, the plugin's leaves it to that one; it never changes your settings.
- Plugin: installing it is the whole setup. On a machine with no plan it writes the first one itself, in the background: the plan `junyir plan --apply` would write from your Claude Code history, or with no history (a fresh container) the starting plan of `junyir plan --start`, with the estimate `scripts/cloud-setup.sh` passes. A chat that has sent nothing by then gets the levers on its first request; one that has waits for its cache to go cold. A plugin installed into a running chat works after `/reload-plugins`, and the band says "Saving Starts After Your Next Pause, So The Cache Is Not Paid Twice" until then, instead of "Saves 0%".
- Band: a reload, or a start whose reading failed, reads usage on the next draw instead of drawing nothing; a chat with limits but no dollar cost draws its limits. When the band does not draw, `band-trace-log.jsonl` says why, and a reload adds to that log instead of starting it over.

- Band: this chat's pair is drawn on the 5-hour limit's own scale too, short bars on a long track (empty while it counts); "If This Differs From The App's…" leads into the app's pair, and under it "If These Savings Are Smaller, Remember That Not All Your Chats Have Junyir". The app's pair and its notes need eight rows; the first note stays down to four.
- Band: on a plan a second pair under the first, "Your 5-Hour Limit In The App, All Chats": with Junyir the limit's own reading (every chat, as the app shows it), without Junyir that plus what Junyir saved in this chat (in the control arm, the reading less what it would save), the ± only on that side, widened by one step of the reading over the points it moved. It goes after the cars and before the note when rows are short (seven rows in the terminal, nine in the apps for everything).
- Band: a new version keeps the chat's running count unless the rule that counts it changed (`COUNT`, apart from `BUILD`), so a change to the look or the diagnostics no longer resets the saving shown. The trace gives both.
- Band: `~/.junyir/band-trace-log.jsonl` keeps the band's last 40 events, one line each (why, the unit, the limits held and read, the room it was given, whether a turn was running, what it drew), draws between turns included. A turn end that reads no limits keeps the 5-hour pair.
- Band: typing in the prompt no longer switches it to dollars or drops its note. A reading with no limits keeps the last ones; as the rows shrink the cars and the apps' big mark go first, the note stays down to four rows. The trace gives the room (surface, rows, columns) and the unit on every write.
- Band: the 90% range sits beside the figure it moves ("≈4.9% ± 0.23% (90% Range)"), not on a line of its own; the saving stays on the header line.
- Band: the saving's range in the ± form `junyir savings` uses ("Would Save 10.7% ± 4.4 (90% Range)", the ± rounded up), in place of "Likely a To b".
- Band: the saving's 90% range and the two cars are back; the header says the bars are this chat's part of your 5-hour limit, and a note says the app's figure counts every chat on your account. With three rows the saving and its range take the header line.
- Band: on a plan the bars are always the 5-hour limit; until this chat's part of it is known they keep the saving's proportion and read "Counting".
- Band: down to three lines: `C: JUNYIR` with what the bars count and the saving, then this chat's use without Junyir and with it, on a plan as its share of the 5-hour limit (the chat against itself until the limit moves), else in API dollars. The ranges, the second currency, the limits, the cars, the next command and the footnote are gone from the band (`/junyir:status --levers` and `junyir savings` keep them), and so is the "too few chats" wording.
- Band: the saving in both currencies, as `junyir savings` gives it: "API Dollars 13.0% ± 3.2 (List Prices)" and "Plan Usage 19.0% ± 3.6 (…Weights)", from the same count (or replay), the ± a 90% range rounded up, with "Negative savings mean higher cost." Rows give ± too. The bars are thin lines in three blues: without Junyir sky (#7db4ff), with Junyir Junyir's own (#1840ff), the limits steel (#4a6fc0), each on a dim track.
- Band: your 5-hour and weekly limits are bars too, right under the saving's bars, and come before the other text when the band is short (terminal and apps); with very few rows the first row drops its title and the limits share one line. The trace records the room the band was given and what it drew.
- Band: the connector text startup-text cuts is sized per server, and text Claude Code sends again (after a compaction or a reconnect) replaces the old size instead of adding to it; the sum had grown past the whole prompt in long chats. A count whose range reaches 100% falls back to the replay. The trace shows the cut sizes.
- Band: a limit's line says this chat's part shows once the limit moves (Claude Code reports limits in whole percents, so a weekly limit can take many messages).
- Band: a count that starts after a chat's first turn (the band loaded late, or a new build) counts the cut text as already cached, not sent again.
- Band: after a compaction the text Junyir cuts counts as sent once more and then read, not re-sent on every request; this had pushed the counted saving past 100%. A count over 100% now falls back to the replay estimate, and a count made by an earlier build starts over.
- Band: writes `~/.junyir/band-trace.json` on every request and turn end: the code it runs (`build`), the arm, the limits Claude Code reported, the requests counted and each row's figures. No paths, prompts or ids.
- Band: the end of a turn no longer drops this chat's running count, so the counted saving stays after Claude answers instead of falling back to the replay estimate.
- A transcript counts one chat per memory gap: a pause past an hour (the longest cache) or a compaction starts a chat over, so one long session of many jobs no longer counts as one chat. The replay still runs over each whole file, so a lever that bridges a pause keeps its saving. Only the count (for the 5-chat minimum and the band's "last N chats") and the units of the range change. Checked before the change on the 72 chats here: the same saving (16.4%, plan meter 17.1%), the range from 14.8% to 19.0% where it was 14.8% to 37.8% on 60 files; `pytest`, `junyir bench` (no paired regressions) and `junyir board --check` pass.
- While a machine has fewer than 5 chats, its plan keeps the starting plan's levers (trim and the start-up deferral), which need no history: a replay on one chat had dropped the deferral, the largest saving in a cloud session.
- The starting estimate (`junyir plan --start --estimate`) is kept in `plan-start.json` and stands while the machine has fewer than 5 chats of its own: a replay on one chat had replaced it, and the band said Range Unknown. `plan --start` writes it even where a plan already is. In the apps the band's bars are solid blocks in a monospaced column, as the Claude app did not draw bars made of filled boxes.
- A project with fewer than 5 chats gets no plan of its own: its sessions follow the all-projects plan. One chat gave a saving with no range (the band said Range Unknown) that rested on that chat alone. Until a chat has a row of its own, the band shows a row for the replay on your past chats, so its bars show from the start.
- The band's bars are thick and solid, a Without Junyir bar and a With Junyir bar in Junyir's blue for each row, with what was saved and its range beside the blue one (in the apps, filled levels). Fix: after the plugin reloaded in a running chat the band counted nothing of the cut skill text, connector notes and tool list, sent once per chat, so the saving read near zero; it keeps their sizes across a reload now.
- The band in the look of the Onism band, in Junyir's blue: `C: JUNYIR` with a blue colon, every word bold and capitalized in the theme's own text colour with no background, blue only for the colon, the row numbers, the dot before the next command and two braille cars; numbered rows with short bars; rows kept in order of need when the band is short, the range never cut; no Hide button in the apps; `/junyir-band demo` for invented figures. `/junyir:status` uses the same words.
- New trial lever `startup-text` (start-up text cut), applied by the plugin: for connectors and skills your last 30 days never used, their notes (MCP server instructions) are left out with one line naming them, their deferred tool names become one line a server with how ToolSearch finds them, and their skill descriptions are cut to 60 characters; every tool and skill stays reachable. It can change answers, so it goes on trial (half the sessions) until the pass rate certifies it. The replay sizes it from each chat's own start-up attachments: on the 17 past chats here only one carried them (18,287 tokens a request), and the plan replays at 24.1% (20.8% to 27.2%) with it, 19.0% without; on a plan's limits 22.8% (21.3% to 37.5%).
- Fix: trim did not cut the descriptions of plugin skills (`plugin:skill` names); it does now.
- README: how to check that the savings are actually going through and that the savings meter is working correctly, five checks with prompts to paste.
- The replay counts the MCP deferral and trim together, as they take out different text; it had counted only the larger. Where `junyir startup --apply` would deny the same tools, it still counts one. On the 17 past chats here: 18.9% (18.3% to 27.2%), was 15.9%; the cloud setup's starting estimate uses it.
- The band's sign is plain bold capitals: terminals size the math letters differently, and JetBrains' cut the sign to C A R P O (seen in PyCharm with the Claude Code plugin).
- The band's text in the terminal takes the theme's own text colour (white on a dark theme), as white did not show on a light one; in a narrow window its rows wrap whole pieces onto the next line instead of squeezing each into a column. Both found on real screenshots.
- Before a chat's first request the band shows the replay and no cost row: Claude Code has no limit reading yet, so it cannot tell a plan from dollars, and the row read $0.00. On the apps' black card the red and green are fixed colours, as a light theme's green was too dark there (seen in VS Code).
- Fix: a new chat's band said the plan did not reach it until the first message: it read the plan's status before the plugin recorded the levers it applied from the start.
- In the desktop app, VS Code and the Claude app the band sits on a black card, so its white capitals read on a light theme; the terminal keeps its own background.
- The start-up deferral counts only MCP tools a hook can move: those a server asks Claude Code to always load. Claude Code defers every other MCP tool itself, and with tool search in auto or off it loads them all whatever a hook answers (checked with a stand-in server and API), so the control arm had counted tools no arm could move.
- The deferral's size checked on real requests: with a stand-in server of 10 always-load tools, the same message with and without Junyir differed by 11,470 tokens, 6,383 of them trim's, leaving 5,087 for the 10 tools; Claude Code's estimate, which the band uses, was 5,223 (3% high, inside the band's 10%).
- `scripts/cloud-setup.sh`: Junyir's cloud setup in the repository, so an environment's setup script is one line that never needs editing when the steps change.
- `junyir install --plugin-dir PATH` loads the plugin from that folder in every session, watched (`CLAUDE_CODE_PLUGIN_DIRS`, `CLAUDE_CODE_PLUGIN_DIR_WATCH`), so a change to its files reloads the mod in a running session. The cloud setup script uses it in place of a marketplace install: a container restored from a saved setup kept the mod of the commit it was saved at.
- The band's saving range adds 2 points for Claude's run-to-run variation; on 10 fresh paired real tasks 9 fell inside it (pooled: 9.5% predicted, 10.0% real).
- The band counts the cut skill text written on each chat's first request, where every new chat writes it (the tool definitions stay cached across chats); counting it as read had halved the saving on short chats in 10 paired real runs.
- Trim's size measured on real requests: 6,383 tokens (2.97 characters a token), not the 3,900 estimated from characters at 4 a token; the band and the replay use it.
- The band counts the saving on the chat's own requests (each request's tokens as the API counted them, plus what the text Junyir took out would have added, read or written), and shows what this session cost without Junyir and with it, as red and green bars under a bold Junyir sign, all in white capitals but the bars, with the saving and its range: on a claude.ai plan as the session's share of the 5-hour and weekly limits, inferred from its tokens in plan-meter units once a limit moves (Claude Code reads it to 0.1 point), with the saving replayed in plan-meter units (`junyir plan` records it; `plan --start --plan-estimate`), and a line saying whether the saving is replayed or measured; else in dollars.
- `junyir plan --start [--estimate SAVING,LOW,HIGH]`: a starting plan for a machine with no history, such as a
  fresh cloud container. It applies trim and the start-up deferral to every project, keeps 10% of sessions plain and
  defers every MCP tool. An existing plan is left as it is. The README gives a setup script for cloud sessions.
- Fix: trim's skill-description cut now rewrites the `skill_listing` attachment the model is sent. `settings.read`
  only sees a plugin's own reads, so the cut never reached Claude Code.
- The plugin's mod applies trim and the start-up audit itself, in the plan's policy arm, in any Claude Code
  session (one the Claude app started too). Trim hides the four rarely used tools (`tool.offer`) and cuts skill
  descriptions to 150 characters in the listing the model is sent (`prompt.attachment`, `skill_listing`); the launcher reads the same list from `holdout_arm.TRIM_TOOLS`.
  The start-up audit moves every MCP tool your last 30 days never called behind ToolSearch (`tool.describe`), per tool
  rather than per server, since deferred tools stay usable. `junyir plan --apply` records the called tools in
  `startup-used.json`. Sessions not deferring measure the deferrable MCP tool tokens in `app-startup.json`, which
  the plan replays. Levers go out before a session's first request, or in an older session once its cache has
  expired; the session records them in `mod-sessions/`, and only one that had them from its start counts as
  evidence. Old thinking is not dropped: the logs keep no thinking text to replay it by.
- `/junyir:status` is answered by the band mod when it is loaded, with no model turn: this session's cost without
  and with Junyir, the saving always with its 90% range (measured from 10 sessions per arm, else a bootstrap of
  the replay over your past conversations, kept in `plan-replay.json`), all in bold. `--levers` adds every lever with
  its share, range and why: applied here, not applied here, off, not measured. Not applied includes the start-up
  the app running Claude Code adds beyond the block `junyir startup` measured (kept in `startup-block.json`),
  replayed per conversation as an upper bound. `junyir plan --now`, its fallback, prints the same.
- Fix: a plan switched off only because an earlier replay saved nothing is switched on again when the same plan
  saves.
- Fix: a session the plan could not reach (started without the launcher, for levers only `junyir code` applies)
  was logged as the plan arm by its coin. It is now logged as neither arm, and `/junyir:status` claims no saving
  for it.
- `/junyir:status` and `junyir plan --now`: the band as text, for cloud sessions where no screen draws it:
  this session's spend at list price (subagents included), its context and the plan line. `junyir install` adds the
  command when the plugin is not enabled, and uninstall removes it. Tests no longer read the real `~/.junyir`.
- Usage band: the Claude Code plugin now draws a band above the prompt (`hooks/register.tsx`) with 5-hour and
  weekly plan usage, this session's context and cost, and the project's plan: levers, trial, this session's arm and
  both realized arms of the current plan version (`holdout_arm.status`). Hide or `/junyir-band` toggles it.
- `junyir plan`: one pipeline for every setup. It reads Claude Code transcripts (subagents included) and the usage,
  proxy and trace logs `junyir audit` reads into one call log (`junyir/calllog.py`), and labels the work by shape:
  conversation, queue, fan-out, lookup and record pipeline, each with its share of spend. It then replays every lever
  of one registry on the shapes it applies to and prints one plan per project and one for all projects. Session
  levers are now registered beside the record and conversation levers, each with its shapes and quality class, and
  the Claude Code lever table is generated from them. Levers that cannot change answers are decided from the
  replay. Levers that can change answers go on trial. Plain Claude Code is the fallback.
- `junyir plan --apply` (also run by `junyir install`, then again at most daily from the session-end hook)
  writes the plan as rollout policies, with a per-session holdout: 10% of sessions stay plain, or 50% while a
  trial runs. `junyir code` chats apply the project's plan and `junyir install` applies the all-projects plan.
  Junyir's hooks stay silent in holdout sessions. Each finished session is logged with counts only: cost, tasks,
  and whether its last test run passed. A trial lever is kept once the pass-rate difference is certified within
  2 points (`certify.newcombe_unpaired`). The rollout guard and the drift check turn a plan off when its pass rate
  drops. A re-plan rewrites a policy only when its levers change, so evidence and guard decisions are kept.
  `junyir plan --status` shows both arms and the saving with its range. `junyir uninstall` removes the plan.
- Clearing old tool results (always, or only on a cold cache) is in the lever table as replay-only: Claude Code
  has no switch for it.
- The older commands are now parts of the plan, and their own commands are kept as aliases.
  - `junyir code TASKS` follows its project's queue plan, which is decided from queued conversations only, with
    its own holdout runs.
  - TASKS runs and `junyir experiment` runs (a fixed-size 50/50 queue trial) log to the same realized log as
    sessions. `junyir plan --status` and its guard see them, and checks come from `--check`.
  - `--keepalive` and `--no-resends` go through the chat launcher, so those sessions are logged and learned from.
    A plan can turn on keep-warm the same way.
  - When the guard or the drift check withdraws a plan that includes the start-up audit, it restores the parts the
    audit switched off. `junyir startup --apply` updates an applied plan.
  - `junyir plan --detail` is `junyir session simulate`.
- `junyir startup`: measures the start-up block every Claude Code call reads again (system prompt, each tool,
  MCP server, agent, skill and plugin) by running `claude -p` once against a local stand-in for the API, so
  nothing is sent or charged. It compares it with what your last 30 days of conversations used and prices each
  part with the session replay. `--apply` switches off what no conversation used, using only documented settings
  (`permissions.deny`, `skillOverrides`, `enabledPlugins`), measures again, and takes back any setting that removed
  nothing. `--restore` undoes exactly what was added. It needs at least 10 conversations, and it never touches
  core tools or Junyir's own parts. Plugins are switched off only as a whole, and only when installed locally.
- `junyir session simulate`: replay your own recorded Claude Code conversations (default `~/.claude/projects`,
  subagents included) under each cost lever, offline: cache lifetime rules, keep-warm resends, startup trim,
  output grouping and clearing old tool results (always, or only when the cache has expired anyway). Cost only,
  no model calls; the report shows how closely the replay matches each log's own list price.
- One cache-pace store: `junyir code` and the end-of-session hook of `junyir install` now learn into the same
  file (`cache-policy/history.json`); a project with at least two sessions follows its own pace, others follow all
  sessions. Older score files are read until the store exists.
- Fix: once `junyir install` had written the 5-minute setting into your user settings, it also applied to
  `--long-cache`, `--keepalive`, the experiment's control arm and sessions where you set a cache variable yourself,
  because user settings outrank the environment. Those sessions now pin their choice through `--settings`.
- `junyir code --keepalive` and `--no-resends` keep the default tool-output grouping and syntax check.
  `--keep-thinking` alone no longer starts a relay that did nothing. The 0.4.0 note below is corrected: the
  interactive chat starts Claude Code directly; the relay is opt-in.
- Docs: the 5-minute figures are labelled repriced, with the per-task R63 result; the R62 trim result notes the
  short-reply request that the shipped trim does not make; the startup size depends on the setup.

- The tool-output hook now also groups commands written as `cd DIR && …` and commands ending in `2>&1` or
  `| tail -N` / `| head -N`, the forms Claude usually writes. Every other compound command is still left as it is.
- `junyir install` sets Junyir up for plain `claude` sessions. It adds the tool-output, syntax and hint hooks,
  the MCP tools, the skill and the status line, and an end-of-session hook that keeps the 5-minute cache on for
  the next sessions only while recent pauses favour it. `--trim` adds the shorter startup tool list, `--minimal`
  keeps the previous MCP-and-skill install, and `junyir uninstall` takes back exactly what was added.
- The Claude Code plugin now runs the tool-output and syntax hook of `junyir code` in every conversation and its
  subagents, keeps per-conversation counts, and shows them in `/junyir:savings` and `junyir_savings`. It stays
  out of sessions `junyir code` starts. Plugin manifest version 0.4.0.
- The paired benchmark's client can use `JUNYIR_ANTHROPIC_API_KEY`.
- Add a paired Claude Code benchmark behind `bench/claude_pilot.py run`: pinned public projects, hidden
  mutation-based checks, sandboxed grading, isolated clients, a frozen design, `--dry-run`, a free `--mock` run and
  explicit `--approve-usd` spending. Interactive launch settings are now built by `junyir.automatic.launch`.
- Separate transcript counts, cache lifetime evidence, cost scenarios and grouping estimates. Include single tasks,
  unknowns and losses. Try `junyir savings --demo`, `--month` and `--html`.
- Add an optional local shared-chat experiment, aggregate exports and an offline paired pilot scorer.
- Add Claude Code profiles, `doctor`, `status`, `install` and `uninstall`. Disable idle requests with `--no-resends`.
- Count only scored records toward replay accuracy, uncertainty and the minimum evidence threshold.

## 0.4.0 — 17 Dec 2026

- `carpool savings` now computes the fresh-chat cost from the log instead of multiplying a replay by a fitted
  factor. That cost includes the extra calls a fresh chat spends looking around the code, read from the session's
  own first task. Only the range's width is learned, from 63 paired sessions. The old factor failed on chats with a
  small Claude Code start-up block (10 of 36 covered, `results/savings/r76-old-meter-checks.json`). In a registered
  check on 16 helper sessions no meter had used, the new range held in 14 of 16 for dollars (±6.2 points) and 15 of
  16 for plan usage (±9.6) (`results/savings/r79-v4-held-out.json`). Before the look-around was added it failed
  twice. On 4 real Claude Opus 5.5 main chats it held in 1 of 4 (`results/savings/r78-opus-main-chats.json`). Its
  earlier held-out pass, 27 of 30, was a scoring error: corrected, 14 of 30 (`results/savings/r77-v3-held-out.json`,
  `correction`). On 3 new Claude Opus 5.5 main chats made by `carpool code` it held in 3 of 3 in a live check, but
  about ±18 points wide (`results/savings/r80-opus-main-chats-v4.json`); the output says so, and also when the first
  task looks much bigger than the rest, which can overstate the saving. It also prices 1-hour cache writes
  at 2× input, joins typed replies under 4 words to the task before, and says when a log's setup is untested (model,
  task count, start-up size, empty first cache, 1-hour writes, typed tasks). New MCP tool `carpool_savings` gives the
  same result.
- `carpool code` with tasks now also leaves four unused tools out of Claude Code's start-up block (Workflow,
  ScheduleWakeup, ReportFindings, ListAgents) and cuts skill descriptions to 150 characters, through `--settings`.
  Same model, effort and prompts. In 72 one-prompt sessions on 12 SWE-bench Verified issues (Claude Opus 5.5) this
  cost 19.8% less per resolved issue (90% range 9.4% to 32.5%), with 17 of 24 resolved against 16 and none lost.
  Python bug fixes only; about 1.8% projected for long human chats. `--no-trim` turns it off, and your own
  `--settings` replaces it (`results/savings/r62-startup-trim.json`).
- `carpool code` with no tasks opens your usual interactive Claude Code through the `carpool keepalive` relay: the
  1-hour cache is kept warm through breaks of up to 4 hours by a no-output resend every 55 minutes. In the one live
  check the resend read the whole chat at 55 minutes and the chat was still cached at 70 minutes; about $0.10 kept on
  that break, estimated without a control run. The registered check failed: part of the chat was written again
  anyway, which looks, after the fact, like Claude Code changing its own turn-2 request (`results/savings/r68-keepalive.json`). `--trim` adds the
  smaller start-up block there (off by default, because it turns those four features off). `carpool keepalive`, the
  same relay on its own, had no changelog line until now.
- The relay also leaves old thinking out after a break the resends did not bridge (on by default; `--keep-thinking`
  turns it off). Once the cache has expired, the chat is written again anyway; at that request the relay asks the
  API to keep thinking only from that turn on, and keeps that starting turn afterwards so nothing extra is written. A
  live three-turn check passed: 919 tokens left out, and every later request read the whole cache. That is under
  1.5% of that chat's bill, so the saving is small. Dropping thinking did not change quality in 8 two-turn bug fixes
  (8 of 8 resolved either way); that check failed its registered size rule because the thinking was about 3 times
  smaller than planned (`results/savings/r72-thinking-drop.json`).
- `carpool code` keeps Claude Code's prompt cache for 5 minutes instead of 1 hour (`FORCE_PROMPT_CACHING_5M=1`),
  which is listed at 1.25× input instead of 2× and changes nothing the model sees. One real run confirmed the
  setting; repriced saved one-task chats cost 21.0% to 26.2% less at list price. The plan-meter effect is unknown
  and a gap of more than 5 minutes means a new cache write; `--long-cache` turns it off
  (`results/savings/r59-cache-5m.json`).
- `carpool code --check CMD`: runs the check before the first task and after each one; a failing check gets one fix
  request in the same conversation, and the run stops if it still fails. `--cheap` (low effort first) and
  `--first-model MODEL` make the first try cheaper and need `--check`. Tested offline with a fake Claude Code only.
- `carpool setup --no-skill`: for plugin users, registers the MCP tools and status line without a second copy of the
  skill, which Claude Code would otherwise list twice.
- New `carpool code TASK ...`: sends coding tasks one after another to one Claude Code conversation (a new one every
  12 tasks), then prints the saving against one new conversation per task. `carpool savings` with no argument reads
  the last run, `--latest` the newest conversation of the current folder, and the plugin command `/carpool:savings`
  shows it inside Claude Code. One task runs as plain Claude Code. The prompt hook stays quiet for these tasks. No
  held-out test covers main conversations on Claude Opus 5.5 yet; the output says so (`results/savings/README.md`).
- New `carpool savings LOG`: estimates, from one Claude Code transcript and with no second run, what giving a
  helper its tasks in one conversation saved against one fresh helper per task, in API dollars and plan usage,
  printed as S ± u (a 90% range). Held-out live test: 8 of 8 sessions on 4 new packages inside the range, ±5.5 points for dollars and
  ±10.4 for plan usage. Tested only on Claude Sonnet 5.5 helpers doing 6 to 12 small bug fixes sent one at a time;
  the plan weights were fit after the fact. Calls and total tokens still have no range
  (`results/savings/README.md`).
- A summary of a 33-round study of whether Carpool can tell a developer, from one session, how much that session
  saved (`bench/optimizer_lab/FINDINGS-session-savings.md`). The
  per-session goal was not met within its USD 20 live budget. The goal was a 90% range for the saving in dollars,
  total tokens and calls, printed before the solo runs are known. On four packages never used before, the calls range
  held 7 of 8 sessions but was 21.0 points wide against a 20-point limit, and the dollars range held 4 of 8
  (`bench/optimizer_lab/results/confirm-r33.json`). What passed: the per-run grouping counterfactual in total tokens
  (round 7, `bench/optimizer_lab/baseline_estimate_r7.py`) and the average saving from a randomized holdout (rounds 5
  and 6). New module `carpool/saving_holdout.py` assigns sessions to a holdout and estimates the average saving with a
  range. It is not wired into the CLI.
- The README opens with a measured result and its scope, a figure built from `public-own-arm.json`, and the two
  plugin install commands. A new guide, `docs/guides/reproduce-public-test.md`, reruns the public test (three arms,
  about $11 at list price), and an issue form collects the results of reruns. The social preview card is rebuilt from
  the same results file (`docs/assets/make_social_preview.py`); GitHub requires uploading it by hand under
  Settings > General.
- New `own` arm in `bench/optimizer_lab/swebench_sessions.py`: Claude Code does the issues itself, with no plugin
  and no helpers, and `report` compares every arm with it. On 12 held-out SWE-bench Verified issues (Claude Code
  2.1.341, every call counted) it cost $0.0435 per resolved issue. One subagent per issue cost 3.3 times as much;
  `/carpool:helper` cost 1.5 times as much (50.2% more, 41.8% to 59.2%). The same 44 of 48 issues were resolved in
  every arm (`bench/optimizer_lab/results/public-own-arm.json`).
- `/carpool:helper` and section 6 of the skill give every task to one low-effort helper in its launch prompt, instead
  of sending the tasks one at a time. This cost 54.7% less per resolved issue than one subagent per issue on those 12
  issues, but not less than doing the issues without helpers. The skill and the two hook notes now say that small
  coding tasks are cheaper to do yourself and that a helper should get all of them in one launch; the new hook wording
  has not been measured. The one-at-a-time version saved 12.2% against one subagent per issue
  (`bench/optimizer_lab/results/public-helper-v2.json`).
- Optional paired accuracy checks in `carpool replay` and offline rescoring with `carpool certify`. Both require complete
  held-out labels and consistent paired outcomes. See [the replay guide](docs/guides/REPLAY.md) and
  [saved study summaries](results/theory-checks/README.md).
- `cache-conversation` uses Anthropic's moving cache breakpoint for growing tool conversations. It preserves
  signed thinking, model settings and existing client cache policy. The paired developer benchmark can now
  apply small repairs and run local behavioral checks (`docs/guides/DEV-TRAFFIC.md`).
- The file-read policy can direct follow-up reads to omitted line ranges when the native `Read` tool supports
  offsets and limits (`docs/guides/SERVE.md`).
- `carpool serve --policies` keeps the original request for plans without qualifying live evidence. Trial mode lets
  developers compare a plan before enabling it. The paired developer workflow runner counts every model
  call and checks task completion across both arms (`docs/guides/DEV-TRAFFIC.md`).
- The `tool-context` proxy policy can send exact, line-numbered excerpts from native Python file-read results
  for focused code inspection. It preserves tool IDs, the caller's cache markers and streaming settings.
- `carpool serve --policies` deploys conversation and checked record plans across Chat Completions, Responses
  and Messages. The proxy preserves native streams and tool payloads and falls back to the original request
  when a record plan cannot validate an answer (`docs/guides/SERVE.md`).
- `carpool serve --api anthropic --cache-system` adds native Anthropic prompt caching for repeated system
  prompts while preserving model, content and generation settings. The proxy reports cache writes and reads
  for regular and streaming Messages responses (`docs/guides/SERVE.md`).
- `carpool serve --upstream` defaults to Chat Completions passthrough, including native SSE, tool-call
  deltas and upstream errors. Stats show how many calls reported usage and cost. Set `--max-batch` above 1
  to enable grouping (`docs/guides/SERVE.md`).
- `shots:k` plan modifier: the k nearest labelled tuning-split records (TF-IDF) go into each request as examples; Haiku 5.5 with `shots:4` was within
  2 records of Sonnet direct on 3 of 4 real-data sets at 81-93% lower cost (`results/real-api/routing-modifier/`). A backend spec can name its effort:
  `anthropic:claude-haiku-5-5,effort=low`.
- `routed:agree` plan modifier: a cheap model answers twice in different contexts and only disagreements go to the
  strong model, because a cheap model's wrong answers almost never fail a schema or check (`docs/guides/REPLAY.md`).
  `carpool audit` shows its per-item fan-out estimate as a share of the workflow's spend, using the model in
  `docs/reference/SAVINGS-MODEL.md` (tested against the recorded live replays: mean absolute error 7.4 points blind on real
  workloads).
- `carpool rollout run --prices`: arms on a raw API (no reported price) are costed from a price table, so the
  realized log and `drift check` see cost. JSONL files are split on `\n` only (`carpool/jsonl.py`):
  `splitlines()` cut records containing U+2028/U+2029, which are legal inside JSON strings.
- `carpool convo-replay`: logged chat, RAG and agent turns rerun under conversation levers (`model:`, `effort:`,
  `cache`, `trim-system:`, `compress-context:`, `history:`), judged pairwise against the baseline on the same
  held-out conversations, against a noise floor (the baseline rerun), with a recommendation or the baseline.
  `carpool convo-decide` re-decides a saved report. Real workloads: MT-Bench multi-turn chat (CC BY 4.0) and
  SQuAD RAG (`docs/guides/CONVERSATIONS.md`).
- `carpool.judge` and `carpool judge-calibrate`: a pairwise model judge run in both orders, calibrated against
  human labels (MT-Bench human judgments by default) with agreement intervals and kappa.
- `carpool drift check` (realized numbers, free) and `carpool drift replay` (re-measure on fresh traffic),
  exit 3 on drift, `--disable-on-drift`; weekly GitHub Actions example (`docs/guides/DRIFT.md`).
- Levers are plugins (`carpool/levers.py`): dedup, cache, batch, routing, compression, compiled code and a
  new `backend:<name>` lever are registered levers; teams add their own with `@lever` and load them with
  `--levers`, `CARPOOL_LEVERS` or the `carpool.levers` entry-point group. `carpool levers` lists them.
- A real-data workload: Banking77 (PolyAI, CC BY 4.0, 77 intents), measured live through Claude Code.
- Results board: `carpool submit` makes a shareable submission from a replay report (no record IDs or paths),
  `carpool board` builds `docs/BOARD.md` and validates submissions in CI; seeded with this project's live runs.
- Replay reports carry 95% intervals: quality (Wilson), the regression rate's upper bound, and the saving per
  correct record (paired bootstrap); `--use-bounds` and `--max-regression-rate` decide on them.
- `carpool suggest-checks`: a model proposes per-record checks; carpool keeps only those that reject no known
  correct answer and catch some corrupted ones.
- Trace importers: `carpool audit` reads OpenTelemetry GenAI spans (OTLP/JSON), Langfuse observations,
  Helicone requests and LangSmith runs directly; `carpool import` converts them to usage logs.
- `carpool serve`: an OpenAI-compatible endpoint that groups concurrent per-item chat requests on the way
  upstream, never mixing callers, checks each answer and falls back to the original request; a LiteLLM
  config and offline smoke test put it behind a LiteLLM proxy (`docs/guides/SERVE.md`). Measured live: −81% cost
  on 30 concurrent invoice requests, 30/30 correct either way.
- `carpool.map`, `carpool.amap` and the `@carpool.task` decorator: one-line adoption for code that loops over
  items, on top of `carpool.extract`.
- `carpool.extract` and `carpool extract`: bulk structured extraction. Records with stable IDs, shared
  instructions, a JSON Schema or Pydantic schema and per-record checks; compatible records are grouped, every
  result is validated, only failures are retried (with the rejection reason), and unresolved records are
  reported. `max_batch=1` is the per-record baseline with the same rules; `plain=True` is positional batch
  prompting. Options for dedup, prompt caching, compression, compiled code and model escalation
  (`docs/guides/EXTRACT.md`).
- `carpool audit`: read-only spend audit of usage logs or traces (carpool, OpenAI-style, Anthropic-style and
  LiteLLM payloads). Spend by workflow with calls, tokens, cache use, latency, retries and errors; flags exact
  duplicates, uncached repeated prefixes, costly retries, per-item fan-out and routing candidates; ranks
  estimated savings with their basis, assumptions and evidence; keeps unknown costs unknown; writes no prompts,
  responses or secrets by default. `--export-workload` turns a workflow's logs into a replay workload
  (`docs/guides/AUDIT.md`).
- `carpool replay`: compares execution plans on the same held-out records: direct calls, unchecked direct
  calls, plain positional batching, verified grouping (fixed or learned group size), exact dedup, provider
  prompt caching (cold and warm rows), async batch APIs, cascade and threshold model routing, extractive or
  LLMLingua compression and compiled code. Direct and grouped plans share one validation and retry policy.
  Costs include retries, cache operations, every routed model and optional local time. Recommends the cheapest
  plan per correct record that meets quality, regression, unresolved and latency thresholds, else direct calls.
  Prints a cost estimate and waits for `--yes` before real calls (`docs/guides/REPLAY.md`).
- LiteLLM integration (`carpool.gateway`, optional `litellm` extra): `LiteLLMBackend` / `--backend litellm:<model>`
  for the SDK and the proxy, with workflow metadata, explicit `cache_control` and LiteLLM-reported cost;
  `CarpoolUsageLogger`, a LiteLLM callback that writes hash-only usage lines for `carpool audit`; a proxy
  config and an offline proxy smoke test (`integrations/litellm/`).
- Rollout (`carpool policy`, `carpool rollout`): per-workflow policies with a rollout share, stable hash
  assignment to a policy arm and a direct-call control arm, realized cost, unresolved, check-pass, latency
  and feedback-accuracy reports per arm, a guard that disables a policy that does worse, `policy disable`
  and `CARPOOL_KILL_SWITCH` to return to direct calls.
- `carpool mock-gateway`: a local OpenAI-compatible endpoint backed by the simulated model, and
  `examples/gateway/end_to_end.py`, which runs audit, replay, rollout and switch-off through it
  (`docs/guides/GATEWAY.md`). OpenAI-compatible responses that report `usage.cost` now carry that cost.
- Prompt caching in the Anthropic backends (`cache_control` on the shared prefix, cache writes reported) and
  a separate system message for the shared prefix in OpenAI-compatible calls.
- Benchmark suite (`bench/suite/`): five synthetic workloads with known answers (bulk extraction,
  classification with duplicates, long-context extraction, agent fan-out, and a little-to-share control),
  a runner for fixture and budget-capped live runs, fixture results in `results/suite-fixture/` (simulated,
  labelled as such), the paid comparisons still to run with their estimates (`docs/reference/BENCHMARKS.md`), and a
  guide for evaluating carpool on your own application (`docs/guides/EVALUATE.md`).
- First live measurements of the suite, compression, compiled code and the LiteLLM proxy through Claude Code
  (`results/suite-live/`, `docs/reference/BENCHMARKS.md`). `carpool replay` isolates each plan's prompts from a
  provider's own prompt cache, after the first live run showed plans reading each other's cache.
- `--compressor llmlingua` for `carpool replay`; a LiteLLM custom provider for the Claude Code CLI
  (`integrations/litellm/claude_code_provider.py`).
- `carpool.mockllm`: a deterministic simulated model for extraction workloads, with every error and cost
  assumption as a parameter. Fixture results from it are labelled as simulated.

## 0.3.0 — 27 Nov 2026

- `carpool compile`: a model reads logged calls and writes a plain function that may abstain; it is kept only if it
  passes a gate on held-out calls (`--held-out` takes calls kept apart from the start; `--match loose` treats "7" and
  "7 days" as the same answer). `Cascade` sends what the function abstains on to the model. On HDFS log lines it
  replaced every call at the same accuracy; on banking intents and open-ended questions it did not, and the gate
  said so (`docs/RESULTS.md` §12).
- Compiled code in front of carpool: `carpool run --compiled FILE`, `carpool bench --compiled FILE`, and
  `compiled=` on `run_carpool` and `run_adaptive`. `carpool compile --answers` learns from a tasks file and the
  answers `carpool run` printed. Where code answered two thirds of the tasks, total tokens fell 52% against carpool
  alone; where it answered 22% there was no measurable saving (`docs/RESULTS.md` §13).
- README: a Related work section crediting batch prompting and explaining what carpool adds.
- Fair baseline: one lean call per task (`--backend claude-lean`). carpool still cut cost per accepted answer by
  78–83% on the first run, with 0 regressions; the README now leads with that figure.
- README, figures, demo and social card restyled: Latin Modern type, black, white and one blue.
- Prompt-time hook (`UserPromptSubmit`): when a request covers several independent items and doesn't ask for
  subagents, adds one note suggesting a single pass. Explicit requests for subagents are left alone.
- Experiments on whether the hooks change agent behaviour (`docs/RESULTS.md` §8–§9).
- README: badges, animated demo, how-it-works diagram, results charts.
- Community files: contributing guide, code of conduct, security policy, issue forms, PR template, citation file.

## 0.2.0 — 27 Nov 2026

- `carpool run --adaptive`: learns how much crowding hurts from observed retries and sizes groups with
  b* = √(H/(φ(H+E))).
- `--backend anthropic-batch`: Anthropic Message Batches API at 50% of the price, for work that isn't urgent.
- `carpool stats`: summary table of a saved benchmark run.
- Launch-time hook (`PreToolUse`): notes subagent fan-out at the 3rd launch.
- Stricter checks: a grouped answer that cites a draft source, or doesn't appear in the source it cites, is redone.
- Ollama backend sets a 32k context window; results on Qwen2.5-1.5B published, failures included.

## 0.1.0 — 26–27 Nov 2026

- First release: grouped requests with stable IDs, preflight for compact evidence, per-answer checks and
  individual retries, exact lookups as code.
- Backends that report real usage: Claude Code, Codex, Gemini CLI, Anthropic, OpenAI-compatible, Gemini API,
  Ollama, plus any CLI via `cmd:`.
- MCP server (`carpool-mcp`) with prompt, verify, run and lookup tools.
- Measured on Claude Code: 93–96% lower cost per accepted answer than one agent call per task, with 0 regressions on two task sets.

# The band, the plan and checking the meter

This guide covers the Claude Code plugin's band above the prompt, the plan that decides which levers a chat gets, and how to check that the meter is counting correctly. It moved here from the README.

## One plan from your own history

`carpool plan` reads every source of calls you have: Claude Code transcripts with their subagents, and usage, proxy or trace logs. It labels the work by shape (conversation, queue, fan-out, lookup, record pipeline) and shows each shape's share of your spend. Then it replays every lever that applies to each shape on your own calls, offline and free, and prints one plan per project:

- levers that cannot change answers are turned on when the replay shows a saving;
- levers that can change answers are turned on the same way once Carpool's paired tests with hidden checks have passed them (the start-up text cut and clearing old tool results on a cold cache); untested ones run only on trial, with `carpool plan --apply --trial`;
- plain Claude Code stays the fallback.

`carpool plan --apply` (also run by `carpool install`) delivers the plan. `carpool code` sessions get the project's plan, and `carpool install` sessions get the all-projects plan. A random 5% of sessions (50% while a trial runs) stay plain, so the saving and the check pass rate are measured, not assumed. A trial lever is kept only after the pass rate of sessions that ran tests is certified within 2 points of plain. With a 2-point margin that takes about 135 such sessions per arm. The rollout guard and drift check turn a plan off when its pass rate drops. `carpool plan --status` shows both arms. `carpool code TASKS` follows a separate queue plan, decided from queued runs only. `--keepalive` and the start-up audit are levers of the same plan. `carpool startup` and `carpool plan --detail` (also `carpool session simulate`) show the start-up block and every replayed variant in more detail.

![The Carpool band above the prompt in the Claude app, a dark card above a light card. Each shows this chat's part of the 5-hour limit without and with Carpool, then the limit as the app shows it, with notes.](../assets/band.png)

The band in the Claude app, dark and light, from a real chat (not a mock-up). The figures are that chat's own counted saving and are not a benchmark result; the measured results are further down and in `results/`.

When Claude Code 2.1.287 or later runs with a screen that draws plugins (the terminal, the desktop app, VS Code or the mobile app), the plugin draws a band above the prompt. A cloud chat shows it only while such an app has the chat open and asks it to draw: where none does, the band still counts but nothing shows. claude.ai in a web browser does not draw plugins, so a chat watched only there never shows the band; open the same chat in the desktop or phone app to see it. The band's trace (`~/.carpool/band-trace.json`) says whether an app asked it to draw (`room` and `view` stay empty until one does). The band: `C: CARPOOL` with what the bars count (`This Chat's Part Of Your 5-Hour Limit`), a thin bar for it without Carpool (sky blue, #7db4ff) and one with it (Carpool's blue, #1840ff), each with its figure, the saving on the header line (`Would Save 10.8%`), its 90% range beside the figure it moves, rounded up (`≈0.88% ± 0.06 (90% Range)`), two small braille cars in Carpool's blue where there is room, on a plan a second pair under it, `Your 5-Hour Limit In The App, All Chats` (with Carpool the limit's own reading, as the app shows it; without Carpool that reading plus what Carpool saved in this chat, never this chat's saving spread over the other chats, its range widened by one step of the limit's reading over the points it moved; both pairs drawn on the limit's own 0 to 100% scale), a note leading into that pair, and one under it that the chats without Carpool make its saving smaller that the app's 5-hour figure counts every chat on your account. On a claude.ai plan the figure is this chat's share of your 5-hour limit (until the limit moves, the bars keep the saving's proportion and read `Counting`); with no plan limits it is this chat's cost in API dollars. Before the chat's first request the saving is what the replay on your past chats expects (`Expected To Save 19.0%`, the bar `80% ± 10% (90% Range)`). The second currency and every lever are in `/carpool:status --levers` and `carpool savings`. Every word is bold and capitalized in the theme's own text colour, with no background; blue marks only the colon, the bars and the cars. The apps get no Hide button, since they draw every button in their own accent colour. When the band has fewer rows (the prompt grows as you type), the cars go first, then the app's pair, then the note; the saving and the bars stay, and a reading with no limits keeps the last ones, so the band does not switch to dollars. `~/.carpool/band-trace.json` shows what the band last counted, and `~/.carpool/band-trace-log.jsonl` its last 40 events (no paths, prompts or ids). `/carpool-band demo` shows invented figures. The saving is counted on the chat's own requests: for each request to Claude, what it used as the API counted it, and what the text Carpool took out (trim's tools and cut skill descriptions, the MCP tools the start-up audit keeps behind ToolSearch until one is searched for: only those a server asks Claude Code to always load, as it already defers the rest, and in auto or off mode loads them all whatever a hook answers; on real requests 10 such tools took 5,087 tokens where Claude Code's estimate, which the band uses, said 5,223) would have added: the tool definitions read from the cache at the price of a read (written where the request read nothing), and the cut skill text, which sits in the chat's first message, written on the chat's first request and read once the cache reaches past it. The one assumption is that Claude would have made the same requests without Carpool. Every saving comes with its range: over every weight pair the plan-meter readings fit (a cache read 0.02 to 0.04, an output token 3 to 5) and over the size of the text taken out, to within 10%, widened by 2 points for Claude doing slightly different work from one run to the next. Checked on 10 fresh bug-fix tasks run with and without Carpool (Sonnet, claude -p, hidden tests, design frozen before the runs, with the weights of the time): 9 of 10 real savings fell inside the range, and over all 10 the box predicted 9.5% where the real saving was 10.0% ([band-range](../../results/band-range/README.md); `python3 results/band-range/analyze.py` checks it). The one miss was a task where Claude took an extra step without Carpool. That size was measured on real requests: the same message with and without trim differed by 6,383 tokens, 2.97 characters a token, where an estimate at 4 a token had counted a quarter too few. The control arm shows what Carpool would have saved, counted the same way. On a claude.ai plan it is counted the way the plan counts (input and 5-minute cache writes 1, a 1-hour cache write 1.86, a cache read 0.03, an output token 4; the range spans a 1-hour write from 0.57 to 2.29, which the plan-meter readings fit if the use they did not log changed its rate once, and nine pairs of read and output weights fit on earlier rounds, a read from 0.02 to 0.04 and an output from 3 to 5, which the readings do not pin: [plan-meter](../../results/plan-meter/README.md), `results/savings/README.md`), and a row per limit shows this chat's share of it once the limit moves (Claude Code reads it to 0.1 point; the account-wide total, so other chats running at the same time count in). Each limit also has a line with the account's own reading, every chat counted, as claude.ai's usage page shows it. Before the first request it shows the replay on your past chats. With no plan limits they show dollars at list price. Each row ends with what Carpool saved. Hide closes it and `/carpool-band` shows or hides it again. Where no screen is attached, `/carpool:status` shows, in bold, what this session cost with Carpool and what it would have cost without, and the saving always comes with its 90% range. That range is measured once each arm has 10 sessions, and replayed on your own past chats until then. `/carpool:status --levers` adds every lever, each with its own share of your spend, range and reason, in four groups: applied here; not applied here (a lever this session's start could not carry, one Claude Code has no setting for, and the start-up the app running Claude Code adds beyond Claude Code's own block, which the start-up audit and your connector settings shrink); off, because on your work it costs more or saves almost nothing; and not measured on your history. A session the plan did not reach (started without `carpool code`, for a lever only the launcher applies: settings such as the shorter tool list and the cache reach both arms alike) shows the same cost on both lines, and its outcome is not logged as either arm. The plugin's mod answers the command directly, with no model turn; where the mod does not load, it falls back to `carpool plan --now`, at list price.

The plugin's mod also applies four levers itself, in any Claude Code session, including one the Claude app started, and in the plan's policy arm only. Trim leaves out four rarely used tools and cuts skill descriptions to 150 characters. The start-up audit moves every MCP tool your last 30 days never called behind ToolSearch, where it can still be found and used. Clearing on a cold cache acts only once the cache has expired anyway and the chat is past 60,000 tokens: old tool results are dropped before the cache is written again, all but the last 3. The start-up text cut shortens what the app sends for connectors and skills your history never used: their notes left out, their tool names one line a server, their skill descriptions cut to 60 characters; in one container's replay of its own 17 past chats, only one of which carried such text, it took the replayed saving from 19.0% to 24.1%. Those chats are private, so that figure cannot be checked from this repository; the paired tests below measure it only together with other levers. `carpool plan --apply` records which tools, servers and skills your history used. A session in the other arm measures what the deferral would move, so the next `carpool plan --apply` can replay it. The levers go out before a session's first request. A session that began before the plugin loaded gets them only once its prompt cache has expired, so a warm cache is never broken. Only a session that had them from its start counts as plan-arm evidence. The plugin cannot drop old thinking: your logs keep no thinking text to size it by, so no replay can decide it.

A cloud container starts with no history, so `carpool plan --apply` there finds nothing to replay. `carpool plan --start` writes a starting plan in its place: the plugin's four levers for every project, with the same 5% kept plain. With no history, every MCP tool moves behind ToolSearch, and the start-up text cut counts every connector and skill as unused: a connector's notes come back the first time a chat reaches for it, and skill descriptions stay at 60 characters until your record shows you use them. `--estimate SAVING,LOW,HIGH` carries a saving replayed on another machine, which `/carpool:status` shows until both arms have measured sessions. An existing plan is left as it is. To have Carpool in every cloud session, add the repository to the environment and put this line in its setup script. The steps themselves live in [scripts/cloud-setup.sh](../../scripts/cloud-setup.sh), so a change to them never needs the environment edited again:

```bash
if [ -d carpool ]; then bash carpool/scripts/cloud-setup.sh; fi
```

It installs the package from the checkout, loads the plugin from the checkout (`--plugin-dir`) and writes the starting plan.

For every cloud session of an environment, whatever repositories it has, clone Carpool's own copy to `/opt/carpool` instead. That copy then follows its branch (`scripts/follow.sh`):

```bash
ref=claude-code-setup
git ls-remote --exit-code --heads https://github.com/nmayp/carpool "$ref" >/dev/null 2>&1 || ref=main
dir="${CARPOOL_DIR:-/opt/carpool}"
if [ ! -d "$dir/.git" ]; then git clone -q --depth 1 -b "$ref" https://github.com/nmayp/carpool "$dir" || echo "carpool setup: clone failed"; fi
# this copy follows its branch from then on (scripts/follow.sh), also in a container restored from a saved setup
if [ -d "$dir/.git" ] && [ ! -f "$dir/.carpool-follow" ]; then echo "$ref" > "$dir/.carpool-follow"; fi
if [ -f "$dir/scripts/cloud-setup.sh" ]; then bash "$dir/scripts/cloud-setup.sh"; fi
exit 0
```

Claude Code on the web saves the container a setup script made and starts later sessions from it, so a copy cloned there can be older than its branch: following its branch is what brings those sessions the newest build. In an environment whose sessions sometimes carry the repository and sometimes not, use both, in place of the one-line version:

```bash
if [ -d carpool ]; then bash carpool/scripts/cloud-setup.sh
else
  ref=claude-code-setup dir=/opt/carpool
  git ls-remote --exit-code --heads https://github.com/nmayp/carpool "$ref" >/dev/null 2>&1 || ref=main
  [ -d "$dir/.git" ] || git clone -q --depth 1 -b "$ref" https://github.com/nmayp/carpool "$dir"
  [ ! -d "$dir/.git" ] || [ -f "$dir/.carpool-follow" ] || echo "$ref" > "$dir/.carpool-follow"
  [ ! -f "$dir/scripts/cloud-setup.sh" ] || bash "$dir/scripts/cloud-setup.sh"
fi
```

A session reopened after its container was reclaimed gets a new container, and the setup script runs again, so a chat left idle has the band when you come back to it.

`--minimal` leaves the cache setting alone, since a container with no history cannot tell whether the 5-minute cache pays. `--plugin-dir` loads the plugin from the checkout itself and watches it. A container restored from a saved setup moves its checkout to the newest commit only after Claude Code has started, and the watch then reloads the mod, so every session runs the branch's current code. The container's `~/.carpool` is wiped with it, so the plan and both arms' records start again in each cloud session.

On our own work on this repository the plan was 5-minute cache writes (5.9% less, replayed) and startup trim (1.8%). Clearing old tool results cost 15.6% more, and merging the subagents into one helper cost more too, because each task then carried all the earlier ones.

These results use different comparisons. Adding the percentages would double count some effects. For these plan levers, overall savings and unchanged quality across task families remain open questions. The plugin's start-up levers were measured that way in the [paired tests](../../README.md#claude-code-plugin-paired-tests) above. [Results board](../BOARD.md)

## Check that the savings are going through and the meter is correct

Five checks, cheapest first. Paste each prompt into Claude Code, in the project you use Carpool in. The first four cost nothing beyond the chat you are in; the fifth makes two tiny real requests.

**1. Is Carpool on in this chat?** Type `/carpool:status --levers` yourself (it answers without a model turn), then paste:

```text
Look at the /carpool:status --levers output above. In plain words: is this chat in the Carpool arm or the plain arm, which levers are applied here, and why is each other lever not applied? If it says the plan did not reach this chat, tell me what to run to fix it.
```

**2. Did the levers really reach the request?**

```text
Find this chat's session id (the newest .jsonl under ~/.claude/projects for this folder) and run: python3 -I -m carpool.holdout_arm SESSION_ID "$PWD". From its JSON tell me: the arm, the levers, which tools trim leaves out, and which MCP tools stay loaded (deliver.defer.keep). Then check that the tools trim leaves out are not in your own tool list in this chat, and that the MCP tools not in the keep list are deferred behind ToolSearch, not loaded. Say yes or no for each.
```

**3. Does the meter count the same as the plan?** Wait until the band shows a row per limit, then paste:

```text
Run /carpool:status and read me the 5-hour and weekly percentages it says this chat used, and the account-wide readings. I will compare the account-wide ones with the usage page on claude.ai (Settings, Usage). They should match to within a point; this chat's share can only be lower, as other chats count in the account-wide one.
```

Then open claude.ai's usage page and compare. A gap of more than a point means the meter is wrong: open an issue with both numbers.

**4. Is the saving measured or only replayed?**

```text
Run carpool plan --status and tell me, for the Carpool and plain arms: how many sessions each has, the cost per session, the test pass rate, and whether the saving is measured yet (it needs 10 sessions per arm) or still replayed from my past chats. Also run carpool plan and tell me the replayed saving and its range.
```

The band's saving should sit inside the replayed range; once both arms have 10 sessions, the measured saving takes over.

**5. One real side-by-side check (two tiny requests).**

```text
Make two new session ids, one in each arm: loop python3 -I -c "import uuid; from carpool.holdout_arm import arm; s=str(uuid.uuid4()); print(s, arm(s, '$PWD'))" until you have one 'policy' and one 'control'. Run claude -p "say ok" --session-id ID --output-format json once with each, from this folder. For each, add input_tokens + cache_read_input_tokens + cache_creation_input_tokens from usage. Tell me the difference, and compare it with what python3 -I -m carpool.holdout_arm reports Carpool takes out (trim plus the deferred MCP tools). They should agree to within about 10%.
```

In our check, with a stand-in server of 10 always-load tools, they agreed to 3%: 5,087 tokens measured against 5,223 estimated, plus 6,383 for trim. The two requests cost $0.23 at list price; on a plan they use a small share of the 5-hour limit.

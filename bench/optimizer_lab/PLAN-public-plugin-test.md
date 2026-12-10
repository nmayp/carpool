# Public plugin test: Carpool on and off in Claude Code, on SWE-bench Verified

**Status:** run 2026-12-10, after nmayp's go-ahead. Sessions ran in a cloud container with Claude Code 2.1.341 and
`claude-opus-5-5`, graded in venvs. **Result:** gates 1 and 2 pass (40 of 48 resolved in each arm, no issue lost); gates 3
and 4 fail (cost 0.3% lower per resolved issue, 10th–90th percentile −13.9% to +13.6%). No session in either arm launched
a helper, so the plugin had nothing to replace. Evidence: `results/public-plugin-test.json`. The one change made after the
pilot and before the full run: each cache write is priced at its own lifetime's list rate (Claude Code's writes here are
1-hour writes, 2x input), as recorded in the diary.

## Question

Every live saving so far comes from a schedule that a script ran by hand, on tasks this project wrote. The question
here is whether installing Carpool lowers the cost of real Claude Code sessions on public tasks without resolving fewer
of them. Claude has to choose to apply the skill by itself.

- **Hypothesis.** With the plugin loaded, a session that is given six related issues costs at least 25% less per
  resolved issue at Opus 5.5 list prices than the same session without it. It resolves no fewer issues.
- **Disproved if** the saving is under 25%, or the plugin arm resolves fewer issues (gate below).
- **Explanatory, not gated.** How many helpers each arm launched, whether the plugin arm used one helper in turn, and the
  share of cost that is cache reads.

## Tasks

`swebench_select.py` applies a fixed rule to the public SWE-bench Verified test split. For sympy 1.5 and Django 3.0, it
takes the six instances rated "<15 min fix" with the lowest instance IDs. Tasks of one version share an environment, so
they count as related work in one project. The output is `fixtures/swebench_verified_batches.json` (IDs, commits, test
lists only).

- sympy 1.5: 16450, 16766, 16886, 17139, 17655, 18763 (`sympy__sympy-…`)
- Django 3.0: 10880, 10914, 10999, 11066, 11099, 11119 (`django__django-…`)

## Arms and sessions

- **Off:** `claude -p` with no Carpool.
- **On:** the same command with `--plugin-dir` set to this checkout: skill, hooks and `/carpool:helper`.
  Nothing else differs.
- **Same in both arms:**
  - model `claude-opus-5-5`, default effort for the main session, and the same permission mode;
  - a fresh `CLAUDE_CONFIG_DIR` per session (no memory, no other plugins), `--strict-mcp-config` with no MCP servers, and
    `--max-budget-usd` as a per-session cap;
  - the same Claude Code version, recorded from the transcripts. The local CLI is now 2.1.341; the earlier tests ran on
    2.1.340.
- **Prompt (identical in both arms):** the six issues, each with its own clean checkout at its base commit and the
  project's general test command. It asks Claude to fix each issue in its folder without editing tests, and to reply
  with one line per issue. It does not mention subagents, effort or Carpool.
- **Units:** one session handles one batch of six. There are 4 sessions per arm per batch: 16 sessions, 96 issue
  attempts. On and off sessions for a batch alternate in order, and each pair runs at about the same time.

## Grading and cost

- **Resolved:** after the session, the script applies that folder's diff to a fresh checkout. It runs the instance's
  `FAIL_TO_PASS` and `PASS_TO_PASS` tests, and all must pass.
- **Grading environment:** venvs per version, because this container has no Docker daemon. Before any live run, the
  harness is validated offline. The gold patch must resolve all 12 issues, and an empty patch must resolve none.
- **Cost:** every call in the session counts, the main conversation and every helper. Usage comes from the saved
  transcripts. Prices are Opus 5.5 list rates: input 1, 5-minute cache write 1.25, cache read 0.05, output 5. The cost
  per resolved issue is the arm's total cost divided by its resolved issues. U is reported too.
- **Bootstrap:** one-sided 90%, resampling sessions within batch, as in the earlier gates.

## Gate (fixed now)

1. The plugin arm resolves at least as many issues as the off arm, minus 2, out of 48 each.
2. No issue that the off arm resolves in at least 3 of 4 sessions is resolved in at most 1 of 4 by the plugin arm.
3. The cost saving per resolved issue is at least 25%.
4. Its lower bound is at least 25%.

If all four pass, that supports the claim "Carpool saves at least 25% on these public tasks". If (3) passes and (4) does
not, the result is promising but not established, and more sessions are needed before any claim. If (1) or (2) fails,
the schedule costs quality on real tasks.

## Pilot first

The pilot is one session per arm on the first three sympy issues. It is used to check four things, and nothing is
claimed from it:
- the harness, grading and transcript capture work;
- the plugin loads (its hooks and skill appear in the on-arm transcript);
- what one issue costs;
- whether the off arm launches helpers at all.

**Stop and re-plan if:**
- an issue costs more than $2 at list price;
- the plugin does not load;
- the grading disagrees with the gold-patch check.

## Cost estimate

- **Measured:** our fixture tasks cost $0.07–0.12 per task at Opus 5.5 list prices, helper only.
- **Assumed:** SWE-bench issues in real repositories need more reading and test runs. Assuming 3 to 10 times the fixture
  cost, with the main session included, gives about $0.30–1.20 per issue attempt. This range is reasoning, not
  measurement; the pilot measures it.
- **Pilot:** 6 attempts, about $2–7.
- **Full run:** 96 attempts, about $30–115 at API list prices.
- **On a subscription:** the cost counts against usage limits instead. The batched fixture unit was about $4 of
  list-price usage, so the full run is roughly 7 to 26 times that, which probably spans several 5-hour windows.
- **Cap:** `--max-budget-usd` caps each session.

## What nmayp decides

1. Go or no-go for live runs, starting with the pilot only.
2. Which account pays.
3. Where it runs. Here, the `claude` CLI must be signed in to that account, and grading uses venvs. On nmayp's machine,
   Docker would allow the official SWE-bench grader.

## Not claimed

- 12 issues in two projects, rated easy, is a small slice of SWE-bench Verified.
- The prompt hands Claude six issues at once, which is the case Carpool targets. It says nothing about sessions with one
  issue.
- Venv grading is not the official harness. It can be re-graded with the official harness on a machine with Docker.

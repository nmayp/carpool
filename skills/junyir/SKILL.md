---
name: junyir
description: Cut agent token spend without losing quality. Use whenever a task contains several independent questions, lookups, files, records or sub-tasks that need answers — before spawning subagents, looping one model call per item, or reading a big table into context. Also use it when several related coding tasks (bug fixes, functions to implement) would each get their own helper. Run exact operations as code, junyir independent reasoning into one request with stable IDs, send compact evidence only when one source clearly wins, verify every answer, and retry only the failures. Also use it when asked to set up Junyir.
---

# junyir: many tasks, one ride

Why make 24 trips when one junyir do trick.

Every separate model call or subagent pays for the harness again: system
prompt, tool schemas, instructions. In Claude Code that is about 26,000 input
tokens per call before the task itself in a plain install, and more with connectors
and skills (about 72,000 measured in a cloud session). We measured 48 independent questions in
a few requests instead of 48: cost per accepted answer fell about 80% against
one lean call per task (93–96% against one full agent call per task), with 0
regressions. Compact evidence on its own, still one call per task, did not save
money. The saving comes from sharing the call.

Follow these rules in order.

## 1. Do exact work with code

If an answer is exact and repeatable (lookup by ID, count, filter, sum, date
math, grep, diff, schema check), run a tool or a script instead of reading the
data into context and reasoning over it.

- Check the contract first: the key is unique and the field exists and is non-empty.
- Report exact results separately from reasoning results.
- An index pays off only after several queries, so count what it costs to build.

## 2. Put independent reasoning in one request

When you have 2 or more independent questions that need judgment (per-file
reviews, per-record classifications, per-ticket triage, "check each of these"),
don't spawn one subagent or make one call per item. Send a single request:

```
You will answer N independent tasks. Answer each ONLY from its own sources.
Return ONLY a JSON array: [{"id": "<task id>", "answer": "...", "source": "<source id>"}]

### TASK T01
Question: ...
Sources:
[T01-a] ...
[T01-b] ...

### TASK T02
...
```

- Give every task and every source a stable ID. Name sources after their task (`T01-a`), so a citation of another task's source shows up as leakage.
- Ask for one structured answer and one source ID per task.
- Only group tasks that are independent. If one answer feeds another, they don't share a request.

## 3. Send compact evidence only when it's clearly safe

Before the call, look at each task's evidence:

- If one current, non-draft source clearly wins (it's the only relevant one, or it leads the runner-up by a wide margin), send just that source.
- If the evidence is weak, tied or ambiguous, or a draft or stale copy competes, send the full evidence straight away rather than trying the cheap route and paying twice.

A grouped request can carry full evidence for some tasks and compact evidence for others.

## 4. Check every answer and retry only the failures

After the call, redo a task on its own, with full evidence, if its answer is:

- missing, duplicated or empty
- citing a source ID that belongs to another task, or a draft or superseded source
- not actually in the source it cites
- in a passage that doesn't mention the question's terms
- a bare number that appears with different units in the source
- a name cut short ("London" where the source says "London Exhibition")

The retry replaces the first answer. All other answers are accepted from the shared request.

## 5. Count the full cost

Cost is everything spent divided by accepted answers, including checks, failed
attempts and retries, with a shared call counted once. A change only counts as a
win if no task that used to pass now fails. Report any such regression even
when savings elsewhere make up for it.

## 6. Several coding tasks: do them yourself, or give one helper all of them

On small fixes, the cheapest way to do several related coding tasks was to do them yourself, in order, in
your own conversation. Handing them to helpers cost more (numbers below). Delegate when you have a reason:
long or parallel work, keeping your own context small, or the user asked for helpers.

When you would hand several related coding tasks to helpers (bug fixes or functions in the same project,
each with its own tests), don't launch one helper per task. Every new helper pays its launch and the
harness's reminders again, and starts with nothing read. Give up to 6 tasks to one helper instead:

1. Launch one general-purpose helper with `effort: low` and exactly this prompt, followed by the tasks:

   ```
   You are a coding helper. Do the coding tasks below in order. For each task, work only where the task says and run its tests until they pass. When all are done, reply with one short line per task.
   ```

   After it, number the tasks, each with where to work and its test command. Start every helper's prompt
   with this text, byte for byte, so a later helper reuses the cached start.
2. Wait for its one reply. Don't send the tasks one at a time: every message to the helper costs your own
   conversation another round trip.
3. Then run every task's tests yourself, in one command if you can. If a task's tests fail, send the helper
   "The tests for task N still fail. Continue until they pass." with SendMessage, at most twice per task,
   then report the task as failed.
4. With more than 6 tasks, give each further group of 6 tasks to a new helper with the same opening text.

Measured in Claude Code 2.1.341 with Opus 5.5 on 12 public SWE-bench Verified issues (Django 3.0 and 3.1, small
fixes) that were not used to design this schedule, six per session and every call counted, with 44 of 48 resolved in
every arm. Cost per resolved issue at list prices (cache reads included): $0.0435 doing the issues in the main
conversation, $0.0654 with one helper given every task at launch, $0.1267 with the tasks sent to the helper one at a
time, $0.1443 with one subagent per issue. So one helper for all the tasks cuts the cost of delegating by 54.7%, and
still costs 50% more than not delegating on these issues. Asked only to fix the issues, Claude Code launched no
helper, with or without this plugin.

## 7. Setting Junyir up

When asked to set up Junyir, do all of it yourself:

1. If the `junyir` command is missing, install it: `pip install "junyir-agents @ git+https://github.com/nmayp/junyir.git"` (or `uv tool install git+https://github.com/nmayp/junyir.git`).
2. Run `junyir install`. Add `--trim` only if the user asks for the shorter startup tool list: it removes tools they may use.
3. If it prints a `cloud session` line, this container's settings will not last. Propose that setup-script line for the
   environment with your environment tool, if you have one. The user approves it in a prompt; never change an
   environment any other way. If the line says the copy is local, tell the user it has to be pushed or published first.
4. `junyir install` also prints the plan from the user's history (`junyir plan`): the shapes of their work, every
   lever replayed on it, what was turned on and what is on trial. Show the user that summary. `junyir plan --status`
   later shows what the plan saved and whether sessions with tests passed as often as the plain holdout.
5. Run `junyir startup` and show the user its summary: what every model call reads at start-up and what their
   history never uses. Run `junyir startup --apply` only if the user agrees; it switches those parts off.
6. Tell the user to start a new session: the hooks, the cache setting and the tool list apply from there.

`junyir uninstall` takes back exactly what `junyir install` added, the plan included; `junyir startup --restore`
what `--apply` added. `JUNYIR_KILL_SWITCH=1` runs every session as plain Claude Code.

## When not to junyir

- Tasks that depend on each other, or open-ended work where each item needs a long conversation, in one request. For related coding tasks, use section 6 instead.
- A single task: there is nothing to share.
- Groups so large that one bad answer could drag the rest down. Split into groups of about 10–48. Small local models need smaller groups.

If you write or run code that loops over items calling a model (a script, pipeline or batch job),
replace that loop with one grouped call plus per-item checks. Use the junyir MCP tools or library if they're available.

Reference implementation and benchmark: `pip install "junyir-agents @ git+https://github.com/nmayp/junyir.git"`, then `junyir bench`.

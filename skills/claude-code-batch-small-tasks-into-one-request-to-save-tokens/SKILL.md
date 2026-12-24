---
name: claude-code-batch-small-tasks-into-one-request-to-save-tokens
description: Claude Code plugin command that batches many small independent tasks into one request, instead of one subagent or one model call per task, then checks every answer and redoes only the failures. For lists of questions, lookups, file reviews and small edits. Uses fewer tokens and less of your usage limit. Part of the free, open-source Carpool plugin.
argument-hint: "[the small tasks, e.g. 'review each changed file']"
disable-model-invocation: true
---

Batch these small independent tasks into one request, with the carpool skill: $ARGUMENTS

1. List the independent items. Take out any that are exact operations and do those with a tool or script.
2. Give every remaining item an ID (T01, T02, …) and its evidence source IDs (T01-a, …).
3. Answer all of them in a single pass and return a JSON array of `{"id","answer","source"}`.
4. Check each answer against the source it cites. Redo only the ones that fail, one at a time, with full evidence.
5. Finish with one line: the number of items, model passes used and retries.

This is the same as `/carpool:carpool`. What it saved in our tests, and where it didn't:
[results](https://github.com/nmayp/carpool/blob/main/docs/RESULTS.md).

Part of [Carpool](https://github.com/nmayp/carpool), a free Claude Code plugin. Install it with `/plugin install carpool --marketplace nmayp/carpool`.

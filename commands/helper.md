---
description: Give several related coding tasks to one low-effort helper in a single launch, instead of one helper per task
argument-hint: "[the coding tasks, e.g. 'make the failing tests pass in parser.py, lexer.py and cli.py']"
---

Apply section 6 of the carpool skill to: $ARGUMENTS

1. Split the request into coding tasks, each with where to work and how to test it. Do exact work (lookups,
   counts) with a tool instead.
2. Launch one general-purpose helper with `effort: low` and exactly this prompt, followed by the tasks:

   ```
   You are a coding helper. Do the coding tasks below in order. For each task, work only where the task says and run its tests until they pass. When all are done, reply with one short line per task.
   ```

   After it, number the tasks, each with where to work and its test command. Keep the text above byte for byte.
3. Wait for its one reply. Do not send the tasks one at a time.
4. Then run every task's tests in one command. If a task's tests fail, send the helper "The tests for task N still
   fail. Continue until they pass." with SendMessage, at most twice per task, then move on.
5. With more than 6 tasks, start a new helper for each further group of 6 tasks, with the same opening text.
6. Finish with one line: tasks passed, tasks failed, helpers used, continue messages sent.

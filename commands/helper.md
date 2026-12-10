---
description: Send several related coding tasks to one low-effort helper, one at a time, instead of one helper per task
argument-hint: "[the coding tasks, e.g. 'make the failing tests pass in parser.py, lexer.py and cli.py']"
---

Apply section 6 of the carpool skill to: $ARGUMENTS

1. Split the request into coding tasks, each with where to work and how to test it. Do exact work (lookups,
   counts) with a tool instead.
2. Launch one general-purpose helper with `effort: low` and exactly this prompt, with nothing added:

   ```
   You are a coding helper. I will send you coding tasks one at a time. For each task, work only where the task says, run its tests, and when they pass reply with one short line. Reply READY now.
   ```

3. Send the tasks to that helper one at a time with SendMessage. Send the next as soon as the previous one is done.
4. After each reply, run the task's tests. If they fail, send "The tests still fail. Continue until they pass."
   at most twice, then move on.
5. After 6 tasks, start a new helper with the same prompt, byte for byte.
6. Finish with one line: tasks passed, tasks failed, helpers used, continue messages sent.

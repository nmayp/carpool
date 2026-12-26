# turn repeated calls into code

If the same kind of call keeps coming back, a small function may be able to handle some of it. Give
`junyir compile` a JSONL file with an `input` and `output` on each line. Keep it to examples you can share
with the configured backend.

```bash
junyir compile calls.jsonl --task 'map one log line to its event id' --out compiled/solve.py
```

The generated function can return `None` when it's unsure. Junyir checks its output on logged examples
held out from generation before saving it. The generated file runs as you, so read it before using it.

## put it in front of junyir

```bash
junyir run new-tasks.jsonl --backend claude-code --compiled compiled/solve.py
```

The function handles the tasks it can answer. Junyir groups the rest and checks the model's answers.
To train from a task file and the answers saved by `junyir run`, pass `--answers answers.jsonl` to
`junyir compile`. To compare with plain junyir, try `junyir bench --compiled compiled/solve.py`.

The savings depend on how much the function can answer correctly. See the [compilation experiments](../RESULTS.md#12-compiling-logged-calls-into-code-junyir-compile)
and the [side-by-side comparison with junyir alone](../RESULTS.md#13-compiled-code-in-front-of-junyir).

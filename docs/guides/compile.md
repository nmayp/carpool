# turn repeated calls into code

If the same kind of call keeps coming back, a small function may be able to handle some of it. Give
`carpool compile` a JSONL file with an `input` and `output` on each line. Keep it to examples you can share
with the configured backend.

```bash
carpool compile calls.jsonl --task 'map one log line to its event id' --out compiled/solve.py
```

The generated function can return `None` when it's unsure. Carpool checks its output on logged examples
held out from generation before saving it. The generated file runs as you, so read it before using it.

## put it in front of carpool

```bash
carpool run new-tasks.jsonl --backend claude-code --compiled compiled/solve.py
```

The function handles the tasks it can answer. Carpool groups the rest and checks the model's answers.
To train from a task file and the answers saved by `carpool run`, pass `--answers answers.jsonl` to
`carpool compile`. To compare with plain carpool, try `carpool bench --compiled compiled/solve.py`.

The savings depend on how much the function can answer correctly. See the [compilation experiments](../RESULTS.md#12-compiling-logged-calls-into-code-carpool-compile)
and the [side-by-side comparison with carpool alone](../RESULTS.md#13-compiled-code-in-front-of-carpool).

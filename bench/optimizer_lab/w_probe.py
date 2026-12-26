"""CPU probe: after a scripted read of solution.py on implement tasks, what does the model's next step emit with the plain
large toolset (A) vs arm W (replace_lines tool + edit sentence)? Local-model measurement (Qwen3-1.7B ONNX q4).

    python bench/optimizer_lab/w_probe.py MODEL_DIR OUT_DIR    (one JSON record per task and arm; reruns skip done ones)"""
import json, shutil, sys, time, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bench.optimizer_lab import large_tools
from bench.optimizer_lab.local_paired import render, split_output, TOOL_CALL, THINK_BUDGET, FORCE_TEXT, step_seed
from bench.optimizer_lab.local_model import Model

fixture = Path(__file__).resolve().parent / "fixtures" / "implement"
manifest = json.loads((fixture / "tasks.json").read_text())
model = Model(sys.argv[1])
out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
tok = model.tokenizer
stop = {tok.added["<|im_end|>"], tok.added["<|endoftext|>"]}
think_close = tok.added["</think>"]
for task in sorted(manifest):
    for arm in ("A", "W"):
        f = out / f"{task}-{arm}.json"
        if f.exists():
            continue
        work = Path(tempfile.mkdtemp())
        shutil.copytree(fixture / task, work / "p")
        counters = {"test_runs": 0, "last_test_passed": None}
        call = json.dumps({"name": "read_file", "arguments": {"path": "solution.py"}})
        _, result = large_tools.run_tool(call, work / "p", fixture / "run_tests.py", counters)
        messages = [{"role": "user", "content": large_tools.first_message(manifest[task])},
                    {"role": "assistant", "reasoning": "I will read solution.py first.", "content": f"<tool_call>\n{call}\n</tool_call>"},
                    {"role": "tool", "content": result}]
        system = large_tools.system_text(edit_lines=(arm == "W"))
        text, _ = render(messages, drop_old_thinking=False, system=system)
        ids = tok.encode(text)
        t = time.time()
        forced = {"after_tokens": THINK_BUDGET, "inside": lambda new: think_close not in new, "text": FORCE_TEXT}
        new, _, did_force = model.generate(ids, seed=step_seed(task, 0, 2), max_new=large_tools.MAX_NEW, stop_ids=stop, forced=forced)
        reasoning, content = split_output(tok.decode(new))
        calls = TOOL_CALL.findall(content)
        names, results = [], []
        for c in large_tools.execution_order(calls):
            name, res = large_tools.run_tool(calls[c], work / "p", fixture / "run_tests.py", counters)
            names.append(name); results.append(res[:200])
        import subprocess
        passed = subprocess.run([sys.executable, str(fixture / "run_tests.py"), str(work / "p")], capture_output=True).returncode == 0
        thinking = new.index(think_close) if think_close in new else len(new)
        rec = {"task": task, "arm": arm, "output_tokens": len(new), "thinking_tokens": thinking, "call_tokens": len(new) - thinking,
               "forced": did_force, "tools": names, "passes_after_step": passed, "seconds": round(time.time() - t, 1),
               "results": results}
        f.write_text(json.dumps(rec, indent=1))
        print(json.dumps({k: rec[k] for k in ("task", "arm", "output_tokens", "call_tokens", "tools", "passes_after_step", "seconds")}), flush=True)

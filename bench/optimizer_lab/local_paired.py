"""Paired local-model test: previous-step thinking carried (A, the model's own template) against dropped (B), in a
tool loop on small bug-fix tasks. Local-model measurement, not replay.

Both arms use the same per-(task, seed, step) random stream, so they are identical until their prompts differ (step 3).
Generations are memoised on (prompt tokens, step seed), so B reuses A's shared steps. Usage per call comes from a
prefix-cache simulation with entries at the end of every earlier request and at the start and end of its last assistant
message; a call reads the longest entry that prefixes its prompt; everything else in the prompt is written. Each run
writes a Claude-Code-style log, acceptance is checked with `carpool session check`, and every run is measured with
`carpool session measure`; arms are compared with `carpool session compare`. Expected uncached tokens at a per-call miss
rate p add p x (cache read beyond the system prompt) per call. Scratch outputs stay under --work; only aggregates go to --out.

    python -m bench.optimizer_lab.local_paired --model-dir DIR --tasks bench/optimizer_lab/fixtures/bugfix \
        --seeds 0 1 --work SCRATCH --out bench/optimizer_lab/results/local-thinking-drop.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

SYSTEM = ("You are a careful coding assistant working in a small Python project directory. Use the tools to inspect files, "
          "fix the bug, and run the tests. When the tests pass, reply with a one-line summary and no tool call.")
USER = "Bug report: {issue}\nThe project has solution.py and test_solution.py. Fix solution.py so that the tests pass."
TOOLS = [
    {"type": "function", "function": {"name": "read_file", "description": "Read a file in the project directory.",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Replace the whole content of a file in the project directory.",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                                                     "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "run_tests", "description": "Run test_solution.py and report failures.",
                                      "parameters": {"type": "object", "properties": {}}}},
]
MODEL_LABEL = "qwen3-1.7b-onnx-q4"
MAX_STEPS, THINK_BUDGET, MAX_NEW = 8, 768, 1400
FORCE_TEXT = "\n\nI have thought enough. Next I will use the tools.\n</think>\n\n"  # pilot: a "give the solution directly" close made the model answer in prose
MISS_RATES = {"set2_0.014": 0.014, "set1_0.127": 0.127}
TOOL_CALL = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.S)


def system_text():
    tools = "".join("\n" + json.dumps(t, ensure_ascii=False) for t in TOOLS)
    return ("<|im_start|>system\n" + SYSTEM + "\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
            "You are provided with function signatures within <tools></tools> XML tags:\n<tools>" + tools + "\n</tools>\n\n"
            "For each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:\n"
            "<tool_call>\n{\"name\": <function-name>, \"arguments\": <args-json-object>}\n</tool_call><|im_end|>\n")


def render(messages, drop_old_thinking, system=None):
    """The model's chat template for this message shape. Returns (text, offsets) where offsets mark the start and end of
    the last assistant message in the text (cache-entry positions). `system` replaces the default system turn."""
    from bench.optimizer_lab import large_tools
    text = system if system is not None else system_text()
    last_assistant = max((k for k, m in enumerate(messages) if m["role"] == "assistant"), default=-1)
    start = end = None
    k = 0
    while k < len(messages):
        m = messages[k]
        if m["role"] == "user":
            text += "<|im_start|>user\n" + m["content"] + "<|im_end|>\n"
        elif m["role"] == "assistant":
            reasoning = m["reasoning"] if (not drop_old_thinking or k == last_assistant) else ""
            if k == last_assistant:
                start = len(text)
            if reasoning:
                text += "<|im_start|>assistant\n<think>\n" + reasoning.strip("\n") + "\n</think>\n\n" + m["content"].lstrip("\n")
            elif m.get("empty_think") and large_tools.HARNESS in ("v1", "v2"):
                # a non-thinking step (gpu_arms arm N) keeps the empty block its prompt ended with; from harness v3 it is
                # shown without it, as the model's own chat template shows a turn with empty reasoning
                text += "<|im_start|>assistant\n<think>\n\n</think>\n\n" + m["content"]
            else:
                text += "<|im_start|>assistant\n" + m["content"]
            text += "<|im_end|>\n"
            if k == last_assistant:
                end = len(text)
        else:  # consecutive tool messages share one user turn
            text += "<|im_start|>user"
            while k < len(messages) and messages[k]["role"] == "tool":
                text += "\n<tool_response>\n" + messages[k]["content"] + "\n</tool_response>"
                k += 1
            text += "<|im_end|>\n"
            continue
        k += 1
    return text + "<|im_start|>assistant\n", (start, end)


def split_output(text):
    text = text.replace("<|im_end|>", "").replace("<|endoftext|>", "")
    if "</think>" in text:
        before, after = text.split("</think>", 1)
        return before.split("<think>", 1)[-1].strip("\n"), after.lstrip("\n")
    return "", text


def run_tool(call, workdir: Path, runner: Path, counters, lenient=None):
    """Small toolset. `lenient` (default: harness v2, `large_tools.HARNESS`) repairs JSON the model left unescaped."""
    from bench.optimizer_lab import large_tools
    lenient = large_tools.HARNESS != "v1" if lenient is None else lenient
    try:
        spec, repaired = large_tools.loads_call(call, lenient)
        name, args = spec.get("name"), spec.get("arguments") or {}
        if isinstance(args, str):
            args = large_tools.loads_call(args, lenient)[0]
    except (ValueError, AttributeError):
        return "unparsed", "Error: the tool call is not valid JSON."
    if repaired:
        counters["repaired_calls"] = counters.get("repaired_calls", 0) + 1
    if name == "run_tests":
        done = subprocess.run([sys.executable, str(runner), str(workdir)], capture_output=True, text=True, timeout=20)
        counters["test_runs"] += 1
        counters["last_test_passed"] = done.returncode == 0
        return name, (done.stdout + done.stderr)[-1500:].strip() or "(no output)"
    path = str(args.get("path", ""))
    target = (workdir / Path(path).name)
    if name == "read_file":
        if not target.is_file():
            return name, f"Error: {Path(path).name} does not exist."
        return name, target.read_text()[:4000]
    if name == "write_file":
        if Path(path).name.startswith("test_"):
            return name, "Error: the test file is read-only."
        target.write_text(str(args.get("content", "")))
        return name, f"Wrote {target.name} ({len(str(args.get('content', '')))} characters)."
    return "unknown", f"Error: unknown tool {name!r}."


def simulate(prompts, assistant_spans, outputs, sys_len, breaks=()):
    """Per call: read, written, out under the prefix-cache simulation. prompts: token lists. `breaks`: indices of requests
    whose thinking setting changed, which per the provider's caching rules invalidates the cached messages (the system
    prompt and tools stay cached), so those requests read only the system prefix."""
    entries, rows = [], []
    for i, ids in enumerate(prompts):
        if i in breaks:
            entries = []
        read = 0
        for length, source in entries:
            if length <= len(ids) and length > read and source[:length] == ids[:length]:
                read = length
        read = max(read, sys_len if i > 0 else 0)
        rows.append({"prompt": len(ids), "read": read, "written": len(ids) - read, "out": outputs[i]})
        entries.append((len(ids), ids))
        for pos in assistant_spans[i]:
            if pos:
                entries.append((pos, ids))
    return rows


def step_seed(task, seed, step):
    return int(hashlib.sha256(f"{task}:{seed}:{step}".encode()).hexdigest()[:8], 16)


def episode(model, task, issue, seed, arm, fixture: Path, work: Path, memo):
    tok = model.tokenizer
    stop = {tok.added["<|im_end|>"], tok.added["<|endoftext|>"]}
    think_close = tok.added["</think>"]
    run_dir = work / f"{task}-s{seed}-{arm}"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    workdir = run_dir / "project"
    shutil.copytree(fixture / task, workdir)
    runner = fixture / "run_tests.py"
    messages = [{"role": "user", "content": USER.format(issue=issue)}]
    prompts, spans, outputs, calls = [], [], [], []
    counters = {"test_runs": 0, "last_test_passed": None}
    sys_len = len(tok.encode(system_text()))
    failed_test_seen, started = False, time.time()
    for step in range(1, MAX_STEPS + 1):
        text, (a_start, a_end) = render(messages, drop_old_thinking=(arm == "B"))
        ids = tok.encode(text)
        span = tuple(len(tok.encode(text[:p])) if p is not None else None for p in (a_start, a_end))
        s = step_seed(task, seed, step)
        key = (hashlib.sha256(json.dumps(ids).encode()).hexdigest(), s)
        if key not in memo:
            forced = {"after_tokens": THINK_BUDGET, "inside": lambda new: think_close not in new, "text": FORCE_TEXT}
            new, _, did_force = model.generate(ids, seed=s, max_new=MAX_NEW, stop_ids=stop, forced=forced)
            memo[key] = (new, did_force)
        new, did_force = memo[key]
        out_text = tok.decode(new)
        reasoning, content = split_output(out_text)
        thinking_tokens = new.index(think_close) if think_close in new else len(new)
        prompts.append(ids)
        spans.append(span)
        outputs.append(len(new))
        messages.append({"role": "assistant", "reasoning": reasoning, "content": content})
        tool_calls = TOOL_CALL.findall(content)
        record = {"step": step, "prompt_tokens": len(ids), "output_tokens": len(new), "thinking_tokens": thinking_tokens,
                  "forced_think_close": did_force, "retry_step": failed_test_seen, "tools": [], "result_tokens": {}}
        for call in tool_calls:
            name, result = run_tool(call, workdir, runner, counters)
            record["tools"].append(name)
            record["result_tokens"][name] = record["result_tokens"].get(name, 0) + len(tok.encode(result))
            messages.append({"role": "tool", "content": result})
            if name == "run_tests" and counters["last_test_passed"] is False:
                failed_test_seen = True
        calls.append(record)
        if not tool_calls:
            break
    rows = simulate(prompts, spans, outputs, sys_len)
    # acceptance: the original tests, checked through carpool
    shutil.copy(fixture / task / "test_solution.py", workdir / "test_solution.py")
    check = subprocess.run([sys.executable, "-m", "carpool.cli", "session", "check", "tests", "--", sys.executable,
                            str(runner), str(workdir)], capture_output=True, text=True)
    check_path = run_dir / "check.json"
    check_path.write_text(check.stdout.strip() + "\n")
    accepted = json.loads(check.stdout.strip())["tests"]
    log = run_dir / "session.jsonl"
    log.write_text("".join(json.dumps({"type": "assistant", "message": {"id": f"{task}-s{seed}-{arm}-{k}", "model": MODEL_LABEL,
                   "usage": {"input_tokens": 0, "cache_read_input_tokens": r["read"], "cache_creation_input_tokens": r["written"],
                             "output_tokens": r["out"]}}}) + "\n" for k, r in enumerate(rows)))
    report = subprocess.run([sys.executable, "-m", "carpool.cli", "session", "measure", str(log), "--client", "claude-code",
                             "--task", f"{task}-s{seed}", "--check-result", str(check_path), "--effort", "thinking",
                             "--cache", "simulated-prefix-cache"], capture_output=True, text=True)
    (run_dir / "measure.json").write_text(report.stdout)
    expected = {name: sum(r["written"] + r["out"] + p * max(0, r["read"] - sys_len) for r in rows) for name, p in MISS_RATES.items()}
    result = {"task": task, "seed": seed, "arm": arm, "accepted": accepted, "steps": len(calls), "seconds": round(time.time() - started, 1),
              "reached_step_3": len(calls) >= 3, "u_p0": sum(r["written"] + r["out"] for r in rows), "expected_u": expected,
              "output_tokens": sum(outputs), "thinking_tokens": sum(c["thinking_tokens"] for c in calls),
              "forced": sum(c["forced_think_close"] for c in calls), "retry_steps": sum(c["retry_step"] for c in calls),
              "test_runs": counters["test_runs"],
              "retrieval_tokens": sum(c["result_tokens"].get("read_file", 0) for c in calls),
              "verification_tokens": sum(c["result_tokens"].get("run_tests", 0) for c in calls),
              "unparsed_calls": sum(c["tools"].count("unparsed") for c in calls), "calls": calls, "cache": rows}
    (run_dir / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--tasks", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0])
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    from bench.optimizer_lab.local_model import Model

    manifest = json.loads((args.tasks / "tasks.json").read_text())
    names = [n for n in manifest if not args.only or n in args.only]
    model, memo = Model(args.model_dir), {}
    args.work.mkdir(parents=True, exist_ok=True)
    for seed in args.seeds:
        for task in names:
            for arm in ("A", "B"):
                done = args.work / f"{task}-s{seed}-{arm}" / "result.json"
                if done.exists():
                    continue
                r = episode(model, task, manifest[task]["issue"], seed, arm, args.tasks, args.work, memo)
                print(json.dumps({k: r[k] for k in ("task", "seed", "arm", "accepted", "steps", "u_p0", "thinking_tokens", "seconds")}), flush=True)
            memo.clear()


if __name__ == "__main__":
    main()

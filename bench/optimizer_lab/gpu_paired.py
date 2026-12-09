"""Paired thinking-drop test on a GPU (vLLM), batched across episodes. Local-model measurement, not replay.

Same prompts, tools, budgets, cache simulation and acceptance check as `local_paired.py`, with three arms:
  A  previous-step thinking carried (the model's own template)
  B  previous-step thinking dropped (only the last assistant message keeps its reasoning)
  C  null control: A with a fresh random stream from step 3 on (where B first differs from A)
C against A gives the number of acceptance flips that sampling alone produces in this paired design; B against A is judged
against it. Every step, all live episodes are sampled in one vLLM batch. Identical (prompt, step seed) requests are
generated once and shared, so arms are token-identical until their prompts or seeds differ.

    # on the GPU machine (written into the Kaggle kernel by `bundle`)
    python -m bench.optimizer_lab.gpu_paired run --model Qwen/Qwen3-8B --tp 2 --label qwen3-8b-vllm-fp16 \
        --tasks bench/optimizer_lab/fixtures/bugfix --seeds 0 1 2 3 4 --work OUT
    # here: build the kernel script, then add carpool check and measure to the downloaded runs
    python -m bench.optimizer_lab.gpu_paired bundle --model ... --tp 2 --label ... --seeds 0 1 2 3 4 --out kernel.py
    python -m bench.optimizer_lab.gpu_paired finalize WORK --tasks bench/optimizer_lab/fixtures/bugfix
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

from bench.optimizer_lab.local_paired import (FORCE_TEXT, MAX_NEW, MAX_STEPS, MISS_RATES, THINK_BUDGET, TOOL_CALL, USER,
                                              render, run_tool, simulate, split_output, step_seed, system_text)

ARMS = ("A", "B", "C")
MAX_MODEL_LEN = 20480  # one T4: the KV pool for the 4B model must hold one full-length sequence


def arm_seed(task, seed, step, arm):
    if arm == "C" and step >= 3:
        return step_seed(task + "#C", seed, step)
    return step_seed(task, seed, step)


class Episode:
    def __init__(self, task, issue, seed, arm, fixture: Path, work: Path):
        self.task, self.seed, self.arm = task, seed, arm
        self.dir = work / f"{task}-s{seed}-{arm}"
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.workdir = self.dir / "project"
        shutil.copytree(fixture / task, self.workdir)
        self.runner = fixture / "run_tests.py"
        self.messages = [{"role": "user", "content": USER.format(issue=issue)}]
        self.prompts, self.spans, self.outputs, self.calls = [], [], [], []
        self.counters = {"test_runs": 0, "last_test_passed": None}
        self.failed_test_seen, self.done, self.stop_reason = False, False, None


def sample_batch(llm, tok, requests, stop_ids, think_close, force_ids):
    """requests: list of (prompt_ids, seed). Returns list of (new_ids, forced). Mirrors local_model.generate: a thinking
    block still open after THINK_BUDGET tokens gets FORCE_TEXT injected once; MAX_NEW counts every new token."""
    from vllm import SamplingParams
    from vllm.inputs import TokensPrompt

    def params(n, seed):
        return SamplingParams(temperature=0.6, top_p=0.95, top_k=20, max_tokens=n, seed=seed, stop_token_ids=sorted(stop_ids))

    def ids_of(out):
        ids = list(out.outputs[0].token_ids)
        reason = out.outputs[0].finish_reason
        stopped = reason == "stop"
        if stopped and (not ids or ids[-1] not in stop_ids):
            sr = out.outputs[0].stop_reason
            ids.append(sr if isinstance(sr, int) else min(stop_ids))
        return ids, stopped

    first = llm.generate([TokensPrompt(prompt_token_ids=p) for p, _ in requests],
                         [params(THINK_BUDGET, s) for _, s in requests], use_tqdm=False)
    results, follow = [None] * len(requests), []
    for k, out in enumerate(first):
        ids, stopped = ids_of(out)
        if stopped or len(ids) < THINK_BUDGET:
            results[k] = (ids, False)
            continue
        forced = think_close not in ids
        head = ids + (force_ids if forced else [])
        follow.append((k, head, forced))
    if follow:
        second = llm.generate(
            [TokensPrompt(prompt_token_ids=requests[k][0] + head) for k, head, _ in follow],
            [params(max(1, MAX_NEW - len(head)), int(hashlib.sha256(f"{requests[k][1]}:2".encode()).hexdigest()[:8], 16))
             for k, head, _ in follow], use_tqdm=False)
        for (k, head, forced), out in zip(follow, second):
            ids, _ = ids_of(out)
            results[k] = (head + ids, forced)
    return results


def run(args):
    from vllm import LLM

    manifest = json.loads((args.tasks / "tasks.json").read_text())
    names = [n for n in manifest if not args.only or n in args.only]
    llm = LLM(args.model, dtype="half", tensor_parallel_size=args.tp, gpu_memory_utilization=0.9,
              enable_prefix_caching=True, max_model_len=MAX_MODEL_LEN, seed=0)
    tok = llm.get_tokenizer()
    enc = lambda text: tok.encode(text, add_special_tokens=False)
    vocab = tok.get_vocab()
    stop_ids = {vocab["<|im_end|>"], vocab["<|endoftext|>"]}
    think_close = vocab["</think>"]
    force_ids = enc(FORCE_TEXT)
    sys_len = len(enc(system_text()))
    args.work.mkdir(parents=True, exist_ok=True)
    episodes = [Episode(t, manifest[t]["issue"], s, a, args.tasks, args.work) for s in args.seeds for t in names for a in ARMS]
    started, log = time.time(), []
    for step in range(1, MAX_STEPS + 1):
        live = [e for e in episodes if not e.done]
        if not live:
            break
        keyed, requests, index = [], [], {}
        for e in live:
            text, (a_start, a_end) = render(e.messages, drop_old_thinking=(e.arm == "B"))
            ids = enc(text)
            span = tuple(len(enc(text[:p])) if p is not None else None for p in (a_start, a_end))
            if len(ids) + MAX_NEW > MAX_MODEL_LEN:
                e.done, e.stop_reason = True, "context_limit"
                continue
            s = arm_seed(e.task, e.seed, step, e.arm)
            key = (hashlib.sha256(json.dumps(ids).encode()).hexdigest(), s)
            if key not in index:
                index[key] = len(requests)
                requests.append((ids, s))
            keyed.append((e, ids, span, index[key]))
        t0 = time.time()
        outs = sample_batch(llm, tok, requests, stop_ids, think_close, force_ids)
        log.append({"step": step, "episodes": len(keyed), "unique_requests": len(requests), "seconds": round(time.time() - t0, 1),
                    "new_tokens": sum(len(o[0]) for o in outs)})
        print(json.dumps(log[-1]), flush=True)
        for e, ids, span, k in keyed:
            new, did_force = outs[k]
            reasoning, content = split_output(tok.decode(new))
            thinking_tokens = new.index(think_close) if think_close in new else len(new)
            e.prompts.append(ids)
            e.spans.append(span)
            e.outputs.append(len(new))
            e.messages.append({"role": "assistant", "reasoning": reasoning, "content": content})
            tool_calls = TOOL_CALL.findall(content)
            record = {"step": step, "prompt_tokens": len(ids), "output_tokens": len(new), "thinking_tokens": thinking_tokens,
                      "forced_think_close": did_force, "retry_step": e.failed_test_seen, "tools": [], "result_tokens": {}}
            for call in tool_calls:
                name, result = run_tool(call, e.workdir, e.runner, e.counters)
                record["tools"].append(name)
                record["result_tokens"][name] = record["result_tokens"].get(name, 0) + len(enc(result))
                e.messages.append({"role": "tool", "content": result})
                if name == "run_tests" and e.counters["last_test_passed"] is False:
                    e.failed_test_seen = True
            e.calls.append(record)
            if not tool_calls:
                e.done, e.stop_reason = True, "no_tool_call"
    for e in episodes:
        e.stop_reason = e.stop_reason or "max_steps"
        rows = simulate(e.prompts, e.spans, e.outputs, sys_len)
        shutil.copy(args.tasks / e.task / "test_solution.py", e.workdir / "test_solution.py")
        check = subprocess.run([sys.executable, str(e.runner), str(e.workdir)], capture_output=True, text=True, timeout=60)
        expected = {n: sum(r["written"] + r["out"] + p * max(0, r["read"] - sys_len) for r in rows) for n, p in MISS_RATES.items()}
        result = {"task": e.task, "seed": e.seed, "arm": e.arm, "model": args.label, "accepted": check.returncode == 0,
                  "accepted_source": "run_tests.py on the GPU machine (finalize re-checks with carpool)",
                  "steps": len(e.calls), "stop_reason": e.stop_reason, "reached_step_3": len(e.calls) >= 3,
                  "u_p0": sum(r["written"] + r["out"] for r in rows), "expected_u": expected,
                  "output_tokens": sum(e.outputs), "thinking_tokens": sum(c["thinking_tokens"] for c in e.calls),
                  "forced": sum(c["forced_think_close"] for c in e.calls), "retry_steps": sum(c["retry_step"] for c in e.calls),
                  "test_runs": e.counters["test_runs"],
                  "retrieval_tokens": sum(c["result_tokens"].get("read_file", 0) for c in e.calls),
                  "verification_tokens": sum(c["result_tokens"].get("run_tests", 0) for c in e.calls),
                  "unparsed_calls": sum(c["tools"].count("unparsed") for c in e.calls), "calls": e.calls, "cache": rows}
        (e.dir / "result.json").write_text(json.dumps(result, indent=1) + "\n")
        (e.dir / "messages.json").write_text(json.dumps(e.messages, indent=1) + "\n")
    (args.work / "run_log.json").write_text(json.dumps({"model": args.label, "seconds": round(time.time() - started, 1),
                                                        "steps": log}, indent=1) + "\n")


def finalize(args):
    """Re-check acceptance with `carpool session check` and measure each run with `carpool session measure`."""
    for path in sorted(args.work.glob("*/result.json")):
        run_dir, r = path.parent, json.loads(path.read_text())
        workdir = run_dir / "project"
        shutil.copy(args.tasks / r["task"] / "test_solution.py", workdir / "test_solution.py")
        check = subprocess.run([sys.executable, "-m", "carpool.cli", "session", "check", "tests", "--", sys.executable,
                                str(args.tasks / "run_tests.py"), str(workdir)], capture_output=True, text=True)
        (run_dir / "check.json").write_text(check.stdout.strip() + "\n")
        accepted = json.loads(check.stdout.strip())["tests"]
        if accepted != r["accepted"]:
            r["accepted_mismatch_gpu_machine"] = r["accepted"]
        r["accepted"], r["accepted_source"] = accepted, "carpool session check"
        log = run_dir / "session.jsonl"
        log.write_text("".join(json.dumps({"type": "assistant", "message": {
            "id": f"{r['task']}-s{r['seed']}-{r['arm']}-{k}", "model": r["model"],
            "usage": {"input_tokens": 0, "cache_read_input_tokens": row["read"], "cache_creation_input_tokens": row["written"],
                      "output_tokens": row["out"]}}}) + "\n" for k, row in enumerate(r["cache"])))
        measure = subprocess.run([sys.executable, "-m", "carpool.cli", "session", "measure", str(log), "--client", "claude-code",
                                  "--task", f"{r['task']}-s{r['seed']}", "--check-result", str(run_dir / "check.json"),
                                  "--effort", "thinking", "--cache", "simulated-prefix-cache"], capture_output=True, text=True)
        (run_dir / "measure.json").write_text(measure.stdout)
        path.write_text(json.dumps(r, indent=1) + "\n")


KERNEL = '''import base64, io, os, subprocess, sys, tarfile, time
SRC = "/tmp/src"
tarfile.open(fileobj=io.BytesIO(base64.b64decode(BUNDLE)), mode="r:gz").extractall(SRC)
print(subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader", shell=True, capture_output=True,
                     text=True).stdout, flush=True)
t = time.time()
subprocess.run(VLLM_INSTALL + " && python -c 'import vllm, torch; print(vllm.__version__, torch.__version__)'", shell=True)
print("install_s", round(time.time() - t, 1), flush=True)
for model, tp, label in JOBS:
    work = "/tmp/runs-" + label
    done = subprocess.run([sys.executable, "-m", "bench.optimizer_lab.gpu_paired", "run", "--model", model, "--tp", str(tp),
                           "--label", label, "--tasks", "bench/optimizer_lab/fixtures/bugfix", "--seeds", *map(str, SEEDS),
                           "--work", work], cwd=SRC)
    print(label, "exit", done.returncode, flush=True)
    if os.path.isdir(work):
        with tarfile.open(f"/kaggle/working/{label}.tar.gz", "w:gz") as out:
            out.add(work, arcname=label)
'''


def bundle(args):
    repo = Path(__file__).resolve().parents[2]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in ("bench/optimizer_lab/local_paired.py", "bench/optimizer_lab/gpu_paired.py", "bench/optimizer_lab/fixtures/bugfix"):
            tar.add(repo / rel, arcname=rel, filter=lambda ti: None if "__pycache__" in ti.name else ti)
    jobs = [tuple(j.split(",")) for j in args.job]
    jobs = [(m, int(tp), label) for m, tp, label in jobs]
    header = (f"BUNDLE = {base64.b64encode(buf.getvalue()).decode()!r}\nJOBS = {jobs!r}\nSEEDS = {list(args.seeds)!r}\n"
              f"VLLM_INSTALL = {args.install!r}\n")
    args.out.write_text(header + KERNEL)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--model", required=True), r.add_argument("--tp", type=int, default=1), r.add_argument("--label", required=True)
    r.add_argument("--tasks", type=Path, required=True), r.add_argument("--seeds", type=int, nargs="+", default=[0])
    r.add_argument("--only", nargs="*"), r.add_argument("--work", type=Path, required=True)
    f = sub.add_parser("finalize")
    f.add_argument("work", type=Path), f.add_argument("--tasks", type=Path, required=True)
    b = sub.add_parser("bundle")
    b.add_argument("--job", action="append", required=True, help="MODEL,TP,LABEL (repeatable, run in order)")
    b.add_argument("--seeds", type=int, nargs="+", required=True), b.add_argument("--out", type=Path, required=True)
    b.add_argument("--install", default="pip install --progress-bar off vllm", help="install command run before the jobs")
    args = parser.parse_args()
    {"run": run, "finalize": finalize, "bundle": bundle}[args.cmd](args)


if __name__ == "__main__":
    main()

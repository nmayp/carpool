"""Kaggle GPU smoke check for the paired thinking-drop test: does vLLM install and run Qwen3 on the T4 pair, is seeded
sampling reproducible across batch shapes, and what is the batched throughput. Writes /kaggle/working/smoke.json.
Run as a Kaggle script kernel (`python -m bench.optimizer_lab.kaggle_client push ...`)."""
import json
import subprocess
import sys
import time

REPORT = {}


def sh(cmd):
    print("$", cmd, flush=True)
    done = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print(done.stdout[-4000:], done.stderr[-4000:], flush=True)
    return done


TEST = r'''
import json, sys, time
from vllm import LLM, SamplingParams
from vllm.inputs import TokensPrompt
name, tp = sys.argv[1], int(sys.argv[2])
started = time.time()
llm = LLM(name, dtype="half", tensor_parallel_size=tp, gpu_memory_utilization=0.88, enable_prefix_caching=True,
          max_model_len=12288, seed=0)
load_s = time.time() - started
tok = llm.get_tokenizer()
questions = ["Write a Python function that reverses a string.", "What is 17 * 23?", "Fix: def add(a, b): return a - b",
             "Explain binary search in two sentences."] * 8
ids = [tok.apply_chat_template([{"role": "user", "content": q}], add_generation_prompt=True, enable_thinking=True)
       for q in questions]
params = [SamplingParams(temperature=0.6, top_p=0.95, top_k=20, max_tokens=600, seed=1000 + i) for i in range(len(ids))]
t = time.time()
outs = llm.generate([TokensPrompt(prompt_token_ids=x) for x in ids], params)
dt = time.time() - t
gen = sum(len(o.outputs[0].token_ids) for o in outs)
# reproducibility of a seeded request alone and in a different batch
alone = llm.generate([TokensPrompt(prompt_token_ids=ids[1])], [params[1]])[0].outputs[0].token_ids
mixed = llm.generate([TokensPrompt(prompt_token_ids=x) for x in ids[:3]], params[:3])[1].outputs[0].token_ids
print(json.dumps({"model": name, "tp": tp, "load_s": round(load_s, 1), "batch": len(ids), "gen_tokens": gen,
                  "seconds": round(dt, 1), "tok_per_s": round(gen / dt, 1),
                  "same_alone": list(alone) == list(outs[1].outputs[0].token_ids),
                  "same_mixed": list(mixed) == list(outs[1].outputs[0].token_ids),
                  "sample": tok.decode(outs[1].outputs[0].token_ids)[-400:]}), flush=True)
'''


def main():
    gpu = sh("nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader")
    REPORT["gpus"] = gpu.stdout.strip().splitlines()
    REPORT["python"] = sys.version.split()[0]
    t = time.time()
    inst = sh("pip install -q vllm 2>&1 | tail -3; python -c 'import vllm, torch; print(vllm.__version__, torch.__version__)'")
    REPORT["install_s"] = round(time.time() - t, 1)
    REPORT["versions"] = inst.stdout.strip().splitlines()[-1:] if inst.returncode == 0 else inst.stderr[-500:]
    with open("/kaggle/working/vllm_test.py", "w") as f:
        f.write(TEST)
    REPORT["runs"] = []
    for name, tp in (("Qwen/Qwen3-1.7B", 1), ("Qwen/Qwen3-8B", 2)):
        done = sh(f"cd /kaggle/working && timeout 1500 python vllm_test.py {name} {tp} 2>&1 | tail -60")
        lines = [ln for ln in done.stdout.splitlines() if ln.startswith("{\"model\"")]
        REPORT["runs"].append(json.loads(lines[-1]) if lines else {"model": name, "tp": tp, "error": done.stdout[-2500:]})
        with open("/kaggle/working/smoke.json", "w") as f:
            json.dump(REPORT, f, indent=1)


if __name__ == "__main__":
    main()

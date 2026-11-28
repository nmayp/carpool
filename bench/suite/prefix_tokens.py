"""Shared-prefix length in tokens per suite workload, via the API's free count_tokens endpoint.
  python bench/suite/prefix_tokens.py results/suite-api/cache-prefix-tokens.json   (needs ANTHROPIC_API_KEY)"""
import sys, json, anthropic
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from carpool.workload import load_workload
from carpool.extract import build_prefix, Schema, build_prompt
c = anthropic.Anthropic()
out = {}
for wn in ["invoices","tickets","contracts","agent-fanout","lean-api"]:
    w = load_workload(f"bench/suite/data/{wn}/workload.json")
    pre = build_prefix(w.instructions, Schema(w.schema))
    row = {"chars": len(pre)}
    for m in ["claude-sonnet-5-5","claude-haiku-5-5"]:
        base = c.messages.count_tokens(model=m, messages=[{"role":"user","content":"x"}]).input_tokens
        full = c.messages.count_tokens(model=m, system=[{"type":"text","text":pre}], messages=[{"role":"user","content":"x"}]).input_tokens
        row[m] = full - base
    out[wn] = row
    print(wn, row)
json.dump(out, open(sys.argv[1], "w"), indent=1)

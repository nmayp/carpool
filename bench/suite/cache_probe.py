"""Live check of the prompt-cache minimum: the same CachedPrompt sent twice as carpool builds it (shared
prefix under the model's minimum: expect no cache write or read) and twice with the prefix padded past the
minimum (expect a write, then a read). A handful of calls. Needs ANTHROPIC_API_KEY for the command.

  python bench/suite/cache_probe.py --workload tickets --model claude-sonnet-5-5 --out results/suite-api/cache-probe.json
"""
import argparse, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from carpool.backends import AnthropicBackend  # noqa: E402
from carpool.cache_minimums import min_cache_tokens  # noqa: E402
from carpool.extract import Schema, build_prefix, build_prompt  # noqa: E402
from carpool.workload import load_workload  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workload", default="tickets")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    w = load_workload(str(ROOT / "bench/suite/data" / a.workload / "workload.json"))
    prefix = build_prefix(w.instructions, Schema(w.schema))
    recs = w.records[:3]
    texts = {r.id: r.text for r in recs}
    # padding: extra neutral guidance, tagged so no other run can have cached it
    pad = "\n".join(f"Note {i}: keep each answer short and take every value from the record's own text."
                    for i in range(1, 60))
    be = AnthropicBackend(model=a.model, max_tokens=1000)
    rows = []
    for label, pre in (("as built", prefix), ("padded", f"[cache probe {time.time_ns()}]\n{pad}\n\n{prefix}")):
        for call in (1, 2):
            c = be(build_prompt(pre, recs, texts, cache=True))
            rows.append({"prefix": label, "call": call, "prefix_chars": len(pre),
                         "input_tokens_total": c.input_tokens, "cache_write_tokens": c.cache_write_tokens,
                         "cache_read_tokens": c.cached_input_tokens, "output_tokens": c.output_tokens})
            print(rows[-1])
    Path(a.out).write_text(json.dumps({"model": a.model, "workload": a.workload,
                                       "documented_minimum_tokens": min_cache_tokens(a.model), "calls": rows},
                                      indent=2) + "\n")


main()

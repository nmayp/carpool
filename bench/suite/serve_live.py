"""Measure `carpool serve` on real traffic shape: N concurrent per-item requests, as an app sends them today.

    python bench/suite/serve_live.py --backend claude-lean:claude-sonnet-5-5 --workload invoices --n 30 --yes

Runs the same requests twice through an in-process `carpool serve`: once with max_batch=1 (every request
passes straight through: the direct baseline) and once with grouping on. Each request carries the workload's
instructions as its system prompt, one record as the user message, and the workload schema as a JSON-schema
response_format, so answers can be checked against known answers. Each run gets its own tag in the system
prompt so the provider's prompt cache cannot carry over between runs. Writes results/suite-live/serve-<workload>/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from carpool.backends import make_backend  # noqa: E402
from carpool.extract import same_value  # noqa: E402
from carpool.serve import BackendUpstream, CarpoolServer  # noqa: E402
from carpool.workload import load_workload  # noqa: E402


def run(w, recs, backend_spec, max_batch, max_wait_ms, tag):
    with CarpoolServer(BackendUpstream(make_backend(backend_spec)), max_batch=max_batch, max_wait_ms=max_wait_ms) as s:
        out, t0 = {}, time.perf_counter()

        def ask(r):
            body = {"model": backend_spec, "messages": [
                {"role": "system", "content": f"[run {tag}]\n{w.instructions}"},
                {"role": "user", "content": r.text}],
                "response_format": {"type": "json_schema", "json_schema": {"name": w.name, "schema": w.schema}}}
            q = urllib.request.Request(s.url + "/chat/completions", data=json.dumps(body).encode(),
                                       headers={"content-type": "application/json", "authorization": "Bearer local"})
            out[r.id] = json.loads(urllib.request.urlopen(q, timeout=900).read())

        ts = [threading.Thread(target=ask, args=(r,)) for r in recs]
        [t.start() for t in ts]
        [t.join() for t in ts]
        wall = time.perf_counter() - t0
        stats = dict(s.carpooler.stats)
    correct = 0
    for r in recs:
        try:
            content = out[r.id]["choices"][0]["message"]["content"]
            got = json.loads(content[content.find("{"): content.rfind("}") + 1])  # tolerate code fences
        except (KeyError, ValueError, TypeError):
            continue
        if isinstance(got, dict) and all(same_value(got.get(k), v) for k, v in r.expected.items()):
            correct += 1
    return {"max_batch": max_batch, "max_wait_ms": max_wait_ms, "requests": len(recs), "correct": correct,
            "wall_seconds": round(wall, 2), **stats, "upstream_cost_usd": round(stats["upstream_cost_usd"], 6)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True)
    ap.add_argument("--workload", default="invoices")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--max-batch", type=int, default=10)
    ap.add_argument("--max-wait-ms", type=float, default=1500)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    if not a.yes:
        print(f"sends about {a.n + a.n // a.max_batch + 1} real requests; re-run with --yes")
        return 2
    w = load_workload(str(ROOT / "bench" / "suite" / "data" / a.workload / "workload.json"))
    recs = w.records[: a.n]
    tag = hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:8]
    rows = [run(w, recs, a.backend, 1, 0, tag + "-direct"), run(w, recs, a.backend, a.max_batch, a.max_wait_ms, tag + "-grouped")]
    d, g = rows
    rep = {"workload": a.workload, "backend": a.backend, "records": len(recs), "runs": rows,
           "cost_change": round(g["upstream_cost_usd"] / d["upstream_cost_usd"] - 1, 4) if d["upstream_cost_usd"] else None,
           "note": "client sends one plain chat request per record, concurrently; carpool serve groups them"}
    out = ROOT / "results" / "suite-live" / f"serve-{a.workload}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(rep, indent=2) + "\n")
    for r in rows:
        print(f"max_batch={r['max_batch']:2d}: {r['upstream_calls']} upstream calls, {r['correct']}/{r['requests']} correct, "
              f"{r['fallbacks']} fallbacks, ${r['upstream_cost_usd']:.4f}, {r['wall_seconds']}s")
    print(f"cost change with grouping: {rep['cost_change']:+.1%}" if rep["cost_change"] is not None else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())

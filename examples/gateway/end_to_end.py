"""Audit -> replay -> rollout -> kill switch, through a gateway, with no provider credentials and no cost.

    pip install litellm            # optional: without it the example talks to the gateway over plain HTTP
    python examples/gateway/end_to_end.py [--workdir DIR]

What happens:
 1. A local mock gateway starts (OpenAI-compatible, simulated model: carpool/mock_gateway.py).
 2. "Production" runs the way many apps do: one request per invoice, through LiteLLM, logged by
    carpool's LiteLLM callback (CarpoolUsageLogger) and by the gateway's own usage log.
 3. `carpool audit` reads those logs and ranks what to fix.
 4. `carpool replay` compares plans on held-out invoices, through the same gateway.
 5. The recommended plan becomes a policy for 25% of traffic; four more batches run under it.
 6. The realized report compares the policy arm with the direct-call control arm.
 7. The policy is disabled; the next batch goes entirely to direct calls.

Every number it prints comes from the simulated model, whose error rates and prices are assumptions.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "examples"))

from bulk_extraction import CHECKS, INSTRUCTIONS, SCHEMA, make_invoices  # noqa: E402

from carpool.audit import audit, load_calls, render_text  # noqa: E402
from carpool.mock_gateway import gateway_for_workload  # noqa: E402
from carpool.replay import Backends, Thresholds, parse_plan, render, replay  # noqa: E402
from carpool.rollout import Policy, PolicyStore, render_report, report, run_workflow  # noqa: E402
from carpool.workload import load_workload  # noqa: E402

WORKFLOW = "invoice-extract"
MOCK_CREDENTIAL = "mock-key"  # the mock gateway accepts any value
INSTRUCTIONS_LONG = INSTRUCTIONS + "\n" + "\n".join(
    f"Guidance {i}: how to read vendor names, invoice numbers, currencies and VAT, case {i}." for i in range(40))


def todays_app(invoices, url: str, use_litellm: bool) -> None:
    """The per-record loop carpool replaces: same system prompt every time, one invoice per request."""
    from carpool.extract import Schema, as_records, build_prefix, build_prompt

    system = build_prefix(INSTRUCTIONS_LONG, Schema(SCHEMA))
    for r in as_records(invoices):
        user = build_prompt(system, [r], {r.id: r.text}, cache=True).suffix
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if use_litellm:
            import litellm

            litellm.completion(model="openai/mock-large", messages=msgs, api_base=url, api_key=MOCK_CREDENTIAL,
                               metadata={"carpool_workflow": WORKFLOW, "carpool_item": r.id},
                               extra_headers={"x-carpool-workflow": WORKFLOW})
        else:
            from carpool.agents import _post

            _post(f"{url}/chat/completions", {"model": "mock-large", "messages": msgs}, {"x-carpool-workflow": WORKFLOW})


def backend_factory(url: str, model: str, use_litellm: bool):
    if use_litellm:
        from carpool.gateway import LiteLLMBackend

        # cache_control marks the shared prefix when a plan asks for caching (explicit caching, Anthropic-style)
        return lambda: LiteLLMBackend(f"openai/{model}", workflow=WORKFLOW, api_base=url, api_key=MOCK_CREDENTIAL,
                                      cache_control=True, extra_headers={"x-carpool-workflow": WORKFLOW})
    from carpool.agents import OpenAICompatBackend

    return lambda: OpenAICompatBackend(model, base_url=url)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir")
    ap.add_argument("--no-litellm", action="store_true", help="use plain HTTP even if litellm is installed")
    a = ap.parse_args(argv)
    work = Path(a.workdir or tempfile.mkdtemp(prefix="carpool-e2e-"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        import litellm
    except ImportError:
        litellm = None
    use_litellm = litellm is not None and not a.no_litellm

    # all invoices the simulated provider knows about; slices of them arrive over time
    invoices = make_invoices(600, seed=11)
    (work / "records.jsonl").write_text("\n".join(json.dumps(r) for r in invoices) + "\n")
    checks = [{"type": "grounded", "fields": ["vendor", "invoice_no", "total"]},
              {"type": "matches", "field": "invoice_no", "pattern": r"[A-Z]{2}-\d{4,6}"}]
    assert len(checks) == len(CHECKS)
    spec = {"name": WORKFLOW, "instructions": INSTRUCTIONS_LONG,
            "schema": SCHEMA, "checks": checks, "records": "records.jsonl",
            "provenance": {"source": "examples/bulk_extraction.py make_invoices(600, seed=11), synthetic",
                           "mock": {"large": {"overhead": 1200, "error_rate": 0.03, "min_cache_tokens": 1024},
                                    "small": {"overhead": 1200, "error_rate": 0.12, "undetectable": 0.2}}}}
    (work / "workload.json").write_text(json.dumps(spec, indent=2))
    w = load_workload(str(work / "workload.json"))
    gw_log, sdk_log = work / "gateway-usage.jsonl", work / "litellm-usage.jsonl"
    for p in (gw_log, sdk_log, work / "realized.jsonl", work / "policies.json"):
        p.unlink(missing_ok=True)

    with gateway_for_workload(w, log_path=str(gw_log)) as gw:
        print(f"[1] mock gateway at {gw.url}; client: {'LiteLLM SDK' if use_litellm else 'plain HTTP'}")
        large = backend_factory(gw.url, "mock-large", use_litellm)
        small = backend_factory(gw.url, "mock-small", use_litellm)
        if use_litellm:
            from carpool.gateway import CarpoolUsageLogger

            litellm.callbacks = [CarpoolUsageLogger(str(sdk_log))]

        # 2. production as it is today: a hand-written loop, one request per invoice, system prompt not cached
        prod = invoices[:200]
        todays_app(prod, gw.url, use_litellm)
        print(f"[2] production: {len(prod)} invoices, one request each")
        if use_litellm:
            litellm.callbacks = []

        # 3. audit the logs (the LiteLLM callback's log if we have it, else the gateway's)
        calls, _ = load_calls([str(sdk_log if sdk_log.exists() else gw_log)])
        rep = audit(calls)
        print("[3] audit\n" + "\n".join("    " + l for l in render_text(rep, top=2).splitlines()))

        # 4. replay on held-out invoices (the next 200), through the gateway
        held = w.subset([r["id"] for r in invoices[200:400]])
        b = Backends(primary=large, cheap=small, describe={"kind": "mock gateway", "url": gw.url,
                                                             "client": "litellm" if use_litellm else "http"})
        rr = replay(held, [parse_plan(p) for p in ("grouped", "grouped+cache", "routed")], b, holdout=1.0,
                    thresholds=Thresholds(max_elapsed_ratio=3.0))
        (work / "replay.json").write_text(json.dumps(rr, indent=2))
        print("[4] replay\n" + "\n".join("    " + l for l in render(rr).splitlines()))
        rec = rr["recommendation"]

        # 5. roll out the recommendation to 25% of records
        store = PolicyStore(str(work / "policies.json"))
        store.set(Policy(WORKFLOW, rec["plan"], rollout_pct=25.0, min_records_for_guard=40,
                         source=str(work / "replay.json")))
        log = str(work / "realized.jsonl")
        for day in range(4):
            batch = w.subset([r["id"] for r in invoices[400 + day * 40: 400 + (day + 1) * 40]])
            out = run_workflow(WORKFLOW, batch, b, store, log)
            print(f"[5] day {day + 1}: " + ", ".join(f"{arm} {s['records']} records ${s['cost_usd']:.4f}"
                                                     for arm, s in out.arms.items())
                  + "".join(f"  EVENT {e['reason']}" for e in out.events))

        # 6. realized report
        print("[6] realized\n" + "\n".join("    " + l for l in render_report(report(log)).splitlines()))

        # 7. switch it off
        store.disable(WORKFLOW, "example: back to direct calls")
        out = run_workflow(WORKFLOW, w.subset([r["id"] for r in invoices[560:600]]), b, store, log)
        print(f"[7] after disable: {list(out.arms)}")
    if not use_litellm:
        print("note: without LiteLLM this client sends no cache_control, so +cache plans show no cache hits")
    print(f"\nfiles in {work}. Simulated model: these numbers exercise the integration, they are not results.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

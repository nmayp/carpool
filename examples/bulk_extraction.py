"""Replace a per-record extraction loop with carpool.extract.

    python examples/bulk_extraction.py                       # offline, simulated model (no key, no cost)
    python examples/bulk_extraction.py --backend anthropic   # real calls: costs money, asks first

The records are synthetic invoices written by `make_invoices` below. The simulated model gets ~8% of
records wrong on purpose (more in big groups), so you can see validation and retries at work. Its numbers are
not evidence of real savings: run a real backend on your own records for that (docs/guides/EVALUATE.md).
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carpool.extract import extract, grounded, matches, score  # noqa: E402
from carpool.mockllm import MockLLM  # noqa: E402

SCHEMA = {
    "type": "object",
    "properties": {
        "vendor": {"type": "string"},
        "invoice_no": {"type": "string"},
        "total": {"type": "number"},
        "currency": {"type": "string", "enum": ["EUR", "USD", "GBP"]},
    },
    "required": ["vendor", "invoice_no", "total", "currency"],
    "additionalProperties": False,
}
INSTRUCTIONS = "Extract the vendor name, invoice number, amount due (total, not subtotal) and currency."
CHECKS = [grounded("vendor", "invoice_no", "total"), matches("invoice_no", r"[A-Z]{2}-\d{4,6}")]


def make_invoices(n: int = 30, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    names = ["Halvard", "Mirefield", "Ostrava", "Kelby", "Tannery", "Brightwater", "Quill", "Norland"]
    kinds = ["Controls", "Logistics", "Supplies", "Systems", "Foods", "Partners"]
    out = []
    for i in range(n):
        vendor = f"{rng.choice(names)} {rng.choice(kinds)}"
        sub = round(rng.uniform(80, 9000), 2)
        total = round(sub * 1.2, 2)
        cur = rng.choice(["EUR", "USD", "GBP"])
        no = f"{rng.choice(['IN', 'AR', 'VX'])}-{rng.randint(1000, 99999)}"
        text = (f"Invoice {no} from {vendor}. Subtotal {sub:,.2f} {cur}; VAT 20%. "
                f"Amount due: {total:,.2f} {cur}, payable within 30 days.")
        out.append({"id": f"inv-{i:03d}", "text": text,
                    "expected": {"vendor": vendor, "invoice_no": no, "total": total, "currency": cur}})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="mock")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--max-batch", type=int, default=10)
    ap.add_argument("--yes", action="store_true", help="confirm real (paid) calls")
    a = ap.parse_args(argv)
    records = make_invoices(a.n)
    expected = {r["id"]: r["expected"] for r in records}
    if a.backend == "mock":
        backend = MockLLM(expected, {r["id"]: r["text"] for r in records}, error_rate=0.08, crowding=0.002,
                          overhead=1200)
    else:
        if not a.yes:
            print(f"--backend {a.backend} makes about {a.n} + {a.n // a.max_batch + 1} real requests. "
                  "Re-run with --yes to spend the money.")
            return 2
        from carpool.backends import make_backend

        backend = make_backend(a.backend)

    # Before: carpool.extract with max_batch=1 is the per-record loop, plus validation and retries.
    direct = extract(records, INSTRUCTIONS, SCHEMA, backend, checks=CHECKS, max_batch=1)
    # After: the same rules, many records per request.
    grouped = extract(records, INSTRUCTIONS, SCHEMA, backend, checks=CHECKS, max_batch=a.max_batch)

    for name, res in (("one request per record", direct), (f"grouped, {a.max_batch} per request", grouped)):
        s, sc = res.summary(), score(res, expected)
        print(f"{name:28s} requests {s['requests']:3d} (retries {s['retry_requests']:2d})  "
              f"ok {s['ok']}/{s['records']}  correct {sc['correct']}/{sc['n']}  "
              f"tokens {s['input_tokens'] + s['output_tokens']:7,d}  ${s['cost_usd']:.4f}")
    for r in grouped.unresolved:
        print(f"  unresolved {r.id}: {r.errors[-1]}")
    if a.backend == "mock":
        print("\nSimulated model: token counts are estimates and the error rates are assumptions, not results.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

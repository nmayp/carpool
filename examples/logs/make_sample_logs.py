"""Write synthetic usage logs for trying `carpool audit` (deterministic, no real traffic or data).

    python examples/logs/make_sample_logs.py            # writes usage-sample.jsonl and litellm-sample.jsonl here

Four made-up workflows, each with a pattern the audit should find:
  invoice-extract    one call per invoice, the same long instruction prefix every time, uncached
  support-classify   short calls, many exact repeats, no cost in the log (cost unknown without a price file)
  report-summarize   frequent retries and errors
  chat-assistant     distinct, long answers: little to do
Models are fictional ("model-large", "model-small"); prices for them are in examples/prices.example.json.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
INSTRUCTIONS = ("You extract invoice fields for the accounts-payable system.\n"
                + "\n".join(f"Rule {i}: field guidance and edge cases for vendors, dates, VAT and totals, case {i}."
                            for i in range(1, 90)) + "\nReturn JSON with vendor, invoice_no, total, currency.\n")


def tok(s: str) -> int:
    return max(1, len(s) // 4)


def cost(model: str, inp: int, out: int, cached: int = 0) -> float:
    pin, pout = {"model-large": (3.0, 15.0), "model-small": (0.25, 1.25)}[model]
    return round(((inp - cached) * pin + cached * pin * 0.1 + out * pout) / 1e6, 8)


def rows(seed: int = 3) -> list[dict]:
    rng = random.Random(seed)
    out = []
    # invoice-extract: 3 batch jobs of 40 invoices, ~1 call/second inside a job
    for job in range(3):
        start = T0 + timedelta(days=job, hours=1)
        for i in range(40):
            text = f"Invoice VX-{1000 + job * 100 + i} from Vendor {i}. Amount due {100 + i * 3}.00 EUR."
            prompt = INSTRUCTIONS + "\n" + text
            resp = json.dumps({"vendor": f"Vendor {i}", "invoice_no": f"VX-{1000 + job * 100 + i}",
                               "total": 100 + i * 3, "currency": "EUR"})
            attempt = 2 if rng.random() < 0.06 else 1
            for a in range(1, attempt + 1):
                inp, o = tok(prompt) + 300, tok(resp)
                out.append({"ts": (start + timedelta(seconds=i * 1.1 + a * 0.4)).isoformat(),
                            "workflow": "invoice-extract", "model": "model-large", "input_tokens": inp,
                            "output_tokens": o, "cached_input_tokens": 0, "cost_usd": cost("model-large", inp, o),
                            "latency_ms": int(rng.uniform(900, 2400)), "status": "error" if a < attempt else "ok",
                            "attempt": a, "trace_id": f"job-{job}", "item_id": f"inv-{job}-{i}",
                            "prompt": prompt, "response": resp if a == attempt else ""})
    # support-classify: 300 tickets, 60 distinct texts -> many exact repeats; no cost field
    tickets = [f"Ticket: my order {n} has not arrived and the tracking page shows nothing." for n in range(60)]
    for i in range(300):
        t = rng.choice(tickets)
        prompt = f"Classify the ticket as shipping, billing, account or other.\n{t}"
        out.append({"ts": (T0 + timedelta(minutes=i * 7)).isoformat(), "workflow": "support-classify",
                    "model": "model-large", "input_tokens": tok(prompt) + 300, "output_tokens": 3,
                    "latency_ms": int(rng.uniform(300, 900)), "status": "ok", "prompt": prompt, "response": "shipping"})
    # report-summarize: 30 calls, a third of them retries after errors
    for i in range(30):
        prompt = f"Summarise weekly report {i}:\n" + ("Lorem ipsum operations update. " * 200)
        retry = i % 3 == 2
        inp, o = tok(prompt) + 300, 400
        out.append({"ts": (T0 + timedelta(hours=i * 5)).isoformat(), "workflow": "report-summarize",
                    "model": "model-large", "input_tokens": inp, "output_tokens": o, "cost_usd": cost("model-large", inp, o),
                    "latency_ms": int(rng.uniform(4000, 15000)), "status": "error" if i % 3 == 1 else "ok",
                    "attempt": 2 if retry else 1, "item_id": f"report-{i // 3}", "prompt": prompt})
    # chat-assistant: distinct conversations, long answers
    for i in range(25):
        prompt = f"User question {i}: how should I plan project {rng.randint(1, 10 ** 6)}?"
        inp, o = tok(prompt) + 300, rng.randint(300, 1200)
        out.append({"ts": (T0 + timedelta(hours=i * 3, minutes=17)).isoformat(), "workflow": "chat-assistant",
                    "model": "model-small", "input_tokens": inp, "output_tokens": o, "cost_usd": cost("model-small", inp, o),
                    "latency_ms": int(rng.uniform(2000, 9000)), "status": "ok", "prompt": prompt})
    return out


def litellm_rows(seed: int = 4) -> list[dict]:
    """The same kind of traffic as LiteLLM's StandardLoggingPayload records it (a subset of its fields)."""
    rng = random.Random(seed)
    out = []
    for i in range(50):
        start = (T0 + timedelta(minutes=i)).timestamp()
        msgs = [{"role": "system", "content": INSTRUCTIONS},
                {"role": "user", "content": f"Invoice AR-{2000 + i} from Supplier {i}. Amount due {50 + i}.00 USD."}]
        inp = tok(INSTRUCTIONS) + tok(msgs[1]["content"]) + 12
        out.append({"id": f"chatcmpl-{i}", "call_type": "completion", "model": "openai/model-large",
                    "messages": msgs, "prompt_tokens": inp, "completion_tokens": 30,
                    "response_cost": cost("model-large", inp, 30), "startTime": start,
                    "endTime": start + rng.uniform(0.8, 2.0), "status": "success", "cache_hit": False,
                    "metadata": {"requester_metadata": {"carpool_workflow": "gateway-invoices"}}})
    return out


def main() -> None:
    (HERE / "usage-sample.jsonl").write_text("\n".join(json.dumps(r) for r in rows()) + "\n")
    (HERE / "litellm-sample.jsonl").write_text("\n".join(json.dumps(r) for r in litellm_rows()) + "\n")
    print(f"wrote {HERE / 'usage-sample.jsonl'} and {HERE / 'litellm-sample.jsonl'}")


if __name__ == "__main__":
    main()

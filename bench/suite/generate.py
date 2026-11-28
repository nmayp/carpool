"""Write the benchmark suite's fixtures: five synthetic workloads with known answers. Deterministic.

    python bench/suite/generate.py            # writes bench/suite/data/<name>/{workload.json, records.jsonl}

All records are generated here from fixed seeds (no copied data), MIT-licensed with the repo. Each workload's
`provenance` names the generator, seed and record count, and holds the simulated-model profile ("mock") that
fixture runs use: those numbers are assumptions chosen to make each workload behave like its real-world
counterpart, not measurements.

  invoices        bulk extraction, short records, a long shared instruction block: grouping should help
  tickets         classification with exact duplicates; wrong labels pass every check: tests dedup and the
                  gap between schema-valid and correct
  contracts       long-context extraction, one long document per record: grouping is unlikely to help
  agent-fanout    many tiny sub-tasks behind a large fixed agent harness: the case carpool was built for
  lean-api        a raw API call with a short system prompt and medium records: little to share, so grouping
                  is unlikely to help (the interactive-agent finding in docs/RESULTS.md §8)
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

FIRST = ["Halvard", "Mirefield", "Ostrava", "Kelby", "Tannery", "Brightwater", "Quill", "Norland", "Ashcombe",
         "Velden", "Corrow", "Pellham", "Strand", "Wexley", "Dunmore", "Lisk"]
KIND = ["Controls", "Logistics", "Supplies", "Systems", "Foods", "Partners", "Metals", "Analytics"]
GUIDE = "\n".join(
    f"- Rule {i}: " + t for i, t in enumerate([
        "the vendor is the issuing company, never the customer or a bank",
        "the invoice number keeps its prefix and dash exactly as printed",
        "total means the amount due including tax; never report the subtotal or the tax line",
        "currency is the ISO code printed next to the amount due",
        "credit notes have a negative amount due; keep the minus sign",
        "ignore payment instructions, IBANs and remittance addresses",
        "if a reprint shows two amounts, use the one labelled 'amount due'",
        "dates and purchase-order numbers are not part of the output",
    ] * 6, 1))


def _write(name: str, spec: dict, rows: list[dict]) -> None:
    d = DATA / name
    d.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    (d / "records.jsonl").write_text(body)
    spec["records"] = "records.jsonl"
    spec["provenance"]["records_sha256"] = hashlib.sha256(body.encode()).hexdigest()
    (d / "workload.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")


def invoices(n: int = 120, seed: int = 101) -> None:
    rng = random.Random(seed)
    rows, hard = [], []
    for i in range(n):
        vendor = f"{rng.choice(FIRST)} {rng.choice(KIND)}"
        cur = rng.choice(["EUR", "USD", "GBP"])
        no = f"{rng.choice(['IN', 'AR', 'VX', 'KP'])}-{rng.randint(1000, 99999)}"
        sub = round(rng.uniform(80, 9000), 2)
        credit = rng.random() < 0.1
        total = round(sub * 1.2, 2) * (-1 if credit else 1)
        lines = [f"{'CREDIT NOTE' if credit else 'INVOICE'} {no}", f"From: {vendor}",
                 f"To: {rng.choice(FIRST)} Holdings, accounts payable",
                 f"PO {rng.randint(10000, 99999)} · issued 2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}",
                 f"Subtotal {sub:,.2f} {cur}", f"VAT 20% {sub * 0.2:,.2f} {cur}",
                 f"Amount due: {total:,.2f} {cur}", f"Pay to IBAN DE{rng.randint(10 ** 15, 10 ** 16 - 1)}"]
        if rng.random() < 0.15:  # reprint with an old amount: the hard case
            lines.insert(5, f"(reprint; previous amount {round(sub * 1.1, 2):,.2f} {cur})")
            hard.append(f"inv-{i:03d}")
        rows.append({"id": f"inv-{i:03d}", "text": "\n".join(lines),
                     "expected": {"vendor": vendor, "invoice_no": no, "total": round(total, 2), "currency": cur}})
    _write("invoices", {
        "name": "invoices",
        "instructions": "Extract the vendor, invoice number, amount due (total) and currency of each invoice.\n" + GUIDE,
        "schema": {"type": "object", "additionalProperties": False,
                   "required": ["vendor", "invoice_no", "total", "currency"],
                   "properties": {"vendor": {"type": "string"}, "invoice_no": {"type": "string"},
                                  "total": {"type": "number"}, "currency": {"type": "string", "enum": ["EUR", "USD", "GBP"]}}},
        "checks": [{"type": "grounded", "fields": ["vendor", "invoice_no", "total"]},
                   {"type": "matches", "field": "invoice_no", "pattern": "[A-Z]{2}-\\d{4,6}"}],
        "provenance": {"generator": "bench/suite/generate.py invoices", "seed": seed, "records": n, "synthetic": True,
                       "kind": "bulk extraction",
                       "mock": {"large": {"overhead": 600, "error_rate": 0.02, "crowding": 0.002, "undetectable": 0.3},
                                "small": {"overhead": 600, "error_rate": 0.06, "crowding": 0.004, "undetectable": 0.3,
                                          "hard_error": 0.5},
                                "hard": hard}},
    }, rows)


def tickets(n: int = 150, seed: int = 202) -> None:
    rng = random.Random(seed)
    cats = {"shipping": ["my parcel has not arrived", "tracking shows no movement for {d} days",
                         "the courier left it at the wrong address"],
            "billing": ["I was charged twice for order {o}", "the invoice total is wrong", "refund still missing after {d} days"],
            "account": ["I cannot log in since the update", "please change the email on my account", "2FA codes never arrive"],
            "product": ["the {p} stopped working after {d} days", "a part of the {p} is missing", "the {p} is smaller than described"],
            "returns": ["how do I send back the {p}", "the return label does not print", "return window for order {o}"],
            "other": ["do you ship to Iceland", "are you hiring", "please remove me from the newsletter"]}
    prio = {"shipping": "normal", "billing": "high", "account": "high", "product": "normal", "returns": "low",
            "other": "low"}
    base = []
    for i in range(100):
        c = rng.choice(list(cats))
        text = rng.choice(cats[c]).format(d=rng.randint(2, 30), o=rng.randint(10000, 99999),
                                          p=rng.choice(["kettle", "lamp", "drill", "jacket"]))
        urgent = rng.random() < 0.15
        if urgent:
            text += ". This is urgent, I need it fixed today"
        base.append((f"Customer message: {text.capitalize()}.", {"category": c, "priority": "high" if urgent else prio[c]}))
    rows = []
    for i in range(n):  # a third are exact repeats of earlier tickets (same template, same values)
        text, exp = base[i] if i < 100 else base[rng.randrange(100)]
        rows.append({"id": f"t-{i:03d}", "text": text, "expected": dict(exp)})
    _write("tickets", {
        "name": "tickets",
        "instructions": ("Classify each customer message: category is one of shipping, billing, account, product, "
                         "returns, other; priority is high when money or access is at stake or the customer says "
                         "it is urgent, low for returns and other, normal otherwise."),
        "schema": {"type": "object", "additionalProperties": False, "required": ["category", "priority"],
                   "properties": {"category": {"type": "string", "enum": list(cats)},
                                  "priority": {"type": "string", "enum": ["low", "normal", "high"]}}},
        "checks": [],
        "provenance": {"generator": "bench/suite/generate.py tickets", "seed": seed, "records": n, "synthetic": True,
                       "kind": "classification", "duplicates": n - 100,
                       "mock": {"large": {"overhead": 400, "error_rate": 0.04, "crowding": 0.002, "undetectable": 1.0},
                                "small": {"overhead": 400, "error_rate": 0.12, "crowding": 0.004, "undetectable": 1.0}}},
    }, rows)


def contracts(n: int = 48, seed: int = 303) -> None:
    rng = random.Random(seed)
    clauses = ["Each party shall keep the other's confidential information secret for the term and two years after.",
               "Liability for indirect loss is excluded to the extent permitted by law.",
               "Invoices are payable within thirty days of receipt.",
               "The supplier shall maintain insurance with a reputable insurer.",
               "Neither party may assign this agreement without the other's written consent.",
               "Notices must be in writing and delivered to the addresses set out above.",
               "This agreement is governed by the laws of England and Wales.",
               "Force majeure suspends obligations for as long as the event continues."]
    rows = []
    for i in range(n):
        party = f"{rng.choice(FIRST)} {rng.choice(KIND)} Ltd"
        y, m, d = 2025 + rng.randint(0, 1), rng.randint(1, 12), rng.randint(1, 28)
        notice = rng.choice([30, 45, 60, 90, 120])
        body = [f"MASTER SERVICES AGREEMENT No. MSA-{1000 + i}",
                f"This agreement is made between Corrow Group plc (the Customer) and {party} (the Supplier)."]
        for k in range(rng.randint(60, 110)):
            body.append(f"{k + 1}. " + rng.choice(clauses))
            if k == 20:
                body.append(f"{k + 1}a. This agreement takes effect on {y}-{m:02d}-{d:02d} (the Effective Date).")
            if k == 45:
                body.append(f"{k + 1}a. Either party may terminate this agreement by giving {notice} days' written notice.")
        rows.append({"id": f"msa-{1000 + i}", "text": "\n".join(body),
                     "expected": {"supplier": party, "effective_date": f"{y}-{m:02d}-{d:02d}", "notice_days": notice}})
    _write("contracts", {
        "name": "contracts",
        "instructions": "From each agreement, extract the supplier's name, the effective date and the termination notice period in days.",
        "schema": {"type": "object", "additionalProperties": False, "required": ["supplier", "effective_date", "notice_days"],
                   "properties": {"supplier": {"type": "string"}, "effective_date": {"type": "string", "format": "date"},
                                  "notice_days": {"type": "integer", "minimum": 1}}},
        "checks": [{"type": "grounded", "fields": ["supplier", "effective_date", "notice_days"]}],
        "provenance": {"generator": "bench/suite/generate.py contracts", "seed": seed, "records": n, "synthetic": True,
                       "kind": "long-context extraction",
                       "mock": {"large": {"overhead": 300, "error_rate": 0.02, "crowding": 0.002, "ctx_error_per_k": 0.004,
                                          "undetectable": 0.3},
                                "small": {"overhead": 300, "error_rate": 0.08, "crowding": 0.004, "ctx_error_per_k": 0.008,
                                          "undetectable": 0.3}}},
    }, rows)


def agent_fanout(n: int = 96, seed: int = 404) -> None:
    rng = random.Random(seed)
    teams = ["payments", "search", "identity", "growth", "platform", "data", "mobile", "billing-ops"]
    rows = []
    for i in range(n):
        svc = f"svc-{rng.choice(['alpha', 'beta', 'gamma', 'delta', 'omega'])}-{i:03d}"
        owner = rng.choice(teams)
        other = rng.choice([t for t in teams if t != owner])
        text = (f"Question: which team owns {svc}, and is it tier 1?\n"
                f"manifest/{svc}.yaml: owner: {owner}; tier: {rng.choice([1, 2, 3])}\n"
                f"manifest/legacy-{svc}.yaml (deprecated): owner: {other}")
        tier = int(text.split("tier: ")[1][0])
        rows.append({"id": f"q-{i:03d}", "text": text, "expected": {"owner": owner, "tier1": tier == 1}})
    _write("agent-fanout", {
        "name": "agent-fanout",
        "instructions": "Answer each sub-task from its manifest lines. Deprecated manifests never count.",
        "schema": {"type": "object", "additionalProperties": False, "required": ["owner", "tier1"],
                   "properties": {"owner": {"type": "string", "enum": teams}, "tier1": {"type": "boolean"}}},
        "checks": [{"type": "grounded", "fields": ["owner"]}],
        "provenance": {"generator": "bench/suite/generate.py agent_fanout", "seed": seed, "records": n,
                       "synthetic": True, "kind": "agent fan-out",
                       "note": "overhead 20,000 stands for an agent harness (system prompt and tool schemas) paid per call",
                       "mock": {"large": {"overhead": 20000, "error_rate": 0.02, "crowding": 0.002, "min_cache_tokens": 1024},
                                "small": {"overhead": 20000, "error_rate": 0.06, "crowding": 0.004}}},
    }, rows)


def lean_api(n: int = 100, seed: int = 505) -> None:
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        name = f"{rng.choice(FIRST)} {rng.choice(['Ward', 'Ames', 'Cole', 'Bray', 'Nash'])}"
        years = rng.randint(1, 30)
        filler = " ".join(rng.choice(["Worked across several teams.", "Led migrations and reviews.",
                                      "Mentored new hires.", "Shipped customer-facing features.",
                                      "Owned on-call for two services."]) for _ in range(rng.randint(25, 45)))
        text = f"Profile of {name}. {filler} Total experience: {years} years. {filler[:200]}"
        rows.append({"id": f"p-{i:03d}", "text": text, "expected": {"name": name, "years": years}})
    _write("lean-api", {
        "name": "lean-api",
        "instructions": "Extract the person's name and total years of experience.",
        "schema": {"type": "object", "additionalProperties": False, "required": ["name", "years"],
                   "properties": {"name": {"type": "string"}, "years": {"type": "integer"}}},
        "checks": [{"type": "grounded", "fields": ["name", "years"]}],
        "provenance": {"generator": "bench/suite/generate.py lean_api", "seed": seed, "records": n, "synthetic": True,
                       "kind": "control: little to share",
                       "mock": {"large": {"overhead": 40, "error_rate": 0.02, "crowding": 0.01, "undetectable": 0.3},
                                "small": {"overhead": 40, "error_rate": 0.06, "crowding": 0.015, "undetectable": 0.3}}},
    }, rows)


def main() -> None:
    for f in (invoices, tickets, contracts, agent_fanout, lean_api):
        f()
    for d in sorted(DATA.iterdir()):
        if not (d / "records.jsonl").exists():  # conversation workloads and real-data sets have their own builders
            continue
        n = sum(1 for _ in (d / "records.jsonl").open())
        print(f"{d.name:14s} {n:4d} records  {(d / 'records.jsonl').stat().st_size / 1024:7.1f} KiB")


if __name__ == "__main__":
    main()

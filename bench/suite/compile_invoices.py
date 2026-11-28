"""Have a real model compile the invoices workload into code, then judge that code on the suite's held-out invoices.

    python bench/suite/compile_invoices.py --backend claude-lean:claude-sonnet-5-5 --yes

Training data: 150 fresh invoices from the same generator with a different seed (909), so nothing the model
sees is in the suite. carpool compile's own gate judges on a held-out third of those. Then the promoted
function runs on the suite's held-out invoices (the records `carpool replay` compares plans on) and is scored
against their known answers. Cost: 1-3 model calls (the CLI reports it). Writes results/suite-live/compile-invoices/.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from carpool.backends import make_backend  # noqa: E402
from carpool.compile import Gate, compile_log, render, run_code  # noqa: E402
from carpool.extract import same_value  # noqa: E402
from carpool.replay import split  # noqa: E402
from carpool.workload import load_workload  # noqa: E402

CONTEXT = ("The argument is the text of one invoice or credit note. Return a dict with keys vendor (str), invoice_no "
           "(str), total (float: the amount due including tax, negative for credit notes; never the subtotal or an "
           "old reprinted amount) and currency ('EUR', 'USD' or 'GBP'). Return None when unsure.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "results" / "suite-live" / "compile-invoices"))
    a = ap.parse_args(argv)
    if not a.yes:
        print("makes 1-3 real model calls (about $0.05-0.60). Re-run with --yes.")
        return 2
    spec = importlib.util.spec_from_file_location("gen", ROOT / "bench" / "suite" / "generate.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    with tempfile.TemporaryDirectory() as td:
        gen.DATA = Path(td)
        gen.invoices(150, seed=909)
        train = [json.loads(l) for l in (Path(td) / "invoices" / "records.jsonl").read_text().splitlines()]
    pairs = [(r["text"], r["expected"]) for r in train]
    res = compile_log(pairs, make_backend(a.backend), "extract the vendor, invoice number, amount due and currency "
                      "from an invoice", context=CONTEXT, val_frac=0.34, gate=Gate(0.95, 0.85, 0.10))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rep = {"backend": a.backend, "train_seed": 909, "train_records": len(pairs), "compile": res.report()}
    if res.promoted:
        (out / "solve.py").write_text(render(res))
    (out / "candidate.py").write_text(res.code)
    w = load_workload(str(ROOT / "bench" / "suite" / "data" / "invoices" / "workload.json"))
    _, held = split(w.records, 0.7, 0)
    outs = run_code(res.code, "solve", [r.text for r in held])
    answered = [(r, o) for r, o in zip(held, outs) if isinstance(o, dict)]
    correct = sum(1 for r, o in answered if all(same_value(o.get(k), v) for k, v in r.expected.items()))
    rep["suite_held_out"] = {"records": len(held), "answered": len(answered), "coverage": round(len(answered) / len(held), 4),
                             "correct_of_answered": correct,
                             "precision": round(correct / len(answered), 4) if answered else None,
                             "wrong_ids": [r.id for r, o in answered
                                           if not all(same_value(o.get(k), v) for k, v in r.expected.items())]}
    (out / "report.json").write_text(json.dumps(rep, indent=2) + "\n")
    print(json.dumps({k: rep[k] for k in ("suite_held_out",)}, indent=2))
    print(f"compile: promoted={res.promoted} ({res.reason}); cost ${res.cost_usd:.4f} in {res.calls} calls")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""carpool suggest-checks: a model drafts per-record checks; carpool keeps only the ones that hold up.

    carpool suggest-checks workload.json --backend claude-lean:claude-sonnet-5-5 --out checks.json

The model sees the schema, the instructions and a sample of records with their known answers, and proposes
checks in carpool's check format (grounded, one_of, matches, in_range, required). Each proposal is then
tested offline, with no further model calls:

* false rejections: run on every record with a known answer. A check that rejects any correct answer is
  dropped: it would send good results to retry or mark them unresolved.
* catch rate: run on corrupted copies of the known answers (a value that is not in the record, a value of
  the right type taken from another record, a wrong type). The share it rejects is how much it can catch.

Without known answers there is nothing to test against, and suggest-checks says so instead of guessing.
"""
from __future__ import annotations

import json
import random
import re
from typing import Callable, Optional

from .extract import check_from_spec
from .schema import Schema
from .workload import Workload

ALLOWED = """Allowed check types (JSON):
{"type": "grounded", "fields": [...]}          string or number fields whose value must appear in the record text
{"type": "one_of", "field": f, "values": [...]} closed sets of allowed values
{"type": "matches", "field": f, "pattern": re}  a full-match regular expression for the field
{"type": "in_range", "field": f, "min": a, "max": b}  numeric bounds
{"type": "required", "fields": [...]}          fields that must not be null or empty"""


def prompt(w: Workload, sample: list) -> str:
    ex = "\n\n".join(f"RECORD:\n{r.text[:1500]}\nCORRECT ANSWER: {json.dumps(r.expected, ensure_ascii=False)}"
                     for r in sample)
    return f"""You design validation checks for an extraction job. A check runs on one record's text and the
model's answer, and rejects answers that must be wrong. A check must NEVER reject a correct answer.
Instructions given to the model: {w.instructions}
Output schema: {Schema(w.schema).text()}
{ALLOWED}
Examples of records with their correct answers:

{ex}

Propose the checks that would catch wrong answers on records like these without rejecting correct ones.
Prefer general patterns over values copied from the examples. Return ONLY a JSON array of checks."""


def _corrupt(rng: random.Random, exp: dict, others: list[dict]) -> list[dict]:
    out = []
    for f, v in exp.items():
        if v is None or isinstance(v, bool):
            continue
        c = dict(exp)
        c[f] = v * 10 + 7 if isinstance(v, (int, float)) else f"{v} Holdings"  # not in the record
        out.append(c)
        pool = [o.get(f) for o in others if o.get(f) not in (None, v)]
        if pool:
            c2 = dict(exp)
            c2[f] = rng.choice(pool)  # right type, from another record
            out.append(c2)
        c3 = dict(exp)
        c3[f] = None if not isinstance(v, str) else ""  # empty
        out.append(c3)
    return out


def evaluate(spec: dict, w: Workload, seed: int = 0) -> dict:
    try:
        check = check_from_spec(spec)
    except (KeyError, ValueError, TypeError, re.error) as e:
        return {"check": spec, "valid": False, "error": f"{type(e).__name__}: {e}"}
    rng = random.Random(seed)
    recs = [r for r in w.records if r.expected is not None]
    false_rej, caught, corrupted = [], 0, 0
    exps = [r.expected for r in recs]
    for r in recs:
        try:
            why = check(r, r.expected)
        except Exception as e:  # noqa: BLE001
            why = f"raised {type(e).__name__}"
        if why:
            false_rej.append(r.id)
        for bad in _corrupt(rng, r.expected, exps):
            corrupted += 1
            try:
                caught += bool(check(r, bad))
            except Exception:  # noqa: BLE001
                caught += 1
    return {"check": spec, "valid": True, "records": len(recs), "false_rejections": len(false_rej),
            "false_rejection_ids": false_rej[:10], "corrupted_answers": corrupted, "caught": caught,
            "catch_rate": round(caught / corrupted, 4) if corrupted else None, "keep": not false_rej and caught > 0}


def suggest(w: Workload, backend: Callable, sample_size: int = 12, seed: int = 0) -> dict:
    labelled = [r for r in w.records if r.expected is not None]
    if not labelled:
        return {"error": "no records with known answers: checks cannot be tested, so none are suggested"}
    rng = random.Random(seed)
    sample = rng.sample(labelled, min(sample_size, len(labelled)))
    c = backend(prompt(w, sample))
    text = re.sub(r"```(?:json)?", "", c.text)
    a, b = text.find("["), text.rfind("]")
    try:
        proposals = json.loads(text[a: b + 1]) if a != -1 and b > a else []
    except json.JSONDecodeError:
        proposals = []
    results = [evaluate(p, w, seed) for p in proposals if isinstance(p, dict)]
    kept = [r["check"] for r in results if r.get("keep")]
    return {"proposed": len(results), "kept": kept, "evaluations": results, "sample_size": len(sample),
            "tested_on": len(labelled), "cost_usd": c.cost_usd, "model": c.model,
            "note": "tested offline on records with known answers; a kept check rejected no correct answer"}


def apply(w_path: str, kept: list, out: Optional[str] = None) -> str:
    """Write the workload with the kept checks added (existing checks are left as they are)."""
    from pathlib import Path

    d = json.loads(Path(w_path).read_text())
    have = {json.dumps(c, sort_keys=True) for c in d.get("checks", [])}
    d["checks"] = d.get("checks", []) + [c for c in kept if json.dumps(c, sort_keys=True) not in have]
    target = out or w_path
    Path(target).write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    return target

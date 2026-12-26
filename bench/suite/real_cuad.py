"""Build a real-data workload: CUAD contract excerpts with lawyer-labelled clause spans (CC BY 4.0).

    python bench/suite/real_cuad.py [path/to/CUAD_v1.json]   # writes bench/suite/data/cuad/

Each record is a ~3,000-character excerpt of a real commercial contract (public SEC EDGAR exhibits). The model
extracts four clauses as verbatim spans: document name, agreement date, effective date and governing law. The
expected value is the Atticus Project annotators' first answer span for that clause, when it lies wholly inside
the excerpt; null when the annotators marked no answer for the contract, or when its answer lies outside the
excerpt. Excerpts where an annotated span is cut by the window edge, or where one clause has several different
annotated spans inside the window, are skipped, so the gold answer is unambiguous. Half the excerpts start at the
top of the contract (front matter); half are centred near the governing-law clause.

The `grounded` check rejects any span that is not verbatim text of the excerpt, which is where validation and
retries get a real test: models paraphrase, trim or splice legal text. Scoring is exact match (case and spacing
ignored), which is strict on span boundaries; that strictness is part of the test, not a defect to hide.

Source: https://huggingface.co/datasets/theatticusproject/cuad (CUAD_v1/CUAD_v1.json), CC BY 4.0.
Attribution: Hendrycks, Burns, Chen, Ball (2021), "CUAD: An Expert-Annotated NLP Dataset for Legal Contract
Review", NeurIPS Datasets and Benchmarks. Contracts are from SEC EDGAR.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data" / "cuad"
URL = "https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/CUAD_v1/CUAD_v1.json"
FIELDS = {"document_name": "Document Name", "agreement_date": "Agreement Date",
          "effective_date": "Effective Date", "governing_law": "Governing Law"}
WINDOW = 3000

INSTRUCTIONS = (
    "You are given an excerpt of a commercial contract. Extract four items as verbatim spans copied exactly "
    "from the excerpt, character for character: document_name (the title of the agreement, as it appears), "
    "agreement_date (the date the agreement is made or signed, as written), effective_date (the date the "
    "agreement takes effect, as written, only if the excerpt states it), governing_law (the sentence or clause "
    "naming the governing law or jurisdiction). Use null for any item that is not stated in this excerpt. "
    "Never paraphrase, correct, shorten or join text from different places.")


def load(path: str | None) -> tuple[list, str]:
    if path:
        raw = Path(path).read_bytes()
    else:
        raw = urllib.request.urlopen(URL, timeout=300).read()
    return json.loads(raw)["data"], hashlib.sha256(raw).hexdigest()


def spans(par: dict) -> dict[str, list[tuple[int, int, str]]]:
    out = {k: [] for k in FIELDS}
    names = {v: k for k, v in FIELDS.items()}
    for qa in par["qas"]:
        key = names.get(qa["id"].split("__", 1)[1])
        if key:
            out[key] = [(a["answer_start"], a["answer_start"] + len(a["text"]), a["text"]) for a in qa["answers"]]
    return out


def make_record(ctx: str, sp: dict, start: int) -> dict | None:
    """The excerpt ctx[start:start+WINDOW] with its gold answers, or None when the gold is ambiguous."""
    end = min(len(ctx), start + WINDOW)
    expected = {}
    for k, lst in sp.items():
        inside = [s for s in lst if s[0] >= start and s[1] <= end]
        cut = [s for s in lst if s[0] < end and s[1] > start and s not in inside]
        if cut or len({s[2] for s in inside}) > 1:
            return None
        expected[k] = inside[0][2] if inside else None
    return {"text": ctx[start:end], "expected": expected}


def build(data: list, n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    contracts = list(data)
    rng.shuffle(contracts)
    recs, used = [], set()
    for want_front in (True, False):
        for c in contracts:
            if len([r for r in recs if r["meta"]["front"] == want_front]) >= n // 2:
                break
            if c["title"] in used:
                continue
            par = c["paragraphs"][0]
            ctx, sp = par["context"], spans(par)
            if want_front:
                start = 0
            else:
                gl = sp["governing_law"]
                if not gl:
                    continue
                start = max(0, gl[0][0] - rng.randint(300, 2200))
            r = make_record(ctx, sp, start)
            if r is None or sum(v is not None for v in r["expected"].values()) == 0:
                continue
            used.add(c["title"])
            r["meta"] = {"contract": c["title"], "offset": start, "front": want_front}
            recs.append(r)
    rng.shuffle(recs)
    for i, r in enumerate(recs):
        r["id"] = f"cuad-{i:03d}"
    return [{"id": r["id"], "text": r["text"], "expected": r["expected"], "meta": r["meta"]} for r in recs]


def main(path: str | None = None, n: int = 150, seed: int = 5) -> None:
    data, sha = load(path)
    recs = build(data, n, seed)
    OUT.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n"
    (OUT / "records.jsonl").write_text(body)
    nonnull = {k: sum(r["expected"][k] is not None for r in recs) for k in FIELDS}
    schema = {"type": "object", "additionalProperties": False, "required": list(FIELDS),
              "properties": {k: {"type": ["string", "null"]} for k in FIELDS}}
    spec = {
        "name": "cuad",
        "instructions": INSTRUCTIONS,
        "schema": schema,
        "checks": [{"type": "grounded", "fields": list(FIELDS)}],
        "records": "records.jsonl",
        "provenance": {"generator": "bench/suite/real_cuad.py", "seed": seed, "records": len(recs),
                       "synthetic": False, "kind": "long-ish extraction with verbatim spans (real data)",
                       "source": "theatticusproject/cuad CUAD_v1/CUAD_v1.json on huggingface.co",
                       "source_sha256": sha, "license": "CC BY 4.0",
                       "citation": "Hendrycks, Burns, Chen, Ball 2021 (CUAD, NeurIPS D&B)",
                       "window_chars": WINDOW, "non_null_expected": nonnull,
                       "records_sha256": hashlib.sha256(body.encode()).hexdigest(),
                       "mock": {"large": {"overhead": 500, "error_rate": 0.1, "undetectable": 0.5},
                                "small": {"overhead": 500, "error_rate": 0.25, "undetectable": 0.5}}},
    }
    (OUT / "workload.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    (OUT / "LICENSE.md").write_text(
        "Excerpts and labels derived from CUAD v1 (https://huggingface.co/datasets/theatticusproject/cuad),\n"
        "licensed CC BY 4.0. Hendrycks, Burns, Chen, Ball (2021), CUAD: An Expert-Annotated NLP Dataset for\n"
        "Legal Contract Review. Contracts are public SEC EDGAR exhibits. Excerpts are verbatim windows of the\n"
        "contract text; the expected values are the annotators' spans. Selection: seed %d.\n" % seed)
    print(f"wrote {len(recs)} records to {OUT}; non-null expected: {nonnull}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)

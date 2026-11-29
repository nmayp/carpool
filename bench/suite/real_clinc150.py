"""Build a real-data workload: CLINC150 intent classification with out-of-scope queries (CC BY 3.0).

    python bench/suite/real_clinc150.py            # writes bench/suite/data/clinc150/

150 in-domain intents across 10 domains plus an `oos` label for queries the assistant should not handle
(small talk, off-topic). 200 utterances are drawn with a fixed seed from the public test split of the `plus`
config (5,500 rows) through the Hugging Face datasets server: 160 in-scope and 40 out-of-scope (20%). The
answer must be one of the 151 labels (`one_of` check). Attribution: Larson et al. 2019, "An Evaluation Dataset
for Intent Classification and Out-of-Scope Prediction", EMNLP, https://huggingface.co/datasets/clinc/clinc_oos,
CC BY 3.0.
"""
from __future__ import annotations

import hashlib
import json
import random
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data" / "clinc150"
DS = "clinc/clinc_oos"


def hf(offset: int, length: int = 100) -> dict:
    u = ("https://datasets-server.huggingface.co/rows?dataset=%s&config=plus&split=test&offset=%d&length=%d"
         % (urllib.parse.quote(DS, safe=""), offset, length))
    err = None
    for i in range(5):
        try:
            return json.load(urllib.request.urlopen(u, timeout=60))
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 * (i + 1))
    raise err


def select(rows: list[dict], labels: list[str], n: int, oos_share: float, seed: int) -> list[dict]:
    """n rows, oos_share of them out-of-scope, in a seeded shuffle."""
    rng = random.Random(seed)
    oos_id = labels.index("oos")
    oos = [r for r in rows if r["intent"] == oos_id]
    ins = [r for r in rows if r["intent"] != oos_id]
    k = round(n * oos_share)
    pick = rng.sample(oos, k) + rng.sample(ins, n - k)
    rng.shuffle(pick)
    return pick


def build(rows: list[dict], labels: list[str], n: int = 200, oos_share: float = 0.2, seed: int = 150) -> list[dict]:
    return [{"id": f"clinc-{i:03d}", "text": r["text"].strip(), "expected": {"intent": labels[r["intent"]]}}
            for i, r in enumerate(select(rows, labels, n, oos_share, seed))]


def main(n: int = 200, seed: int = 150) -> None:
    first = hf(0, 1)
    labels = [f for f in first["features"] if f["name"] == "intent"][0]["type"]["names"]
    total = first["num_rows_total"]
    rows = []
    for off in range(0, total, 100):
        rows += [r["row"] for r in hf(off)["rows"]]
    recs = build(rows, labels, n, 0.2, seed)
    OUT.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n"
    (OUT / "records.jsonl").write_text(body)
    spec = {
        "name": "clinc150",
        "instructions": "Classify each user request to a voice assistant into exactly one intent from the list in "
                        "the schema. Use `oos` (out of scope) only when the request fits none of the other "
                        "intents. Choose the most specific intent that fits.",
        "schema": {"type": "object", "additionalProperties": False, "required": ["intent"],
                   "properties": {"intent": {"type": "string", "enum": labels}}},
        "checks": [{"type": "one_of", "field": "intent", "values": labels}],
        "records": "records.jsonl",
        "provenance": {"generator": "bench/suite/real_clinc150.py", "seed": seed, "records": len(recs),
                       "synthetic": False, "kind": "classification with out-of-scope (real data)",
                       "source": "clinc/clinc_oos config plus, test split, via datasets-server.huggingface.co",
                       "license": "CC BY 3.0", "citation": "Larson et al. 2019 (EMNLP)",
                       "oos_share": sum(r["expected"]["intent"] == "oos" for r in recs) / len(recs),
                       "records_sha256": hashlib.sha256(body.encode()).hexdigest(),
                       "mock": {"large": {"overhead": 900, "error_rate": 0.08, "undetectable": 1.0},
                                "small": {"overhead": 900, "error_rate": 0.2, "undetectable": 1.0}}},
    }
    (OUT / "workload.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    (OUT / "LICENSE.md").write_text("Records drawn from CLINC150 / clinc_oos (https://huggingface.co/datasets/clinc/clinc_oos),\n"
                                    "licensed CC BY 3.0. Larson, Mahendran, Peper, Clarke, Lee, Hill, Kummerfeld, Leach,\n"
                                    "Laurenzano, Tang, Mars (2019), An Evaluation Dataset for Intent Classification and\n"
                                    "Out-of-Scope Prediction. Selection: plus config, test split, seed %d.\n" % seed)
    print(f"wrote {len(recs)} records, {len(labels)} labels to {OUT}")


if __name__ == "__main__":
    main()

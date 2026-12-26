"""Build a real-data workload: Banking77 customer messages (PolyAI, CC BY 4.0), 77 intents.

    python bench/suite/real_banking77.py            # writes bench/suite/data/banking77/

Real, short, noisy customer messages with 77 fine-grained labels, several of them near-duplicates
("card_not_working" vs "card_swallowed"): much harder than the synthetic suite, so validation, routing and
grouping get a real test. 150 messages are drawn with a fixed seed from the public test split through the
Hugging Face datasets server. Attribution: Casanueva et al. 2020, "Efficient Intent Detection with Dual
Sentence Encoders", https://huggingface.co/datasets/PolyAI/banking77, CC BY 4.0.
"""
from __future__ import annotations

import hashlib
import json
import random
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data" / "banking77"
DS = "PolyAI/banking77"


def hf(split: str, offset: int, length: int = 100) -> dict:
    u = ("https://datasets-server.huggingface.co/rows?dataset=%s&config=default&split=%s&offset=%d&length=%d"
         % (urllib.parse.quote(DS, safe=""), split, offset, length))
    err = None
    for i in range(5):
        try:
            return json.load(urllib.request.urlopen(u, timeout=60))
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 * (i + 1))
    raise err


def main(n: int = 150, seed: int = 77) -> None:
    first = hf("test", 0, 1)
    labels = [f for f in first["features"] if f["name"] == "label"][0]["type"]["names"]
    rng = random.Random(seed)
    rows = []
    for off in sorted(rng.sample(range(0, 3080 - 100, 100), 4)):
        rows += [r["row"] for r in hf("test", off)["rows"]]
    rng.shuffle(rows)
    rows = rows[:n]
    recs = [{"id": f"b77-{i:03d}", "text": r["text"].strip(), "expected": {"intent": labels[r["label"]]}}
            for i, r in enumerate(rows)]
    OUT.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n"
    (OUT / "records.jsonl").write_text(body)
    spec = {
        "name": "banking77",
        "instructions": "Classify each customer message from a banking app into exactly one intent from the list "
                        "in the schema. Choose the most specific intent that fits.",
        "schema": {"type": "object", "additionalProperties": False, "required": ["intent"],
                   "properties": {"intent": {"type": "string", "enum": labels}}},
        "checks": [{"type": "one_of", "field": "intent", "values": labels}],
        "records": "records.jsonl",
        "provenance": {"generator": "bench/suite/real_banking77.py", "seed": seed, "records": len(recs),
                       "synthetic": False, "kind": "classification (real data)",
                       "source": "PolyAI/banking77 test split via datasets-server.huggingface.co",
                       "license": "CC BY 4.0", "citation": "Casanueva et al. 2020",
                       "records_sha256": hashlib.sha256(body.encode()).hexdigest(),
                       "mock": {"large": {"overhead": 600, "error_rate": 0.12, "undetectable": 1.0},
                                "small": {"overhead": 600, "error_rate": 0.25, "undetectable": 1.0}}},
    }
    (OUT / "workload.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    (OUT / "LICENSE.md").write_text("Records drawn from PolyAI/banking77 (https://huggingface.co/datasets/PolyAI/banking77),\n"
                                    "licensed CC BY 4.0. Casanueva, Temcinas, Gerz, Henderson, Vulic (2020), Efficient\n"
                                    "Intent Detection with Dual Sentence Encoders. Selection: test split, seed 77.\n")
    print(f"wrote {len(recs)} records, {len(labels)} labels to {OUT}")


if __name__ == "__main__":
    main()

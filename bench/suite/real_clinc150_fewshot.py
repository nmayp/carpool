"""Build a real-data workload with a long shared prefix: CLINC150 with a few-shot block (CC BY 3.0).

    python bench/suite/real_clinc150_fewshot.py     # reads bench/suite/data/clinc150/, writes .../clinc150-fewshot/

The public datasets carry tiny prompts, so provider prompt caching and batching have little to act on. This
variant keeps the same 200 utterances and gold labels as `clinc150` and puts `n` labelled examples into the
instructions (the shared prefix, with the 151-label schema). The examples are taken only from the TUNING split
(`sha256(seed:id)` >= holdout, the split `carpool replay` uses) and are removed from the records, so no example
can be a held-out record and the 138 held-out records are exactly those of `clinc150`. Attribution: Larson et al.
2019, https://huggingface.co/datasets/clinc/clinc_oos, CC BY 3.0.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from carpool.replay import split
from carpool.workload import load_workload

DATA = Path(__file__).resolve().parent / "data"
SRC, OUT = DATA / "clinc150", DATA / "clinc150-fewshot"


def pick_examples(tuning: list, n: int, n_oos: int, seed: int) -> list:
    """n tuning records with distinct labels, n_oos of them out-of-scope, in a seeded order."""
    rng = random.Random(seed)
    pool = sorted(tuning, key=lambda r: r.id)
    rng.shuffle(pool)
    oos = [r for r in pool if r.expected["intent"] == "oos"][:n_oos]
    out, seen = list(oos), {"oos"}
    for r in pool:
        lab = r.expected["intent"]
        if len(out) >= n:
            break
        if lab not in seen:
            seen.add(lab)
            out.append(r)
    rng.shuffle(out)
    return out


def block(examples: list) -> str:
    return "\n".join(f'- "{r.text}" -> {r.expected["intent"]}' for r in examples)


def build(src: Path = SRC, out: Path = OUT, n: int = 30, n_oos: int = 3, seed: int = 7,
          holdout: float = 0.7, split_seed: int = 0) -> dict:
    w = load_workload(str(src / "workload.json"))
    tune, held = split(w.records, holdout, split_seed)
    ex = pick_examples(tune, n, n_oos, seed)
    ex_ids = {r.id for r in ex}
    assert not ex_ids & {r.id for r in held}
    keep = [r for r in w.records if r.id not in ex_ids]
    spec = json.loads((src / "workload.json").read_text())
    spec["name"] = "clinc150-fewshot"
    spec["instructions"] = (spec["instructions"] + "\n\nLabelled examples (utterance -> intent):\n" + block(ex))
    body = "\n".join(json.dumps({"id": r.id, "text": r.text, "expected": r.expected}, ensure_ascii=False)
                     for r in keep) + "\n"
    out.mkdir(parents=True, exist_ok=True)
    (out / "records.jsonl").write_text(body)
    prov = dict(spec["provenance"])
    prov.update({"generator": "bench/suite/real_clinc150_fewshot.py", "derived_from": "bench/suite/data/clinc150",
                 "few_shot": {"n": len(ex), "oos": sum(r.expected["intent"] == "oos" for r in ex), "seed": seed,
                              "taken_from": f"tuning split (sha256({split_seed}:id) >= {holdout})",
                              "example_ids": sorted(ex_ids)},
                 "records": len(keep), "records_sha256": hashlib.sha256(body.encode()).hexdigest()})
    spec["provenance"] = prov
    (out / "workload.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    (out / "LICENSE.md").write_text(
        "Records and few-shot examples drawn from CLINC150 / clinc_oos "
        "(https://huggingface.co/datasets/clinc/clinc_oos),\nlicensed CC BY 3.0. Larson, Mahendran, Peper, Clarke, "
        "Lee, Hill, Kummerfeld, Leach, Laurenzano, Tang, Mars (2019),\nAn Evaluation Dataset for Intent "
        "Classification and Out-of-Scope Prediction. Same records as bench/suite/data/clinc150; %d of them, all "
        "from the tuning split, are shown as examples in the instructions.\n" % len(ex))
    return {"examples": len(ex), "records": len(keep), "held_out": len(held)}


if __name__ == "__main__":
    print(build())

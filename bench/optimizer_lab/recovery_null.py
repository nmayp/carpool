"""Exact conditional null for recoveries on the fixed jointly missed subset."""
import json
from math import comb
from pathlib import Path

from .paired_leads import keyed, read


def distribution(n, hits, subset):
    denominator = comb(n, subset)
    return {i: comb(hits, i) * comb(n-hits, subset-i) / denominator
            for i in range(max(0, subset-(n-hits)), min(hits, subset)+1)}


def analyze(rows, encoder, generator, arm):
    rows = keyed(rows)
    if rows.keys() != encoder.keys() or rows.keys() != generator.keys():
        raise ValueError("unmatched keys")
    total = observed = 0
    pmf = {0: 1.0}
    for gold in (True, False):
        group = [k for k,r in rows.items() if r["gold"] is gold]
        if any(encoder[k]["gold"] is not gold or generator[k]["gold"] is not gold for k in group):
            raise ValueError("inconsistent gold")
        hit = {k for k in group if rows[k]["predictions"][arm] is gold}
        missed = {k for k in group if encoder[k]["encoder"] is not gold and generator[k]["prediction"] is not gold}
        observed += len(hit & missed)
        total += len(hit)
        updated = {}
        for i, p in distribution(len(group), len(hit), len(missed)).items():
            for j, q in pmf.items():
                updated[i+j] = updated.get(i+j, 0) + p*q
        pmf = updated
    return dict(arm=arm, correct=total, observed=observed, expected=sum(k*p for k,p in pmf.items()),
                tail=sum(p for k,p in pmf.items() if k >= observed))


if __name__ == "__main__":
    root = Path(__file__).with_name("results")
    enc = keyed([r for r in read(root/"relevance-interactions-dev.jsonl") if r["arm"] == "query" and "block" in r])
    gen = keyed(read(root/"source-full-expanded.jsonl"))
    for file, arms in (("word-evidence-dev", ["pooled","late"]),
                       ("structure-evidence-dev", ["slice","slice_late","rotated"])):
        rows = read(root/(file+".jsonl"))
        for arm in arms:
            print(json.dumps(analyze(rows, enc, gen, arm)))

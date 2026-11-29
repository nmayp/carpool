"""Retrieved few-shot examples for the `shots:k` lever: the k labelled tuning-split records nearest to a record.

Similarity is TF-IDF cosine over lowercase word tokens, dependency-free. The examples are input-output pairs from the
tuning split only (never a held-out record). In production they would come from logged answers that someone reviewed.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Optional

_TOK = re.compile(r"[a-z0-9_]+")


def _tokens(text: str) -> list[str]:
    return _TOK.findall(text.lower())


class ShotIndex:
    def __init__(self, records) -> None:
        """`records`: objects with `.text` and `.expected` (a dict); records without an expected answer are skipped."""
        self.items = [r for r in records if r.expected is not None]
        docs = [Counter(_tokens(r.text)) for r in self.items]
        n = len(docs)
        df: Counter = Counter()
        for d in docs:
            df.update(d.keys())
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1.0 for t, c in df.items()}
        self.vecs = [self._vec(d) for d in docs]

    def _vec(self, counts: Counter) -> dict:
        v = {t: (1 + math.log(c)) * self.idf[t] for t, c in counts.items() if t in self.idf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def nearest(self, text: str, k: int) -> list:
        q = self._vec(Counter(_tokens(text)))
        scored = sorted(((sum(w * v.get(t, 0.0) for t, w in q.items()), i) for i, v in enumerate(self.vecs)),
                        key=lambda s: (-s[0], s[1]))
        return [self.items[i] for _, i in scored[:k]]


def with_shots(index: ShotIndex, text: str, k: int, header: Optional[str] = None) -> str:
    """`text` with its k nearest labelled examples put in front, the nearest last (closest to the record)."""
    ex = list(reversed(index.nearest(text, k)))
    if not ex:
        return text
    pairs = "\n\n".join(f"Example input:\n{r.text}\nExample output:\n{json.dumps(r.expected, ensure_ascii=False)}"
                        for r in ex)
    return (f"{header or 'Labelled examples of the same task (similar records, with their correct answers):'}\n\n"
            f"{pairs}\n\nNow the record to answer (answer only this one):\n{text}")

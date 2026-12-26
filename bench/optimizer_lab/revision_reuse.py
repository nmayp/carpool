"""Measure exact request-key reuse after a document revision."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from .document_revision import examples, paragraphs
from .shared_context import rank_passages


def audit(articles):
    # Same article pool and independent cohort construction as the revision pilot.
    dev = [a for a in articles if hashlib.sha256(a["title"].encode()).digest()[0] % 2 == 0
           and len(paragraphs(a)) >= 4]
    counts = defaultdict(Counter)
    for _, layout, before, current, qa in examples(articles, len(dev) // 2, "dev"):
        question = qa["question"]
        original = rank_passages(question, before, adaptive=False)
        updated = rank_passages(question, current, adaptive=False)
        counts[layout].update(tasks=1, whole_document_hit=int(before == current),
                              retrieved_request_hit=int(original == updated))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("squad", type=Path)
    print(json.dumps(audit(json.loads(parser.parse_args().squad.read_text())["data"]), sort_keys=True))

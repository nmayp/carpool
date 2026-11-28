"""Build a real-data workload: BFCL v3 "simple" function calls (Apache 2.0).

    python bench/suite/real_bfcl.py [simple.json simple_answers.json]   # writes bench/suite/data/bfcl-simple/

Berkeley Function-Calling Leaderboard, category `simple`: one function spec and one user request; the model
returns the call as {name, arguments}. Gold is the leaderboard's `possible_answer` file. That file lists several
acceptable values per parameter and lets optional parameters be left out (an empty string among the values);
carpool scores by exact match against one answer, so the conversion keeps only records where the gold is
unambiguous and says so:

- every parameter has exactly one acceptable non-empty value, and it is a scalar (nested objects are skipped:
  the leaderboard gives their leaves as lists of alternatives too);
- parameters the gold marks optional ("" among the values) are omitted from the gold arguments, the instruction
  tells the model to omit optional parameters the request does not state, and a record is skipped if the request
  already contains the literal text of an optional parameter's accepted value (then either answer would be fair).

So a call is correct when the name matches and the arguments equal the gold arguments (strings ignore case and
spacing, numbers compare by value). This is stricter than the leaderboard on string normalisation and on
alternative values, and the same for every plan. The `tool_call` check validates each call against the spec in
the record (known function, required parameters present, no unknown parameters, JSON types), which is where
validation and retries can fire for agent-style traffic.

Source: https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard
(BFCL_v3_simple.json and possible_answer/BFCL_v3_simple.json), Apache 2.0. Attribution: Patil, Mao, Yan, Ji,
Suresh, Stoica, Gonzalez, "The Berkeley Function Calling Leaderboard (BFCL): From Tool Use to Agentic
Evaluation of Large Language Models", ICML 2025; https://github.com/ShishirPatil/gorilla.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data" / "bfcl-simple"
BASE = "https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard/resolve/main/"

INSTRUCTIONS = (
    "Each record gives the specification of one function and a user request. Produce the function call that "
    "fulfils the request: `name` is the function's name exactly as specified, `arguments` is an object keyed by "
    "the specification's parameter names, with values of the declared types. Always include required "
    "parameters. Include an optional parameter only when the request states a value for it; otherwise leave it "
    "out. Do not invent values the request does not give.")


def jsonl(raw: bytes) -> list[dict]:
    return [json.loads(l) for l in raw.decode().splitlines() if l.strip()]


def _norm(s: str) -> str:
    return " ".join(str(s).casefold().split())


def gold_arguments(params: dict, request: str) -> dict | None:
    """The unambiguous gold arguments, or None when the leaderboard's answer allows more than one reading."""
    out = {}
    for k, vals in params.items():
        real = [v for v in vals if v != ""]
        if len(real) > 1 or any(isinstance(v, (dict, list)) for v in real):   # alternatives, or a nested object
            return None                                                      # whose leaves are alternative lists
        if "" in vals:                              # optional: omitted from the gold
            if real and _norm(real[0]) in _norm(request):
                return None
            continue
        if not real:
            return None
        out[k] = real[0]
    return out


def make_record(q: dict, ans: dict) -> dict | None:
    if len(q["function"]) != 1 or len(ans["ground_truth"]) != 1 or len(q["question"]) != 1 \
            or len(q["question"][0]) != 1:
        return None
    request = q["question"][0][0]["content"]
    (name, params), = ans["ground_truth"][0].items()
    args = gold_arguments(params, request)
    if args is None:
        return None
    text = "Function specification:\n%s\n\nUser request:\n%s" % (json.dumps(q["function"][0], ensure_ascii=False,
                                                                           indent=1), request)
    return {"id": q["id"], "text": text, "function": q["function"],
            "expected": {"name": name, "arguments": args}}


def build(questions: list[dict], answers: list[dict], n: int, seed: int) -> tuple[list[dict], int]:
    by_id = {a["id"]: a for a in answers}
    eligible = [r for r in (make_record(q, by_id[q["id"]]) for q in questions if q["id"] in by_id) if r]
    rng = random.Random(seed)
    pick = rng.sample(eligible, min(n, len(eligible)))
    rng.shuffle(pick)
    return pick, len(eligible)


def main(q_path: str | None = None, a_path: str | None = None, n: int = 150, seed: int = 3) -> None:
    def get(path, url):
        raw = Path(path).read_bytes() if path else urllib.request.urlopen(url, timeout=120).read()
        return raw, hashlib.sha256(raw).hexdigest()

    qraw, qsha = get(q_path, BASE + "BFCL_v3_simple.json")
    araw, asha = get(a_path, BASE + "possible_answer/BFCL_v3_simple.json")
    questions, answers = jsonl(qraw), jsonl(araw)
    recs, n_eligible = build(questions, answers, n, seed)
    OUT.mkdir(parents=True, exist_ok=True)
    body = "\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n"
    (OUT / "records.jsonl").write_text(body)
    spec = {
        "name": "bfcl-simple",
        "instructions": INSTRUCTIONS,
        "schema": {"type": "object", "additionalProperties": False, "required": ["name", "arguments"],
                   "properties": {"name": {"type": "string"}, "arguments": {"type": "object"}}},
        "checks": [{"type": "tool_call", "name_field": "name", "args_field": "arguments", "spec_key": "function"}],
        "records": "records.jsonl",
        "provenance": {"generator": "bench/suite/real_bfcl.py", "seed": seed, "records": len(recs),
                       "synthetic": False, "kind": "function calling (real data)",
                       "source": "gorilla-llm/Berkeley-Function-Calling-Leaderboard BFCL_v3_simple.json and "
                                 "possible_answer/BFCL_v3_simple.json on huggingface.co",
                       "source_sha256": {"BFCL_v3_simple.json": qsha, "possible_answer/BFCL_v3_simple.json": asha},
                       "license": "Apache 2.0", "citation": "Patil et al., BFCL, ICML 2025",
                       "questions_in_category": len(questions), "unambiguous_gold": n_eligible,
                       "records_sha256": hashlib.sha256(body.encode()).hexdigest(),
                       "mock": {"large": {"overhead": 300, "error_rate": 0.05, "undetectable": 0.5},
                                "small": {"overhead": 300, "error_rate": 0.15, "undetectable": 0.5}}},
    }
    (OUT / "workload.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    (OUT / "LICENSE.md").write_text(
        "Records derived from the Berkeley Function Calling Leaderboard, category simple\n"
        "(https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard), Apache License 2.0.\n"
        "Patil, Mao, Yan, Ji, Suresh, Stoica, Gonzalez: The Berkeley Function Calling Leaderboard (BFCL), ICML 2025.\n"
        "Changes: records with ambiguous gold answers removed; optional parameters dropped from the gold.\n"
        "Selection: seed %d.\n" % seed)
    print(f"wrote {len(recs)} of {n_eligible} unambiguous records ({len(questions)} in category) to {OUT}")


if __name__ == "__main__":
    main(*(sys.argv[1:3] if len(sys.argv) >= 3 else ()))

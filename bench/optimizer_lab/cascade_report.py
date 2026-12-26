"""Score an encoder-only decision and selective replay against a matched fallback."""
import argparse
import json
from pathlib import Path


def summarize(generated, encoder, arm, decision="selective"):
    reference = {r["block"]: r for r in generated if r["arm"] == arm}
    if len(reference) != sum(r["arm"] == arm for r in generated) or not reference:
        raise ValueError("expected exactly one generator row per block for this arm")
    scores = {r["block"]: r for r in encoder if "block" in r}
    if len(scores) != sum("block" in r for r in encoder):
        raise ValueError("expected one encoder score per block; select an encoder arm")
    accepted = {"generator": [], "encoder": [], "cascade": []}
    all_tokens = routed_tokens = calls = encoder_tokens = 0
    for key, row in reference.items():
        score = scores[key]
        if type(row["gold"]) is not bool or row["gold"] != score["gold"]:
            raise ValueError(f"reference mismatch for {key}")
        prediction = row["prediction"]
        passed = prediction is row["gold"]
        if passed != bool(row["accepted"]):
            raise ValueError(f"generator check mismatch for {key}")
        tokens = row["input"] - row["cached"] + row["output"]
        all_tokens += tokens
        encoder_tokens += score["encoder_tokens"]
        selection = score[decision]
        if decision == "concordant" and score["selective"] is not None:
            encoder_tokens += score["additional_view_tokens"]
        if selection is None:
            calls += row["calls"]
            routed_tokens += tokens
            selection = prediction
        if passed:
            accepted["generator"].append(key)
        if score["encoder"] is row["gold"]:
            accepted["encoder"].append(key)
        if selection is row["gold"]:
            accepted["cascade"].append(key)
    return {"fallback_arm": arm, "decision": decision, "tasks": len(reference),
            "correct": {k: len(v) for k, v in accepted.items()},
            "regressions": sorted(set(accepted["generator"]) - set(accepted["cascade"])),
            "gains": sorted(set(accepted["cascade"]) - set(accepted["generator"])),
            "generator_tokens": all_tokens, "cascade_generator_tokens": routed_tokens,
            "cascade_generator_calls": calls, "cascade_encoder_tokens": encoder_tokens}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generated", type=Path)
    parser.add_argument("encoder", type=Path)
    parser.add_argument("--decision", choices=("selective", "concordant", "matched_confidence"), default="selective")
    parser.add_argument("--arms", nargs="+", default=["signature", "full"])
    parser.add_argument("--encoder-arm", help="select one encoder ablation from a combined results file")
    args = parser.parse_args()
    generated, encoder = [[json.loads(line) for line in p.read_text().splitlines()]
                          for p in (args.generated, args.encoder)]
    if args.encoder_arm:
        encoder = [r for r in encoder if r.get("arm") == args.encoder_arm]
    for arm in args.arms:
        print(json.dumps(summarize(generated, encoder, arm, args.decision)))

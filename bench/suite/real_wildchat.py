"""Build realistic-traffic inputs for carpool's production tools from WildChat (allenai/WildChat-1M, ODC-BY).

    python bench/suite/real_wildchat.py            # writes bench/suite/data/wildchat/ (git-ignored) + manifest.json

WildChat is real user conversations with ChatGPT, collected with consent and published with personal data
masked. It is a **public traffic sample, not a production system**: what follows is a replay of it. The text is
user-written, so the converted files are not committed; the committed `manifest.json` carries the sampling
rules, counts and SHA-256 hashes of the exact files used, and this script rebuilds them from the Hugging Face
datasets server. Attribution: Zhao et al. 2024, "WildChat: 1M ChatGPT Interaction Logs in the Wild", ICLR,
https://huggingface.co/datasets/allenai/WildChat-1M, ODC-BY 1.0.

Selection, all from the public train split through the datasets server: 60 pages of 100 rows at seeded random
offsets; keep English conversations with no turn flagged toxic or redacted, at most 8,000 characters in total
and ending in an assistant turn. Country, state, IP hash and headers are never copied. Outputs:

- usage.jsonl:   a carpool usage log for `carpool audit`, one line per assistant turn (tokens are chars/4
                 estimates, cost unknown: the original calls went to gpt-3.5/gpt-4 models whose prices carpool
                 does not ship), prompt = the conversation so far, workflow = single-turn or multi-turn;
- convos.jsonl + convos.json: 40 multi-turn conversations cut at a user turn, for `carpool convo-replay`;
- triage.jsonl + triage.json: 220 first user prompts as an extraction workload (request category and a
                 verbatim quote), for `carpool replay` and `carpool rollout`. No gold labels exist, so quality
                 there is the check pass rate and says so.
"""
from __future__ import annotations

import hashlib
import json
import random
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data" / "wildchat"
DS = "allenai/WildChat-1M"
CATEGORIES = ["coding", "creative_writing", "roleplay", "translation", "rewrite_or_summarize", "factual_question",
              "math_or_reasoning", "advice_or_how_to", "data_or_business_task", "other"]
MAX_CHARS = 8000

TRIAGE_INSTRUCTIONS = (
    "Each record is the first message a user sent to a general-purpose chat assistant. Triage it: `category` is "
    "the single best match from the schema's list; `quote` is a short phrase (at most 12 words) copied exactly "
    "from the message that most clearly shows the request, or null if the message has no usable phrase. Never "
    "alter the quote.")


def hf(offset: int, length: int = 100) -> dict:
    u = ("https://datasets-server.huggingface.co/rows?dataset=%s&config=default&split=train&offset=%d&length=%d"
         % (urllib.parse.quote(DS, safe=""), offset, length))
    err = None
    for i in range(5):
        try:
            return json.load(urllib.request.urlopen(u, timeout=120))
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 * (i + 1))
    raise err


def usable(row: dict) -> list[dict] | None:
    """The conversation as [{role, content}] if it passes the filters, else None. Nothing personal is kept."""
    conv = row["conversation"]
    if row.get("language") != "English" or row.get("toxic") or row.get("redacted"):
        return None
    if not conv or any(t.get("toxic") or t.get("redacted") for t in conv):
        return None
    turns = [{"role": t["role"], "content": t["content"]} for t in conv]
    if turns[0]["role"] != "user" or turns[-1]["role"] != "assistant" or not all(t["content"].strip() for t in turns):
        return None
    if any(a["role"] == b["role"] for a, b in zip(turns, turns[1:])):
        return None
    return turns if sum(len(t["content"]) for t in turns) <= MAX_CHARS else None


def transcript(turns: list[dict]) -> str:
    return "\n".join(f"{t['role']}: {t['content']}" for t in turns)


def usage_lines(turns: list[dict], model: str, ts: str, conv_id: str) -> list[dict]:
    out = []
    for i in range(0, len(turns) - 1, 2):
        prompt, resp = transcript(turns[:i + 1]), turns[i + 1]["content"]
        out.append({"ts": ts, "workflow": "wildchat-multi-turn" if len(turns) > 2 else "wildchat-single-turn",
                    "model": model, "input_tokens": max(1, len(prompt) // 4), "output_tokens": max(1, len(resp) // 4),
                    "status": "ok", "trace_id": conv_id, "item_id": f"{conv_id}-{i // 2}", "prompt": prompt,
                    "response": resp})
    return out


def sample(pages: int = 60, seed: int = 11) -> tuple[list[dict], int]:
    first = hf(0, 1)
    total = first["num_rows_total"]
    rng = random.Random(seed)
    offsets = sorted(rng.sample(range(0, total - 100, 100), pages))
    kept, seen = [], 0
    for off in offsets:
        for r in hf(off)["rows"]:
            seen += 1
            turns = usable(r["row"])
            if turns:
                kept.append({"hash": r["row"]["conversation_hash"], "model": r["row"]["model"],
                             "ts": r["row"]["timestamp"], "turns": turns})
    return kept, seen


def write(path: Path, lines: list[dict]) -> str:
    # ASCII-escaped on purpose: carpool's JSONL readers use str.splitlines(), which also splits on U+2028/U+2029,
    # characters that real chat text contains. Escaped, every record stays on one physical line.
    body = "\n".join(json.dumps(x) for x in lines) + "\n"
    path.write_text(body)
    return hashlib.sha256(body.encode()).hexdigest()


def build(kept: list[dict], n_convos: int = 40, n_triage: int = 220, seed: int = 11) -> dict:
    rng = random.Random(seed)
    usage = [u for c in kept for u in usage_lines(c["turns"], c["model"], c["ts"], c["hash"][:12])]
    multi = [c for c in kept if len(c["turns"]) >= 4]
    rng.shuffle(multi)
    convos = []
    for c in multi[:n_convos]:
        k = rng.choice([i for i in range(2, len(c["turns"]), 2)])        # cut so the last message is a user turn
        convos.append({"id": f"wc-{len(convos):03d}", "messages": c["turns"][:k + 1]})
    firsts = [c for c in kept if len(c["turns"][0]["content"]) <= 2000]
    rng.shuffle(firsts)
    triage = [{"id": f"wt-{i:03d}", "text": c["turns"][0]["content"]} for i, c in enumerate(firsts[:n_triage])]
    return {"usage": usage, "convos": convos, "triage": triage}


def main(pages: int = 60, seed: int = 11) -> None:
    kept, seen = sample(pages, seed)
    parts = build(kept, seed=seed)
    OUT.mkdir(parents=True, exist_ok=True)
    hashes = {"usage.jsonl": write(OUT / "usage.jsonl", parts["usage"]),
              "convos.jsonl": write(OUT / "convos.jsonl", parts["convos"]),
              "triage.jsonl": write(OUT / "triage.jsonl", parts["triage"])}
    prov = {"source": "allenai/WildChat-1M train split via datasets-server.huggingface.co",
            "license": "ODC-BY 1.0", "citation": "Zhao et al. 2024 (WildChat, ICLR)", "synthetic": False,
            "kind": "public chat traffic replay (not production)", "generator": "bench/suite/real_wildchat.py",
            "seed": seed, "rows_read": seen, "conversations_kept": len(kept)}
    (OUT / "convos.json").write_text(json.dumps({
        "name": "wildchat-convos", "conversations": "convos.jsonl",
        "provenance": dict(prov, records_sha256=hashes["convos.jsonl"], conversations=len(parts["convos"]))},
        indent=2) + "\n")
    (OUT / "triage.json").write_text(json.dumps({
        "name": "wildchat-triage", "instructions": TRIAGE_INSTRUCTIONS,
        "schema": {"type": "object", "additionalProperties": False, "required": ["category", "quote"],
                   "properties": {"category": {"type": "string", "enum": CATEGORIES},
                                  "quote": {"type": ["string", "null"]}}},
        "checks": [{"type": "one_of", "field": "category", "values": CATEGORIES},
                   {"type": "grounded", "fields": ["quote"]}],
        "records": "triage.jsonl",
        "provenance": dict(prov, records_sha256=hashes["triage.jsonl"], records=len(parts["triage"]),
                           labels="none: quality is the check pass rate")}, indent=2) + "\n")
    manifest = {"provenance": prov, "max_chars": MAX_CHARS, "pages": pages,
                "counts": {k: len(v) for k, v in parts.items()}, "sha256": hashes,
                "note": "The converted text is not committed (user-written). Rerun the script; the hashes say whether "
                        "the datasets server returned the same rows."}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest["counts"]), "from", seen, "rows;", len(kept), "kept")


if __name__ == "__main__":
    main()

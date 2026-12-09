"""Compare consecutive recorded requests of one conversation, block by block.

A provider's prefix cache only helps when each request begins with the exact bytes of the previous one. This flattens
every ``/v1/messages`` request recorded by ``capture_proxy.py`` into an ordered list of blocks (tool definitions,
system blocks, then message blocks), hashes each block without its ``cache_control`` marker, and reports for every
consecutive pair of tool-using requests whether the earlier request is a prefix of the later one and, if not, where
and how it first differs. Only counts, positions and block kinds are written; no text.

    python bench/optimizer_lab/request_diff.py DIR [DIR ...] --out results/request-diff-x.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _digest(value) -> str:
    return hashlib.sha1(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def _strip(block):
    if isinstance(block, dict):
        return {k: v for k, v in block.items() if k != "cache_control"}
    return block


def flatten(request):
    """Ordered (region, kind, hash, has_marker) items of a request."""
    items = []
    for tool in request.get("tools") or []:
        items.append(("tools", tool.get("name", "?"), _digest(_strip(tool)), bool(tool.get("cache_control"))))
    system = request.get("system")
    if isinstance(system, str):
        system = [{"type": "text", "text": system}]
    for block in system or []:
        items.append(("system", block.get("type", "?"), _digest(_strip(block)), bool(block.get("cache_control"))))
    for message in request.get("messages") or []:
        content = message.get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        for block in content or []:
            kind = f"{message.get('role', '?')}:{block.get('type', '?') if isinstance(block, dict) else '?'}"
            items.append(("messages", kind, _digest(_strip(block)), bool(isinstance(block, dict) and block.get("cache_control"))))
    return items


def compare(earlier, later):
    """None when ``earlier`` is a prefix of ``later``; else a description of the first difference."""
    a = [(r, k, h) for r, k, h, _ in earlier]
    b = [(r, k, h) for r, k, h, _ in later]
    index = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), None)
    if index is None:
        return None if len(a) <= len(b) else {"region": a[len(b)][0], "kind": "removed_tail", "index": len(b),
                                              "fraction": round(len(b) / len(a), 3), "item": a[len(b)][1]}
    how = "changed"
    for shift in range(1, 8):
        n = min(3, len(a) - index, len(b) - index - shift)
        if n > 0 and a[index:index + n] == b[index + shift:index + shift + n]:
            how = "inserted"
            break
        n = min(3, len(a) - index - shift, len(b) - index)
        if n > 0 and b[index:index + n] == a[index + shift:index + shift + n]:
            how = "removed"
            break
    return {"region": a[index][0], "kind": how, "index": index, "fraction": round(index / len(a), 3),
            "item": a[index][1], "item_after": b[index][1]}


def markers(items):
    return [i for i, item in enumerate(items) if item[3]]


def main_requests(directory):
    paths = sorted(Path(directory).glob("req-*.json"))
    requests = []
    for path in paths:
        try:
            request = json.loads(path.read_text())
        except ValueError:
            continue
        if request.get("tools"):
            requests.append(request)
    return requests


def analyse(directory):
    requests = main_requests(directory)
    flat = [flatten(r) for r in requests]
    pairs = []
    for i in range(1, len(flat)):
        difference = compare(flat[i - 1], flat[i])
        before, after = markers(flat[i - 1]), markers(flat[i])
        pairs.append({"append_only": difference is None, "difference": difference,
                      "items_before": len(flat[i - 1]), "items_after": len(flat[i]),
                      "marker_distance": (after[-1] - before[-1]) if before and after else None})
    changed = [p["difference"] for p in pairs if p["difference"]]
    distances = [p["marker_distance"] for p in pairs if p["marker_distance"] is not None]
    reminder_blocks = 0
    for request in requests[-1:]:
        for message in request.get("messages") or []:
            content = message.get("content")
            if isinstance(content, list):
                reminder_blocks += sum(1 for b in content if isinstance(b, dict) and b.get("type") == "text"
                                       and (b.get("text") or "").lstrip().startswith("<system-reminder>"))
    return {"tool_requests": len(requests), "pairs": len(pairs), "append_only": sum(p["append_only"] for p in pairs),
            "not_append_only": len(changed),
            "first_differences": [{k: d[k] for k in ("region", "kind", "index", "fraction", "item") if k in d} for d in changed],
            "marker_distance_blocks": {"max": max(distances) if distances else None,
                                         "over_20": sum(1 for d in distances if d > 20)},
            "system_reminder_blocks_in_last_request": reminder_blocks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = {Path(d).parent.name if Path(d).name == "req" else Path(d).name: analyse(d) for d in args.directories}
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()

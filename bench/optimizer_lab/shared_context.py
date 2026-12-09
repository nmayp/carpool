"""Compare evidence layouts on matched SQuAD questions with a local llama-server."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import random
import re
import time
from urllib.request import build_opener, ProxyHandler, Request

from carpool.batch import BATCH_INSTRUCTIONS, build_batch_prompt, build_single_prompt, parse_batch, parse_single
from carpool.compact import normalize, verify
from carpool.types import Source, Task


DEFAULT_ARMS = ("individual", "grouped", "dedup", "passages", "lexical")
ARMS = (*DEFAULT_ARMS, "guarded", "bm25", "adaptive-rank", "coverage", "llmlingua")
LAYOUTS = ("aligned", "overlap", "disjoint")
SIZE = 4
WINDOW = 5


def _questions(paragraph, short):
    return [qa for qa in paragraph["qas"] if qa["answers"] and
            (not short or any(len(a["text"].split()) <= 5 for a in qa["answers"]))]


def cases(articles, count, split, short=False):
    """Exclude any article used for development from the final article pool."""
    articles = [a for a in articles if len(a["paragraphs"]) >= WINDOW + SIZE - 1]
    random.Random(412).shuffle(articles)
    articles = articles[::2] if split == "dev" else articles[1::2]
    rng = random.Random(159 if split == "dev" else 827)
    if not 1 <= count <= len(articles) // (SIZE + 1):
        raise ValueError(f"{split} supports 1 to {len(articles) // (SIZE + 1)} cohorts")
    iterator = iter(articles)
    for index in range(count):
        article = next(iterator)["paragraphs"]
        start = rng.randrange(0, len(article) - WINDOW - SIZE + 2)
        aligned = article[start : start + WINDOW]
        windows = {
            "aligned": [aligned] * SIZE,
            "overlap": [article[start + i : start + i + WINDOW] for i in range(SIZE)],
        }
        windows["disjoint"] = []
        for _ in range(SIZE):
            other = next(iterator)["paragraphs"]
            j = rng.randrange(0, len(other) - WINDOW + 1)
            windows["disjoint"].append(other[j : j + WINDOW])
        for layout, passages in windows.items():
            items = []
            for i, window in enumerate(passages):
                gold = window[i + 1 if layout == "aligned" else 2]
                qa = rng.choice(_questions(gold, short) or _questions(gold, False))
                task_id = str(i + 1)
                chunks = [p["context"] for p in window]
                task = Task(task_id, qa["question"], [Source(task_id, "\n\n".join(chunks))],
                            [a["text"] for a in qa["answers"]])
                items.append((task, chunks))
            yield f"{layout}-{index + 1}", layout, items


def _terms(text):
    return set(re.findall(r"\b\w{3,}\b", text.lower()))


def ranked_passages(question, blocks):
    if not blocks:
        return []
    terms = sorted(set(re.findall(r"\w+", question.casefold())))
    counts = [Counter(re.findall(r"\w+", block.casefold())) for block in blocks]
    lengths = [sum(count.values()) for count in counts]
    average = sum(lengths) / len(blocks) or 1.0
    weights = {}
    for term in terms:
        df = sum(term in count for count in counts)
        weights[term] = math.log1p((len(blocks) - df + 0.5) / (df + 0.5))

    def score(i):
        count = counts[i]
        length_scale = 1.2 * (0.25 + 0.75 * lengths[i] / average)
        return sum(weight * tf * 2.2 / (tf + length_scale)
                   for term, weight in weights.items() if (tf := count[term]))

    ranking = sorted(((i, score(i)) for i in range(len(blocks))), key=lambda item: (-item[1], item[0]))
    return ranking


def rank_passages(question, blocks, *, adaptive):
    ranking = ranked_passages(question, blocks)
    take = 2
    if adaptive and len(ranking) >= 2:
        best, second = ranking[0][1], ranking[1][1]
        take = 1 if best >= 1.0 and best >= 1.5 * second else 2
    return [blocks[i] for i in sorted(i for i, _ in ranking[:take])]


def shared_coverage(items):
    """Reuse second passages while retaining the top passage and its complementary terms."""
    emitted = set()
    plans, pending = {}, []
    for task, blocks in items:
        ranked = ranked_passages(task.question, blocks)
        first = ranked[0][0]
        emitted.add(blocks[first])
        plans[task.id] = (first,)
        if len(ranked) < 2:
            continue
        terms = _terms(task.question)
        missing = (terms & _terms(blocks[ranked[1][0]])) - _terms(blocks[first])
        if missing:
            eligible = [i for i, _ in ranked if i != first and missing <= _terms(blocks[i])]
            pending.append((len(eligible), task.id, blocks, eligible))
    for _, key, blocks, eligible in sorted(pending, key=lambda row: (row[0], row[1])):
        pick = min(eligible, key=lambda i: (0 if blocks[i] in emitted else len(blocks[i].encode()), i))
        emitted.add(blocks[pick])
        plans[key] = tuple(sorted((*plans[key], pick)))
    return {task.id: [blocks[i] for i in plans[task.id]] for task, blocks in items}


def render(arm, items, constrained=False, objective=None):
    if arm == "guarded":
        full = render("grouped", items, constrained, objective)
        shared = min((render("dedup", items, constrained, objective), render("passages", items, constrained, objective)), key=len)
        return shared if len(shared) <= 0.90 * len(full) else full
    if objective is not None:
        rules = objective
    elif constrained:
        rules = ("Answer each numbered question with the shortest verbatim text supported by its "
                 "allowed passages. Return a JSON object mapping question numbers to answers. "
                 "Use an empty string if you cannot answer from the allowed context.")
    else:
        rules = BATCH_INSTRUCTIONS.format(n=len(items))
    if arm == "grouped":
        original = build_batch_prompt([(task, task.sources) for task, _ in items])
        return original.replace(BATCH_INSTRUCTIONS.format(n=len(items)), rules, 1) if constrained else original
    contexts, views = {}, []
    coverage = shared_coverage(items) if arm == "coverage" else {}
    for task, blocks in items:
        if arm == "dedup":
            blocks = ["\n\n".join(blocks)]
        elif arm == "lexical":
            terms = _terms(task.question)
            top = sorted(range(len(blocks)), key=lambda i: -len(terms & _terms(blocks[i])))[:2]
            blocks = [blocks[i] for i in sorted(top)]
        elif arm in ("bm25", "adaptive-rank"):
            blocks = rank_passages(task.question, blocks, adaptive=arm == "adaptive-rank")
        elif arm == "coverage":
            blocks = coverage[task.id]
        refs = [contexts.setdefault(block, f"P{len(contexts) + 1}") for block in blocks]
        views.append((task, refs))
    scope = "Use only the passages assigned to each task, in the listed order."
    if not constrained:
        scope += " For source, use the task's source ID, not the passage ID."
    lines = [rules, scope, "PASSAGES"]
    lines.extend(f"[{key}] {block}" for block, key in contexts.items())
    lines.extend(
        f"### TASK {task.id}\nQuestion: {task.question}\nSource ID: {task.sources[0].id}\n"
        f"Allowed passages: {', '.join(refs)}"
        for task, refs in views
    )
    return "\n\n".join(lines)


class LocalModel:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}))

    def erase_cache(self):
        request = Request(self.url + "/slots/0?action=erase", data=b"", method="POST")
        with self.opener.open(request, timeout=15):
            pass

    def call(self, prompt, schema=None, *, cache=False, max_tokens=400):
        body = {"messages": [{"role": "user", "content": prompt}], "temperature": 0,
                "max_tokens": max_tokens, "cache_prompt": cache}
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "answers", "strict": True, "schema": schema,
            }}
        request = Request(self.url + "/v1/chat/completions", json.dumps(body).encode(),
                          {"Content-Type": "application/json"})
        start = time.monotonic()
        with self.opener.open(request, timeout=100) as response:
            result = json.load(response)
        usage = result["usage"]
        cached = usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
        return result["choices"][0]["message"]["content"], usage["prompt_tokens"], cached, (
            usage["completion_tokens"]
        ), time.monotonic() - start


def _answer_schema(ids):
    return {"type": "object", "properties": {key: {"type": "string"} for key in ids},
            "required": list(ids), "additionalProperties": False}


def _object_answer(reply):
    try:
        value = json.loads(reply)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def single_question(task):
    return (
        "Copy the shortest verbatim answer from the source. "
        "Return a JSON object whose answer field contains just that text.\n\n"
        f"Source:\n{task.sources[0].text}\n\nQuestion: {task.question}"
    )


def run(model, arm, items, constrained=False, compressor=None):
    start_time = time.monotonic()
    totals = Counter()
    accepted = []
    answers = {}
    tasks = {task.id: task for task, _ in items}

    def call(prompt, ids=None):
        reply, inputs, cached, outputs, seconds = model.call(prompt, _answer_schema(ids) if ids else None)
        totals.update(input=inputs, cached=cached, output=outputs, calls=1, model_seconds=seconds)
        return reply

    if arm != "individual":
        view = items
        layout = arm
        if arm == "llmlingua":
            start = time.monotonic()
            compressed = {text: compressor(text, "") for text in dict.fromkeys(
                task.sources[0].text for task, _ in items
            )}
            view = [(task, [compressed[task.sources[0].text]]) for task, _ in items]
            seconds = time.monotonic() - start
            totals.update(compressor_seconds=seconds)
            layout = "dedup"
        reply = call(render(layout, view, constrained), tasks if constrained else None)
        if constrained:
            raw = {key: (value.strip(), key) for key, value in _object_answer(reply).items()
                   if key in tasks and isinstance(value, str) and value.strip()}
        else:
            raw, _ = parse_batch(reply, [(task, task.sources) for task in tasks.values()])
        totals.update(parse_failures=len(tasks) - len(raw))
        for task_id, (answer, _) in raw.items():
            task = tasks[task_id]
            if verify(task, answer, task.sources[0]):
                totals.update(verifier_failures=1)
            else:
                answers[task_id] = answer
        totals.update(retries=len(tasks) - len(answers))
    for task in tasks.values():
        if task.id not in answers:
            if constrained:
                answer = _object_answer(call(single_question(task), ("answer",))).get("answer")
                answers[task.id] = answer.strip() if isinstance(answer, str) else ""
            else:
                parsed, _ = parse_single(call(build_single_prompt(task)), task)
                answers[task.id] = parsed[0] if parsed else ""
        if answers[task.id] and normalize(answers[task.id]) in {normalize(a) for a in task.answers}:
            accepted.append(task.id)
    return {**totals, "seconds": time.monotonic() - start_time, "accepted": accepted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("squad", type=Path)
    parser.add_argument("--port", type=int, default=19091)
    parser.add_argument("--blocks", type=int, default=2)
    parser.add_argument("--split", choices=("dev", "final"), default="dev")
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=DEFAULT_ARMS)
    parser.add_argument("--constrained", action="store_true")
    parser.add_argument("--short", action="store_true")
    parser.add_argument("--layouts", nargs="+", choices=LAYOUTS, default=LAYOUTS)
    parser.add_argument("--llmlingua-model", type=Path, help="local LLMLingua-2 model snapshot")
    args = parser.parse_args()
    compressor = None
    if "llmlingua" in args.arms:
        if not args.llmlingua_model or not args.llmlingua_model.is_dir():
            parser.error("the llmlingua arm requires a local --llmlingua-model directory")
        from carpool.compress import llmlingua

        compressor = llmlingua(0.5, model_name=str(args.llmlingua_model.resolve()),
                               device_map="cpu", use_llmlingua2=True)
    model = LocalModel(args.port)
    articles = json.loads(args.squad.read_text())["data"]
    for index, (block, layout, items) in enumerate(cases(articles, args.blocks, args.split, args.short)):
        if layout not in args.layouts:
            continue
        order = list(args.arms)
        random.Random(203 + index).shuffle(order)
        for arm in order:
            row = run(model, arm, items, args.constrained, compressor)
            print(json.dumps({"block": block, "layout": layout, "arm": arm, **row}), flush=True)


if __name__ == "__main__":
    main()

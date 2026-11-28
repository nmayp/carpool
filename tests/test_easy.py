import asyncio
import json
import re

import pytest

import carpool
from carpool.types import Completion

SCHEMA = {"type": "object", "properties": {"label": {"type": "string", "enum": ["pos", "neg"]}},
          "required": ["label"], "additionalProperties": False}


class Model:
    def __init__(self, drop=()):
        self.prompts, self.drop = [], set(drop)

    def __call__(self, prompt):
        self.prompts.append(prompt)
        rows = []
        for rid, body in re.findall(r"### RECORD (\S+)\n(.*?)(?=\n\n### RECORD |\n*\Z)", prompt, re.S):
            if any(d in body for d in self.drop):
                continue
            rows.append({"id": rid, "data": {"label": "pos" if "good" in body else "neg"}})
        return Completion(json.dumps(rows), input_tokens=len(prompt) // 4, output_tokens=5)


ITEMS = [{"body": "good film"}, {"body": "bad film"}, {"body": "good food"}]


def test_map_returns_results_in_order_with_one_grouped_request():
    m = Model()
    out = carpool.map(ITEMS, "Classify.", SCHEMA, m, text=lambda t: t["body"])
    assert out == [{"label": "pos"}, {"label": "neg"}, {"label": "pos"}] and len(m.prompts) == 1


def test_map_unresolved_is_none_or_raises():
    m = Model(drop=["bad"])
    out = carpool.map(ITEMS, "Classify.", SCHEMA, m, text=lambda t: t["body"], retries=1)
    assert out[1] is None and out[0] == {"label": "pos"}
    with pytest.raises(carpool.Unresolved) as e:
        carpool.map(ITEMS, "Classify.", SCHEMA, Model(drop=["bad"]), text=lambda t: t["body"], strict=True, retries=0)
    assert e.value.ids == ["item-1"]
    res = carpool.map(ITEMS, "Classify.", SCHEMA, Model(), text=lambda t: t["body"], result=True)
    assert isinstance(res, carpool.ExtractionResult) and len(res.ok) == 3


def test_custom_ids_and_duplicate_ids_rejected():
    out = carpool.map(ITEMS, "Classify.", SCHEMA, Model(), text=lambda t: t["body"], id=lambda t: t["body"])
    assert len(out) == 3
    with pytest.raises(ValueError):
        carpool.map(ITEMS, "Classify.", SCHEMA, Model(), text=lambda t: t["body"], id=lambda t: "same")


def test_task_decorator_single_and_many():
    m = Model()

    @carpool.task("Classify.", SCHEMA, backend=m, max_batch=2)
    def sentiment(item):
        """Text the model reads."""
        return item["body"]

    assert sentiment.__doc__ == "Text the model reads."
    assert sentiment({"body": "good day"}) == {"label": "pos"}
    m.prompts.clear()
    assert [x["label"] for x in sentiment.map(ITEMS)] == ["pos", "neg", "pos"] and len(m.prompts) == 2
    assert len(sentiment.result(ITEMS).ok) == 3
    with pytest.raises(carpool.Unresolved):
        sentiment({"body": "bad"}, backend=Model(drop=["bad"]), retries=0)
    out = asyncio.run(sentiment.amap(ITEMS))
    assert len(out) == 3
    out2 = asyncio.run(carpool.amap(ITEMS, "Classify.", SCHEMA, Model(), text=lambda t: t["body"]))
    assert out2[1] == {"label": "neg"}


def test_task_without_backend_fails_clearly():
    @carpool.task("Classify.", SCHEMA)
    def f(item):
        return item

    with pytest.raises(ValueError, match="no backend"):
        f.map(["x"])


def test_existing_task_type_is_untouched():
    from carpool.types import Task as QATask

    assert carpool.Task is QATask and carpool.task is not carpool.Task

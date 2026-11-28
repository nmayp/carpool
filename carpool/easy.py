"""One-line adoption: run an LLM over a list of things without writing a workload file.

    import carpool

    labels = carpool.map(tickets, "Classify each ticket.", schema, backend, text=lambda t: t["body"])
    # -> one result per item, in order; None where an item stayed unresolved

    @carpool.task("Extract the vendor and amount due.", schema=Invoice, backend=backend,
                  checks=[carpool.grounded("vendor", "total")])
    def invoice(doc):                      # the function turns one item into the text the model reads
        return doc.text

    invoice(doc)                           # one item: a dict, or raises carpool.Unresolved
    invoice.map(docs)                      # many items: grouped, validated, retried, in input order
    invoice.map(docs, result=True)         # the full ExtractionResult (routes, errors, tokens, cost)

Both are thin layers over `carpool.extract`, with the same validation, retries and unresolved reporting.
"""
from __future__ import annotations

import asyncio
import functools
from typing import Any, Callable, Iterable, Optional

from .extract import ExtractionResult, Record, extract


class Unresolved(Exception):
    """Raised when items stay unresolved and the caller asked for strict results."""

    def __init__(self, ids: list[str], errors: dict[str, list[str]]):
        self.ids, self.errors = ids, errors
        first = ids[0] if ids else "?"
        super().__init__(f"{len(ids)} item(s) unresolved, e.g. {first}: {(errors.get(first) or ['no answer'])[-1]}")


def _records(items: list, text: Callable[[Any], str], id: Optional[Callable[[Any], Any]]) -> list[Record]:
    recs = []
    for i, it in enumerate(items):
        rid = str(id(it)) if id else f"item-{i}"
        recs.append(Record(rid, str(text(it)), {"item_index": i}))
    return recs


def map(items: Iterable[Any], instructions: str, schema: Any, backend: Callable, *,  # noqa: A001 - carpool.map
        text: Callable[[Any], str] = str, id: Optional[Callable[[Any], Any]] = None,  # noqa: A002
        strict: bool = False, result: bool = False, **kw) -> Any:
    """Process every item with one shared instruction and schema. Returns a list aligned with `items`
    (None for unresolved items), or the ExtractionResult with `result=True`. `strict=True` raises
    `Unresolved` instead of returning None. Other keywords go to `carpool.extract` (max_batch, checks,
    retries, dedup, cache, workers, ...)."""
    items = list(items)
    recs = _records(items, text, id)
    res = extract(recs, instructions, schema, backend, **kw)
    if result:
        return res
    bad = [r.id for r in res.unresolved]
    if strict and bad:
        raise Unresolved(bad, {i: res[i].errors for i in bad})
    return [res[r.id].data for r in recs]


async def amap(items: Iterable[Any], instructions: str, schema: Any, backend: Callable, **kw) -> Any:
    """`map` for async code: runs in a worker thread so the event loop keeps running."""
    return await asyncio.to_thread(map, items, instructions, schema, backend, **kw)


class ItemTask:
    """A per-item function turned into a grouped, validated LLM task. See the module docstring."""

    def __init__(self, render: Callable[[Any], str], instructions: str, schema: Any, backend: Optional[Callable],
                 **defaults):
        self.render, self.instructions, self.schema = render, instructions, schema
        self.backend, self.defaults = backend, defaults
        functools.update_wrapper(self, render)

    def _kw(self, kw: dict) -> tuple[Callable, dict]:
        backend = kw.pop("backend", None) or self.backend
        if backend is None:
            raise ValueError("no backend: pass backend= to @carpool.task or to the call")
        return backend, {**self.defaults, **kw}

    def __call__(self, item: Any, **kw) -> dict:
        backend, opts = self._kw(kw)
        opts.pop("strict", None)
        return map([item], self.instructions, self.schema, backend, text=self.render, strict=True, **opts)[0]

    def map(self, items: Iterable[Any], **kw) -> Any:
        backend, opts = self._kw(kw)
        return map(items, self.instructions, self.schema, backend, text=self.render, **opts)

    async def amap(self, items: Iterable[Any], **kw) -> Any:
        return await asyncio.to_thread(self.map, items, **kw)

    def result(self, items: Iterable[Any], **kw) -> ExtractionResult:
        return self.map(items, result=True, **kw)


def task(instructions: str, schema: Any, backend: Optional[Callable] = None, **defaults) -> Callable[[Callable], ItemTask]:
    """Decorator: `@carpool.task(instructions, schema, backend=..., checks=[...], max_batch=...)` on a
    function that turns one item into the text the model reads."""

    def wrap(render: Callable[[Any], str]) -> ItemTask:
        return ItemTask(render, instructions, schema, backend, **defaults)

    return wrap

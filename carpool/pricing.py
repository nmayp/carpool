"""Prices, kept apart from code. carpool ships no real price list: prices change, and a wrong built-in number
would turn into a wrong saving. Give a price file for your models, or use costs the provider reports.

Price file (JSON), USD per million tokens:

    {"models": {"my-model": {"input": 2.0, "output": 10.0,
                             "cache_read": 0.2, "cache_write": 2.5, "batch_discount": 0.5}},
     "source": "where these numbers came from, and when"}

`cache_read` and `cache_write` default to 0.1x and 1.25x `input` (Anthropic's standard multipliers for 5-minute
cache writes; Claude Opus and Sonnet 5.5 and 5.6 read at 0.05x and Fable and Mythos 5.1 and 5.2 at 0.025x, and other
providers differ: set them). `batch_discount` is the share taken off for asynchronous
batch APIs (0.5 = half price).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .types import Completion


@dataclass
class Price:
    input: float
    output: float
    cache_read: Optional[float] = None
    cache_write: Optional[float] = None
    batch_discount: float = 0.5

    def cost(self, c: Completion) -> float:
        read = self.cache_read if self.cache_read is not None else 0.1 * self.input
        write = self.cache_write if self.cache_write is not None else 1.25 * self.input
        plain = max(0, c.input_tokens - c.cached_input_tokens - c.cache_write_tokens)
        usd = (plain * self.input + c.cached_input_tokens * read + c.cache_write_tokens * write
               + c.output_tokens * self.output) / 1e6
        return usd * (1 - self.batch_discount) if c.batch else usd


class PriceTable:
    def __init__(self, models: Optional[dict[str, Price]] = None, source: str = ""):
        self.models, self.source = dict(models or {}), source

    @classmethod
    def load(cls, path: str) -> "PriceTable":
        d = json.loads(Path(path).read_text())
        return cls({k: Price(**v) for k, v in d.get("models", {}).items()}, d.get("source", path))

    def get(self, model: str) -> Optional[Price]:
        if model in self.models:
            return self.models[model]
        base = model.split("/")[-1]  # "openai/x" or "anthropic/x" as gateways write it
        return self.models.get(base)

    def cost(self, c: Completion, model: str = "") -> tuple[Optional[float], str]:
        """(USD, basis). Basis is "reported" (the provider or CLI said so), "price table", or "unknown"."""
        if c.cost_usd:
            return c.cost_usd, "reported"
        p = self.get(c.model or model)
        if p is not None:
            return p.cost(c), "price table"
        return None, "unknown"

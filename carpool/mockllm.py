"""A simulated model for extraction workloads: offline, deterministic, and not evidence of anything.

`MockLLM` answers `carpool.extract` prompts (grouped, single and plain positional) from known answers, and
gets some wrong on purpose so validation, retries, routing and caching can be exercised without a provider.
Every behaviour is a parameter, so a fixture result says exactly what it assumed:

  overhead          fixed input tokens per request (system prompt, tool schemas): what grouping shares
  error_rate        base chance that a record's answer is wrong
  crowding          extra error chance per additional record in the same request
  ctx_error_per_k   extra error chance per 1,000 prompt tokens (long requests get worse)
  hard, hard_error  records that are harder (e.g. for a small model) and their extra error chance
  undetectable      share of wrong answers that still pass schema and grounding checks
  plain_shift       chance that a dropped answer in a plain positional batch shifts the later ones
  min_cache_tokens  shortest prefix the simulated provider will cache
  latency, per_out  simulated seconds per request and per output token (`sleep=True` waits them out)
  price             (input, output) USD per million tokens; cache reads 0.1x, writes 1.25x, batch 0.5x

Token counts are estimated (chars/4) and flagged `estimated`. Draws are seeded by model, record and prompt,
so the same run gives the same result, and a retry (a different prompt) gets a fresh draw.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from typing import Any, Optional

from .backends import estimate_tokens
from .types import CachedPrompt, Completion

_BLOCK = re.compile(r"### RECORD (\S+)\n(.*?)(?=\n\n### RECORD |\n*\Z)", re.S)
_PLAIN = re.compile(r"^Record\[(\d+)\]: (.*?)(?=\n\nRecord\[|\n*\Z)", re.M | re.S)
_NUMS = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def _u(*parts: Any) -> float:
    h = hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.casefold()).strip()


def _in_text(v: Any, text: str) -> bool:
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, (int, float)):
        return any(abs(float(m.replace(",", "")) - v) < 1e-9 for m in _NUMS.findall(text) if m.strip("-,"))
    return isinstance(v, str) and _norm(v) in _norm(text)


class MockLLM:
    def __init__(self, expected: dict[str, dict], texts: Optional[dict[str, str]] = None, *,
                 model: str = "mock-large", overhead: int = 1200, error_rate: float = 0.02,
                 crowding: float = 0.002, ctx_error_per_k: float = 0.0, hard: Optional[set] = None,
                 hard_error: float = 0.0, undetectable: float = 0.3, plain_shift: float = 0.5,
                 enums: Optional[dict[str, list]] = None, min_cache_tokens: int = 1024,
                 latency: float = 0.0, per_out: float = 0.0, sleep: bool = False,
                 price: tuple[float, float] = (3.0, 15.0), seed: int = 0):
        self.expected, self.texts = expected, dict(texts or {})
        self.by_text = {_norm(t): i for i, t in self.texts.items()}
        self.model, self.overhead = model, overhead
        self.error_rate, self.crowding, self.ctx_error_per_k = error_rate, crowding, ctx_error_per_k
        self.hard, self.hard_error = set(hard or ()), hard_error
        self.undetectable, self.plain_shift, self.enums = undetectable, plain_shift, dict(enums or {})
        self.min_cache_tokens = min_cache_tokens
        self.latency, self.per_out, self.sleep = latency, per_out, sleep
        self.price, self.seed = price, seed
        self._cache: set[str] = set()
        self._lock = threading.Lock()
        self.calls = 0
        # which fields can be read off each record's original text (labels usually cannot)
        self.observable = {i: {f for f, v in d.items() if i in self.texts and _in_text(v, self.texts[i])}
                           for i, d in expected.items()}

    # -------------------------------------------------------------- answering
    def _answer(self, rid: str, text: str, n: int, ktok: float, salt: str) -> Optional[dict]:
        if rid not in self.expected:  # an ID the caller made up (e.g. carpool serve): find the record by its text
            rid = self.by_text.get(_norm(text), rid)
        gold = self.expected.get(rid)
        if gold is None:
            return {}
        data = {}
        for f, v in gold.items():
            # a value the model cannot see (e.g. cut by compression) comes back as null
            data[f] = v if f not in self.observable.get(rid, ()) or _in_text(v, text) else None
        p = self.error_rate + self.crowding * (n - 1) + self.ctx_error_per_k * ktok
        if rid in self.hard:
            p += self.hard_error
        if _u(self.seed, self.model, rid, salt, "err") >= min(p, 0.95):
            return data
        v = _u(self.seed, self.model, rid, salt, "kind")
        if v < 0.2:
            return None  # dropped from the reply
        fields = [f for f in data if data[f] is not None] or list(data)
        if not fields:
            return data
        f = fields[int(_u(self.seed, rid, salt, "field") * len(fields)) % len(fields)]
        val = data[f]
        if v < 0.35:  # wrong type, the kind of thing a schema catches
            data[f] = f"{val} (approx.)" if not isinstance(val, str) else 0
            return data
        if v < 0.35 + 0.65 * self.undetectable:  # wrong but plausible: passes schema and grounding
            data[f] = self._plausible(f, val, text)
            return data
        # wrong and detectable by a grounding check (value not in the record)
        data[f] = val * 10 + 1 if isinstance(val, (int, float)) and not isinstance(val, bool) else f"{val} Holdings"
        return data

    def _plausible(self, f: str, val: Any, text: str) -> Any:
        if f in self.enums:
            others = [e for e in self.enums[f] if e != val]
            return others[0] if others else val
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            nums = [float(m.replace(",", "")) for m in _NUMS.findall(text) if m.strip("-,")]
            nums = [x for x in nums if abs(x - val) > 1e-9]
            if nums:
                x = nums[0]
                return int(x) if isinstance(val, int) and x.is_integer() else x
            return val + 1
        if isinstance(val, str):
            words = [w for w in re.findall(r"[A-Z][a-z]{3,}", text) if w.casefold() not in val.casefold()]
            return words[0] if words else val + "s"
        return val

    def _reply(self, prompt: str) -> str:
        salt = hashlib.sha256(prompt.encode()).hexdigest()[:12]
        ktok = estimate_tokens(prompt) / 1000
        blocks = _BLOCK.findall(prompt)
        free_text = '"answer": {' in prompt.split("### RECORD", 1)[0]  # carpool serve's free-text answer schema
        if blocks:
            rows = []
            for rid, text in blocks:
                d = self._answer(rid, text, len(blocks), ktok, salt)
                if d is not None:
                    if free_text and "answer" not in d:
                        d = {"answer": json.dumps(d, sort_keys=True)}
                    rows.append({"id": rid, "data": d})
            return json.dumps(rows)
        plain = _PLAIN.findall(prompt)
        lines, shift = [], 0
        for n, text in plain:
            rid = self.by_text.get(_norm(text), f"?{n}")
            d = self._answer(rid, text, len(plain), ktok, salt)
            if d is None:
                if _u(self.seed, rid, salt, "shift") < self.plain_shift:
                    shift -= 1  # the model loses its place: later answers move up one slot
                continue
            lines.append(f"A[{int(n) + shift}]: {json.dumps(d)}")
        return "\n".join(lines)

    # -------------------------------------------------------------- usage
    def _usage(self, prompt: str, out: str, batch: bool) -> Completion:
        inp = estimate_tokens(prompt) + self.overhead
        read = write = 0
        if isinstance(prompt, CachedPrompt):
            pre = estimate_tokens(prompt.prefix) + self.overhead
            if pre >= self.min_cache_tokens:
                key = hashlib.sha256(prompt.prefix.encode()).hexdigest()
                with self._lock:
                    hit = key in self._cache
                    self._cache.add(key)
                read, write = (pre, 0) if hit else (0, pre)
        c = Completion(text=out, input_tokens=inp, cached_input_tokens=read, cache_write_tokens=write,
                       output_tokens=estimate_tokens(out), estimated=True, model=self.model, batch=batch)
        pin, pout = self.price
        plain = inp - read - write
        usd = (plain * pin + read * 0.1 * pin + write * 1.25 * pin + c.output_tokens * pout) / 1e6
        c.cost_usd = usd * (0.5 if batch else 1.0)
        c.seconds = self.latency + self.per_out * c.output_tokens
        return c

    def __call__(self, prompt: str) -> Completion:
        with self._lock:
            self.calls += 1
        c = self._usage(prompt, self._reply(prompt), batch=False)
        if self.sleep and c.seconds:
            time.sleep(c.seconds)
        return c

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()


class MockBatchLLM:
    """The same simulated model behind an asynchronous batch API: half price, and every request in a
    submission waits `queue_delay` seconds (real batch APIs take minutes to hours)."""

    def __init__(self, inner: MockLLM, queue_delay: float = 0.0):
        self.inner, self.queue_delay = inner, queue_delay
        self.model = inner.model

    def map(self, prompts: list[str]) -> list[Completion]:
        outs = []
        for p in prompts:
            with self.inner._lock:
                self.inner.calls += 1
            c = self.inner._usage(p, self.inner._reply(p), batch=True)
            c.seconds = self.queue_delay + c.seconds
            outs.append(c)
        if self.inner.sleep and self.queue_delay:
            time.sleep(self.queue_delay)  # only sensible with small delays (tests use sleep=False)
        return outs

    def __call__(self, prompt: str) -> Completion:
        return self.map([prompt])[0]


def mock_from_records(records, model: str = "mock-large", **kw) -> MockLLM:
    """A MockLLM that knows the `expected` answers stored in the records' meta."""
    from .extract import as_records

    recs = as_records(records)
    exp = {r.id: r.expected for r in recs if r.expected is not None}
    return MockLLM(exp, {r.id: r.text for r in recs}, model=model, **kw)

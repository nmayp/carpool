"""Bulk structured extraction: replace a per-record loop with grouped, validated calls.

    from carpool.extract import extract, grounded

    res = extract(records, "Extract the invoice fields.", schema, backend,
                  checks=[grounded("vendor", "total")])
    for r in res:                      # one ExtractedRecord per input record, in input order
        print(r.id, r.status, r.data, r.errors)

What it does, per call to `extract`:

1. Groups compatible records (same `group_key`, within `max_batch` records and `max_group_chars`).
2. Sends one request per group: shared instructions and schema first, then each record under its stable ID.
3. Validates every result on its own: the ID must be one it sent, exactly once; the data must match the
   schema; every per-record check must pass.
4. Retries only the records that failed, by default one record per request, with the same validation.
5. Reports what is still failing after the last retry as `unresolved`, with the reasons. Nothing is dropped
   and nothing unvalidated is passed off as a result.

`max_batch=1` gives a direct per-record loop with exactly the same validation and retry rules, which is the
baseline to compare against. `validate=False` turns validation and retries off; with `plain=True` it is
plain positional batch prompting (as in Cheng et al. 2023, "Batch Prompting"), the technical baseline.

Schema-valid is not the same as correct: `score()` compares results with known answers and reports both.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Hashable, Iterable, Iterator, Optional, Union

from .ledger import Ledger
from .schema import Schema
from .types import CachedPrompt, Completion

Check = Callable[["Record", dict], Optional[str]]


# ------------------------------------------------------------------- records
@dataclass
class Record:
    """One input record. `text` is what the model reads. `meta` is yours (never sent); `expected` in meta,
    if present, is used only by `score()`."""

    id: str
    text: str
    meta: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict, id_key: str = "id", text_key: str = "text") -> "Record":
        if id_key not in d:
            raise ValueError(f"record without '{id_key}': {str(d)[:120]}")
        meta = {k: v for k, v in d.items() if k not in (id_key, text_key)}
        if text_key in d:
            text = str(d[text_key])
        else:  # no text field: show the other fields (except bookkeeping) as JSON
            text = json.dumps({k: v for k, v in meta.items() if k not in ("expected", "meta")},
                              sort_keys=True, ensure_ascii=False)
        return cls(str(d[id_key]), text, meta)

    @property
    def expected(self) -> Optional[dict]:
        return self.meta.get("expected")


def as_records(items: Iterable[Union[Record, dict]], id_key: str = "id", text_key: str = "text") -> list[Record]:
    out = [x if isinstance(x, Record) else Record.from_dict(x, id_key, text_key) for x in items]
    seen: set[str] = set()
    for r in out:
        if not r.id.strip():
            raise ValueError("record IDs must be non-empty")
        if r.id in seen:
            raise ValueError(f"duplicate record id {r.id!r}: results are bound to IDs, so they must be unique")
        if any(c in r.id for c in "\n\r"):
            raise ValueError(f"record id {r.id!r} contains a line break")
        seen.add(r.id)
    return out


# ------------------------------------------------------------------- checks
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).casefold()
    return re.sub(r"\s+", " ", s).strip()


_NUMS = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> list[float]:
    out = []
    for m in _NUMS.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def grounded(*fields: str) -> Check:
    """Each named field, when not null, must appear in the record's own text: strings as a substring
    (case and spacing ignored), numbers as a number in the text (thousands separators ignored). Catches
    values copied from another record or made up. It cannot catch a wrong value that also appears in the
    text (the subtotal given as the total)."""

    def check(rec: Record, data: dict) -> Optional[str]:
        text = _norm(rec.text)
        nums = None
        for f in fields:
            v = data.get(f)
            if v is None:
                continue
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                nums = _numbers(rec.text) if nums is None else nums
                if not any(abs(n - v) < 1e-9 for n in nums):
                    return f"{f}={v!r} does not appear in the record"
            elif isinstance(v, str) and _norm(v) not in text:
                return f"{f}={v!r} does not appear in the record"
        return None

    check.__name__ = f"grounded({', '.join(fields)})"
    return check


def one_of(field_name: str, values: Iterable[Any]) -> Check:
    allowed = list(values)

    def check(rec: Record, data: dict) -> Optional[str]:
        v = data.get(field_name)
        return None if v is None or v in allowed else f"{field_name}={v!r} is not an allowed value"

    check.__name__ = f"one_of({field_name})"
    return check


def matches(field_name: str, pattern: str) -> Check:
    rx = re.compile(pattern)

    def check(rec: Record, data: dict) -> Optional[str]:
        v = data.get(field_name)
        return None if v is None or rx.fullmatch(str(v)) else f"{field_name}={v!r} does not match {pattern!r}"

    check.__name__ = f"matches({field_name})"
    return check


def in_range(field_name: str, lo: Optional[float] = None, hi: Optional[float] = None) -> Check:
    def check(rec: Record, data: dict) -> Optional[str]:
        v = data.get(field_name)
        if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            return f"{field_name}={v!r} is outside [{lo}, {hi}]"
        return None

    check.__name__ = f"in_range({field_name})"
    return check


def required(*fields: str) -> Check:
    """Fields that must be present and not null (when the schema allows null but your use does not)."""

    def check(rec: Record, data: dict) -> Optional[str]:
        miss = [f for f in fields if data.get(f) in (None, "")]
        return f"missing {', '.join(miss)}" if miss else None

    check.__name__ = f"required({', '.join(fields)})"
    return check


_JSON_TYPES = {"integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
               "float": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
               "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
               "string": lambda v: isinstance(v, str), "boolean": lambda v: isinstance(v, bool),
               "array": lambda v: isinstance(v, list), "tuple": lambda v: isinstance(v, list),
               "dict": lambda v: isinstance(v, dict), "object": lambda v: isinstance(v, dict)}


def tool_call(name_field: str = "name", args_field: str = "arguments", spec_key: str = "function") -> Check:
    """The call in `data` must fit one of the function specs in the record's meta[spec_key] (a list of
    {"name", "parameters": {"properties", "required"}}): a known function name, every required parameter present,
    no parameter the function does not have, and each value of the declared JSON type. It cannot tell whether
    the values are the right ones for the request, only whether the call could be made at all."""

    def check(rec: Record, data: dict) -> Optional[str]:
        specs = {f.get("name"): f for f in rec.meta.get(spec_key) or []}
        name, args = data.get(name_field), data.get(args_field)
        if name not in specs:
            return f"{name_field}={name!r} is not one of the available functions"
        if not isinstance(args, dict):
            return f"{args_field} must be an object"
        params = (specs[name].get("parameters") or {})
        props = params.get("properties") or {}
        miss = [k for k in params.get("required") or [] if k not in args]
        if miss:
            return f"missing required parameter(s): {', '.join(miss)}"
        for k, v in args.items():
            if k not in props:
                return f"unknown parameter {k!r}"
            t = props[k].get("type")
            if t in _JSON_TYPES and not _JSON_TYPES[t](v):
                return f"parameter {k!r} should be {t}, got {type(v).__name__}"
        return None

    check.__name__ = "tool_call"
    return check


def check_from_spec(spec: dict) -> Check:
    """Build a check from JSON, for CLI and workload files:
    {"type": "grounded", "fields": [...]} | {"type": "one_of", "field": f, "values": [...]}
    | {"type": "matches", "field": f, "pattern": p} | {"type": "in_range", "field": f, "min": a, "max": b}
    | {"type": "required", "fields": [...]} | {"type": "tool_call", "name_field": f, "args_field": f, "spec_key": k}"""
    t = spec.get("type")
    if t == "grounded":
        return grounded(*spec["fields"])
    if t == "one_of":
        return one_of(spec["field"], spec["values"])
    if t == "matches":
        return matches(spec["field"], spec["pattern"])
    if t == "in_range":
        return in_range(spec["field"], spec.get("min"), spec.get("max"))
    if t == "required":
        return required(*spec["fields"])
    if t == "tool_call":
        return tool_call(spec.get("name_field", "name"), spec.get("args_field", "arguments"),
                         spec.get("spec_key", "function"))
    raise ValueError(f"unknown check type {t!r}")


# ------------------------------------------------------------------- prompts
RULES = """Rules:
- Every record below is independent. Extract each one ONLY from its own text. Never copy a value from another record.
- Return exactly one object per record, with the record's id exactly as given.
- If a value is not stated in the record, use null where the schema allows it. Do not guess.
Return ONLY a JSON array, no prose:
[{"id": "<record id>", "data": {<fields matching the schema>}}]
"""

PLAIN_RULES = """Answer every numbered record. Write one line per record, in order, in the form
A[<number>]: <JSON object matching the schema>
"""


def build_prefix(instructions: str, schema: Schema, plain: bool = False) -> str:
    """The part of every request that does not change: instructions, schema, rules. It comes first so
    provider prompt caching can reuse it."""
    return (f"{instructions.strip()}\n\nOutput schema (JSON Schema) for each record:\n{schema.text()}\n\n"
            + (PLAIN_RULES if plain else RULES))


def build_prompt(prefix: str, recs: list[Record], texts: dict[str, str], *, plain: bool = False,
                 cache: bool = False, feedback: Optional[dict[str, str]] = None, attempt: int = 1) -> str:
    """`feedback` (retries): why the previous answer for a record was rejected. It goes after the record
    text, so the model can fix the problem instead of repeating it (as Instructor's re-ask does)."""
    feedback = feedback or {}

    def note(r: Record) -> str:
        why = feedback.get(r.id)
        return (f"\n(Attempt {attempt}. A previous answer for this record was rejected: {why}. "
                "Answer again from the text above.)") if why else ""

    if plain:
        body = "\n\n".join(f"Record[{i}]: {texts[r.id]}" for i, r in enumerate(recs, 1))
    else:
        body = "\n\n".join(f"### RECORD {r.id}\n{texts[r.id]}{note(r)}" for r in recs)
    suffix = f"\n{len(recs)} record(s):\n\n{body}\n"
    return CachedPrompt(prefix, suffix) if cache else prefix + suffix


def _json_span(text: str, open_ch: str, close_ch: str) -> Any:
    text = re.sub(r"```(?:json)?", "", text)
    a, b = text.find(open_ch), text.rfind(close_ch)
    if a == -1 or b <= a:
        raise ValueError("no JSON found")
    return json.loads(text[a: b + 1])


def parse_reply(text: str, ids: list[str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Parse a grouped reply. Returns ({id: data}, {id: why it failed}). An ID that appears twice is a
    failure for that record (which answer is right is unknown); IDs that were not sent are ignored."""
    want = set(ids)
    try:
        rows = _json_span(text, "[", "]")
        if not isinstance(rows, list):
            raise ValueError("not a list")
    except (ValueError, json.JSONDecodeError):
        return {}, {i: "unparseable reply" for i in ids}
    count: dict[str, int] = {}
    for row in rows:
        if isinstance(row, dict) and "id" in row:
            count[str(row["id"])] = count.get(str(row["id"]), 0) + 1
    ok: dict[str, Any] = {}
    bad: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        rid = str(row.get("id", ""))
        if rid not in want or rid in ok or rid in bad:
            continue
        if count[rid] > 1:
            bad[rid] = "duplicate id in reply"
        elif not isinstance(row.get("data"), dict):
            bad[rid] = "no data object"
        else:
            ok[rid] = row["data"]
    for i in ids:
        if i not in ok and i not in bad:
            bad[i] = "missing from reply"
    return ok, bad


_PLAIN_LINE = re.compile(r"^\s*A\[(\d+)\]\s*:\s*(.+?)\s*$", re.M)


def parse_plain(text: str, ids: list[str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Positional parse, as plain batch prompting does: answer n belongs to record n."""
    ok: dict[str, Any] = {}
    for m in _PLAIN_LINE.finditer(text):
        n = int(m.group(1))
        if 1 <= n <= len(ids) and ids[n - 1] not in ok:
            try:
                d = json.loads(m.group(2))
            except json.JSONDecodeError:
                continue
            if isinstance(d, dict):
                ok[ids[n - 1]] = d
    return ok, {i: "missing from reply" for i in ids if i not in ok}


# ------------------------------------------------------------------- results
@dataclass
class ExtractedRecord:
    id: str
    data: Optional[dict]
    status: str  # "ok" | "unresolved"
    route: str = ""  # "group" | "single" | "plain" | "compiled" | "dedup"
    attempts: int = 0  # model requests that included this record
    errors: list[str] = field(default_factory=list)  # why earlier attempts were rejected (and the last one, if unresolved)
    schema_valid: Optional[bool] = None  # final data matches the schema (None: no data)
    checks_passed: Optional[bool] = None  # final data passed every check (None: not run)
    tier: str = "primary"  # "primary" or "strong" (which backend produced the accepted data)
    candidate: Optional[dict] = None  # unresolved only: the last rejected data, for debugging. Never a result.

    @property
    def ok(self) -> bool:
        return self.status == "ok"


@dataclass
class ExtractionResult:
    records: dict[str, ExtractedRecord]
    ledger: Ledger
    wall_seconds: float = 0.0
    requests: list[dict] = field(default_factory=list)  # one entry per model request: phase, size, tier
    model_seconds: float = 0.0  # provider time on the critical path (requests in a phase run concurrently)

    @property
    def elapsed_seconds(self) -> float:
        """Wall clock, or provider latency plus local work when that is larger (simulated backends report
        latency without sleeping it)."""
        return max(self.wall_seconds, self.model_seconds + self.ledger.local_seconds)

    def __iter__(self) -> Iterator[ExtractedRecord]:
        return iter(self.records.values())

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, rid: str) -> ExtractedRecord:
        return self.records[rid]

    @property
    def ok(self) -> list[ExtractedRecord]:
        return [r for r in self if r.ok]

    @property
    def unresolved(self) -> list[ExtractedRecord]:
        return [r for r in self if not r.ok]

    @property
    def retries(self) -> int:
        """Model requests made after the first attempt, for records that needed another try."""
        return sum(1 for q in self.requests if q["phase"] > 1)

    def data(self) -> dict[str, Optional[dict]]:
        return {r.id: r.data for r in self}

    def rows(self) -> list[dict]:
        return [asdict(r) for r in self]

    def summary(self) -> dict:
        L = self.ledger
        routes: dict[str, int] = {}
        for r in self:
            routes[r.route] = routes.get(r.route, 0) + 1
        return {
            "records": len(self), "ok": len(self.ok), "unresolved": len(self.unresolved),
            "schema_valid": sum(1 for r in self if r.schema_valid), "requests": len(self.requests),
            "retry_requests": self.retries, "routes": routes,
            "input_tokens": L.input_tokens, "cached_input_tokens": L.cached_input_tokens,
            "cache_write_tokens": sum(c.cache_write_tokens for c in L.calls),
            "output_tokens": L.output_tokens, "cost_usd": round(L.cost_usd, 6),
            "tokens_estimated": L.estimated, "wall_seconds": round(self.wall_seconds, 3),
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "local_seconds": round(L.local_seconds, 4),
        }


# ------------------------------------------------------------------- engine
def _key_fn(group_key) -> Callable[[Record], Hashable]:
    if group_key is None:
        return lambda r: None
    if callable(group_key):
        return group_key
    return lambda r: r.meta.get(group_key)


def _groups(recs: list[Record], texts: dict[str, str], key: Callable[[Record], Hashable], size: int,
            max_chars: int) -> list[list[Record]]:
    by_key: dict[Hashable, list[Record]] = {}
    for r in recs:
        by_key.setdefault(key(r), []).append(r)
    out: list[list[Record]] = []
    for members in by_key.values():
        cur: list[Record] = []
        chars = 0
        for r in members:
            n = len(texts[r.id])
            if cur and (len(cur) >= size or chars + n > max_chars):
                out.append(cur)
                cur, chars = [], 0
            cur.append(r)
            chars += n
        if cur:
            out.append(cur)
    return out


def call_all(backend: Callable, prompts: list[str], workers: int) -> list[Union[Completion, Exception]]:
    """Send independent prompts. Backends with `map` (batch APIs) get them all at once; others are called
    concurrently with `workers` threads. A call that raises gives its exception in place of a Completion."""
    if not prompts:
        return []
    if hasattr(backend, "map"):
        try:
            return list(backend.map(prompts))
        except Exception as e:  # noqa: BLE001
            return [e] * len(prompts)

    def one(p):
        try:
            return backend(p)
        except Exception as e:  # noqa: BLE001 - a failed request fails its records, not the run
            return e

    if workers <= 1 or len(prompts) == 1:
        return [one(p) for p in prompts]
    with ThreadPoolExecutor(min(workers, len(prompts))) as ex:
        return list(ex.map(one, prompts))


def extract(
    records: Iterable[Union[Record, dict]],
    instructions: str,
    schema: Any,
    backend: Callable,
    *,
    checks: Iterable[Check] = (),
    max_batch: int = 16,
    max_group_chars: int = 40_000,
    group_key: Union[None, str, Callable[[Record], Hashable]] = None,
    retries: int = 2,
    retry_batch: int = 1,
    retry_backend: Optional[Callable] = None,
    strong_first: Optional[Callable[[Record], bool]] = None,
    workers: int = 8,
    validate: bool = True,
    plain: bool = False,
    dedup: bool = False,
    cache: bool = False,
    compress: Optional[Callable[[str, str], str]] = None,
    compiled: Optional[Callable[[Record], Optional[dict]]] = None,
    id_key: str = "id",
    text_key: str = "text",
) -> ExtractionResult:
    """Extract `schema`-shaped data from every record. See the module docstring.

    records        Record objects or dicts with an id and a text field (`id_key`, `text_key`).
    schema         JSON Schema dict or Pydantic model class.
    backend        any carpool backend: a callable prompt -> Completion.
    checks         per-record checks, `check(record, data) -> None | reason`; applied to every attempt.
    max_batch      records per request (1 = one request per record).
    group_key      only records with the same key share a request (a meta field name or a function).
    retries        extra attempts for records that fail; `retry_batch` records per retry request.
    retry_backend  backend for retries (e.g. a stronger model). Default: `backend`.
    strong_first   records for which this returns True go straight to `retry_backend` (threshold routing).
    workers        concurrent requests per phase (ignored by backends with `map`, which batch them).
    validate       False: accept whatever parses, no retries (for baselines). Validity is still reported.
    plain          positional batch prompting with no ID binding (baseline; implies validate=False).
    dedup          records with identical text (and group key) are extracted once and the result copied.
    cache          mark the shared prefix for provider prompt caching (backends that support it).
    compress       `compress(text, instructions) -> shorter text`, first attempt only; retries and
                   checks always use the original text.
    compiled       `compiled(record) -> data | None`, tried before any model call; its answers are
                   validated like model answers and the model handles whatever it returns None for.
    """
    t_start = time.perf_counter()
    recs = as_records(records, id_key, text_key)
    sch = Schema(schema)
    checks = list(checks)
    if plain:
        validate = False
    key = _key_fn(group_key)
    strong = retry_backend or backend
    ledger = Ledger()
    out: dict[str, ExtractedRecord] = {r.id: ExtractedRecord(r.id, None, "unresolved") for r in recs}
    by_id = {r.id: r for r in recs}
    requests: list[dict] = []

    def judge(rec: Record, data: Any) -> tuple[Any, Optional[bool], Optional[bool], Optional[str]]:
        data, problems = sch.check(data)
        if problems:
            return data, False, None, "schema: " + "; ".join(problems[:3])
        for c in checks:
            try:
                why = c(rec, data)
            except Exception as e:  # noqa: BLE001 - a crashing check rejects, it does not crash the run
                why = f"check {getattr(c, '__name__', 'check')} raised {type(e).__name__}"
            if why:
                return data, True, False, f"check: {why}"
        return data, True, True, None

    # 1. compiled code first
    pending: list[Record] = []
    t0 = time.perf_counter()
    for r in recs:
        got = None
        if compiled is not None:
            try:
                got = compiled(r)
            except Exception:  # noqa: BLE001 - crashing compiled code abstains
                got = None
        if got is not None:
            data, sv, cp, why = judge(r, got)
            if why is None:
                out[r.id] = ExtractedRecord(r.id, data, "ok", "compiled", 0, [], sv, cp, "code")
                continue
            out[r.id].errors.append(f"compiled code: {why}")
        pending.append(r)

    # 2. exact deduplication
    copies: dict[str, str] = {}  # copy id -> canonical id
    if dedup:
        first: dict[tuple, str] = {}
        uniq = []
        for r in pending:
            k = (key(r), r.text)
            if k in first:
                copies[r.id] = first[k]
            else:
                first[k] = r.id
                uniq.append(r)
        pending = uniq

    prefix = build_prefix(instructions, sch, plain)
    texts = {r.id: r.text for r in pending}
    if compress is not None:
        texts = {r.id: compress(r.text, instructions) for r in pending}
    ledger.local_seconds += time.perf_counter() - t0

    # 3. attempts: the first in groups, then retries of what failed
    attempts = 1 + (max(0, retries) if validate else 0)
    last_error: dict[str, str] = {}
    model_seconds = 0.0
    for phase in range(1, attempts + 1):
        if not pending:
            break
        t0 = time.perf_counter()
        if phase == 1:
            first_strong = [r for r in pending if strong_first and strong_first(r)]
            first_main = [r for r in pending if not (strong_first and strong_first(r))]
            batches = [(g, backend, "primary") for g in _groups(first_main, texts, key, max_batch, max_group_chars)]
            batches += [(g, strong, "strong") for g in _groups(first_strong, texts, key, max_batch, max_group_chars)]
        else:
            texts = {r.id: r.text for r in pending}  # retries see the original text
            batches = [(g, strong, "strong" if retry_backend else "primary")
                       for g in _groups(pending, texts, key, max(1, retry_batch), max_group_chars)]
        ledger.local_seconds += time.perf_counter() - t0
        replies: list = [None] * len(batches)
        phase_secs: list[float] = []
        for tier_backend in {id(b): b for _, b, _ in batches}.values():
            idx = [i for i, (_, b, _) in enumerate(batches) if b is tier_backend]
            prompts = [build_prompt(prefix, batches[i][0], texts, plain=plain, cache=cache,
                                    feedback=last_error if phase > 1 else None, attempt=phase) for i in idx]
            got = call_all(tier_backend, prompts, workers)
            for i, rep in zip(idx, got):
                replies[i] = rep
            secs = [r.seconds for r in got if isinstance(r, Completion)]
            if secs and hasattr(tier_backend, "map"):
                phase_secs.append(max(secs))  # one submission, processed together
            elif secs:
                lanes = [0.0] * max(1, min(workers, len(secs)))
                for x in sorted(secs, reverse=True):
                    lanes[lanes.index(min(lanes))] += x
                phase_secs.append(max(lanes))
        t0 = time.perf_counter()
        failed: list[Record] = []
        for (group, _b, tier), rep in zip(batches, replies):
            ids = [r.id for r in group]
            requests.append({"phase": phase, "size": len(group), "tier": tier, "ok": not isinstance(rep, Exception)})
            if isinstance(rep, Exception):
                parsed, bad = {}, {i: f"request failed: {type(rep).__name__}: {str(rep)[:200]}" for i in ids}
            else:
                ledger.add(rep)
                parsed, bad = (parse_plain if plain else parse_reply)(rep.text, ids)
            for r in group:
                e = out[r.id]
                e.attempts += 1
                route = "plain" if plain else ("group" if len(group) > 1 else "single")
                if r.id in bad:
                    e.errors.append(f"attempt {phase}: {bad[r.id]}")
                    e.route, e.tier = route, tier
                    last_error[r.id] = bad[r.id]
                    failed.append(r)
                    continue
                data, sv, cp, why = judge(r, parsed[r.id])
                if why is None or not validate:
                    out[r.id] = ExtractedRecord(r.id, data, "ok", route, e.attempts, e.errors, sv, cp, tier)
                else:
                    e.errors.append(f"attempt {phase}: {why}")
                    last_error[r.id] = why
                    e.candidate, e.schema_valid, e.checks_passed, e.route, e.tier = data, sv, cp, route, tier
                    failed.append(r)
        pending = failed
        model_seconds += sum(phase_secs)  # backends within a phase are called one after the other
        ledger.local_seconds += time.perf_counter() - t0

    # 4. copies get their canonical record's result (validated against their own record)
    for cid, src in copies.items():
        s = out[src]
        e = ExtractedRecord(cid, s.data, s.status, "dedup", 0, list(s.errors), s.schema_valid, s.checks_passed, s.tier)
        if s.ok and validate:
            _, sv, cp, why = judge(by_id[cid], s.data)
            if why:  # the copy's own checks failed: never hand back the canonical record's data for it
                e.status, e.errors = "unresolved", e.errors + [f"dedup copy: {why}"]
                e.data, e.candidate, e.schema_valid, e.checks_passed = None, s.data, sv, cp
        out[cid] = e
    return ExtractionResult(out, ledger, time.perf_counter() - t_start, requests, model_seconds)


# ------------------------------------------------------------------- scoring
def same_value(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    if isinstance(a, str) and isinstance(b, str):
        return _norm(a) == _norm(b)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same_value(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_value(a[k], b[k]) for k in a)
    return a == b


def score(result: ExtractionResult, expected: dict[str, dict], fields: Optional[list[str]] = None) -> dict:
    """Compare results with known answers. A record is correct when every compared field matches (strings
    ignore case and spacing). Unresolved records count as not correct. Reports schema validity separately:
    the gap between `schema_valid` and `correct` is the part no schema can catch."""
    ids = [i for i in result.records if i in expected]
    correct, per_field, wrong = 0, {}, []
    for i in ids:
        r, gold = result.records[i], expected[i]
        fs = fields or list(gold)
        hits = {f: r.ok and r.data is not None and same_value(r.data.get(f), gold.get(f)) for f in fs}
        for f, h in hits.items():
            per_field[f] = per_field.get(f, 0) + int(h)
        if all(hits.values()):
            correct += 1
        else:
            wrong.append(i)
    n = len(ids)
    return {
        "n": n, "correct": correct, "accuracy": correct / n if n else None,
        "resolved": sum(1 for i in ids if result.records[i].ok),
        "unresolved": sum(1 for i in ids if not result.records[i].ok),
        "schema_valid": sum(1 for i in ids if result.records[i].schema_valid),
        "field_accuracy": {f: v / n for f, v in per_field.items()} if n else {},
        "wrong_ids": wrong,
    }


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

"""Workload files: one extraction job described in JSON, shared by `carpool extract`, `carpool replay`,
the rollout runner and the benchmark suite.

    {
      "name": "invoices",
      "instructions": "Extract the vendor, invoice number and total of each invoice.",
      "schema": {...JSON Schema...}            or "schema.json" (path relative to this file),
      "checks": [{"type": "grounded", "fields": ["vendor", "total"]}],
      "group_key": null,                        or a field of the records' meta
      "records": "records.jsonl",               JSONL: {"id": ..., "text": ..., "expected": {...}?}
      "id_key": "id", "text_key": "text",
      "provenance": {...}                       free-form: where the records came from
    }

`expected` answers are optional. Without them, quality can only be measured as "passed the checks" and the
replay planner says so.
"""
from __future__ import annotations

from .jsonl import lines as _jsonl_lines

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from .extract import Check, Record, as_records, check_from_spec


@dataclass
class Workload:
    name: str
    instructions: str
    schema: Any
    records: list[Record]
    checks: list[Check] = field(default_factory=list)
    check_specs: list[dict] = field(default_factory=list)
    group_key: Optional[str] = None
    provenance: dict = field(default_factory=dict)
    path: Optional[str] = None

    @property
    def expected(self) -> dict[str, dict]:
        return {r.id: r.expected for r in self.records if r.expected is not None}

    def subset(self, ids) -> "Workload":
        keep = set(ids)
        return Workload(self.name, self.instructions, self.schema, [r for r in self.records if r.id in keep],
                        self.checks, self.check_specs, self.group_key, self.provenance, self.path)


def read_jsonl(path: str) -> list[dict]:
    return [json.loads(l) for l in _jsonl_lines(Path(path).read_text())]


def load_workload(path: str, records: Optional[str] = None) -> Workload:
    p = Path(path)
    d = json.loads(p.read_text())
    base = p.parent
    schema = d["schema"]
    if isinstance(schema, str):
        schema = json.loads((base / schema).read_text())
    rec_path = records or d.get("records")
    if not rec_path:
        raise ValueError(f"{path}: no records file")
    rp = Path(rec_path) if records else base / rec_path
    recs = as_records(read_jsonl(str(rp)), d.get("id_key", "id"), d.get("text_key", "text"))
    specs = d.get("checks", [])
    return Workload(d.get("name", p.stem), d["instructions"], schema, recs, [check_from_spec(c) for c in specs],
                    specs, d.get("group_key"), d.get("provenance", {}), str(p))


def make_extract_backend(spec: str, workload: Workload, **mock_kw) -> Callable:
    """`mock` / `mock:<model>` builds a MockLLM from the records' expected answers; anything else goes to
    `carpool.backends.make_backend`."""
    if spec == "mock" or spec.startswith("mock:"):
        from .mockllm import mock_from_records

        model = spec.split(":", 1)[1] if ":" in spec else "mock-large"
        return mock_from_records(workload.records, model=model, **mock_kw)
    from .backends import make_backend

    return make_backend(spec)

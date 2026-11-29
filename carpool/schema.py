"""Output schemas for structured extraction. Stdlib only.

A schema is either a JSON Schema dict (the subset below) or a Pydantic model class, if Pydantic is installed.
Validation says whether a result has the right *shape*. It says nothing about whether the values are *true*:
a well-formed invoice total can still be the wrong number. Keep the two apart (see `carpool.extract.score`).

Supported JSON Schema keywords: type (incl. lists such as ["string", "null"]), enum, const, properties,
required, additionalProperties (bool or schema), items, minItems, maxItems, minLength, maxLength, pattern,
minimum, maximum, exclusiveMinimum, exclusiveMaximum, format ("date", "date-time", "email"), anyOf, oneOf,
allOf, and local $ref ("#/$defs/..." or "#/definitions/...").
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any, Callable, Optional

_TYPES: dict[str, Callable[[Any], bool]] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "null": lambda v: v is None,
}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _fmt_ok(fmt: str, v: str) -> bool:
    try:
        if fmt == "date":
            return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)) and bool(date.fromisoformat(v))
        if fmt == "date-time":
            return bool(datetime.fromisoformat(v.replace("Z", "+00:00")))
        if fmt == "email":
            return bool(_EMAIL.match(v))
    except ValueError:
        return False
    return True  # unknown formats are annotations, as in JSON Schema


def _resolve(ref: str, root: dict) -> dict:
    if not ref.startswith("#/"):
        raise ValueError(f"only local $ref is supported, got {ref!r}")
    node: Any = root
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def validate(value: Any, schema: dict, path: str = "$", root: Optional[dict] = None) -> list[str]:
    """Return a list of problems ("$.total: expected number, got string"); empty means valid."""
    root = root if root is not None else schema
    if "$ref" in schema:
        return validate(value, _resolve(schema["$ref"], root), path, root)
    errs: list[str] = []
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_TYPES.get(x, lambda v: True)(value) for x in types):
            return [f"{path}: expected {' or '.join(types)}, got {_name(value)}"]
    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: does not match {schema['pattern']!r}")
        if "format" in schema and not _fmt_ok(schema["format"], value):
            errs.append(f"{path}: not a valid {schema['format']}")
    if _TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errs.append(f"{path}: above maximum {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errs.append(f"{path}: must be > {schema['exclusiveMinimum']}")
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            errs.append(f"{path}: must be < {schema['exclusiveMaximum']}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value:
                errs.append(f"{path}.{k}: required")
        for k, v in value.items():
            if k in props:
                errs += validate(v, props[k], f"{path}.{k}", root)
            else:
                extra = schema.get("additionalProperties", True)
                if extra is False:
                    errs.append(f"{path}.{k}: not allowed")
                elif isinstance(extra, dict):
                    errs += validate(v, extra, f"{path}.{k}", root)
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errs.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errs.append(f"{path}: more than {schema['maxItems']} items")
        if isinstance(schema.get("items"), dict):
            for i, v in enumerate(value):
                errs += validate(v, schema["items"], f"{path}[{i}]", root)
    for sub in schema.get("allOf", []):
        errs += validate(value, sub, path, root)
    if "anyOf" in schema and not any(not validate(value, s, path, root) for s in schema["anyOf"]):
        errs.append(f"{path}: matches none of anyOf")
    if "oneOf" in schema and sum(not validate(value, s, path, root) for s in schema["oneOf"]) != 1:
        errs.append(f"{path}: must match exactly one of oneOf")
    return errs


def _name(v: Any) -> str:
    for n, f in _TYPES.items():
        if n != "number" and f(v):
            return n
    return "number" if _TYPES["number"](v) else type(v).__name__


class Schema:
    """One output schema: its JSON Schema (sent to the model) and a validator.

    `Schema(dict)` uses the built-in validator. `Schema(PydanticModel)` uses the model's own JSON Schema and
    `model_validate`, and returns plain dicts (`model_dump()`), so results look the same either way."""

    def __init__(self, spec: Any):
        self.model = None
        if isinstance(spec, Schema):
            self.json, self.model = spec.json, spec.model
        elif isinstance(spec, dict):
            self.json = spec
        elif hasattr(spec, "model_json_schema") and hasattr(spec, "model_validate"):
            self.model, self.json = spec, spec.model_json_schema()
        else:
            raise TypeError("schema must be a JSON Schema dict or a Pydantic model class")

    @property
    def fields(self) -> list[str]:
        return list(self.json.get("properties", {}))

    def text(self) -> str:
        return json.dumps(self.json, sort_keys=True, ensure_ascii=False)

    def check(self, data: Any) -> tuple[Any, list[str]]:
        """Return (normalised data, problems). With Pydantic, coercions it applies are kept."""
        if self.model is not None:
            try:
                return self.model.model_validate(data).model_dump(mode="json"), []
            except Exception as e:  # noqa: BLE001 - pydantic.ValidationError, without importing pydantic
                errs = getattr(e, "errors", None)
                if callable(errs):
                    return data, [f"$.{'.'.join(str(x) for x in d.get('loc', ()))}: {d.get('msg')}" for d in errs()]
                return data, [str(e)]
        return data, validate(data, self.json)

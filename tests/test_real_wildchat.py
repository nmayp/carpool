"""The WildChat converter, offline, on rows shaped like the datasets server's."""
import importlib.util
import json
from pathlib import Path

from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("real_wildchat", ROOT / "bench/suite/real_wildchat.py")
rw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rw)


def turn(role, text, **kw):
    return dict({"role": role, "content": text, "toxic": False, "redacted": False, "country": "Nowhere",
                 "hashed_ip": "abc", "state": "X", "header": {}}, **kw)


def row(i, turns, **kw):
    return dict({"conversation_hash": f"{i:032x}", "model": "gpt-3.5-turbo-0613", "timestamp": "2023-10-29T13:44:20Z",
                 "language": "English", "toxic": False, "redacted": False, "conversation": turns}, **kw)


ROWS = [
    row(0, [turn("user", "hi"), turn("assistant", "hello")]),
    row(1, [turn("user", "a b question"), turn("assistant", "ans"), turn("user", "more"), turn("assistant", "ok")]),
    row(2, [turn("user", "bonjour"), turn("assistant", "salut")], language="French"),
    row(3, [turn("user", "bad"), turn("assistant", "x")], toxic=True),
    row(4, [turn("user", "pii"), turn("assistant", "x", redacted=True)]),
    row(5, [turn("user", "unanswered")]),
    row(6, [turn("user", "u" * 9000), turn("assistant", "x")]),
]


def test_usable_applies_the_filters_and_drops_personal_fields():
    kept = [rw.usable(r) for r in ROWS]
    assert [k is not None for k in kept] == [True, True, False, False, False, False, False]
    assert all(set(t) == {"role", "content"} for t in kept[0] + kept[1])


def test_build_files_are_valid_workloads_and_usage_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(rw, "OUT", tmp_path)
    monkeypatch.setattr(rw, "hf", lambda off, length=100: {"num_rows_total": 100000,
                        "rows": [{"row": r} for r in ROWS][:length]})
    rw.main(pages=2, seed=1)
    m = json.loads((tmp_path / "manifest.json").read_text())
    assert m["provenance"]["license"] == "ODC-BY 1.0" and set(m["sha256"]) == {"usage.jsonl", "convos.jsonl", "triage.jsonl"}
    # one physical line per record even with U+2028 in the text (carpool reads JSONL with splitlines())
    lines = (tmp_path / "usage.jsonl").read_text().splitlines()
    assert all(json.loads(l) for l in lines) and len(lines) == m["counts"]["usage"]
    w = load_workload(str(tmp_path / "triage.json"))
    assert w.records and w.checks and w.provenance["labels"].startswith("none")
    convos = [json.loads(l) for l in (tmp_path / "convos.jsonl").read_text().splitlines()]
    assert all(c["messages"][-1]["role"] == "user" for c in convos)

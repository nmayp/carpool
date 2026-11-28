"""The CUAD converter, offline, on a tiny fixture shaped like CUAD_v1.json."""
import importlib.util
import json
from pathlib import Path

from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("real_cuad", ROOT / "bench/suite/real_cuad.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


def contract(title, ctx, answers):
    qas = []
    for label in rc.FIELDS.values():
        found = [{"text": t, "answer_start": ctx.index(t)} for lbl, t in answers if lbl == label]
        qas.append({"id": f"{title}__{label}", "answers": found, "is_impossible": not found})
    return {"title": title, "paragraphs": [{"context": ctx, "qas": qas}]}


def fixture():
    out = []
    for i in range(8):
        ctx = (f"SUPPLY AGREEMENT {i}\nThis agreement is made on June {i + 1}, 2012 between A and B. " + "filler text. " * 400
               + "This Agreement shall be governed by the laws of the State of Texas. " + "more filler. " * 100)
        out.append(contract(f"c{i}", ctx, [("Document Name", f"SUPPLY AGREEMENT {i}"),
                                           ("Agreement Date", f"June {i + 1}, 2012"),
                                           ("Governing Law", "This Agreement shall be governed by the laws of the State of Texas.")]))
    return out


def test_make_record_gold_inside_and_outside_window():
    c = fixture()[0]["paragraphs"][0]
    sp = rc.spans(c)
    front = rc.make_record(c["context"], sp, 0)
    assert front["expected"]["document_name"] == "SUPPLY AGREEMENT 0"
    assert front["expected"]["governing_law"] is None          # clause lies outside the window
    assert front["expected"]["effective_date"] is None         # no annotation
    gl = sp["governing_law"][0][0]
    back = rc.make_record(c["context"], sp, gl - 500)
    assert back["expected"]["governing_law"].startswith("This Agreement shall be governed")
    assert back["expected"]["document_name"] is None


def test_make_record_skips_span_cut_by_window_edge():
    c = fixture()[0]["paragraphs"][0]
    sp = rc.spans(c)
    gl = sp["governing_law"][0][0]
    assert rc.make_record(c["context"], sp, gl + 10) is None   # window starts inside the annotated span


def test_build_and_workload_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "OUT", tmp_path)
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps({"data": fixture()}))
    rc.main(str(raw), n=4, seed=1)
    w = load_workload(str(tmp_path / "workload.json"))
    assert len(w.records) == 4
    assert w.provenance["license"] == "CC BY 4.0" and w.provenance["source_sha256"]
    assert all(set(r.expected) == set(rc.FIELDS) for r in w.records)
    assert [c.__name__ for c in w.checks] == ["grounded(document_name, agreement_date, effective_date, governing_law)"]
    # the gold answers are verbatim in their own excerpt, so the grounded check accepts them
    for r in w.records:
        assert w.checks[0](r, r.expected) is None

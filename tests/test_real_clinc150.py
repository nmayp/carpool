"""The CLINC150 converter, offline, on a tiny fixture."""
import importlib.util
from pathlib import Path

from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("real_clinc150", ROOT / "bench/suite/real_clinc150.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

LABELS = ["alarm", "weather", "oos", "yes"]
ROWS = [{"text": f"q{i}", "intent": i % 4} for i in range(200)]


def test_select_keeps_the_out_of_scope_share_and_is_deterministic():
    a = rc.build(ROWS, LABELS, n=40, oos_share=0.25, seed=3)
    b = rc.build(ROWS, LABELS, n=40, oos_share=0.25, seed=3)
    assert a == b and len(a) == 40
    assert sum(r["expected"]["intent"] == "oos" for r in a) == 10
    assert len({r["text"] for r in a}) == 40                 # no row drawn twice
    assert a[0]["id"] == "clinc-000"


def test_workload_file_accepts_gold_labels(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "OUT", tmp_path)
    monkeypatch.setattr(rc, "hf", lambda off, length=100: {
        "features": [{"name": "text"}, {"name": "intent", "type": {"names": LABELS}}],
        "num_rows_total": len(ROWS), "rows": [{"row": r} for r in ROWS[off:off + length]]})
    rc.main(n=40, seed=3)
    w = load_workload(str(tmp_path / "workload.json"))
    assert len(w.records) == 40 and w.provenance["license"] == "CC BY 3.0"
    assert w.schema["properties"]["intent"]["enum"] == LABELS
    assert all(w.checks[0](r, r.expected) is None for r in w.records)
    assert w.checks[0](w.records[0], {"intent": "made_up"}) is not None

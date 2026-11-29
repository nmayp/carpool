import json
from pathlib import Path

import pytest

from carpool.board import board, make_submission, validate
from carpool.cli import main
from carpool.replay import mock_backends, parse_plan, replay
from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def rep():
    w = load_workload(str(ROOT / "bench/suite/data/tickets/workload.json"))
    return replay(w, [parse_plan("grouped"), parse_plan("grouped+dedup")], mock_backends(w))


def test_submission_drops_ids_and_validates(rep):
    sub = make_submission(rep, task="triage", kind="classification", data="synthetic", by="tester")
    assert validate(sub) == []
    blob = json.dumps(sub)
    assert not any(r.startswith("t-") for row in rep["rows"] for r in row["regressions"] if r in blob.split('"'))
    assert all(isinstance(r["regressions"], int) for r in sub["rows"])
    assert "workload_file" not in blob
    with pytest.raises(ValueError):
        make_submission(rep, task="x", kind="poetry", data="d", by="b")
    bad = dict(sub, rows=[dict(sub["rows"][0], regressions=["t-001"])])
    assert any("count" in e for e in validate(bad))


def test_board_renders_and_check_fails_on_bad_files(rep, tmp_path):
    sub = make_submission(rep, task="triage", kind="classification", data="synthetic", by="tester")
    (tmp_path / "a.json").write_text(json.dumps(sub))
    md, errs = board(str(tmp_path))
    assert errs == [] and "| triage | classification | synthetic |" in md
    (tmp_path / "b.json").write_text(json.dumps({"format": "nope"}))
    assert main(["board", str(tmp_path), "--check"]) == 1


def test_cli_submit_and_committed_board_is_valid(rep, tmp_path):
    (tmp_path / "r.json").write_text(json.dumps(rep))
    out = tmp_path / "s.json"
    main(["submit", str(tmp_path / "r.json"), "--task", "t", "--kind", "classification", "--data", "synthetic",
          "--by", "me", "--out", str(out)])
    assert validate(json.loads(out.read_text())) == []
    assert main(["board", str(ROOT / "results/community"), "--check"]) == 0

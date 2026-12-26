import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "bench" / "suite"


def load(name):
    spec = importlib.util.spec_from_file_location(f"suite_{name}", SUITE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_fixtures_are_reproducible(tmp_path, monkeypatch):
    gen = load("generate")
    monkeypatch.setattr(gen, "DATA", tmp_path)
    gen.main()
    for name in ("invoices", "tickets", "contracts", "agent-fanout", "lean-api"):
        fresh = (tmp_path / name / "records.jsonl").read_bytes()
        committed = (SUITE / "data" / name / "records.jsonl").read_bytes()
        assert fresh == committed, f"{name}: committed fixture differs from the generator's output"
        spec = json.loads((SUITE / "data" / name / "workload.json").read_text())
        assert spec["provenance"]["synthetic"] and spec["provenance"]["records_sha256"]
        assert "mock" in spec["provenance"]


def test_fixture_run_and_summary(tmp_path):
    run = load("run")
    assert run.main(["--mode", "fixture", "--workloads", "invoices,lean-api", "--out", str(tmp_path)]) == 0
    s = json.loads((tmp_path / "summary.json").read_text())
    assert [w["workload"] for w in s["workloads"]] == ["invoices", "lean-api"]
    md = (tmp_path / "SUMMARY.md").read_text()
    assert "**Simulated.**" in md and "grouped+compiled" in md
    rep = json.loads((tmp_path / "invoices.json").read_text())
    assert rep["mode"] == "fixture" and "hand-written stand-in" in rep["provenance"]["compiled"]
    assert rep["provenance"]["dataset"]["seed"] == 101 and rep["provenance"]["backends"]["primary"]["error_rate"]
    states = {(r["plan"], r["cache_state"]) for r in rep["rows"]}
    assert ("grouped+cache", "cold") in states and ("grouped+cache", "warm") in states


def test_live_mode_estimates_and_waits(tmp_path, capsys):
    run = load("run")
    args = ["--mode", "live", "--backend", "anthropic:claude-haiku-5-5", "--prices",
            str(SUITE / "prices.anthropic.json"), "--workloads", "tickets", "--out", str(tmp_path / "live")]
    assert run.main(args) == 2
    assert "nothing sent" in capsys.readouterr().out and not (tmp_path / "live").exists()
    with pytest.raises(SystemExit, match="above --budget"):
        run.main(args + ["--budget", "0.0001"])

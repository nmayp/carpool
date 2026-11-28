import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from carpool.cli import main
from carpool.drift import check, compare_replays
from carpool.replay import mock_backends, parse_plan, replay
from carpool.rollout import Policy, PolicyStore
from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def run_line(days_ago, arm, unresolved, passed, n=100, cost=0.1):
    ts = (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"type": "run", "ts": ts, "workflow": "inv", "arm": arm, "plan": "grouped", "records": n,
            "ok": n - unresolved, "unresolved": unresolved, "checks_passed": passed, "cost_usd": cost,
            "record_ids": [f"{arm}{days_ago}-{i}" for i in range(n)]}


def test_realized_drift_is_flagged_against_history_and_control(tmp_path):
    log = tmp_path / "r.jsonl"
    lines = [run_line(20, "policy", 1, 99), run_line(15, "policy", 0, 100), run_line(3, "policy", 9, 90),
             run_line(3, "control", 1, 99)]
    log.write_text("\n".join(json.dumps(l) for l in lines))
    rep = check(str(log), now=NOW)
    x = rep["workflows"]["inv"]
    assert rep["drift"] == ["inv"] and x["status"] == "drift"
    assert any("previous period" in f for f in x["findings"]) and any("control arm" in f for f in x["findings"])
    quiet = tmp_path / "q.jsonl"
    quiet.write_text("\n".join(json.dumps(l) for l in [run_line(20, "policy", 1, 99), run_line(3, "policy", 1, 99)]))
    assert check(str(quiet), now=NOW)["drift"] == []
    small = tmp_path / "s.jsonl"
    small.write_text(json.dumps(run_line(2, "policy", 5, 5, n=10)))
    assert check(str(small), now=NOW)["workflows"]["inv"]["status"] == "too few records"


def test_replay_drift_and_disable(tmp_path):
    w = load_workload(str(ROOT / "bench/suite/data/invoices/workload.json"))
    source = replay(w, [parse_plan("grouped")], mock_backends(w))
    (tmp_path / "source.json").write_text(json.dumps(source))
    assert compare_replays(source, source, "grouped")["drift"] is False
    spec = json.loads((ROOT / "bench/suite/data/invoices/workload.json").read_text())
    spec["records"] = str(ROOT / "bench/suite/data/invoices/records.jsonl")
    spec["provenance"]["mock"]["large"].update({"crowding": 0.05, "undetectable": 1.0})  # grouping got worse
    (tmp_path / "fresh.json").write_text(json.dumps(spec))
    store = PolicyStore(str(tmp_path / "p.json"))
    store.set(Policy("inv", "grouped", 20))
    code = main(["drift", "replay", str(tmp_path / "fresh.json"), "--workflow", "inv", "--store", str(tmp_path / "p.json"),
                 "--source", str(tmp_path / "source.json"), "--backend", "mock", "--sample", "100", "--yes",
                 "--disable-on-drift", "--json", str(tmp_path / "d.json")])
    rep = json.loads((tmp_path / "d.json").read_text())
    assert code == 3 and rep["drift"] and not store.get("inv").enabled
    assert store.get("inv").disabled_reason.startswith("drift:")


def test_cli_check_exit_codes(tmp_path):
    log = tmp_path / "r.jsonl"
    log.write_text("")
    assert main(["drift", "check", "--log", str(log)]) == 0

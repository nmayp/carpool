"""Offline flows. The fake Claude runs in a temporary project and never contacts a provider."""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from carpool import code, experiment, insights, savings
from carpool.cli import main
from tests.test_code import FAKE, box, calls, check_command
from tests.test_savings import call, jsonl, prompt


@pytest.fixture
def local(box, monkeypatch):
    for k in (code.CACHE_5M, "CLAUDE_CODE_PROMPT_CACHE_TTL", "DISABLE_PROMPT_CACHING"):
        monkeypatch.delenv(k, raising=False)
    exe = box["project"].parent / "claude"
    exe.write_text(f"#!{sys.executable}\n" + FAKE)
    exe.chmod(0o700)
    monkeypatch.setenv("PATH", str(exe.parent) + os.pathsep + os.environ["PATH"])
    return box


def test_run_trial_no_copies_no_text_and_stop(local, capsys, monkeypatch):
    assert not experiment.snapshot()
    assert main(["experiment", "start", "--sessions", "4"]) == 0
    monkeypatch.setattr(experiment.saving_holdout, "assign", lambda salt, index: index == "1")
    with pytest.raises(SystemExit, match="already exists"):
        main(["experiment", "start"])
    for _ in range(2):
        assert main(["code", "one PRIVATE", "two", "--check", check_command(local)]) == 0
    c = calls(local)
    assert len(c) == 4 and [x["cache_5m"] for x in c] == [None, None, "1", "1"]
    settings = [json.loads(code.flag_value(x["args"], "--settings")) for x in c]
    assert settings[0] == settings[1] == {"env": {code.CACHE_5M: "0"}}  # control: client default, pinned
    assert all("permissions" in s for s in settings[2:])
    data = experiment.snapshot()
    assert [r["arm"] for r in data["sessions"]] == ["control", "carpool"]
    assert "PRIVATE" not in json.dumps(data) and "salt" not in data
    for row in data["sessions"]:
        assert row["outcome"]["usd"] == pytest.approx(.07)
        assert row["outcome"]["accepted"] == row["outcome"]["attempted"] == 2
    assert main(["experiment", "stop"]) == 0
    assert main(["code", "three"]) == 0
    capsys.readouterr()
    assert main(["experiment", "results", "--export", "counts.json", "--html", "report.html", "--json"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["cost_result"] == "inconclusive" and first["reason"] == "Enrollment stopped early."
    assert first["arms"]["control"]["usd_per_accepted"] == pytest.approx(.035)
    assert "Shared chat experiment" in (local["project"] / "report.html").read_text()
    raw = (local["project"] / "counts.json").read_text()
    assert all(x not in raw for x in ("PRIVATE", "salt", "claude", "my project", "check_script"))
    with pytest.raises(SystemExit, match="permanent"):
        main(["experiment", "delete"])
    assert main(["experiment", "delete", "--yes"]) == 0
    assert not experiment.snapshot()
    capsys.readouterr()
    assert main(["experiment", "results", "--from-file", "counts.json", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == first


def test_checks_and_repair_costs_included(local):
    experiment.start(4)
    check = check_command(local)
    assert main(["code", "BREAK", "--check", check]) == 0
    assert main(["code", "STUBBORN", "not sent", "--check", check]) == 1
    first, second = [r["outcome"] for r in experiment.snapshot()["sessions"]]
    assert first["usd"] == pytest.approx(.07) and first["accepted"] == first["retries"] == 1
    assert second["usd"] == pytest.approx(.07) and second["accepted"] == 0
    assert not second["complete"] and second["attempted"] == second["retries"] == 1
    result = code.log_report(code.latest_transcript(local["project"]))
    assert result["dollars"] is None and result["outcome"]["failed"] == 1


def test_trial_ignores_overrides_and_profiles(local, monkeypatch):
    experiment.start(4)
    for profile in ("safe", "balanced", "aggressive"):
        assert main(["code", "x", "--profile", profile, "--check", check_command(local)]) == 0
    with pytest.raises(SystemExit, match="requires --check"):
        main(["code", "x", "--profile", "aggressive"])
    with pytest.raises(SystemExit, match="profile or"):
        main(["code", "x", "--profile", "safe", "--cheap"])
    c = calls(local)
    assert ["--settings" in x["args"] for x in c] == [False, True, True]
    assert ["low" in x["args"] for x in c] == [False, False, True]
    assert main(["code", "x", "--no-trim"]) == 0
    assert main(["code", "x", "--", "--model", "custom"]) == 0
    assert main(["code", "a", "b", "--max-per-chat", "1"]) == 0
    monkeypatch.setenv(code.CACHE_5M, "0")
    assert main(["code", "other"]) == 0
    assert code.last_run()["cache"] == "environment override"
    assert experiment.snapshot()["sessions"] == []


def test_concurrent_reservations_capped_and_stale_writes_ignored(box):
    experiment.start(8)
    with ThreadPoolExecutor(max_workers=5) as pool:
        tickets = [t for t in pool.map(experiment.reserve, [1] * 14) if t]
    assert sorted(t[1] for t in tickets) == list(range(8))
    assert "Unfinished" in experiment.results(experiment.snapshot())["reason"]
    experiment.stop(delete=True)
    experiment.start(4)
    experiment.finish(tickets[0], {"chats": [{}]}, 0)
    assert experiment.snapshot()["sessions"] == []


def sample(ratio=1):
    return {"format": experiment.FORMAT, "target": 30, "stopped": False, "sessions": [
        {"arm": "control" if i % 2 else "carpool", "tasks": 2, "outcome": {
            "usd": (i // 2 + 20) / 100 * (1 if i % 2 else ratio), "seconds": 2, "complete": True,
            "completed": 2, "attempted": 2, "accepted": 2 if i % 2 else None, "retries": 0}} for i in range(30)]}


@pytest.mark.parametrize("ratio,expected", [(1.4, "higher cost"), (1, "inconclusive"), (.6, "lower cost")])
def test_controlled_outcomes(ratio, expected):
    report = experiment.results(sample(ratio))
    assert report["cost_result"] == expected
    assert report["estimate"]["saving_pct"] == pytest.approx((1 - ratio) * 100)
    assert report["arms"]["carpool"]["usd_per_accepted"] is None
    assert report["arms"]["control"]["usd_per_accepted"] == pytest.approx(.135)


@pytest.mark.parametrize("controls", [14, 16])
def test_identical_costs_with_unequal_arm_sizes_are_inconclusive(controls):
    data = sample()
    for i, row in enumerate(data["sessions"]):
        row["arm"] = "control" if i < controls else "carpool"
        row["outcome"]["usd"] = 0.07
    report = experiment.results(data)
    assert report["cost_result"] == "inconclusive"
    assert report["estimate"]["saving_pct"] == 0
    assert report["estimate"]["low_pct"] <= 0 <= report["estimate"]["high_pct"]


def test_missing_costs_unavailable_stats_and_rejected_fields(monkeypatch):
    data = sample()
    def missing(*args, **kwargs):
        raise ImportError
    monkeypatch.setattr(experiment.saving_holdout, "estimate_saving", missing)
    assert "extra" in experiment.results(data)["reason"]
    data["sessions"][0]["outcome"]["usd"] = None
    report = experiment.results(data)
    assert "missing costs" in report["reason"] and report["arms"]["carpool"]["usd_per_task"] is None
    data["sessions"][0]["outcome"]["usd"] = float("nan")
    with pytest.raises(ValueError):
        experiment.results(data)
    with pytest.raises(ValueError):
        experiment.results({**sample(), "prompt": "private"})


def test_demo_html_safe_and_no_overwrite(box, capsys):
    assert main(["savings", "--demo", "--json", "--html", "demo.html"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["demo"] and result["usage"]["write_5m"] == 56000
    assert result["cache_scenario"]["extra_usd_at_1h"] == pytest.approx(.084)
    assert "Synthetic example" in (box["project"] / "demo.html").read_text()
    with pytest.raises(SystemExit, match="exists"):
        main(["savings", "--demo", "--html", "demo.html"])
    assert "<script>" not in insights.page("<script>", "test <script>", {})
    with pytest.raises(SystemExit):
        main(["savings", "--latest", "--demo"])
    assert not code.state_path().exists()


def test_month_skips_old_broken_and_subagent_logs(local, capsys):
    assert main(["code", "x"]) == 0
    proj = code.project_dir(local["project"])
    old = jsonl(proj / "old.jsonl", call("a", 3, 10, 0, 5))
    os.utime(old, (0, 0))
    (proj / "subagents").mkdir()
    jsonl(proj / "subagents" / "agent.jsonl", call("b", 3, 10, 0, 5))
    jsonl(proj / "broken.jsonl", {"type": "user", "message": "unknown"})
    capsys.readouterr()
    assert main(["savings", "--month", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["skipped"] == data["conversations"] == 1 and data["usage"]["calls"] == 3
    assert savings.month(proj, time.time() + 10)["usage"] is None


def test_unknown_ttl_changed_fields_and_missing_cost(tmp_path):
    e = call("a", 3, 10, 0, 5)
    path = jsonl(tmp_path / "chat.jsonl", prompt("short"), e)
    report = savings.report(path)
    assert report["usage"]["write_unknown"] == 10 and report["cache_scenario"] is None
    chat = {"transcript": str(path), "done": 1, "failed": 0, "redone": 0, "tasks": 1, "cost_missing": True}
    record = {"chats": [chat], "trim": True, "cache": "5m"}
    e["message"]["usage"]["cache_creation"] = {"ephemeral_1h_input_tokens": 10}
    jsonl(path, e)
    text = code.savings_report(record)
    assert "despite the 5m request" in text and "list price · unknown" in text
    for usage in ({"new_usage": 300}, {"input_tokens": -1, "output_tokens": 20}):
        e["message"]["usage"] = usage
        jsonl(path, e)
        with pytest.raises(ValueError):
            savings.report(path)
        assert code.chat_estimates(record)[0]["result"]["usage"] is None
    path.unlink()
    assert "unavailable" in code.savings_report(record)


def test_install_uninstall_and_doctor_are_local(local, capsys):
    assert main(["install"]) == 0
    assert insights.diagnostics()["User MCP"] == "configured"
    from carpool import code as _code
    status_md = _code.config_dir() / "commands" / "carpool" / "status.md"
    assert "!`carpool plan --now $ARGUMENTS`" in status_md.read_text()  # /carpool:status without the plugin
    assert main(["status", "--json"]) == 0
    assert main(["doctor"]) == 0
    assert "on PATH" in capsys.readouterr().out
    assert main(["uninstall"]) == 0
    assert not insights.diagnostics()["User skill"] and not status_md.exists()
    assert not (local["config"] / "calls.jsonl").exists()


def test_partial_usage_or_corrupt_tail_cannot_create_savings(tmp_path):
    a = call("a", 3, 10, 0, 5)
    b = call("b", 3, 10, 5, 6)
    incomplete = {"type": "assistant", "message": {"id": "b"}}
    path = jsonl(tmp_path / "log.jsonl", a, incomplete)
    with pytest.raises(ValueError, match="missing usage"):
        savings.report(path)
    jsonl(path, a, incomplete, b)
    assert savings.report(path)["usage"]["calls"] == 2  # usage arrived later in the same stream
    with path.open("a") as out:
        out.write('{"partial":')
    with pytest.raises(ValueError, match="incomplete transcript"):
        savings.report(path)
    del b["message"]["usage"]["cache_read_input_tokens"]
    with pytest.raises(ValueError, match="missing usage"):
        savings.report(jsonl(path, a, b))


def test_check_runs_even_if_claude_stops_writing_transcripts(box):
    import subprocess

    checks = iter([(0, ""), (1, "failed")])
    def runner(cmd, prompt):
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"type": "result", "total_cost_usd": .12}))

    record = code.run(["test"], runner=runner, check="test", check_runner=lambda: next(checks))
    chat = record["chats"][0]
    assert chat["failed"] == chat["check_failed"] == 1
    assert code.chat_estimates(record)[0]["result"]["outcome"]["cli_usd"] == .12
    assert "1 failed" in code.savings_report(record)


def test_empty_trial_status_and_project_isolation(box, monkeypatch):
    experiment.start(4)
    other = box["project"].parent / "other"
    other.mkdir()
    with monkeypatch.context() as m:
        m.chdir(other)
        assert not experiment.snapshot()
        assert experiment.reserve(1) is None
    assert experiment.snapshot()["sessions"] == []
    with pytest.raises(SystemExit, match="4 to 500"):
        main(["experiment", "start", "--sessions", "10000"])


def test_no_advice_for_low_data_or_missing_checks():
    data = sample()
    data.update(sessions=data["sessions"][:4], target=4)
    report = experiment.results(data)
    assert report["estimate"] is None and report["cost_result"] == "inconclusive"
    assert report["arms"]["carpool"]["accepted"] is None


def test_plugin_dir_loads_the_plugin_from_a_watched_folder(tmp_path):
    from carpool import setup

    claude = tmp_path / ".claude"
    claude.mkdir()
    (claude / "settings.json").write_text(json.dumps({"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/other"}, "model": "opus"}))
    setup.plugin_dir(claude, tmp_path / "carpool")
    setup.plugin_dir(claude, tmp_path / "carpool")  # twice: named once
    d = json.loads((claude / "settings.json").read_text())
    assert d["env"] == {"CLAUDE_CODE_PLUGIN_DIRS": os.pathsep.join(["/other", str(tmp_path / "carpool")]),
                        "CLAUDE_CODE_PLUGIN_DIR_WATCH": "1"} and d["model"] == "opus"
    setup.plugin_dir(claude, tmp_path / "carpool", remove=True)
    assert json.loads((claude / "settings.json").read_text())["env"] == {
        "CLAUDE_CODE_PLUGIN_DIRS": "/other", "CLAUDE_CODE_PLUGIN_DIR_WATCH": "1"}

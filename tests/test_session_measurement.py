import json
import subprocess
import sys

import pytest

from carpool.session import compare, measure


def jsonl(path, *events):
    path.write_text("\n".join(json.dumps(event) for event in events), encoding="utf-8")
    return path


def usage(inputs, outputs, cached=0):
    return {"input_tokens": inputs, "output_tokens": outputs, "cached_input_tokens": cached}


def token_count(total):
    return {"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": total}}}


def codex_exec(path, inputs, outputs=4):
    return jsonl(path, {"type": "thread.started", "thread_id": "private-thread"},
                 {"type": "item.completed", "item": {"text": "private reply"}},
                 {"type": "turn.completed", "usage": usage(inputs, outputs, 5)})


def test_codex_thread_uses_last_cumulative_total(tmp_path):
    first = token_count(usage(10, 4, 5))
    last = token_count({**usage(30, 8, 12), "reasoning_output_tokens": 3})
    log = jsonl(tmp_path / "codex.jsonl", {"type": "session_meta", "payload": {"id": "private-thread"}},
                {"type": "turn_context", "payload": {"model": "gpt-test", "cwd": "private-path"}},
                first, last, last)
    report = measure(log, "codex", "fix-01", {})
    assert report["source"] == "codex-thread"
    assert report["models"] == ["gpt-test"]
    assert report["usage"] == {"input_tokens": 30, "cached_input_tokens": 12, "cache_write_tokens": 0,
                               "output_tokens": 8, "total_tokens": 38, "uncached_plus_output_tokens": 26}
    assert "private-" not in json.dumps(report)
    jsonl(log, last, first)
    with pytest.raises(ValueError, match="went backwards"):
        measure(log, "codex", "fix-01", {})


def test_codex_exec_capture_rejects_joined_completions(tmp_path):
    log = codex_exec(tmp_path / "exec.jsonl", 25)
    report = measure(log, "codex", "fix", {}, model="gpt-test")
    assert report["usage"]["total_tokens"] == 29
    assert report["models"] == ["gpt-test"]
    with log.open("a", encoding="utf-8") as stream:
        stream.write("\n" + json.dumps({"type": "turn.completed", "usage": usage(50, 8)}))
    with pytest.raises(ValueError, match="one Codex exec capture"):
        measure(log, "codex", "fix", {})


def test_missing_usage_cannot_be_reported_as_zero_token_savings(tmp_path):
    log = jsonl(tmp_path / "empty-usage.jsonl", {"type": "turn.completed", "usage": usage(0, 0)})
    with pytest.raises(ValueError, match="no nonzero token usage"):
        measure(log, "codex", "fix", {})


def claude_message(message_id, outputs):
    return {"type": "assistant", "message": {
        "id": message_id, "model": "claude-test", "content": [{"text": "private text"}],
        "usage": {"input_tokens": 2, "cache_creation_input_tokens": 8,
                  "cache_read_input_tokens": 10, "output_tokens": outputs}}}


def test_claude_deduplicates_content_blocks_in_parent_and_subagent_logs(tmp_path):
    log = jsonl(tmp_path / "claude.jsonl", claude_message("m1", 1), claude_message("m1", 5))
    subagents = tmp_path / "claude" / "subagents"
    subagents.mkdir(parents=True)
    jsonl(subagents / "agent-id.jsonl", claude_message("m1", 3), claude_message("m2", 4))
    report = measure(log, "claude-code", "fix", {})
    assert report["usage"] == {"input_tokens": 40, "cached_input_tokens": 20, "cache_write_tokens": 16,
                               "output_tokens": 9, "total_tokens": 49, "uncached_plus_output_tokens": 29}
    assert "private" not in json.dumps(report)


def test_claude_uses_the_result_instead_of_counting_it_and_the_stream(tmp_path):
    result = {"type": "result", "result": "private answer", "session_id": "private-session",
              "total_cost_usd": 0.1, "modelUsage": {"claude-test": {}},
              "usage": {"input_tokens": 4, "cache_creation_input_tokens": 16,
                        "cache_read_input_tokens": 20, "output_tokens": 9}}
    stream = jsonl(tmp_path / "claude.jsonl", claude_message("m1", 5), result)
    result_path = tmp_path / "result.json"
    result_path.write_text(json.dumps(result, indent=2))
    report = measure(stream, "claude-code", "fix", {})
    assert report == measure(result_path, "claude-code", "fix", {})
    assert report["usage"]["total_tokens"] == 49
    assert "private" not in json.dumps(report)
    assert "usd" not in json.dumps(report)


def test_compare_pairs_by_task_and_reports_regressions_even_with_equal_pass_counts(tmp_path):
    baseline = codex_exec(tmp_path / "baseline.jsonl", 96)
    candidate = codex_exec(tmp_path / "candidate.jsonl", 46)

    def report(path, task, passed):
        return measure(path, "codex", task, {"tests": passed}, model="gpt-test")

    before = [report(baseline, "one", True), report(baseline, "two", False)]
    after = [report(candidate, "two", True), report(candidate, "one", False)]
    result = compare(before, after)
    assert result["baseline"]["accepted_tasks"] == result["candidate"]["accepted_tasks"] == 1
    assert result["quality"]["regressions"] == [{"task": "one", "check": "tests"}]
    assert result["quality"]["improvements"] == [{"task": "two", "check": "tests"}]
    assert result["total_token_savings_pct"] == 50
    assert result["tokens_per_accepted_task_savings_pct"] == 50
    with pytest.raises(ValueError, match="same task IDs"):
        compare(before, after[:1])
    with pytest.raises(ValueError, match="same check IDs"):
        compare(before, [{**after[0], "checks": {"lint": True}}, after[1]])
    unchecked = compare([measure(baseline, "codex", "one", {})], [measure(candidate, "codex", "one", {})])
    assert unchecked["quality"]["checked_tasks"] == 0
    assert unchecked["tokens_per_accepted_task_savings_pct"] is None


def test_session_cli_captures_failing_check_with_no_command_output_in_report(tmp_path):
    def cli(*args):
        return subprocess.run([sys.executable, "-m", "carpool.cli", "session", *args],
                              text=True, capture_output=True, timeout=30)

    check = cli("check", "behavior", "--", sys.executable, "-c", "print('private command output'); raise SystemExit(1)")
    assert check.returncode == 1
    assert json.loads(check.stdout) == {"behavior": False}
    assert "private command output" in check.stderr
    check_path = tmp_path / "check.json"
    check_path.write_text(check.stdout)
    log = codex_exec(tmp_path / "session.jsonl", 96)
    measured = cli("measure", str(log), "--client", "codex", "--task", "fix", "--check-result", str(check_path))
    assert measured.returncode == 0, measured.stderr
    assert json.loads(measured.stdout)["checks"] == {"behavior": False}
    assert "private" not in measured.stdout

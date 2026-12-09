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


def test_share_comparison_requires_matching_conditions_and_exports_only_counts(tmp_path):
    log = codex_exec(tmp_path / "private-session.jsonl", 96)
    before = measure(log, "codex", "private-task", {"private-check": True}, model="private-model",
                     revision="abc1234", effort="private-effort", cache="cold")
    after = {**before, "checks": {"private-check": False}}
    baseline, candidate = tmp_path / "before.json", tmp_path / "after.json"
    baseline.write_text(json.dumps(before))

    def share(report):
        candidate.write_text(json.dumps(report))
        return subprocess.run(
            [sys.executable, "-m", "carpool.cli", "session", "compare", "--share",
             "--baseline", str(baseline), "--candidate", str(candidate)],
            text=True, capture_output=True, timeout=30,
        )

    result = share(after)
    assert result.returncode == 0, result.stderr
    assert "| Total tokens | 100 | 100 |" in result.stdout
    assert "| Cache-read tokens | 5 | 5 |" in result.stdout
    assert "| Checks passed | 1/1 | 0/1 |" in result.stdout
    assert "Checks that regressed: 1" in result.stdout
    assert "1 cold" in result.stdout
    assert "private" not in result.stdout and "abc1234" not in result.stdout
    mismatch = share({**after, "conditions": {**after["conditions"], "cache": "warm"}})
    assert mismatch.returncode == 1 and not mismatch.stdout
    assert "cache condition label differs" in mismatch.stderr

    baseline.write_text(json.dumps({**before, "checks": {}}))
    unchecked = share({**after, "checks": {}})
    assert unchecked.returncode == 1 and not unchecked.stdout
    assert "quality checks for every pair" in unchecked.stderr


@pytest.mark.parametrize("client", ["claude-code", "codex"])
def test_status_cli_from_log_through_finished_comparison(tmp_path, client, monkeypatch):
    def cli(*args, stdin=None, expected=0):
        result = subprocess.run([sys.executable, "-m", "carpool.cli", "session", *map(str, args)],
                                text=True, input=stdin, capture_output=True, timeout=30)
        assert result.returncode == expected, result.stderr
        assert "private" not in result.stdout
        return result.stdout.strip()

    if client == "claude-code":
        baseline = jsonl(tmp_path / "baseline.jsonl", claude_message("private-baseline-id", 80))
        candidate = jsonl(tmp_path / "private-candidate.jsonl", claude_message("private-candidate-id", 62))
        with candidate.open("a") as stream:
            stream.write('\n{"type":')
        assert cli("status", "--claude-statusline", stdin=json.dumps({
            "transcript_path": str(candidate), "session_id": "private-session",
        })) == "carpool · 82 tokens used · checks pending"
        assert "no transcript" in cli("status", "--claude-statusline", stdin="{}")
        jsonl(candidate, claude_message("private-candidate-id", 62))
        model = "claude-test"
    else:
        baseline = codex_exec(tmp_path / "baseline.jsonl", 96)
        candidate = codex_exec(tmp_path / "private-candidate.jsonl", 78)
        assert cli("status", "--log", candidate) == "carpool · 82 tokens used · checks pending"
        assert cli("status", "--codex-session-end", stdin=json.dumps({
            "hook_event_name": "SessionEnd", "transcript_path": str(candidate),
            "session_id": "private-session",
        })) == "carpool · 82 tokens used · checks pending"
        model = "gpt-test"

    def finish(log, arm, check_exit, cache="fresh-session"):
        check = tmp_path / f"{arm}-check.json"
        check.write_text(cli("check", "behavior", "--", sys.executable, "-c",
                             f"raise SystemExit({check_exit})", expected=check_exit))
        path = tmp_path / f"{arm}.json"
        path.write_text(cli("measure", log, "--client", client, "--task", "fix-01",
                            "--model", model, "--revision", "ae5ed30", "--effort", "default",
                            "--cache", cache, "--check-result", check))
        return path

    before = finish(baseline, "baseline", 0)
    after = finish(candidate, "candidate", 0)
    assert cli("status", "--candidate", after, "--baseline", before) == (
        "carpool · 18% fewer tokens · 1/1 checks passed · 0 regressions"
    )
    after = finish(candidate, "candidate", 1)
    assert cli("status", "--candidate", after, "--baseline", before) == (
        "carpool · 18% fewer tokens · 0/1 checks passed · failed: behavior · 1 regression"
    )
    monkeypatch.setenv("CARPOOL_SESSION_REPORT_DIR", str(tmp_path))
    expected = "carpool · 18% fewer tokens · 0/1 checks passed · failed: behavior · 1 regression"
    assert cli("status", "--configured-reports") == expected
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "carpool_session_status", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "carpool_session_status", "arguments": {"path": "private-path"}}},
    ]
    server = subprocess.run(
        [sys.executable, "-m", "carpool.mcp_server"],
        input="".join(json.dumps(request) + "\n" for request in requests),
        capture_output=True, text=True, check=True, timeout=30,
    )
    listed, called, rejected = map(json.loads, server.stdout.splitlines())
    assert any(tool["name"] == "carpool_session_status" for tool in listed["result"]["tools"])
    assert called["result"]["content"] == [{"type": "text", "text": expected}]
    assert rejected["error"]["code"] == -32602
    assert "private" not in server.stdout
    after = finish(candidate, "candidate", 1, cache="warm")
    assert cli("status", "--candidate", after, "--baseline", before) == (
        "carpool · 82 tokens used · 0/1 checks passed · failed: behavior · "
        "comparison unavailable (cache condition label differs between runs)"
    )


def test_app_server_cumulative_usage_from_one_thread(tmp_path):
    def notification(inputs, thread="private-thread"):
        totals = {"inputTokens": inputs, "cachedInputTokens": 12, "outputTokens": 4,
                  "cacheWriteInputTokens": 2, "reasoningOutputTokens": 3, "totalTokens": inputs + 4}
        return {"jsonrpc": "2.0", "method": "thread/tokenUsage/updated", "params": {
            "threadId": thread, "turnId": "private-turn",
            "tokenUsage": {"total": totals, "last": totals},
        }}

    log = jsonl(tmp_path / "events.jsonl", notification(18), notification(20))
    report = measure(log, "codex", "fix-01", {}, model="gpt-test")
    assert report["source"] == "codex-app-server"
    assert report["usage"]["total_tokens"] == 24
    assert report["usage"]["uncached_plus_output_tokens"] == 12
    assert report["usage"]["cache_write_tokens"] == 2
    assert "private" not in json.dumps(report)
    captured = subprocess.run(
        [sys.executable, "-m", "carpool.cli", "session", "measure", "-",
         "--client", "codex", "--task", "fix-01", "--model", "gpt-test"],
        input=log.read_text(), text=True, capture_output=True, check=True, timeout=30,
    )
    assert json.loads(captured.stdout) == report
    assert "private" not in captured.stdout and not captured.stderr
    jsonl(log, notification(18), notification(20, thread="another"))
    with pytest.raises(ValueError, match="one Codex thread"):
        measure(log, "codex", "fix-01", {})

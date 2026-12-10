"""`carpool session delegation`: the main conversation and its helpers, priced apart, from local transcripts.

Transcripts here are synthetic. Each test builds the files it needs, so nothing depends on a real session, and the
privacy test plants a marker in the text of every event and checks that it never reaches the output.
"""
import json
from pathlib import Path

import pytest

from carpool import delegation as d
from carpool.pricing import PriceTable, Price

ROOT = Path(__file__).resolve().parent.parent
MARKER = "SECRET-PROMPT-TEXT-91f3"


def event(mid, *, model="claude-opus-5-5", inp=0, w5=0, w1=0, read=0, out=0, side=False, tools=(), kind="assistant"):
    return json.dumps({
        "type": kind, "isSidechain": side, "requestId": f"req-{mid}", "cwd": f"/home/{MARKER}",
        "message": {"id": mid, "model": model,
                    "usage": {"input_tokens": inp, "cache_creation_input_tokens": w5 + w1,
                              "cache_read_input_tokens": read, "output_tokens": out,
                              "cache_creation": {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": w1}},
                    "content": [{"type": "text", "text": MARKER}] +
                               [{"type": "tool_use", "name": n, "input": {"prompt": MARKER}} for n in tools]}})


def write(path: Path, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def session(root: Path, name: str, main_lines, helper_logs=()):
    main = write(root / "proj" / f"{name}.jsonl", *main_lines)
    for i, lines in enumerate(helper_logs):
        write(root / "proj" / name / "subagents" / f"agent-{i}.jsonl", *lines)
    return main


def test_weights_are_the_documented_multipliers(tmp_path):
    main = session(tmp_path, "s1", [event("m1", inp=100, w5=100, w1=100, read=1000, out=10)])
    r = d.report([main])
    # 100 + 1.25*100 + 2*100 + 0.05*1000 + 5*10
    assert r["without_helpers"]["main"] == 525 and r["without_helpers"]["sessions"] == 1
    assert r["unit"] == "weighted input tokens"


def test_a_streamed_call_is_counted_once_with_its_largest_counters(tmp_path):
    main = session(tmp_path, "s1", [event("m1", out=5), event("m1", out=20), event("m1", out=12)])
    r = d.report([main])
    assert r["without_helpers"]["main"] == 5 * 20
    # Control: counting every line would give another number.
    assert r["without_helpers"]["main"] != 5 * (5 + 20 + 12)


def test_helper_calls_are_the_subagent_files_and_sidechain_events_and_each_call_is_counted_once(tmp_path):
    main = session(
        tmp_path, "s1",
        [event("m1", out=10, tools=("Agent",)),
         event("side1", out=7, side=True),                 # a helper event inside the main file
         event("m2", out=3, tools=("Task", "Read"))],
        helper_logs=[[event("h1", out=100, side=True), event("h1", out=200, side=True),   # streamed
                      event("m1", out=999, side=True)],                                   # also in the main transcript
                     [event("h2", out=50, side=True)]])
    r = d.report([main])
    w = r["with_helpers"]
    assert w["sessions"] == 1 and r["without_helpers"]["sessions"] == 0
    assert w["main"] == 5 * (10 + 3)
    assert w["helpers"] == 5 * (7 + 200 + 50)             # m1 stays in the main bill only
    assert (r["helper_launches"], r["helper_transcripts"]) == (2, 2)
    assert round(r["helper_share_of_bill_with_helpers"], 6) == round(w["helpers"] / (w["main"] + w["helpers"]), 6)
    assert round(r["per_helper_launch"], 6) == w["helpers"] / 2


def test_helper_launches_are_counted_in_the_main_conversation_only(tmp_path):
    main = session(tmp_path, "s1", [event("m1", out=1, tools=("Agent", "Bash")),
                                    event("s1", out=1, side=True, tools=("Agent", "Agent"))])
    r = d.report([main])
    assert r["helper_launches"] == 1
    # A session that launched a helper but wrote no helper transcript still counts as using helpers.
    assert r["with_helpers"]["sessions"] == 1


def test_sessions_without_helpers_are_kept_apart(tmp_path):
    a = session(tmp_path, "a", [event("a1", out=10)])
    b = session(tmp_path, "b", [event("b1", out=30, tools=("Agent",))], helper_logs=[[event("h", out=70, side=True)]])
    r = d.report([a, b])
    assert (r["with_helpers"]["sessions"], r["without_helpers"]["sessions"]) == (1, 1)
    assert r["without_helpers"]["main"] == 50 and r["per_session_without_helpers"] == 50
    assert r["with_helpers"]["main"] == 150 and r["with_helpers"]["helpers"] == 350
    assert r["sessions_read"] == 2


def test_prices_per_model_and_unpriced_models_are_listed_not_guessed(tmp_path):
    main = session(tmp_path, "s1", [event("m1", model="big", inp=1_000_000, out=1_000_000, tools=("Agent",))],
                   helper_logs=[[event("h1", model="small", inp=1_000_000, w1=1_000_000, side=True),
                                 event("h2", model="mystery", inp=5, side=True)]])
    prices = PriceTable({"big": Price(input=10.0, output=50.0), "small": Price(input=1.0, output=5.0)})
    r = d.report([main], prices=prices)
    assert r["unit"] == "usd"
    assert r["with_helpers"]["main"] == pytest.approx(10 + 50)
    assert r["with_helpers"]["helpers"] == pytest.approx(1 + 2)        # input, then a 1-hour write at 2x input
    assert r["unpriced_calls_by_model"] == {"mystery": 1}


def test_one_rate_turns_weighted_tokens_into_dollars(tmp_path):
    main = session(tmp_path, "s1", [event("m1", inp=1_000_000)])
    assert d.report([main], usd_per_mtok_input=4.0)["without_helpers"]["main"] == pytest.approx(4.0)


def test_nothing_from_the_transcripts_reaches_the_output(tmp_path, capsys):
    main = session(tmp_path, "secret-session-name", [event("m1", out=10, tools=("Agent",))],
                   helper_logs=[[event("h1", out=10, side=True)]])
    for per_session in (False, True):
        r = d.report([main], per_session=per_session)
        blob = json.dumps(r) + d.render(r)
        assert MARKER not in blob and "secret-session-name" not in blob and str(tmp_path) not in blob
    assert d.report([main], per_session=True)["sessions"][0]["session"] != "secret-session-name"


def test_agrees_with_the_independent_bench_implementation(tmp_path):
    from bench.optimizer_lab import swebench_sessions as ss

    main = session(tmp_path, "s1", [event("m1", inp=3, w5=0, w1=900, read=40_000, out=120, tools=("Agent",)),
                                    event("m2", inp=1, w1=100, read=41_000, out=80)],
                   helper_logs=[[event("h1", inp=2, w1=500, read=9_000, out=60, side=True),
                                 event("h2", inp=1, w1=50, read=9_500, out=300, side=True)]])
    others = sorted((main.with_suffix("") / "subagents").glob("agent-*.jsonl"))
    reference = ss.split(main, others)
    mine = d.read_session(main)
    assert sum(d._weighted(c) for c in mine["main"]) == pytest.approx(reference["main"])
    assert sum(d._weighted(c) for c in mine["helpers"]) == pytest.approx(reference["helpers"])


def test_the_closing_note_quotes_the_public_result():
    r = json.loads((ROOT / "bench/optimizer_lab/results/public-own-arm.json").read_text(encoding="utf-8"))
    cmp = r["full_run"]["comparisons"]
    low = cmp["on2_vs_own"]["cost"]["per_resolved"]["on"] / cmp["on2_vs_own"]["cost"]["per_resolved"]["off"]
    high = cmp["off_vs_own"]["cost"]["per_resolved"]["on"] / cmp["off_vs_own"]["cost"]["per_resolved"]["off"]
    note = d.render(d.report([]))
    assert f"{low:.1f} to {high:.1f} times" in note
    assert "not what they saved" in note


def test_empty_and_unreadable_transcripts_are_skipped_not_fatal(tmp_path):
    empty = write(tmp_path / "proj" / "empty.jsonl", "{not json", json.dumps({"type": "user"}))
    good = session(tmp_path, "good", [event("m1", out=1)])
    r = d.report([empty, good, tmp_path / "missing.jsonl"])
    assert r["sessions_read"] == 1 and r["sessions_without_usage"] == 1


def test_folder_scan_finds_sessions_but_not_subagent_transcripts(tmp_path):
    a = session(tmp_path, "a", [event("a1", out=1, tools=("Agent",))], helper_logs=[[event("h", out=1, side=True)]])
    found = d.sessions_under(tmp_path)
    assert found == [a]
    assert d.sessions_under(tmp_path / "nowhere") == []
    import os, time
    os.utime(a, (time.time() - 10 * 86400,) * 2)
    assert d.sessions_under(tmp_path, since_days=5) == []
    assert d.sessions_under(tmp_path, since_days=30) == [a]


def run_cli(*args):
    import sys
    from carpool.cli import main

    old = sys.argv
    sys.argv = ["carpool", "session", "delegation", *map(str, args)]
    try:
        main()
    finally:
        sys.argv = old


def test_cli_prints_aggregate_json_and_text(tmp_path, capsys):
    main = session(tmp_path, "s1", [event("m1", out=10, tools=("Agent",))], helper_logs=[[event("h", out=30, side=True)]])
    run_cli(main, "--json")
    out = json.loads(capsys.readouterr().out)
    assert out["format"] == d.FORMAT and out["with_helpers"]["helpers"] == 150
    run_cli("--root", tmp_path, "--sessions")
    text = capsys.readouterr().out
    assert "sessions with helpers" in text and MARKER not in text


def test_cli_without_transcripts_says_so(tmp_path):
    with pytest.raises(SystemExit) as exc:
        run_cli("--root", tmp_path)
    assert "no Claude Code transcripts" in str(exc.value)


def test_every_documented_command_parses(tmp_path):
    import re
    from carpool.cli import main

    guide = (ROOT / "docs/guides/session-measurement.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    commands = re.findall(r"^carpool session delegation([^\n#]*)", guide, re.M)
    commands += re.findall(r"`carpool session delegation([^`]*)`", readme)
    assert len(commands) >= 4
    for flags in commands:
        with pytest.raises(SystemExit) as exc:      # an empty folder: it must get as far as looking for transcripts
            main(["session", "delegation", *flags.split(), "--root", str(tmp_path)])
        assert isinstance(exc.value.code, str) and "no Claude Code transcripts" in exc.value.code, flags


def test_failure_control_an_unknown_documented_flag_would_not_parse(tmp_path):
    from carpool.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["session", "delegation", "--no-such-flag", "--root", str(tmp_path)])
    assert exc.value.code == 2

"""Offline replay of Claude Code logs under each lever: synthetic logs with known answers."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from carpool import session_sim as S
from carpool.cli import main

PYTEST = "\n".join(f"tests/test_a.py::test_{i} PASSED [{i * 100 // 60:3}%]" for i in range(60)) + "\n60 passed"


def write_log(path: Path, turns, *, ttl="1h", sidechain=False, tool="Bash", command="python3 -m pytest -v tests",
              model="claude-opus-5-5"):
    """turns: list of (minute, context tokens, tool output or None). Each call reads the previous context."""
    lines, prev = [], 0
    for i, (minute, context, output) in enumerate(turns):
        if output is not None:
            lines.append({"type": "assistant", "isSidechain": sidechain, "timestamp": f"2026-01-01T10:{minute:02}:00Z",
                          "message": {"id": f"u{i}", "content": [{"type": "tool_use", "id": f"t{i}", "name": tool,
                                                                   "input": {"command": command}}]}})
            lines.append({"type": "user", "isSidechain": sidechain, "toolUseResult":
                          {"stdout": output, "stderr": "", "interrupted": False, "isImage": False},
                          "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": output}]}})
        read = min(prev, context)
        split = {"ephemeral_1h_input_tokens": context - read if ttl == "1h" else 0,
                 "ephemeral_5m_input_tokens": context - read if ttl == "5m" else 0}
        usage = {"input_tokens": 0, "output_tokens": 100, "cache_read_input_tokens": read,
                 "cache_creation_input_tokens": context - read, "cache_creation": split}
        lines.append({"type": "assistant", "isSidechain": sidechain, "timestamp": f"2026-01-01T{10 + minute // 60}:{minute % 60:02}:00Z",
                      "message": {"id": f"m{i}", "model": model, "usage": usage,
                                  "stop_reason": "end_turn", "content": []}})
        prev = context
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(l) for l in lines))
    return path


def saving(conv, **kw):
    base = S.simulate(conv, S.Policy("base"))["units"]
    return 1 - S.simulate(conv, S.Policy("x", **kw))["units"] / base


def test_replay_fits_a_warm_log_and_prices_lifetimes(tmp_path):
    log = write_log(tmp_path / "a.jsonl", [(0, 30000, None), (1, 32000, None), (2, 34000, None)])
    conv = S.load(log)
    assert conv["base_ttl"] == "1h"
    assert S.simulate(conv, S.Policy("base"))["units"] == pytest.approx(S.observed(log))
    assert saving(conv, ttl="5m") > 0.25  # short gaps: cheaper writes, same reads
    slow = S.load(write_log(tmp_path / "b.jsonl", [(0, 30000, None), (20, 32000, None), (40, 34000, None)]))
    assert saving(slow, ttl="5m") < 0  # 20-minute pauses rewrite everything at 5 minutes
    assert saving(slow, ttl="oracle") >= 0


def test_keepalive_bridges_a_break_over_an_hour(tmp_path):
    conv = S.load(write_log(tmp_path / "a.jsonl", [(0, 50000, None), (70, 52000, None)]))
    res = S.simulate(conv, S.Policy("k", ttl="1h", keepalive=True))
    trail = int(S.KEEP_MAX // S.KEEP_EVERY)  # after the last call too: nothing says it is the last
    assert res["resends"] == 1 + trail and saving(conv, ttl="1h", keepalive=True) > 0.2


def test_keepalive_past_its_longest_pause_pays_for_every_resend_and_still_finds_the_cache_gone(tmp_path):
    conv = S.load(write_log(tmp_path / "a.jsonl", [(0, 50000, None), (300, 52000, None)]))
    trail = int(S.KEEP_MAX // S.KEEP_EVERY)
    res = S.simulate(conv, S.Policy("k", ttl="1h", keepalive=True))
    assert res["resends"] == 2 * trail and saving(conv, ttl="1h", keepalive=True) < 0


def test_keep_warm_bridges_a_long_tool_call_and_never_an_idle_pause(tmp_path):
    # a 20-minute tool call inside one turn: 4 refreshes (270 s apart, 30 s before each expiry) keep the cache
    run = S.load(write_log(tmp_path / "a.jsonl", [(0, 60000, None), (20, 64000, None)]))
    run["calls"][0].end_turn = False
    assert saving(run, ttl="5m") < 0  # without them the call's result writes it all again
    res = S.simulate(run, S.Policy("w", ttl="5m", warm=True))
    assert res["resends"] == 4 and 0 < saving(run, ttl="5m", warm=True)
    for entry in ("remote", "sdk-cli", "cli"):  # Claude Code waits for the call in every kind of session
        conv = {**run, "meta": {"entrypoint": entry}}
        assert S.simulate(conv, S.Policy("w", ttl="5m", warm=True))["resends"] == 4
    # the same 20 minutes as an idle pause after the turn: no refresh, the cache lapses, as on the 5-minute cache alone
    idle = S.load(write_log(tmp_path / "b.jsonl", [(0, 60000, None), (20, 64000, None)]))
    assert S.simulate(idle, S.Policy("w", ttl="5m", warm=True))["resends"] == 0
    assert saving(idle, ttl="5m", warm=True) == pytest.approx(saving(idle, ttl="5m"))


def test_keep_warm_stops_at_its_limit_in_one_call():
    assert S._warm(30 * 60) == (6, True)
    assert S._warm(3 * 3600) == (S.WARM_MAX, False)  # a call past 59 minutes pays for 12 and finds the cache gone
    assert S._warm(200) == (0, True)  # under 5 minutes: nothing to do


def test_trim_and_grouping(tmp_path):
    turns = [(0, 30000, None), (1, 60000, PYTEST), (2, 61000, None), (3, 62000, None)]
    conv = S.load(write_log(tmp_path / "a.jsonl", turns))
    assert saving(conv, trim=3900) > 0 and saving(conv, group=True) > 0
    used = S.load(write_log(tmp_path / "b.jsonl", turns, tool="Workflow"))
    assert saving(used, trim=3900) == 0  # a trimmed tool was used: the trim stays off


def test_clearing_breaks_the_cache_unless_it_is_cold_anyway(tmp_path):
    big = "x" * 200_000
    warm = [(0, 30000, None), (1, 90000, big), (2, 92000, None), (3, 94000, None)]
    conv = S.load(write_log(tmp_path / "a.jsonl", warm))
    assert S.simulate(conv, S.Policy("c", clear=(80000, 0, 1, False)))["cleared"] == 1
    assert saving(conv, clear=(80000, 0, 1, True)) == 0  # never cold: never cleared
    cold = [(0, 30000, None), (1, 90000, big), (2, 92000, None), (80, 94000, None), (81, 95000, None)]
    conv = S.load(write_log(tmp_path / "b.jsonl", cold))
    charged = saving(conv, clear=(80000, 0, 1, True))
    assert charged > 0.1
    S.REREAD, kept = 0.0, S.REREAD
    try:  # a cleared result fetched again in part is charged: without that charge the saving is larger
        assert saving(conv, clear=(80000, 0, 1, True)) > charged + 0.01
    finally:
        S.REREAD = kept


def test_subagent_logs_and_cli(tmp_path, capsys):
    write_log(tmp_path / "p" / "s" / "subagents" / "agent-x.jsonl", [(0, 30000, None), (1, 31000, None)],
              ttl="5m", sidechain=True)
    write_log(tmp_path / "p" / "s.jsonl", [(0, 30000, None), (1, 31000, None)])
    rep = S.report([tmp_path])
    assert rep["conversations"] == 2 and rep["subagent_conversations"] == 1
    assert rep["client_default"] == {"1h": 1, "5m": 1}
    assert main(["session", "simulate", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["format"] == "carpool-session-sim/1"
    with pytest.raises(SystemExit, match="no Claude Code conversation"):
        main(["session", "simulate", str(tmp_path / "none")])


def test_a_file_is_one_chat_per_memory_gap_and_the_replay_still_spans_the_gaps(tmp_path):
    # a 70-minute pause: the cache is gone whatever its lifetime, so the chat starts over: two chats in one file
    conv = S.load(write_log(tmp_path / "a.jsonl", [(0, 50000, None), (2, 52000, None), (72, 54000, None), (74, 56000, None)]))
    assert S.starts(conv) == [0, 2] and S.chats(conv) == 2
    keep = S.simulate(conv, S.Policy("k", ttl="1h", keepalive=True))
    base = S.simulate(conv, S.Policy("base"))
    assert keep["resends"] == 1 + int(S.KEEP_MAX // S.KEEP_EVERY)  # bridges the pause: the replay spans the file
    for r in (keep, base):  # the chats' parts add up to the whole, the keep-warm counted in the chat it saved
        assert sum(p[0] for p in r["pieces"]) == pytest.approx(r["units"])
        assert sum(p[1] for p in r["pieces"]) == pytest.approx(r["plan_units"])
    assert keep["pieces"][1][0] < base["pieces"][1][0] and keep["pieces"][0][0] == pytest.approx(base["pieces"][0][0])


def test_a_cut_tool_list_loses_the_start_up_block_other_chats_cached(tmp_path):
    # measured in a paired cloud check: both chats' first request read the same 64.5k block other chats had cached;
    # a cut tool list sends another block, which nobody cached, while cut start-up text comes after it and keeps it
    conv = S.load(write_log(tmp_path / "a.jsonl", [(0, 100000, None), (1, 101000, None), (2, 102000, None)]))
    conv["calls"][0].cr = 60000
    assert saving(conv, text=20000) > 0.3
    assert saving(conv, trim=20000) < 0  # 20k fewer tokens a call does not pay for writing the 60k it could read
    conv["calls"][0].cr = 0  # nothing cached before the chat: the same cut saves either way
    assert saving(conv, trim=20000) == pytest.approx(saving(conv, text=20000)) and saving(conv, trim=20000) > 0


def test_keep_warm_never_pays_more_for_refreshes_than_the_rewrite_they_save():
    import re
    from pathlib import Path

    from carpool import holdout_arm

    # of input, a token: (a cache read, a 5-minute cache write) at Sonnet 5.6 list price and on the plan's meter
    for read, rewrite in ((0.10 / 2, 2.50 / 2), (0.03, 1.0)):
        assert read * S.WARM_MAX + read < rewrite  # every refresh, then the next request's own read
    tsx = (Path(__file__).resolve().parents[1] / "hooks" / "register.tsx").read_text()
    assert int(re.search(r"export const WARM_MAX = (\d+)", tsx).group(1)) == S.WARM_MAX == holdout_arm.WARM_MAX


def test_each_call_is_priced_at_its_own_models_list_price(tmp_path):
    """platform.claude.com pricing: a read is 0.05 of input on Sonnet 5.6 and Opus 5.5, 0.1 on Opus 5; writes 1.25 and 2,
    output 5 on every model. The replay's unit is Opus 5.5's input price, so a Sonnet 5.6 token costs half as much."""
    turns = [(0, 50_000, None), (2, 60_000, None)]
    son = S.load(write_log(tmp_path / "s.jsonl", turns, model="claude-sonnet-5-6"))
    opus5 = S.load(write_log(tmp_path / "o.jsonl", turns, model="claude-opus-5"))
    assert [(c.rr, c.price) for c in son["calls"]] == [(0.05, 0.5)] * 2
    assert [(c.rr, c.price) for c in opus5["calls"]] == [(0.1, 1.25)] * 2
    # what the log reports, in dollars: the first call writes 50k for an hour, the second reads it and writes 10k more
    usd = lambda inp, rd, out: (2 * 50_000 + 2 * 10_000 + rd * 50_000 + 5 * 200) * inp
    assert S.observed(tmp_path / "s.jsonl") * S.USD_PER_UNIT == pytest.approx(usd(2e-6, 0.05, 10e-6))
    assert S.observed(tmp_path / "o.jsonl") * S.USD_PER_UNIT == pytest.approx(usd(5e-6, 0.1, 25e-6))
    # the replay of the client's own setting prices the same calls: it matches what the log reports
    assert S.simulate(son, S.Policy("client default"))["units"] == pytest.approx(S.observed(tmp_path / "s.jsonl"))

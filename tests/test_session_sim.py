"""Offline replay of Claude Code logs under each lever: synthetic logs with known answers."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from carpool import session_sim as S
from carpool.cli import main

PYTEST = "\n".join(f"tests/test_a.py::test_{i} PASSED [{i * 100 // 60:3}%]" for i in range(60)) + "\n60 passed"


def write_log(path: Path, turns, *, ttl="1h", sidechain=False, tool="Bash", command="python3 -m pytest -v tests"):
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
                      "message": {"id": f"m{i}", "model": "claude-opus-5-5", "usage": usage,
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


def test_keep_warm_bridges_a_pause_that_the_5_minute_cache_alone_loses(tmp_path):
    # one long first turn, then a 20-minute pause: 4 refreshes (270 s apart, 30 s before each expiry) keep the cache
    chat = S.load(write_log(tmp_path / "a.jsonl", [(0, 60000, None), (20, 64000, None)]))
    assert saving(chat, ttl="5m") < 0  # the pause writes it all again
    res = S.simulate(chat, S.Policy("w", ttl="5m", warm=True))
    # and 3 after the last call, as a chat left open: what is left of the saving allows no more, so even then the
    # chat costs less than on the 1-hour cache
    assert res["resends"] == 4 + 3 and 0 < saving(chat, ttl="5m", warm=True)


def test_keep_warm_lets_a_chat_of_small_turns_and_long_pauses_go_cold_rather_than_spend_past_its_saving(tmp_path):
    slow = S.load(write_log(tmp_path / "a.jsonl", [(0, 30000, None), (20, 32000, None), (40, 34000, None)]))
    res = S.simulate(slow, S.Policy("w", ttl="5m", warm=True))
    assert res["resends"] == 4 + 3 + 1  # the first pause bridged; the second spends what is left and lapses
    assert saving(slow, ttl="5m", warm=True) < 0  # this chat is cheaper on the 1-hour cache, which the plan keeps


def test_keep_warm_counts_only_the_refreshes_a_kind_of_session_can_make(tmp_path):
    chat = S.load(write_log(tmp_path / "a.jsonl", [(0, 60000, None), (20, 64000, None)]))
    assert S.warm_most(chat) == S.WARM_MAX  # no entrypoint recorded: an open terminal
    for entry, most in (("cli", S.WARM_MAX), ("remote_mobile", 1), ("sdk-cli", 0)):
        conv = {**chat, "meta": {**chat.get("meta", {}), "entrypoint": entry}}
        assert S.warm_most(conv) == most
    cloud = {**chat, "meta": {"entrypoint": "remote"}}
    assert S.simulate(cloud, S.Policy("w", ttl="5m", warm=True))["resends"] == 1 + 1  # one a pause, and the cache lapses
    assert saving(cloud, ttl="5m", warm=True) < saving(chat, ttl="5m", warm=True)
    # a 20-minute tool call inside one turn: Claude Code waits for it, so every kind of session refreshes through it
    run = S.load(write_log(tmp_path / "b.jsonl", [(0, 60000, None), (20, 64000, None)]))
    run["calls"][0].end_turn = False
    for entry, after in (("remote", 1), ("sdk-cli", 0)):  # and then the idle refreshes that kind can make
        conv = {**run, "meta": {"entrypoint": entry}}
        assert S.simulate(conv, S.Policy("w", ttl="5m", warm=True))["resends"] == 4 + after


def test_keep_warm_spends_only_what_the_5_minute_writes_saved_and_stops_at_its_limit():
    n, kept, bank = S._warm(30 * 60, 70000, 0.75 * 70000)
    assert (n, kept) == (6, True) and bank == pytest.approx(0.75 * 70000 - 6 * 7000)
    n, kept, _ = S._warm(30 * 60, 70000, 0.75 * 30000)  # three refreshes' worth: the cache lapses before the return
    assert (n, kept) == (3, False)
    n, kept, _ = S._warm(3 * 3600, 70000, 1e9)
    assert (n, kept) == (S.WARM_MAX, False)  # a pause past 59 minutes pays for 12 and finds the cache gone
    assert S._warm(200, 70000, 1e9)[:2] == (0, True)  # under 5 minutes: nothing to do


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

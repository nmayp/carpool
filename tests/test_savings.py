import json
import math
import statistics

import pytest

from carpool import savings as sv
from carpool.cli import main


def jsonl(path, *events):
    path.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    return path


def prompt(text, meta=False, origin=None):
    e = {"type": "user", "message": {"role": "user", "content": text}}
    if meta:
        e["isMeta"] = True
    if origin:
        e["origin"] = {"kind": origin}
    return e


def call(ident, inp, cw, cr, out, model="claude-sonnet-5-5"):
    return {"type": "assistant", "message": {"id": ident, "model": model, "content": [],
                                             "usage": {"input_tokens": inp, "cache_creation_input_tokens": cw,
                                                       "cache_read_input_tokens": cr, "output_tokens": out}}}


def tool_result():
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}}


def subagent_log(path, tasks=7, start_cold=False, turn2=1_500, first_out=400):
    """A subagent given tasks one after another: the first prompt opens it, the rest arrive as coordinator messages.
    Each task reads 3 times; later tasks carry the earlier tasks' context."""
    events, ctx, n = [], 0, 0
    for t in range(tasks):
        events.append(prompt("fix bug %d" % t) if t == 0 else prompt("next: bug %d" % t, meta=True, origin="coordinator"))
        for i in range(3):
            n += 1
            if t == 0 and i == 0:
                cw, cr = (70_000, 0) if start_cold else (26_000, 44_000)
            elif t == 0 and i == 1:
                cw, cr = turn2, ctx
            else:
                cw, cr = 1_500, ctx
            events.append(call("m%d" % n, 3, cw, cr, first_out if t == 0 else 400))
            ctx = 3 + cw + cr
            events.append(tool_result())
    return jsonl(path, *events)


def test_reader_splits_tasks_and_counts_each_response_once(tmp_path):
    log = jsonl(tmp_path / "agent-a.jsonl",
                prompt("first task"),
                call("a", 3, 26_000, 44_000, 10), call("a", 3, 26_000, 44_000, 120),   # one response, streamed twice
                tool_result(),
                prompt("reminder", meta=True),                                         # injected, not a task
                {"type": "assistant", "message": {"id": "s", "model": "<synthetic>", "usage": {"output_tokens": 9}}},
                call("b", 2, 500, 70_000, 50),
                prompt("<command-name>/clear</command-name>"),                         # a local command, not a task
                prompt("second task", meta=True, origin="coordinator"),
                call("c", 1, 900, 70_600, 30), tool_result(), call("d", 1, 200, 71_500, 20))
    tasks, models = sv.tasks_from_transcript(log)
    assert [len(t) for t in tasks] == [2, 2]
    assert models == {"claude-sonnet-5-5"}
    rows = sv.task_rows(tasks)
    assert rows[0] == {"k": 2, "inp": 5, "cw": 26_500, "cr": 114_000, "out": 170, "cw1h": 0, "cw2": 502,
                       "ctx1": 70_003, "cw1": 26_003}
    assert rows[1]["ctx1"] == 71_501 and rows[1]["cw1"] == 901


def test_shipped_calibration_reproduces_the_registered_check():
    """Leave-one-package-out on the 22 calibration sessions, as in results/savings/README.md (R55)."""
    cal = sv.load_calibration()
    assert len(cal["sessions"]) == 22 and len({s["package"] for s in cal["sessions"]}) == 11

    def loo(cur):
        out = {}
        for s in cal["sessions"]:
            L, q, m = sv.calibration_factor(cal, cur, exclude_package=s["package"])
            assert m == 10
            g, o = s["g"][cur], s["o"][cur]
            out[s["id"]] = (1 - g / math.exp(L - q), 1 - g / math.exp(L + q), 1 - g / math.exp(o))
        return out

    d = loo("usd")
    assert sum(lo <= t <= hi for lo, hi, t in d.values()) == 21
    assert 5.2 <= statistics.median(50 * (hi - lo) for lo, hi, _ in d.values()) <= 5.35
    fresh = [k for k in d if k.startswith("r54-")]
    assert len(fresh) == 8 and all(d[k][0] <= d[k][2] <= d[k][1] for k in fresh)
    names = [sv.plan_name(w) for w in cal["plan_weights"]]
    plans = {w: loo(w) for w in names}
    lo = {k: min(plans[w][k][0] for w in names) for k in d}
    hi = {k: max(plans[w][k][1] for w in names) for k in d}
    assert sum(all(lo[k] <= plans[w][k][2] <= hi[k] for w in names) for k in d) == 20
    assert 10.1 <= statistics.median(50 * (hi[k] - lo[k]) for k in d) <= 10.25


def test_estimate_matches_the_formula(tmp_path):
    rows = sv.task_rows(sv.tasks_from_transcript(subagent_log(tmp_path / "a.jsonl"))[0])
    cal = sv.load_calibration()
    res = sv.estimate(rows, cal)
    c0, w0 = rows[0]["ctx1"], rows[0]["cw1"]
    G = sum(1.25 * (r["inp"] + r["cw"]) + 0.05 * r["cr"] + 5 * r["out"] for r in rows[1:])
    R = sum(1.25 * (r["inp"] + r["cw"]) + 0.05 * r["cr"] + 5 * r["out"]
            - 0.05 * r["k"] * (r["ctx1"] - c0) + 1.2 * (w0 - r["cw1"]) for r in rows[1:])
    L, q, m = sv.calibration_factor(cal, "usd")
    assert m == 11
    low, high = 1 - G / (R * math.exp(L - q)), 1 - G / (R * math.exp(L + q))
    assert (res["dollars"]["low"], res["dollars"]["high"]) == (pytest.approx(low), pytest.approx(high))
    assert res["dollars"]["saving"] == pytest.approx((low + high) / 2)
    assert res["dollars"]["plus_minus"] == pytest.approx((high - low) / 2)
    assert res["plan"]["saving"] - res["plan"]["plus_minus"] == pytest.approx(res["plan"]["low"])
    assert res["dollars"]["low"] < res["dollars"]["saving"] < res["dollars"]["high"]
    assert res["plan"]["low"] < res["plan"]["saving"] < res["plan"]["high"]
    assert res["tasks"] == 7 and res["judged_tasks"] == 6 and res["notes"] == []


def test_notes_flag_untested_conditions(tmp_path):
    cal = sv.load_calibration()
    rows = sv.task_rows(sv.tasks_from_transcript(subagent_log(tmp_path / "cold.jsonl", tasks=3, start_cold=True))[0])
    res = sv.estimate(rows, cal, models=["claude-haiku-5-5"])
    text = " ".join(res["notes"])
    assert "3 tasks" in text and "claude-haiku-5-5" in text and "empty cache" in text
    c0, w0, cold = sv.constants(rows[0], cal["kappa"])
    assert cold and w0 == pytest.approx(cal["kappa"] * c0)


def test_needs_two_tasks(tmp_path):
    with pytest.raises(ValueError, match="fewer than two tasks"):
        sv.estimate(sv.task_rows([[{"inp": 1, "cw": 10, "cr": 0, "out": 5}]]))


def test_two_task_report(tmp_path, capsys):
    log = subagent_log(tmp_path / "pair.jsonl", tasks=2)
    assert main(["savings", str(log)]) == 0
    assert "Estimated grouping effect on 1 task after the first." in capsys.readouterr().out


def test_cli(tmp_path, capsys):
    log = subagent_log(tmp_path / "agent-x.jsonl")
    assert main(["savings", str(log)]) == 0
    out = capsys.readouterr().out
    assert "Estimated grouping effect" in out and "Plan usage:" in out and "Tested on" in out
    assert "% ± " in out and "90% range" in out
    assert "Tested on Claude Code helper chats (Sonnet 5.5)" in out.splitlines()
    assert main(["savings", str(log), "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["format"] == "carpool-savings/1" and 0 < d["dollars"]["saving"] < 1
    log = jsonl(tmp_path / "single.jsonl", prompt("only one task"), call("z", 1, 10, 0, 1))
    assert main(["savings", str(log), "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["usage"]["input"] == 1 and d["dollars"] is d["plan"] is None


def test_plus_minus_text_never_narrows_the_range():
    assert sv.plus_minus_text({"saving": 0.6264, "low": 0.5791, "high": 0.6736}) == "62.6% ± 4.8"
    assert sv.plus_minus_text({"saving": 0.60, "low": 0.55, "high": 0.65}) == "60.0% ± 5.0"
    for low, high in [(0.583, 0.672), (0.10149, 0.30451), (-0.05, 0.12), (0.44449, 0.45551), (0.50, 0.6042)]:
        text = sv.plus_minus_text({"saving": (low + high) / 2, "low": low, "high": high})
        s, u = (float(x.strip(" %")) for x in text.split("±"))
        assert s - u <= 100 * low + 1e-9 and s + u >= 100 * high - 1e-9


def chat_log(path, prompts, one_hour=False, start=(26_000, 44_000)):
    """A main chat a person typed into: each prompt makes 3 calls; later prompts carry the earlier context."""
    events, ctx, n = [], 0, 0
    for t, text in enumerate(prompts):
        events.append(prompt(text))
        for i in range(3):
            n += 1
            cw, cr = start if t == 0 and i == 0 else (1_500, ctx)
            e = call("c%d" % n, 3, cw, cr, 400, model="claude-opus-5-5")
            if one_hour:
                e["message"]["usage"]["cache_creation"] = {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": cw}
            events.append(e)
            ctx = 3 + cw + cr
            events.append(tool_result())
    return jsonl(path, *events)


TASKS = ["fix the slug function in utils", "make the wrap helper keep the last item",
         "the duration parser gets hours wrong", "add a test for empty input to the parser"]


def test_short_typed_replies_join_the_task_before(tmp_path):
    log = chat_log(tmp_path / "c.jsonl", [TASKS[0], "yes", TASKS[1], "ok go", TASKS[2]])
    info = sv.read_transcript(log)
    assert [len(t) for t in info["tasks"]] == [6, 6, 3] and info["merged_followups"] == 2 and info["typed_tasks"] == 3
    r = sv.estimate_transcript(log)
    assert r["tasks"] == 3
    assert any("2 short replies" in n for n in r["notes"]) and any("each message you typed" in n for n in r["notes"])
    # counting the replies as tasks of their own would add a fresh chat for each: a higher saving
    split = sv.read_transcript(log, merge_followups=False)
    assert len(split["tasks"]) == 5 and split["merged_followups"] == 0
    assert sv.estimate(sv.task_rows(split["tasks"]))["dollars"]["saving"] > r["dollars"]["saving"]


def test_a_short_first_prompt_still_starts_a_task(tmp_path):
    info = sv.read_transcript(chat_log(tmp_path / "c.jsonl", ["fix it", TASKS[1], TASKS[2]]))
    assert len(info["tasks"]) == 3 and info["merged_followups"] == 0


def test_helper_logs_get_no_follow_up_note(tmp_path):
    r = sv.estimate_transcript(subagent_log(tmp_path / "a.jsonl"))
    assert r["notes"] == [] and r["cache_writes_1h_share"] == 0


def test_a_carpool_code_run_counts_every_sent_task(tmp_path):
    log = chat_log(tmp_path / "c.jsonl", ["fix a", "fix b", "fix c"])
    r = sv.estimate_transcript(log, sent_tasks=3)
    assert r["tasks"] == 3 and not any("typed" in n or "short repl" in n for n in r["notes"])
    assert any("sent 4 tasks but the log shows 3" in n for n in sv.estimate_transcript(log, sent_tasks=4)["notes"])


def test_one_hour_writes_cost_more_and_get_a_note(tmp_path):
    five = sv.estimate_transcript(chat_log(tmp_path / "5.jsonl", TASKS))
    hour = sv.estimate_transcript(chat_log(tmp_path / "h.jsonl", TASKS, one_hour=True))
    assert hour["cache_writes_1h_share"] == 1 and five["cache_writes_1h_share"] == 0
    assert any("1-hour" in n for n in hour["notes"]) and not any("1-hour" in n for n in five["notes"])
    assert hour["dollars"]["saving"] != five["dollars"]["saving"]
    assert hour["plan"] != five["plan"]  # the plan counts a 1-hour write at its measured weight (results/plan-meter)
    assert any("on the plan" in n for n in hour["notes"])
    r = {"inp": 0, "cw": 100, "cw1h": 40, "cr": 0, "out": 0}
    assert sv._cost(r, "usd") == pytest.approx(1.25 * 60 + 2.0 * 40)
    assert sv._cost(r, sv.plan_name([0.03, 4])) == pytest.approx(60 + sv.PLAN_WRITE_1H * 40)
    assert sv.PLAN_WRITE_1H == sv.load_calibration()["plan_write_1h"][0]


@pytest.mark.parametrize("method", ["v4", "v3"])
def test_the_meter_shows_the_compute_based_estimate(tmp_path, method):
    """The middle is the fresh-chat replay itself (v4: plus the first task's extra own work in every fresh chat); the
    range is the replay ± q x the tasks' own work. The meter shows v4; v3 is kept for the checks that used it."""
    log = subagent_log(tmp_path / "agent-v3.jsonl", turn2=15_000, first_out=2_400)
    res = sv.estimate_transcript(log) if method == "v4" else sv.estimate_v3(sv.task_rows(sv.tasks_from_transcript(log)[0]))
    assert res["method"] == method and res["tasks"] == 7 and res["judged_tasks"] == 6 and res["notes"] == []
    cal = sv.load_calibration(sv.CALIBRATION_V4 if method == "v4" else sv.CALIBRATION_V3)
    assert len(cal["sessions"]) == {"v4": 63, "v3": 58}[method] and cal["level"] == 0.9
    rows = sv.task_rows(sv.tasks_from_transcript(log)[0])
    c0, w0 = rows[0]["ctx1"], rows[0]["cw1"]
    r0 = max(0, rows[0]["cw2"] - statistics.median(r["cw2"] for r in rows[1:]))
    assert r0 == 13_500
    cost = lambda r: 1.25 * (r["inp"] + r["cw"]) + 0.05 * r["cr"] + 5 * r["out"]
    R = [cost(r) - 0.05 * r["k"] * (r["ctx1"] - c0) + 1.2 * (w0 - r["cw1"] + r0) for r in rows[1:]]
    own = [max(x - 1.2 * (w0 + r0) - 0.05 * c0, 0) for x in R]
    first = cost(rows[0]) - 1.2 * (w0 + r0) - 0.05 * c0
    O = max(0, first - statistics.median(own)) if method == "v4" else 0
    assert O > 0 or method == "v3"
    R, own = [x + O for x in R], [x + O for x in own]
    scores = sorted(s["score"]["usd"] for s in cal["sessions"])
    q = scores[math.ceil(0.9 * (len(scores) + 1)) - 1]
    assert q == pytest.approx({"v4": 0.525, "v3": 0.517}[method], abs=0.001)
    G = sum(cost(r) for r in rows[1:])
    d = res["dollars"]
    assert d["middle"] == pytest.approx(1 - G / sum(R))
    assert (d["low"], d["high"]) == (pytest.approx(1 - G / (sum(R) - q * sum(own))),
                                     pytest.approx(1 - G / (sum(R) + q * sum(own))))
    assert d.get("look_around_share", 0) == pytest.approx(6 * O / sum(R))
    assert res["plan"]["low"] <= res["plan"]["high"]


def test_the_meter_warns_when_the_chat_starts_small_or_cold(tmp_path):
    assert not any("starts with a" in n for n in sv.estimate_transcript(chat_log(tmp_path / "big.jsonl", TASKS))["notes"])
    small_log = chat_log(tmp_path / "chat.jsonl", TASKS, start=(6_000, 14_000))
    small = sv.estimate_transcript(small_log)
    assert any("starts with a" in n and "held in a live check (3 of 3 inside, R80)" in n for n in small["notes"])
    old = sv.estimate_v3(sv.task_rows(sv.tasks_from_transcript(small_log)[0]))
    assert any("starts with a" in n and "failed a live check: 1 of 4 inside" in n for n in old["notes"])
    cold = sv.estimate_transcript(subagent_log(tmp_path / "agent-cold.jsonl", start_cold=True))
    assert cold["cold_first_task"] and any("empty cache" in n for n in cold["notes"])
    short = sv.estimate_transcript(subagent_log(tmp_path / "agent-3.jsonl", tasks=3))
    assert any("13 of 16 inside" in n for n in short["notes"])


def test_a_big_first_task_gets_a_look_around_note(tmp_path):
    """A first task much bigger than the rest is read as looking around, which can overstate the saving (R79)."""
    plain = sv.estimate_transcript(subagent_log(tmp_path / "a.jsonl"))
    big = sv.estimate_transcript(subagent_log(tmp_path / "b.jsonl", first_out=40_000))
    assert big["dollars"]["look_around_share"] > sv.LOOK_AROUND_NOTE >= plain["dollars"]["look_around_share"]
    assert any("finding its way around" in n for n in big["notes"])
    assert not any("finding its way around" in n for n in plain["notes"])
    assert big["dollars"]["middle"] > plain["dollars"]["middle"]
    note = lambda share: any("finding its way around" in n for n in sv._v3_notes(6, [], False, 0, 72_000, 0, 0, None, "v4", share))
    assert sv.LOOK_AROUND_NOTE == 0.4 and note(0.41) and not note(0.4) and not note(0.0)


def test_v3_low_end_never_goes_below_minus_100_percent():
    rows = [{"k": 2, "inp": 3, "cw": 3000, "cr": 20000, "out": 100, "ctx1": 20000, "cw1": 3000, "cw2": 0},
            {"k": 2, "inp": 3, "cw": 90000, "cr": 50000, "out": 9000, "ctx1": 25000, "cw1": 90000, "cw2": 0}]
    base = sv.load_calibration(sv.CALIBRATION_V3)
    names = ["usd"] + [sv.plan_name(w) for w in base["plan_weights"]]
    with_q = lambda q: {**base, "sessions": [{"id": "x", "package": "p", "score": {k: q for k in names}}]}
    c0, w0, r0, _ = sv.fresh_chat(rows, base["kappa"])
    R, own = sv.replay_v3(rows[1], "usd", c0, w0, r0)
    G = sv._cost(rows[1], "usd")
    assert G / R > 0.2
    for q in (50.0, 0.9 * R / own):      # range past zero cost, and a positive cost that would give a low below -100%
        res = sv.estimate_v3(rows, with_q(q))
        assert res["dollars"]["low"] == -1.0 and res["dollars"]["high"] < 1


def test_v3_pieces():
    assert sv._prices("usd") == (0.05, 1.25)
    assert sv._prices("usd", 1.0) == (0.05, 2.0) and sv._prices("usd", 0.5) == (0.05, 1.625)
    tiny = {"k": 1, "inp": 3, "cw": 10, "cr": 100, "out": 5, "ctx1": 20_113, "cw1": 13, "cw2": 0}
    R, own = sv.replay_v3(tiny, "usd", 20_000, 6_000, 0)
    assert own == 0.0 and R > 0
    assert sv.conformal_q(range(1, 11), 0.9) == 10 and sv.conformal_q(range(1, 20), 0.9) == 18


def test_negative_reuse_preserved_mixed_prices_suppressed(tmp_path):
    a, b = call("a", 3, 10, 0, 100), call("b", 3, 10, 300000, 100)
    log = tmp_path / "session.jsonl"
    jsonl(log, prompt("explain the first bug"), a, prompt("now fix the parser"), b)
    report = sv.report(log)
    assert report["dollars"]["saving"] < 0 and "Negative savings" in sv.render(report)
    b["message"]["model"] = "unknown"
    jsonl(log, prompt("explain the first bug"), a, prompt("now fix the parser"), b)
    report = sv.report(log)
    assert report["usage"]["calls"] == 2 and report["dollars"] is report["cache_scenario"] is None

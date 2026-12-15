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


def subagent_log(path, tasks=7, start_cold=False):
    """A subagent given tasks one after another: the first prompt opens it, the rest arrive as coordinator messages.
    Each task reads 3 times; later tasks carry the earlier tasks' context."""
    events, ctx, n = [], 0, 0
    for t in range(tasks):
        events.append(prompt("fix bug %d" % t) if t == 0 else prompt("next: bug %d" % t, meta=True, origin="coordinator"))
        for i in range(3):
            n += 1
            if t == 0 and i == 0:
                cw, cr = (70_000, 0) if start_cold else (26_000, 44_000)
            else:
                cw, cr = 1_500, ctx
            events.append(call("m%d" % n, 3, cw, cr, 400))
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
    assert rows[0] == {"k": 2, "inp": 5, "cw": 26_500, "cr": 114_000, "out": 170, "ctx1": 70_003, "cw1": 26_003}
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
    assert res["dollars"]["saving"] == pytest.approx(1 - G / (R * math.exp(L)))
    assert res["dollars"]["low"] == pytest.approx(1 - G / (R * math.exp(L - q)))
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


def test_cli(tmp_path, capsys):
    log = subagent_log(tmp_path / "agent-x.jsonl")
    assert main(["savings", str(log)]) == 0
    out = capsys.readouterr().out
    assert "API dollars:  saved" in out and "Plan usage:" in out and "Tested on" in out
    assert main(["savings", str(log), "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["format"] == "carpool-savings/1" and 0 < d["dollars"]["saving"] < 1
    with pytest.raises(SystemExit, match="carpool savings"):
        main(["savings", str(jsonl(tmp_path / "empty.jsonl", prompt("only one task"), call("z", 1, 10, 0, 1)))])

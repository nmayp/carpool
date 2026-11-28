import json

import pytest

from carpool.convo import (Conversation, ConvoBackends, ConvoThresholds, ConvoWorkload, MockChat, MockJudge,
                           apply_levers, convo_replay, render, render_report)
from carpool.judge import Judge, calibrate, noninferior
from carpool.types import CachedPrompt, Completion

SYSTEM = "You are the support assistant for Acme.\n" + "\n".join(f"Policy {i}: be precise and polite." for i in range(60))


def convs(n=40):
    out = []
    for i in range(n):
        msgs = [{"role": "user", "content": f"[conv:c{i}] My order number is ORD-{i}."},
                {"role": "assistant", "content": "Thanks, noted."},
                {"role": "user", "content": "What was my order number again?"}]
        ctx = [f"Shipping note {i}: parcels for ORD-{i} leave from depot D{i % 3}. " + "Filler sentence. " * 40]
        out.append(Conversation(f"c{i}", msgs, SYSTEM, ctx, reference=f"Your order number is ORD-{i}."))
    return out


def backends(cheap_quality=1.0):
    refs = {f"c{i}": f"Your order number is ORD-{i}." for i in range(100)}
    facts = {f"c{i}": [f"ORD-{i}"] for i in range(100)}

    def make(name, effort):
        if name == "cheap":
            return MockChat(refs, facts, model="mock-small", price=(0.25, 1.25), quality=cheap_quality)
        return MockChat(refs, facts, quality=0.98 if effort == "low" else 1.0)

    return ConvoBackends(make, {"kind": "simulated (test)"}), set(refs.values())


CAL = {"agreement_noninferiority": 0.9, "agreement_noninferiority_ci": [0.8, 0.95], "n": 80}


def judge(good):
    j = Judge(MockJudge(good))
    j.calibration = CAL
    return j


def test_levers_change_the_request_not_the_original():
    c = convs(1)[0]
    ctx = apply_levers("model:cheap+effort:low+cache+trim-system:200+history:0+compress-context:0.3", c)
    assert (ctx.backend, ctx.effort, ctx.cache) == ("cheap", "low", True)
    assert len(ctx.conv.system) <= 200 and len(ctx.conv.messages) == 1 and len(ctx.conv.context[0]) < len(c.context[0])
    assert len(c.messages) == 3 and len(c.system) > 200  # untouched
    p = render(ctx.conv, "[tag]")
    assert isinstance(p, CachedPrompt) and p.prefix.startswith("[tag]") and "[context]" in p.prefix
    with pytest.raises(ValueError):
        apply_levers("warp:9", c)


def test_replay_finds_the_lever_that_breaks_quality_and_keeps_cheap_safe_ones():
    b, good = backends()
    w = ConvoWorkload("acme", convs(60))
    rep = convo_replay(w, ["model:cheap", "history:0", "cache", "trim-system:300"], b, judge(good), holdout=1.0)
    rows = {(r["plan"], r["cache_state"]): r for r in rep["rows"]}
    assert rows[("baseline (rerun)", "none")]["noninferior"] == 1.0  # noise floor
    assert rows[("history:0", "none")]["noninferior"] == 0.0  # the order number was in the dropped turn
    assert rows[("model:cheap", "none")]["noninferior"] == 1.0 and rows[("model:cheap", "none")]["saving"] > 0.8
    assert rows[("cache", "warm")]["cached_input_tokens"] > 0 and rows[("cache", "cold")]["requests"] == 60
    rec = rep["recommendation"]
    assert rec["plan"] == "model:cheap" and not rec["fallback"]
    assert "history:0" in json.dumps(rec["verdicts"]) and "KEEP" not in render_report(rep).split("\n")[-3]
    assert rep["provenance"]["judge"]["calibration"] == CAL and rep["provenance"]["cache_isolation"] == "off"


def test_judge_must_be_calibrated_and_trusted():
    b, good = backends()
    w = ConvoWorkload("acme", convs(40))
    j = Judge(MockJudge(good))
    rep = convo_replay(w, ["model:cheap"], b, j, holdout=1.0)
    assert rep["recommendation"]["fallback"] and "not calibrated" in rep["recommendation"]["reason"]
    j.calibration = {**CAL, "agreement_noninferiority_ci": [0.5, 0.7]}
    rep = convo_replay(w, ["model:cheap"], b, j, holdout=1.0)
    assert "as low as 50%" in rep["recommendation"]["reason"]
    rep = convo_replay(w, ["model:cheap"], b, Judge(MockJudge(good)), holdout=1.0,
                       thresholds=ConvoThresholds(allow_uncalibrated_judge=True))
    assert not rep["recommendation"]["fallback"] and "unverified" in rep["recommendation"]["reason"]


def test_bounds_and_weaker_cheap_model():
    b, good = backends(cheap_quality=0.85)
    w = ConvoWorkload("acme", convs(50))
    rep = convo_replay(w, ["model:cheap"], b, judge(good), holdout=1.0)
    assert rep["recommendation"]["fallback"]  # ~85% as good: below 90%


def test_judge_runs_both_orders_and_cancels_position_bias():
    class AlwaysA:
        def __call__(self, prompt):
            return Completion('{"winner": "A", "reason": "first is better"}', cost_usd=0.001)

    v = Judge(AlwaysA()).compare("ctx", "x", "y")
    assert v.winner == "tie" and not v.consistent and noninferior(v)
    labelled = [{"context": "c", "answer_a": "good", "answer_b": "bad", "human": "A"},
                {"context": "c", "answer_a": "bad", "answer_b": "good", "human": "B"},
                {"context": "c", "answer_a": "good", "answer_b": "good", "human": "tie"},
                {"context": "c", "answer_a": "bad", "answer_b": "good", "human": "A"}]
    cal = calibrate(Judge(MockJudge({"good"})), labelled)
    assert cal["n"] == 4 and cal["agreement_3way"] == 0.75 and cal["agreement_noninferiority"] == 0.75
    assert cal["confusion_human_by_judge"]["A"]["B"] == 1 and cal["order_inconsistent_rate"] == 0
    assert 0 < cal["agreement_noninferiority_ci"][0] < 0.75 < cal["agreement_noninferiority_ci"][1]


def test_grade_parses_scores():
    class G:
        def __call__(self, prompt):
            return Completion('```json\n{"score": 4, "reason": "close"}\n```')

    assert Judge(G()).grade("c", "a", "ref") == 4


def test_a_noisy_noise_floor_makes_the_run_inconclusive():
    from carpool.convo import ConvoRow, recommend_convo

    def row(plan, ni, saving=0.5):
        ci = None if ni is None else [ni - 0.1, ni + 0.1]
        return ConvoRow(plan, "none", 60, 60, 0, 0, 0, 1.0, 0.01, saving, 1.0, noninferior=ni, noninferior_ci=ci)

    rows = [row("baseline", None, None), row("baseline (rerun)", 0.72), row("model:cheap", 0.7)]
    rec = recommend_convo(rows, ConvoThresholds(), CAL)
    assert rec["fallback"] and rec["inconclusive"] and "inconclusive" in rec["reason"]
    rec = recommend_convo(rows, ConvoThresholds(min_noninferior=0.0), CAL)
    assert rec["plan"] == "model:cheap"  # within 5 points of the noise floor

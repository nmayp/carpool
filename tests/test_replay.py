import json
from types import SimpleNamespace as NS

import pytest

from junyir.agents import openai_messages
from junyir.backends import AnthropicBackend, AnthropicBatchBackend
from junyir.cli import main
from junyir.compress import extractive
from junyir.extract import as_records, grounded
from junyir.pricing import Price, PriceTable
from junyir.replay import (Backends, Thresholds, estimate, load_compiled_fn, mock_backends, parse_plan, recommend,
                            render, replay, split)
from junyir.types import CachedPrompt, Completion
from junyir.workload import Workload

SCHEMA = {"type": "object", "properties": {"vendor": {"type": "string"}, "total": {"type": "number"}},
          "required": ["vendor", "total"], "additionalProperties": False}


def workload(n=100, labelled=True, mock=None):
    recs = []
    for i in range(n):
        v, tot = f"Vendor{i}", round(100 + i * 7.5, 2)
        filler = " ".join(f"Clause {j} of the agreement applies." for j in range(i % 30))
        r = {"id": f"INV-{i:03d}", "text": f"{filler} Invoice from {v}. Amount due: {tot} EUR. Subtotal {tot - 10}."}
        if labelled:
            r["expected"] = {"vendor": v, "total": tot}
        recs.append(r)
    prov = {"mock": mock or {"large": {"overhead": 1500, "min_cache_tokens": 1024},
                             "small": {"overhead": 1500, "error_rate": 0.1}}}
    return Workload("inv", "Extract the vendor and amount due (total).", SCHEMA, as_records(recs),
                    [grounded("vendor", "total")], [{"type": "grounded", "fields": ["vendor", "total"]}],
                    provenance=prov)


def test_plan_grammar():
    p = parse_plan("grouped:k=8+cache+dedup")
    assert (p.base, p.k, p.cache, p.dedup, p.size) == ("grouped", 8, True, True, 8)
    assert parse_plan("routed").routed == "cascade" and parse_plan("grouped+routed:threshold").routed == "threshold"
    assert parse_plan("direct").size == 1 and parse_plan("grouped:k=auto").k == "auto"
    for bad in ("nope", "grouped+warp", "plain+routed", "grouped:z=1", "grouped+routed:magic"):
        with pytest.raises(ValueError):
            parse_plan(bad)


def test_split_is_stable_and_disjoint():
    w = workload(50)
    t1, h1 = split(w.records, 0.7, 3)
    t2, h2 = split(w.records, 0.7, 3)
    assert [r.id for r in h1] == [r.id for r in h2] and not {r.id for r in t1} & {r.id for r in h1}
    assert len(t1) + len(h1) == 50 and split(w.records, 1.0, 0)[0] == []


def test_replay_compares_plans_on_the_same_records():
    w = workload()
    plans = [parse_plan(p) for p in ("grouped", "grouped+cache", "plain", "direct-unchecked")]
    rep = replay(w, plans, mock_backends(w))
    rows = {(r["plan"], r["cache_state"]): r for r in rep["rows"]}
    assert ("direct", "none") in rows  # the fallback is always measured
    assert {r["n"] for r in rep["rows"]} == {rep["records"]["held_out"]}
    cold, warm = rows[("grouped+cache", "cold")], rows[("grouped+cache", "warm")]
    assert cold["cache_write_tokens"] > 0 and warm["cache_write_tokens"] == 0
    assert warm["cached_input_tokens"] > cold["cached_input_tokens"]
    assert rows[("grouped", "none")]["requests"] < rows[("direct", "none")]["requests"]
    assert rows[("plain", "none")]["retry_requests"] == 0 and rows[("direct-unchecked", "none")]["retry_requests"] == 0
    rec = rep["recommendation"]
    assert rec["plan"] != "direct" and not rec["fallback"] and rec["cache_state"] != "warm"
    assert "lowest cost per correct" in rec["reason"]
    assert rep["provenance"]["records_sha256"] and rep["provenance"]["backends"]["kind"].startswith("simulated")
    assert "RECOMMEND" in render(rep)


def test_fallback_to_direct_when_nothing_qualifies_or_evidence_is_thin():
    w = workload()
    rep = replay(w, [parse_plan("grouped")], mock_backends(w), thresholds=Thresholds(min_quality=1.01))
    assert rep["recommendation"]["plan"] == "direct" and rep["recommendation"]["fallback"]
    rep = replay(w, [parse_plan("grouped")], mock_backends(w), thresholds=Thresholds(min_records=500))
    assert "insufficient evidence" in rep["recommendation"]["reason"]


def test_latency_threshold_rules_out_batch_api():
    w = workload()
    plans = [parse_plan("grouped"), parse_plan("grouped+batch")]
    loose = replay(w, plans, mock_backends(w))
    assert loose["recommendation"]["plan"] == "grouped+batch"
    strict = replay(w, plans, mock_backends(w), thresholds=Thresholds(max_elapsed_ratio=2.0))
    assert strict["recommendation"]["plan"] == "grouped"
    batch = next(r for r in strict["rows"] if r["plan"] == "grouped+batch")
    assert batch["elapsed_seconds"] >= 600


def test_routing_counts_both_models_and_regressions():
    w = workload(mock={"large": {"overhead": 1500}, "small": {"overhead": 1500, "error_rate": 0.3, "undetectable": 1.0}})
    rep = replay(w, [parse_plan("routed")], mock_backends(w))
    routed = next(r for r in rep["rows"] if r["plan"] == "routed")
    assert set(routed["models"]) == {"mock-small", "mock-large"} or set(routed["models"]) == {"mock-small"}
    assert routed["regressions"]  # undetectable cheap-model errors cost correct records
    assert rep["recommendation"]["plan"] == "direct"
    with pytest.raises(ValueError, match="cheap backend"):
        replay(w, [parse_plan("routed")], Backends(primary=mock_backends(w).primary))


def test_unlabelled_workload_says_quality_is_check_pass_rate():
    w = workload(labelled=False)
    w2 = workload()
    b = mock_backends(w2)  # the simulated model needs answers; the workload under test has none
    rep = replay(w, [parse_plan("grouped")], b)
    assert "not accuracy" in rep["rows"][0]["quality_basis"]
    assert "not accuracy" in rep["recommendation"]["reason"] or rep["recommendation"]["fallback"]


def test_compiled_and_compression_paths(tmp_path):
    code = tmp_path / "solve.py"
    code.write_text("import re\n"
                    "def solve(text):\n"
                    "    m = re.search(r'Invoice from (\\\\S+)\\\\. Amount due: ([\\\\d.]+)', text)\n"
                    "    if not m or not m.group(1).endswith('5'):\n"
                    "        return None\n"
                    "    return {'vendor': m.group(1), 'total': float(m.group(2))}\n")
    w = workload()
    fn = load_compiled_fn(str(code))
    rep = replay(w, [parse_plan("grouped+compiled"), parse_plan("grouped+compress")], mock_backends(w),
                 compiled=fn, compressor=extractive(0.3))
    rows = {r["plan"]: r for r in rep["rows"]}
    comp = rows["grouped+compiled"]
    assert comp["correct"] == comp["n"] and comp["requests"] < rows["direct"]["requests"]
    assert rows["grouped+compress"]["retry_requests"] > 0  # compression cut values, retries recovered them
    with pytest.raises(ValueError, match="needs --compiled"):
        replay(w, [parse_plan("grouped+compiled")], mock_backends(w))


def test_auto_group_size_uses_the_tuning_split():
    w = workload(120)
    rep = replay(w, [parse_plan("grouped:k=auto")], mock_backends(w))
    row = next(r for r in rep["rows"] if r["plan"] == "grouped:k=auto")
    assert row["calibration"]["chosen_k"] >= 1 and row["calibration"]["tune_records"] == rep["records"]["tuning"]


def test_estimate_needs_prices_and_counts_cache_runs_twice():
    w = workload()
    prices = PriceTable({"m": Price(2.0, 10.0), "s": Price(0.1, 0.5)})
    est = estimate(w, [parse_plan("grouped"), parse_plan("grouped+cache"), parse_plan("routed")], prices, "m", "s")
    by = {p["plan"]: p for p in est["plans"]}
    assert by["direct"]["requests"] > by["grouped"]["requests"] and by["grouped+cache"]["runs"] == 2
    assert by["routed"]["usd"] < by["grouped"]["usd"] and est["total_usd"] > 0
    with pytest.raises(ValueError):
        estimate(w, [parse_plan("grouped")], prices, "unknown-model")


def test_recommend_requires_a_saving():
    def row(plan, cpc, q=1.0, state="none"):
        from junyir.replay import Row

        return Row(plan, state, 50, 50, q, "expected answers", 50, 0, 10, 0, 0, 0, 0, 0, cpc * 50, "reported", 0, 0,
                   cpc, 1.0, 1.0, False, {})

    rec = recommend([row("direct", 1.0), row("grouped", 0.97)], Thresholds())
    assert rec["plan"] == "direct" and "need 5%" in rec["verdicts"][1]["reasons"][0]
    rec = recommend([row("direct", 1.0), row("grouped", 0.5), row("grouped+cache", 0.1, state="warm")], Thresholds())
    assert rec["plan"] == "grouped"
    rec = recommend([row("direct", 1.0), row("grouped+cache", 0.1, state="warm")], Thresholds(allow_warm=True))
    assert rec["plan"] == "grouped+cache"


def test_anthropic_backends_mark_the_prefix_for_caching():
    sent = {}
    usage = NS(input_tokens=10, cache_read_input_tokens=0, cache_creation_input_tokens=1500, output_tokens=5)
    msg = NS(stop_reason="end_turn", content=[NS(type="text", text="[]")], usage=usage, model="claude-x")

    class Client:
        beta = NS(messages=NS(create=lambda **kw: sent.update(kw) or msg))

    b = AnthropicBackend("claude-x", client=Client())
    c = b(CachedPrompt("PREFIX", "SUFFIX"))
    assert sent["system"] == [{"type": "text", "text": "PREFIX", "cache_control": {"type": "ephemeral"}}]
    assert sent["messages"] == [{"role": "user", "content": "SUFFIX"}]
    assert (c.input_tokens, c.cache_write_tokens, c.model) == (1510, 1500, "claude-x")
    b("plain prompt")
    assert "system" not in sent or sent.get("messages") == [{"role": "user", "content": "plain prompt"}]
    p = AnthropicBatchBackend("m", client=object())._params(CachedPrompt("A", "B"))
    assert p["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert openai_messages(CachedPrompt("A", "B")) == [{"role": "system", "content": "A"}, {"role": "user", "content": "B"}]
    assert Price(1.0, 2.0).cost(Completion("", 1_000_000, 0, 0, batch=True)) == 0.5


def test_cli_replay(tmp_path, capsys):
    w = workload(60)
    (tmp_path / "r.jsonl").write_text("\n".join(json.dumps({"id": r.id, "text": r.text, "expected": r.expected})
                                                for r in w.records))
    (tmp_path / "w.json").write_text(json.dumps({"name": "inv", "instructions": w.instructions, "schema": SCHEMA,
                                                 "records": "r.jsonl", "checks": w.check_specs,
                                                 "provenance": w.provenance}))
    out = tmp_path / "rep.json"
    assert main(["replay", str(tmp_path / "w.json"), "--plans", "grouped,grouped+cache", "--json", str(out),
                 "--min-records", "10"]) == 0
    rep = json.loads(out.read_text())
    assert rep["recommendation"]["plan"] and len(rep["rows"]) == 4
    assert "Simulated backends" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="spend money"):
        main(["replay", str(tmp_path / "w.json"), "--backend", "anthropic:claude-x"])
    (tmp_path / "p.json").write_text(json.dumps({"models": {"claude-x": {"input": 2, "output": 10}}}))
    assert main(["replay", str(tmp_path / "w.json"), "--backend", "anthropic:claude-x", "--prices",
                 str(tmp_path / "p.json")]) == 2
    assert "estimated cost of this replay" in capsys.readouterr().out


def test_junyir_compile_output_plugs_into_replay(tmp_path):
    """compile_log on (record text, expected dict) pairs -> a promoted file -> +compiled plan."""
    from junyir.compile import compile_log, render

    w = workload(120)
    code = ("```python\nimport re\ndef solve(text):\n"
            "    m = re.search(r'Invoice from (\\S+)\\. Amount due: ([\\d.]+) EUR', text)\n"
            "    return {'vendor': m.group(1), 'total': float(m.group(2))} if m else None\n```")

    class Writer:  # stands in for the model that writes the function
        def __call__(self, prompt):
            return Completion(code, cost_usd=0.01)

    tune, held = split(w.records, 0.7, 0)
    pairs = [(r.text, r.expected) for r in tune]
    res = compile_log(pairs, Writer(), "extract vendor and total", val_frac=0.9)
    assert res.promoted, res.reason
    path = tmp_path / "solve.py"
    path.write_text(render(res))
    rep = replay(w, [parse_plan("grouped+compiled")], mock_backends(w), compiled=load_compiled_fn(str(path)))
    row = next(r for r in rep["rows"] if r["plan"] == "grouped+compiled")
    assert row["requests"] == 0 and row["correct"] == row["n"]


def test_direct_variants_do_not_replace_the_baseline():
    w = workload(60)
    rep = replay(w, [parse_plan("direct:retries=1"), parse_plan("grouped")], mock_backends(w),
                 thresholds=Thresholds(min_records=10))
    names = [r["plan"] for r in rep["rows"]]
    assert names[0] == "direct" and "direct:retries=1" in names and rep["recommendation"]["plan"]


def test_live_backends_get_a_cache_isolating_tag_per_plan():
    w = workload(40)
    seen = []
    mb = mock_backends(w)

    def factory():
        inner = mb.primary()

        def call(prompt):
            seen.append(prompt.split("\n", 1)[0])
            return inner(prompt)
        return call

    replay(w, [parse_plan("grouped")], Backends(primary=factory, describe={"kind": "live"}),
           thresholds=Thresholds(min_records=5))
    tags = {s for s in seen if s.startswith("[replay run ")}
    assert len(tags) == 2  # one per plan (direct, grouped)
    seen.clear()
    replay(w, [parse_plan("grouped")], Backends(primary=factory, describe={"kind": "simulated (test)"}),
           thresholds=Thresholds(min_records=5))
    assert not any(s.startswith("[replay run ") for s in seen)


def test_report_paths_are_relative(tmp_path, monkeypatch):
    from junyir.replay import display_path

    (tmp_path / "data").mkdir()
    monkeypatch.chdir(tmp_path)
    assert display_path(tmp_path / "data" / "w.json") == "data/w.json"
    assert display_path("/elsewhere/dir/w.json") == "w.json"
    assert display_path(None) is None


def test_cache_minimums_table_and_note():
    from junyir.cache_minimums import cache_note, min_cache_tokens
    assert min_cache_tokens("claude-sonnet-5-5") == 512
    assert min_cache_tokens("anthropic:claude-haiku-5-5") == 512
    assert min_cache_tokens("claude-sonnet-5") == 1024
    assert min_cache_tokens("claude-haiku-4-5-20251001") == 4096
    assert min_cache_tokens("gpt-x") is None
    assert "under" in cache_note("claude-sonnet-5-5", 300) and "prompt-caching" in cache_note("claude-sonnet-5-5", 300)
    assert cache_note("claude-sonnet-5-5", 600) == "" and cache_note("gpt-x", 1) == ""


def test_replay_notes_short_cache_prefix():
    import dataclasses
    from junyir import replay as R
    from junyir.workload import load_workload
    w = load_workload("bench/suite/data/tickets/workload.json")
    b = R.mock_backends(w)
    b = dataclasses.replace(b, describe={**b.describe, "primary": "anthropic:claude-sonnet-5-5"})
    rep = R.replay(w, [R.parse_plan("grouped+cache")], b)
    cache_rows = [r for r in rep["rows"] if r["cache_state"] in ("cold", "warm")]
    assert cache_rows and all("minimum for prompt caching" in r["note"] for r in cache_rows)
    assert "note: shared prefix" in R.render(rep)


def test_anthropic_cache_breakpoint_is_on_the_shared_prefix():
    from junyir.backends import anthropic_messages
    from junyir.types import CachedPrompt
    m = anthropic_messages(CachedPrompt("PREFIX", "SUFFIX"), "1h")
    assert m["system"] == [{"type": "text", "text": "PREFIX", "cache_control": {"type": "ephemeral", "ttl": "1h"}}]
    assert m["messages"] == [{"role": "user", "content": "SUFFIX"}]
    assert "system" not in anthropic_messages("plain")


def _tickets():
    from junyir.replay import mock_backends
    from junyir.workload import load_workload

    w = load_workload("bench/suite/data/tickets/workload.json")
    return w, mock_backends(w)


def test_routed_agree_needs_a_grouped_base():
    import pytest

    from junyir.replay import parse_plan

    assert parse_plan("grouped+routed:agree").routed == "agree"
    with pytest.raises(ValueError, match="grouped base"):
        parse_plan("direct+routed:agree")
    with pytest.raises(ValueError):
        parse_plan("grouped+routed:nonsense")


def test_routed_agree_escalates_disagreements_and_accounts_for_every_call():
    from junyir.extract import score
    from junyir.replay import parse_plan, run_plan

    w, b = _tickets()
    recs = w.records[:60]
    res, _ = run_plan(parse_plan("grouped+routed:agree"), w, recs, b)
    cheap, _ = run_plan(parse_plan("grouped+routed"), w, recs, b)
    assert set(res.records) == {r.id for r in recs}
    routes = {r.route for r in res}
    assert routes <= {"agree", "escalated"} and "agree" in routes
    esc = [r for r in res if r.route == "escalated"]
    assert esc and all(r.tier == "strong" for r in esc)
    # every call of the three passes is in the ledger, and passes are labelled
    assert {q["pass"] for q in res.requests} <= {"a", "b", "c"} and "c" in {q["pass"] for q in res.requests}
    exp = {r.id: w.expected[r.id] for r in recs if r.id in w.expected}
    assert score(res, exp)["correct"] >= score(cheap, exp)["correct"]


def test_partial_labels_use_only_scored_records_for_evidence():
    w = workload(40)
    backends = mock_backends(w)
    for r in w.records[1:]:
        r.meta.pop("expected")
    rep = replay(w, [parse_plan("grouped")], backends, holdout=1)
    for r in rep["rows"]:
        assert (r["n"], r["labeled_n"], r["correct"]) == (40, 1, 1)
        assert r["quality"] == 1 and r["quality_ci"][0] < 0.3
        assert r["cost_per_correct"] == pytest.approx(r["cost_usd"])
    assert rep["recommendation"]["fallback"]
    assert "1 scored held-out" in rep["recommendation"]["reason"]
    assert "Only 1/40 records labeled" in render(rep)


def test_no_labels_in_held_out_split_keeps_quality_unknown():
    w = workload(40)
    backends = mock_backends(w)
    _, held = split(w.records, 0.7, 0)
    for r in held:
        r.meta.pop("expected")
    rep = replay(w, [parse_plan("grouped")], backends)
    assert all(r["quality"] is None and r["quality_ci"] is None for r in rep["rows"])
    assert rep["recommendation"]["fallback"] and "0 scored" in rep["recommendation"]["reason"]

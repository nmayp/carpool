import json
import os

import pytest

from carpool.agents import OpenAICompatBackend
from carpool.audit import load_calls
from carpool.cli import main
from carpool.extract import as_records, extract, grounded
from carpool.gateway import LiteLLMBackend, completion_from_litellm, usage_line
from carpool.mock_gateway import MockGateway, gateway_for_workload
from carpool.mockllm import MockLLM
from carpool.replay import mock_backends
from carpool.rollout import KILL_SWITCH, Policy, PolicyStore, bucket, record_feedback, report, run_workflow
from carpool.types import CachedPrompt
from carpool.workload import Workload

SCHEMA = {"type": "object", "properties": {"vendor": {"type": "string"}, "total": {"type": "number"}},
          "required": ["vendor", "total"], "additionalProperties": False}


def workload(n=120, mock=None):
    recs = [{"id": f"r{i:03d}", "text": f"Invoice from Vendor{i}. Amount due: {100 + i} EUR.",
             "expected": {"vendor": f"Vendor{i}", "total": 100 + i}} for i in range(n)]
    return Workload("inv", "Extract the vendor and amount due.\n" + "Guidance line.\n" * 300, SCHEMA,
                    as_records(recs), [grounded("vendor", "total")], [{"type": "grounded", "fields": ["vendor", "total"]}],
                    provenance={"mock": mock or {"large": {"overhead": 500, "error_rate": 0.02}}})


# --- LiteLLM backend and logger -----------------------------------------------

def test_litellm_backend_shapes_requests_and_reads_usage():
    seen = {}

    def fake(**kw):
        seen.clear()
        seen.update(kw)
        return {"model": "anthropic/x", "choices": [{"message": {"content": "[]"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 60},
                          "cache_creation_input_tokens": 0},
                "_hidden_params": {"response_cost": 0.0012}}

    b = LiteLLMBackend("anthropic/x", workflow="wf", completion=fake, cache_control=True)
    c = b(CachedPrompt("PREFIX", "SUFFIX"))
    assert seen["messages"][0] == {"role": "system", "content": [{"type": "text", "text": "PREFIX",
                                                                  "cache_control": {"type": "ephemeral"}}]}
    assert seen["metadata"] == {"carpool_workflow": "wf", "tags": ["wf"]}
    assert (c.input_tokens, c.cached_input_tokens, c.cost_usd, c.model) == (100, 60, 0.0012, "anthropic/x")
    LiteLLMBackend("x", completion=fake)(CachedPrompt("P", "S"))
    assert seen["messages"][0] == {"role": "system", "content": "P"}
    LiteLLMBackend("litellm_proxy/m", workflow="wf", completion=fake)("plain")
    assert seen["extra_body"]["metadata"]["carpool_workflow"] == "wf" and "metadata" not in seen
    assert seen["messages"] == [{"role": "user", "content": "plain"}]
    assert completion_from_litellm({"choices": [], "usage": {}}).cost_usd == 0.0


def test_usage_line_keeps_hashes_not_text():
    payload = {"model": "openai/m", "prompt_tokens": 10, "completion_tokens": 2, "response_cost": 0.01,
               "startTime": 1.0, "endTime": 1.5, "status": "success",
               "request_tags": ["User-Agent: OpenAI", "billing"],
               "messages": [{"role": "system", "content": "SECRET INSTRUCTIONS"}, {"role": "user", "content": "doc"}],
               "metadata": {"requester_metadata": {}}}
    line = usage_line(payload)
    assert line["workflow"] == "billing" and line["latency_ms"] == 500 and line["prefix_hash"]
    assert "SECRET" not in json.dumps(line)
    assert usage_line(payload, call_meta={"carpool_workflow": "wf"})["workflow"] == "wf"
    assert "SECRET INSTRUCTIONS" in usage_line(payload, keep_text=True)["prompt"]


def test_litellm_sdk_against_mock_gateway(tmp_path):
    litellm = pytest.importorskip("litellm")
    from carpool.gateway import CarpoolUsageLogger

    w = workload(20)
    log = tmp_path / "u.jsonl"
    litellm.callbacks = [CarpoolUsageLogger(str(log))]
    try:
        with gateway_for_workload(w) as gw:
            b = LiteLLMBackend("openai/mock-large", workflow="inv", api_base=gw.url, api_key="k", cache_control=True)
            res = extract(w.records, w.instructions, w.schema, b, checks=w.checks, max_batch=5, cache=True, workers=1)
        assert len(res.ok) == 20 and res.ledger.cost_usd > 0
        assert any(c.cached_input_tokens for c in res.ledger.calls)  # cache_control reached the gateway
        import time

        for _ in range(50):
            if log.exists() and len(log.read_text().splitlines()) >= len(res.requests):
                break
            time.sleep(0.1)
        calls, _ = load_calls([str(log)])
        assert {c.workflow for c in calls} == {"inv"} and all(c.cost_usd for c in calls)
    finally:
        litellm.callbacks = []


# --- mock gateway ------------------------------------------------------------

def test_mock_gateway_http_round_trip(tmp_path):
    w = workload(10)
    log = tmp_path / "gw.jsonl"
    with gateway_for_workload(w, log_path=str(log)) as gw:
        b = OpenAICompatBackend("mock-large", base_url=gw.url)
        res = extract(w.records, w.instructions, w.schema, b, max_batch=5, cache=True)
        assert len(res.ok) == 10 and res.ledger.cost_usd > 0  # cost from usage.cost
        assert not any(c.cached_input_tokens for c in res.ledger.calls)  # no cache_control: explicit caching only
    lines = [json.loads(l) for l in log.read_text().splitlines()]
    assert len(lines) == len(res.requests) and all("prompt" not in l and l["prefix_hash"] for l in lines)
    m = MockGateway({"a": MockLLM({})}, auto_cache=True)
    code, out, _ = m.handle({"model": "a", "messages": [{"role": "system", "content": "x" * 8000},
                                                        {"role": "user", "content": "hi"}]})
    code2, out2, hdr = m.handle({"model": "a", "messages": [{"role": "system", "content": "x" * 8000},
                                                           {"role": "user", "content": "yo"}]})
    assert out2["usage"]["prompt_tokens_details"]["cached_tokens"] > 0 and "x-litellm-response-cost" in hdr
    assert m.handle({"model": "nope", "messages": []})[0] == 404


# --- policies and rollout ------------------------------------------------------

def test_policy_store(tmp_path):
    s = PolicyStore(str(tmp_path / "p.json"))
    s.set(Policy("inv", "grouped+cache", 20))
    assert s.get("inv").plan == "grouped+cache" and s.get("inv").enabled
    s.disable("inv", "dip")
    assert not s.get("inv").enabled and s.get("inv").disabled_reason == "dip"
    s.enable("inv")
    assert s.get("inv").enabled
    with pytest.raises(ValueError):
        s.set(Policy("x", "warp-drive"))
    with pytest.raises(ValueError):
        s.set(Policy("x", "grouped", 150))
    with pytest.raises(KeyError):
        s.disable("missing", "x")
    assert bucket("inv", "r1") == bucket("inv", "r1") and 0 <= bucket("inv", "r1") < 100


def test_rollout_splits_logs_reports_and_switches_off(tmp_path, monkeypatch):
    w = workload(200)
    store = PolicyStore(str(tmp_path / "p.json"))
    store.set(Policy("inv", "grouped+cache", 30))
    log = str(tmp_path / "realized.jsonl")
    out = run_workflow("inv", w, mock_backends(w), store, log)
    assert set(out.arms) == {"control", "policy"} and list(out.results) == [r.id for r in w.records]
    n_policy = out.arms["policy"]["records"]
    assert 35 <= n_policy <= 85  # ~30% of 200
    again = run_workflow("inv", w, mock_backends(w), store, log)
    assert again.arms["policy"]["records"] == n_policy  # stable assignment
    for rid in list(out.results)[:30]:
        record_feedback(log, "inv", rid, True)
    rep = report(log)["workflows"]["inv"]
    assert rep["policy"]["cost_per_resolved"] < rep["control"]["cost_per_resolved"]
    assert rep["comparison"]["saving_per_resolved"] > 0 and rep["control"]["feedback"] + rep["policy"]["feedback"] == 60
    store.disable("inv", "test")
    off = run_workflow("inv", w, mock_backends(w), store, log)
    assert list(off.arms) == ["direct (policy disabled)"] and off.arms["direct (policy disabled)"]["records"] == 200
    store.enable("inv")
    monkeypatch.setenv(KILL_SWITCH, "1")
    killed = run_workflow("inv", w, mock_backends(w), store, log)
    assert list(killed.arms) == ["direct (kill switch)"]


def test_guard_disables_a_policy_that_does_worse(tmp_path):
    w = workload(200, mock={"large": {"overhead": 500, "error_rate": 0.3, "undetectable": 0.0}})
    store = PolicyStore(str(tmp_path / "p.json"))
    store.set(Policy("inv", "plain", 50, min_records_for_guard=20, max_unresolved_rate=0.02,
                     max_check_pass_drop=0.02))
    log = str(tmp_path / "r.jsonl")
    out = run_workflow("inv", w, mock_backends(w), store, log)
    assert out.events and out.events[0]["event"] == "policy disabled by guard"
    assert not store.get("inv").enabled and store.get("inv").disabled_reason.startswith("guard:")
    assert report(log)["events"]


def test_cli_policy_and_rollout(tmp_path, capsys):
    w = workload(60)
    (tmp_path / "r.jsonl").write_text("\n".join(json.dumps({"id": r.id, "text": r.text, "expected": r.expected})
                                                for r in w.records))
    (tmp_path / "w.json").write_text(json.dumps({"name": "inv", "instructions": w.instructions, "schema": SCHEMA,
                                                 "records": "r.jsonl", "checks": w.check_specs,
                                                 "provenance": w.provenance}))
    store, log = str(tmp_path / "p.json"), str(tmp_path / "l.jsonl")
    main(["policy", "set", "inv", "--plan", "grouped", "--rollout", "50", "--store", store])
    main(["rollout", "run", str(tmp_path / "w.json"), "--workflow", "inv", "--store", store, "--log", log])
    main(["rollout", "report", log])
    main(["policy", "disable", "inv", "--store", store, "--reason", "manual"])
    main(["policy", "list", "--store", store])
    out = capsys.readouterr().out
    assert "policy vs control" in out and "OFF inv" in out
    with pytest.raises(SystemExit, match="spend money"):
        main(["rollout", "run", str(tmp_path / "w.json"), "--workflow", "inv", "--backend", "anthropic:x",
              "--store", store, "--log", log])
    os.environ.pop(KILL_SWITCH, None)


def test_guard_ignores_runs_from_an_earlier_policy_version(tmp_path):
    bad = workload(200, mock={"large": {"overhead": 500, "error_rate": 0.3, "undetectable": 0.0}})
    store = PolicyStore(str(tmp_path / "p.json"))
    log = str(tmp_path / "r.jsonl")
    store.set(Policy("inv", "plain", 50, min_records_for_guard=20, max_unresolved_rate=0.02))
    run_workflow("inv", bad, mock_backends(bad), store, log)
    assert not store.get("inv").enabled  # the bad plan tripped the guard
    good = workload(200)
    store.set(Policy("inv", "grouped:k=5", 50, min_records_for_guard=20, max_unresolved_rate=0.02))
    out = run_workflow("inv", good, mock_backends(good), store, log)
    assert out.events == [] and store.get("inv").enabled  # judged on its own runs only


def test_claude_code_litellm_provider_maps_usage_and_cost(monkeypatch):
    pytest.importorskip("litellm")
    import importlib.util
    import sys
    from pathlib import Path

    from carpool.types import Completion

    path = Path(__file__).resolve().parents[1] / "integrations" / "litellm" / "claude_code_provider.py"
    spec = importlib.util.spec_from_file_location("claude_code_provider", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["claude_code_provider"] = mod
    spec.loader.exec_module(mod)
    seen = {}

    class FakeCLI:
        def __init__(self, model, extra=""):
            seen["model"], seen["extra"] = model, extra

        def __call__(self, prompt):
            seen["prompt"] = prompt
            return Completion("[]", input_tokens=120, cached_input_tokens=100, output_tokens=3, cost_usd=0.004,
                              model="claude-sonnet-5-5")

    monkeypatch.setattr(mod, "ClaudeCodeBackend", FakeCLI)
    r = mod.handler.completion("claude-code/claude-sonnet-5-5",
                               [{"role": "system", "content": "PREFIX"}, {"role": "user", "content": "SUFFIX"}])
    assert seen["model"] == "claude-sonnet-5-5" and '--tools ""' in seen["extra"]
    assert seen["prompt"] == "PREFIX\n\nSUFFIX"
    assert r.choices[0].message.content == "[]" and r.usage.prompt_tokens == 120
    assert r._hidden_params["response_cost"] == 0.004


def test_rollout_costs_calls_with_a_price_table(tmp_path):
    """A backend that reports no price (a raw API) is costed from the table, and the arm is marked complete."""
    from carpool.pricing import Price, PriceTable
    from carpool.rollout import _arm_cost
    from carpool.types import Completion

    class Led:
        calls = [Completion(text="x", input_tokens=1_000_000, output_tokens=1_000_000, model="m")]

    class Res:
        ledger = Led()

    usd, complete = _arm_cost(Res(), PriceTable({"m": Price(input=3.0, output=15.0)}))
    assert complete and abs(usd - 18.0) < 1e-9
    usd, complete = _arm_cost(Res(), None)
    assert usd == 0.0 and not complete

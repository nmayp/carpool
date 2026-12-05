import json

import pytest

from carpool.proxy_policy import CHAT, MESSAGES, ProxyPolicies
from carpool.qualification import REPORT_KIND, assessment, fingerprint, summarize


ORIGIN = "https://api.anthropic.com/v1"
PLAN = "tool-context:0.65"
BODY = {"model": "tested-model", "output_config": {"effort": "medium"}, "thinking": {"type": "disabled"}}


def paired_tasks():
    return [{"task": f"t{i}", "repository": f"project-{i % 2}", "category": f"kind-{i % 3}",
             "baseline": {"passed": True, "cost_usd": 0.02, "calls": 2},
             "candidate": {"passed": True, "cost_usd": 0.005 if i < 8 else 0.02,
                           "calls": 2, "changed": i < 8}} for i in range(12)]


def evidence(tasks=None):
    return {"kind": REPORT_KIND, "mode": "live", "complete": True, "path": MESSAGES, "upstream": ORIGIN,
            "fingerprint": fingerprint("dev", BODY["model"], PLAN, MESSAGES, ORIGIN),
            "tasks": paired_tasks() if tasks is None else tasks}


def config(tmp_path, include_evidence=True, trial=False, plan=PLAN):
    filename = tmp_path / "policies.json"
    fields = {"model": BODY["model"], "plan": plan}
    if include_evidence:
        fields["evidence"] = "evidence.json"
    filename.write_text(json.dumps({"trial": trial, "default_workflow": "dev", "policies": {"dev": fields}}))
    return filename


def test_cost_per_completed_task_counts_spend_on_failures():
    tasks = paired_tasks()
    tasks[0]["candidate"]["passed"] = False
    result = summarize(tasks)
    assert result["candidate_usd_per_success"] == pytest.approx((8 * 0.005 + 4 * 0.02) / 11)
    assert result["regressed_tasks"] == ["t0"]
    assert result["changed_regression_rate_upper_95"] > 0.1
    assert not assessment(evidence(tasks))[0]


def test_preserves_baseline_for_missing_failed_stale_or_simulated_evidence(tmp_path):
    path = config(tmp_path)
    assert ProxyPolicies(path).select(MESSAGES, b"{}", BODY, {}, ORIGIN) is None
    report = evidence()
    dest = tmp_path / "evidence.json"
    for bad in (dict(report, mode="fixture"), dict(report, complete=False), dict(report, fingerprint="expired")):
        dest.write_text(json.dumps(bad))
        assert ProxyPolicies(path).select(MESSAGES, b"{}", BODY, {}, ORIGIN) is None
    dest.write_text("{")
    assert ProxyPolicies(path).select(MESSAGES, b"{}", BODY, {}, ORIGIN) is None


def test_verified_policy_is_bound_to_matching_model_effort_protocol_and_provider(tmp_path):
    (tmp_path / "evidence.json").write_text(json.dumps(evidence()))
    p = ProxyPolicies(config(tmp_path))
    assert p.select(MESSAGES, b"{}", BODY, {}, ORIGIN).plan == PLAN
    assert p.select(MESSAGES, b"{}", {"model": BODY["model"]}, {}, ORIGIN) is None
    assert p.select(MESSAGES, b"{}", {**BODY, "thinking": {"type": "adaptive"}}, {}, ORIGIN) is None
    assert p.select(MESSAGES, b"{}", {**BODY, "model": "different"}, {}, ORIGIN) is None
    assert p.select(CHAT, b"{}", BODY, {}, ORIGIN) is None
    assert p.select(MESSAGES, b"{}", BODY, {}, "https://example.test/v1") is None
    assert ProxyPolicies(config(tmp_path, plan="tool-context:0.8")).select(MESSAGES, b"{}", BODY, {}, ORIGIN) is None


def test_explicit_trial_remains_available(tmp_path):
    policy = ProxyPolicies(config(tmp_path, include_evidence=False, trial=True))
    assert policy.select(MESSAGES, b"{}", BODY, {}, ORIGIN).plan == PLAN


def test_conversation_cache_evidence_preserves_adaptive_thinking_scope(tmp_path):
    plan = "cache-conversation"
    report = evidence()
    report["fingerprint"] = fingerprint("dev", BODY["model"], plan, MESSAGES, ORIGIN)
    dest = tmp_path / "evidence.json"
    dest.write_text(json.dumps(report))
    adaptive = {**BODY, "thinking": {"type": "adaptive"}}
    path = config(tmp_path, plan=plan)
    assert ProxyPolicies(path).select(MESSAGES, b"{}", adaptive, {}, ORIGIN) is None
    report["thinking"] = "adaptive"
    dest.write_text(json.dumps(report))
    p = ProxyPolicies(path)
    assert p.select(MESSAGES, b"{}", adaptive, {}, ORIGIN).plan == plan
    assert p.select(MESSAGES, b"{}", BODY, {}, ORIGIN) is None


def test_qualification_requires_positive_lower_bound_and_enough_changed_baselines():
    good = evidence()
    assert assessment(good)[0]
    for row in good["tasks"]:
        row["candidate"]["cost_usd"] = row["baseline"]["cost_usd"]
    assert not assessment(good)[0]
    fewer = evidence(paired_tasks()[:5])
    assert not assessment(fewer)[0]

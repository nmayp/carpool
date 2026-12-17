import pytest

from bench.claude_pilot import fixture, score, template


def test_pilot_scoring_includes_failures_and_losses():
    scored = score(fixture())
    assert scored["synthetic"] and scored["decision"] == "fixture only"
    both = scored["overall"]
    assert both["regressions"] == [["click-repair", "repair-1"]]
    assert both["repeat"]["accepted"] == 23 and both["shared"]["accepted"] == 24
    assert both["repeat"]["usd_per_accepted"] == pytest.approx((.13 * 4 + .095 * 12) / 23)
    assert both["usd_per_accepted_savings_pct"] < 0 and len(both["more_expensive"]) == 4
    assert both["exploratory_paired_95_pct"] is None  # only four independent projects
    assert both["resampling_unit"] == "project"
    assert scored["criteria"]["projects"] == 4
    assert scored["families"]["docs"]["exploratory_paired_95_pct"] is None
    assert scored["families"]["docs"]["usd_per_accepted_savings_pct"] == pytest.approx(-30)
    assert set(template("fresh", "rtk")["versions"]) == {"fresh", "rtk"}
    with pytest.raises(ValueError):
        score(template())


@pytest.mark.parametrize("key,value", [("permissions", "different"), ("model", "other"), ("effort", "low"),
                                      ("cache", "warm"), ("checks", {}), ("usd", None), ("calls", -1)])
def test_pilot_refuses_unmatched_or_incomplete_arms(key, value):
    data = fixture()
    data["blocks"][0]["repeat"][key] = value
    with pytest.raises(ValueError):
        score(data)


def test_walkthrough_matches_the_archived_session_aggregates():
    from examples.claude_replay import panels
    text = "\n".join(line for title, lines in panels() for line in lines)
    assert "12 / 12 passed" in text and "49.7%" in text and "17.9 points" in text
    assert "Already working in one chat?" in text


def comparison(n):
    from copy import deepcopy
    data = template(candidate="compact")
    data["versions"] = {"shared": "plain", "compact": "test"}
    original = data["blocks"][:4]
    data.update(blocks=[], projects={})
    for i in range(n):
        for base in original:
            block = deepcopy(base)
            block["id"] = f"project-{i}-{block['family']}"
            data["projects"][block["id"]] = f"project-{i}"
            for a in data["versions"]:
                run = block[a] = dict.fromkeys(base[a], "same")
                run.update(calls=4, retries=0, resends=0, input=200, cache_read=500, cache_write=80, output=30,
                           usd=1 if a == "shared" else .8, seconds=10, checks=dict.fromkeys(base[a]["checks"], True))
            data["blocks"].append(block)
    return data


def test_gate_requires_independent_projects_frozen_checks_and_no_losses():
    from bench.claude_pilot import _design
    d = comparison(4)
    design = _design(d)
    s = score(d, design)
    assert s["decision"] == "inconclusive pilot"
    assert s["criteria"]["any_loss_upper_95_pct_if_zero"] == pytest.approx(52.7129, abs=.001)
    assert "missing pre-run design" in score(d)["criteria"]["reasons"]
    d["blocks"][0]["compact"]["checks"]["repair-1"] = False
    assert "lost at least one baseline pass" in score(d, design)["criteria"]["reasons"]
    d["projects"].pop(d["blocks"].pop()["id"])
    with pytest.raises(ValueError, match="pre-run design"):
        score(d, design)


def test_confirmatory_thresholds_and_unfavorable_family():
    from bench.claude_pilot import _design
    data = comparison(149)
    frozen = _design(data)
    result = score(data, frozen)
    assert result["criteria"]["any_loss_upper_95_pct_if_zero"] < 2
    assert result["criteria"]["reasons"] == []
    assert result["overall"]["savings_lower_95_pct"] == pytest.approx(20)
    assert result["decision"].startswith("meets")
    for x in data["blocks"]:
        if x["family"] == "docs":
            x["compact"]["usd"] = .9
    result = score(data, frozen)
    assert result["overall"]["savings_lower_95_pct"] > 15
    assert result["criteria"]["reasons"] == [
        "docs lacks a 95% lower savings bound of at least 15% on total spend",
        "docs lacks a 95% lower savings bound of at least 15% on cost per pass",
    ]


def test_legacy_inputs_remain_exploratory():
    d = fixture()
    del d["projects"]
    s = score(d)
    assert len(s["overall"]["exploratory_paired_95_pct"]) == 2
    assert s["overall"]["resampling_unit"] == "queue"
    assert s["decision"] == "fixture only"


def test_new_gate_cannot_certify_fixtures_or_missing_usage():
    from bench.claude_pilot import _design
    data = comparison(11)
    data["synthetic"] = True
    data["blocks"][0]["compact"]["calls"] = 0
    d = _design(data)
    criteria = score(data, d)["criteria"]
    assert "synthetic data" in criteria["reasons"]
    assert "empty run or unpriced usage" in criteria["reasons"]
    del data["projects"]["project-0-repair"]
    with pytest.raises(ValueError, match="project"):
        score(data)


def test_extra_pass_does_not_disguise_total_spend():
    data = comparison(12)
    for x in data["blocks"]:
        x["compact"]["usd"] = .9
        if x["family"] == "tests":
            x["shared"]["checks"]["tests-1"] = False
    report = score(data)["overall"]
    assert report["spend_savings_pct"] == pytest.approx(10)
    assert report["spend_lower_95_pct"] == pytest.approx(10)
    assert report["usd_per_accepted_savings_pct"] == pytest.approx(25)
    assert report["savings_lower_95_pct"] == pytest.approx(25)

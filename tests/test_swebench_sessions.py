"""The session driver for the public plugin test, end to end with a stand-in for `claude` that makes no model calls:
same prompt and command in both arms but `--plugin-dir`, a clean environment, transcripts summed once per call, folders
graded, and the plan's gate."""
import json
import subprocess
import sys
import textwrap

import pytest

from bench.optimizer_lab import swebench_grade as sg
from bench.optimizer_lab import swebench_sessions as ss
from bench.optimizer_lab.price_weighted import OPUS_5_5
from hooks import prompt_hint

STAND_IN = textwrap.dedent('''\
    import json, os, pathlib, sys
    on = "--plugin-dir" in sys.argv
    prompt = sys.stdin.read()
    cwd, cfg = pathlib.Path.cwd(), pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"])
    assert "CLAUDE_CODE_SESSION_ID" not in os.environ and "## issue2" in prompt
    for name in (["issue1", "issue2"] if on else ["issue1"]):
        p = cwd / name / "calc.py"
        p.write_text(p.read_text().replace("return a - b\\n\\n\\ndef sub", "return a + b\\n\\n\\ndef sub"))
    sid = "s-on" if on else "s-off"
    proj = cfg / "projects" / str(cwd).replace("/", "-")
    proj.mkdir(parents=True)

    def call(mid, i, w, r, o, content=(), w1h=0):
        return json.dumps({"type": "assistant", "version": "9.9.9", "message": {"id": mid, "model": "m", "content":
                           list(content), "usage": {"input_tokens": i, "cache_creation_input_tokens": w,
                           "cache_creation": {"ephemeral_1h_input_tokens": w1h, "ephemeral_5m_input_tokens": w - w1h},
                           "cache_read_input_tokens": r, "output_tokens": o}}})

    main = [call("m1", 10, 100, 0, 5, w1h=100), call("m1", 10, 100, 0, 20, [{"type": "tool_use", "name": "Agent" if on
            else "Bash", "input": {}}], w1h=100), json.dumps({"type": "user", "message": {"content": "carpool: a note" if on else
            "plain"}}), call("m2", 1, 0, 1000, 2)]
    (proj / f"{sid}.jsonl").write_text("\\n".join(main) + "\\n")
    if on:
        (proj / sid / "subagents").mkdir(parents=True)
        # A forked helper's transcript can repeat messages of the parent (m2): counted once.
        (proj / sid / "subagents" / "helper-1.jsonl").write_text(call("m2", 1, 0, 1000, 2) + "\\n"
                                                                + call("h1", 3, 50, 400, 7) + "\\n")
    print(json.dumps({"type": "system", "subtype": "init", "plugins": [{"name": "carpool"}] if on else []}))
    print(json.dumps({"type": "result", "subtype": "success", "session_id": sid, "total_cost_usd": 0.01,
                      "permission_denials": []}))
''')


def _git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=fixture@example.invalid", *args], cwd=cwd, check=True,
                   capture_output=True)


def _toy(tmp_path):
    src = tmp_path / "src"
    (src / "tests").mkdir(parents=True)
    (src / "calc.py").write_text("def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n")
    (src / "run.py").write_text("import calc, sys\nprint('test_add', 'ok' if calc.add(2, 2) == 4 else 'F')\n")
    (src / "tests" / "test_calc.py").write_text("x = 1\n")
    _git("init", "-q", cwd=src)
    _git("add", "-A", cwd=src)
    _git("commit", "-qm", "base", cwd=src)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=src, capture_output=True, text=True).stdout.strip()
    mirror = tmp_path / "mirror.git"
    _git("clone", "-q", "--bare", str(src), str(mirror), cwd=tmp_path)
    _git("update-ref", sg.mirror_ref(sha), sha, cwd=mirror)
    rows = [{"instance_id": f"toy-{k}", "base_commit": sha, "problem_statement": f"add is wrong ({k}).",
             "test_patch": "", "FAIL_TO_PASS": ["test_add"], "PASS_TO_PASS": []} for k in (1, 2)]
    spec = {"cmd": ["run.py"], "parser": "sympy", "labels": "files"}

    def grader(row, diff):
        tree = sg.fresh_tree(mirror, sha, tmp_path / "g" / f"{row['instance_id']}-{len(list(tmp_path.glob('g/*')))}")
        return sg.grade_in(tree, row, diff, sg.Path(sys.executable), spec)

    return rows, mirror, grader


def test_prompt_is_neutral_and_still_triggers_the_prompt_hook():
    rows = [{"problem_statement": "First issue."}, {"problem_statement": "Second issue."}, {"problem_statement": "Third."}]
    text = ss.prompt_text("sympy/sympy", rows)
    low = text.lower()
    assert "issue1" in text and "## issue3\n\nThird." in text
    assert not any(w in low for w in ("subagent", "helper", "effort", "carpool", "parallel"))
    # The plugin arm's prompt hook does see several independent items here, so it adds its note.
    assert prompt_hint.decide(text)[0] == "independent"
    # The permissive prompt adds one sentence and nothing else; the hook reads it as permission and still adds its note.
    permissive = ss.prompt_text("sympy/sympy", rows, permissive=True)
    assert permissive.replace(ss.PERMISSION + " ", "", 1) == text and ss.PERMISSION in permissive
    assert prompt_hint.decide(permissive)[0] == "permission"


def test_helper_design_differs_only_by_how_the_issues_are_handed_out():
    rows = [{"problem_statement": "First issue."}, {"problem_statement": "Second issue."}, {"problem_statement": "Third."}]
    neutral = ss.prompt_text("django/django", rows)
    assert ss.arm_prompt("plugin", "off", "django/django", rows) == ss.arm_prompt("plugin", "on", "django/django", rows)
    fan, helper = (ss.arm_prompt("helper", arm, "django/django", rows) for arm in ("off", "on"))
    assert fan.replace(ss.FAN_OUT + " ", "", 1) == neutral and ss.FAN_OUT in fan
    assert helper == f"/carpool:helper {neutral}"
    # Without the plugin the fan-out arm has no hook; with one, the hook would read the request and stay silent.
    assert prompt_hint.decide(fan)[0] == "request"
    with pytest.raises(ValueError):
        ss.arm_prompt("helper", "off", "django/django", rows, permissive=True)


def test_own_arm_is_claude_code_doing_the_issues_itself(tmp_path):
    rows = [{"problem_statement": "First issue."}, {"problem_statement": "Second issue."}]
    own = ss.arm_prompt("helper", "own", "django/django", rows)
    assert own == ss.prompt_text("django/django", rows) == ss.arm_prompt("plugin", "off", "django/django", rows)
    assert not any(w in own.lower() for w in ("subagent", "helper", "carpool", "effort"))
    # No plugin, so the command is the off arm's; only the prompt differs from it.
    assert ss.command(["claude"], "own", tmp_path, 8) == ss.command(["claude"], "off", tmp_path, 8)
    assert "--plugin-dir" not in ss.command(["claude"], "own", tmp_path, 8)
    assert ss.arm_prompt("helper", "off", "django/django", rows) != own


def test_report_compares_every_arm_with_the_own_arm(tmp_path, monkeypatch):
    costs = {"own": 50, "off": 100, "on2": 60}
    for arm in costs:
        for b in "ab":
            run = tmp_path / "runs" / b / f"{arm}-1"
            run.mkdir(parents=True)
            (run / "events.jsonl").write_text("")
    monkeypatch.setattr(ss, "session_row", lambda run: _row(run.name.split("-")[0], run.parent.name, {run.parent.name: True},
                                                            costs[run.name.split("-")[0]]) | {"usage": {"U": 1}, "cost_5m": costs[run.name.split("-")[0]]})
    out = ss.report(tmp_path, boot=50)
    assert set(out["comparisons"]) == {"on2_vs_off", "on2_vs_own", "off_vs_own"}
    # A negative saving is a cost increase: the helper costs 20% more than doing the issues itself here.
    assert out["comparisons"]["on2_vs_own"]["cost"]["saving"] == -0.2
    assert out["comparisons"]["off_vs_own"]["cost"]["saving"] == -1.0
    assert out["comparisons"]["on2_vs_off"]["cost"]["saving"] == 0.4


def test_arms_differ_only_by_the_plugin_dir_and_the_child_gets_no_session_variables(tmp_path):
    off, on = ss.command(["claude"], "off", tmp_path, 8), ss.command(["claude"], "on", tmp_path, 8)
    assert on[:-2] == off and on[-2:] == ["--plugin-dir", str(tmp_path)]
    assert off[off.index("--model") + 1] == "claude-opus-5-5" and "--strict-mcp-config" in off
    env = ss.child_env(tmp_path / "cfg", tmp_path / "venv", base={
        "PATH": "/usr/bin", "ANTHROPIC_BASE_URL": "http://localhost:1", "HTTPS_PROXY": "http://proxy",
        "CLAUDE_CODE_SESSION_ID": "x", "CLAUDE_CODE_MESSAGING_TOKEN": "x", "CLAUDE_CONFIG_DIR": "/elsewhere"})
    assert env == {"PATH": f"{tmp_path / 'venv'}:/usr/bin", "ANTHROPIC_BASE_URL": "http://localhost:1",
                   "HTTPS_PROXY": "http://proxy", "CLAUDE_CONFIG_DIR": str(tmp_path / "cfg")}


def test_plugin_copy_holds_the_plugin_and_nothing_of_the_experiment(tmp_path):
    dest = ss.plugin_copy(tmp_path / "plugin")
    for part in (".claude-plugin/plugin.json", "skills/carpool/SKILL.md", "hooks/hooks.json", "commands/helper.md"):
        assert (dest / part).is_file()
    assert {p.name for p in dest.iterdir()} == set(ss.PLUGIN_PARTS)
    assert not list(dest.rglob("*swebench*")) and not list(dest.rglob("__pycache__"))


def test_a_plugin_arm_can_carry_the_plugin_of_another_commit(tmp_path):
    import subprocess

    repo = tmp_path / "repo"
    for part in ss.PLUGIN_PARTS:
        (repo / part).mkdir(parents=True)
        (repo / part / "f.md").write_text(part + " v1\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run([*git, "add", "."], cwd=repo, check=True)
    subprocess.run([*git, "commit", "-qm", "v1"], cwd=repo, check=True)
    (repo / "commands" / "f.md").write_text("commands v2\n")
    (repo / "elsewhere.txt").write_text("not a plugin part\n")
    v1 = ss.plugin_copy(tmp_path / "v1", src=repo, rev="HEAD")
    v2 = ss.plugin_copy(tmp_path / "v2", src=repo)
    assert (v1 / "commands" / "f.md").read_text() == "commands v1\n" and (v2 / "commands" / "f.md").read_text() == "commands v2\n"
    assert {p.name for p in v1.iterdir()} == set(ss.PLUGIN_PARTS) == {p.name for p in v2.iterdir()}
    # The digest names the text: equal for equal copies, different when one file differs.
    assert ss.plugin_digest(v1) == ss.plugin_digest(ss.plugin_copy(tmp_path / "v1b", src=repo, rev="HEAD"))
    assert ss.plugin_digest(v1) != ss.plugin_digest(v2)
    # Every plugin arm gets the plugin dir and the same prompt; only the off arm runs without it.
    assert ss.command(["claude"], "on2", v2, 8)[-2:] == ["--plugin-dir", str(v2)]
    rows = [{"problem_statement": "Fix x."}]
    assert ss.arm_prompt("helper", "on2", "django/django", rows) == ss.arm_prompt("helper", "on", "django/django", rows)


def test_compare_takes_any_two_arms():
    rows = [_row(arm, b, {b: True}, cost) for arm, cost in (("off", 100), ("on", 80), ("on2", 60)) for b in "ab"
            for _ in range(4)]
    v2_v1 = ss.compare(rows, base="on", treat="on2")
    assert v2_v1["saving"] == 0.25 and v2_v1["arms"] == {"off": "on", "on": "on2"}
    relabelled = [r | {"arm": {"on": "off", "on2": "on"}[r["arm"]]} for r in rows if r["arm"] != "off"]
    assert {k: v for k, v in v2_v1.items() if k != "arms"} == ss.compare(relabelled)
    assert "arms" not in ss.compare(rows) and ss.compare(rows)["saving"] == 0.2
    # A session stopped by an API error (a usage limit) is no attempt: it changes nothing, whatever it "resolved".
    limited = rows + [_row("on2", "a", {"a": False}, 1) | {"api_error": "usage_limit_reached"}]
    assert ss.compare(limited, base="on", treat="on2") == v2_v1


def test_end_to_end_with_a_stand_in_claude(tmp_path):
    rows, mirror, grader = _toy(tmp_path)
    work, stand_in = tmp_path / "work", tmp_path / "stand_in.py"
    stand_in.write_text(STAND_IN)
    plugin = ss.plugin_copy(work / "plugin")
    jobs = []
    for arm in ("off", "on"):
        cwd, run = ss.prepare(work, "toy", arm, 1, rows, mirror)
        jobs.append(ss.launch(cwd, run, ss.command([sys.executable, str(stand_in)], arm, plugin, 8),
                              ss.prompt_text("sympy/sympy", rows), ss.child_env(run / "config", None), 60))
    assert all(ss.wait(j)["exit"] == 0 for j in jobs)
    for arm in ("off", "on"):
        cwd, run = ss.session_paths(work, "toy", arm, 1)
        ss.grade_session(cwd, run, rows, grader)
    out = ss.report(work)
    off, on = sorted(out["sessions"], key=lambda r: r["arm"])
    # Each call counted once (m1 streamed twice; the larger output kept), the helper's transcript included.
    assert off["usage"] | {"models": 0, "versions": 0} == {"calls": 2, "input": 11, "cache_write": 100,
                                                           "cache_write_1h": 100, "cache_read": 1000, "output": 22,
                                                           "U": 133, "models": 0, "versions": 0}
    assert on["usage"]["calls"] == 3 and on["usage"]["cache_read"] == 1400 and on["usage"]["versions"] == ["9.9.9"]
    # The bill prices the 1-hour writes at 2x and the 5-minute ones at 1.25x; cost_5m prices every write at 1.25x.
    assert off["cost"] == 11 + 2.0 * 100 + 0.05 * 1000 + 5 * 22 and off["cost_5m"] == 11 + 1.25 * 100 + 50 + 110
    assert on["cost"] == 14 + 2.0 * 100 + 1.25 * 50 + 0.05 * 1400 + 5 * 29
    assert off["resolved"] == {"toy-1": True, "toy-2": False} and on["resolved"] == {"toy-1": True, "toy-2": True}
    assert (off["helpers"], on["helpers"], off["carpool_notes"], on["carpool_notes"]) == (0, 1, 0, 1)
    # The split puts the helper's own call (h1) on the helpers' side and its copy of m2 on the main side only.
    assert off["split"] == {"main": off["cost"], "helpers": 0}
    assert on["split"] == {"main": off["cost"], "helpers": 3 + 1.25 * 50 + 0.05 * 400 + 5 * 7}
    assert on["split"]["main"] + on["split"]["helpers"] == on["cost"]
    assert on["plugins"] == ["carpool"] and off["plugins"] == [] and on["transcripts"] == 2
    c = out["compare"]
    assert c["resolved"] == {"off": 1, "on": 2}
    assert c["saving"] == round(1 - (on["cost"] / 2) / (off["cost"] / 1), 4) == c["saving_lower_90"] == c["saving_upper_90"]
    assert json.loads((work / "runs" / "toy" / "on-1" / "tasks.json").read_text()) == ["toy-1", "toy-2"]
    assert "comparisons" not in out and on["plugin_sha256"] is None
    # A third arm (a copy of the on session, as if run with another plugin text) adds the pairwise comparisons.
    import shutil

    shutil.copytree(work / "runs" / "toy" / "on-1", work / "runs" / "toy" / "on2-1")
    (work / "runs" / "toy" / "on2-1" / "plugin.txt").write_text("ab12\n")
    out3 = ss.report(work)
    assert set(out3["comparisons"]) == {"on2_vs_off", "on_vs_off", "on2_vs_on"}
    assert out3["comparisons"]["on_vs_off"]["cost"] | {"arms": None} == out3["compare"] | {"arms": None}
    assert out3["comparisons"]["on2_vs_on"]["cost"]["saving"] == 0.0
    assert [r["plugin_sha256"] for r in out3["sessions"] if r["arm"] == "on2"] == ["ab12"]
    # A session whose result event carries an API error is listed as incomplete and left out of the comparison.
    shutil.copytree(work / "runs" / "toy" / "off-1", work / "runs" / "toy" / "off-2")
    with open(work / "runs" / "toy" / "off-2" / "events.jsonl", "a") as f:
        f.write(json.dumps({"type": "result", "subtype": "success", "is_error": True, "api_error": "usage_limit_reached",
                            "total_cost_usd": 0}) + "\n")
    out4 = ss.report(work)
    assert out4["incomplete"] == ["toy/off-2: usage_limit_reached"]
    assert out4["compare"] == out3["compare"] and "incomplete" not in out3


def _row(arm, batch, resolved, cost):
    return {"arm": arm, "batch": batch, "resolved": resolved, "cost": cost}


def test_gate_needs_quality_and_a_saving_that_holds_at_the_lower_bound():
    def both(b, ok=True):
        return {f"{b}x": ok, f"{b}y": True}

    good = [_row("off", b, both(b), 100) for b in "ab" for _ in range(4)] + \
           [_row("on", b, both(b), 60) for b in "ab" for _ in range(4)]
    assert ss.compare(good)["gate_passed"] and ss.compare(good)["saving"] == 0.4
    # Control: cheaper, but issue ax lost (4 of 4 resolved without the plugin, 0 of 4 with it).
    lost = [r if not (r["arm"] == "on" and r["batch"] == "a") else _row("on", "a", both("a", False), 60) for r in good]
    c = ss.compare(lost)
    assert c["issues_lost"] == ["ax"] and not c["gate"]["2_no_issue_lost"] and not c["gate_passed"]
    assert not c["gate"]["1_resolved_within_2"]  # 12 resolved against 16
    # Losing ax in only 2 of 4 sessions is neither a lost issue nor more than 2 fewer resolved.
    half = [r for r in good if not (r["arm"] == "on" and r["batch"] == "a")] + \
           [_row("on", "a", both("a", k % 2 == 0), 60) for k in range(4)]
    h = ss.compare(half)
    assert h["issues_lost"] == [] and h["gate"]["1_resolved_within_2"] and h["resolved"] == {"off": 16, "on": 14}
    # At the plan's edges: resolved 3 of 4 without the plugin and 1 of 4 with it counts as lost.
    edge = [r for r in good if r["batch"] != "a"] + [_row("off", "a", both("a", k > 0), 100) for k in range(4)] + \
           [_row("on", "a", both("a", k == 0), 60) for k in range(4)]
    assert ss.compare(edge)["issues_lost"] == ["ax"]
    # Control: the whole saving comes from one cheap session per batch, so its lower bound is low.
    noisy = [_row("off", b, {b: True}, 100) for b in "ab" for _ in range(4)] + \
            [_row("on", b, {b: True}, 100 if k else 10) for b in "ab" for k in range(4)]
    n = ss.compare(noisy)
    assert n["gate"]["3_saving_at_least_25"] is (n["saving"] >= 0.25) and not n["gate"]["4_lower_bound_at_least_25"]
    assert n["saving_lower_90"] < n["saving"] < n["saving_upper_90"]


def test_the_committed_public_result_recomputes_from_its_own_sessions():
    data = json.loads((ss.ROOT / "bench" / "optimizer_lab" / "results" / "public-plugin-test.json").read_text())
    full = data["full_run"]
    sessions = full["sessions"]
    assert ss.compare(sessions, key="cost") == full["compare"]
    assert ss.compare(sessions, key="cost_5m") == full["compare_all_writes_5m"]
    assert ss.compare(sessions, key="U_total") == full["compare_U"]
    c = full["compare"]
    assert c["sessions"] == {"off": 8, "on": 8} and c["resolved"] == {"off": 40, "on": 40}
    assert (c["saving"], c["saving_lower_90"], c["saving_upper_90"]) == (0.003, -0.1391, 0.1356)
    assert c["gate"] == {"1_resolved_within_2": True, "2_no_issue_lost": True, "3_saving_at_least_25": False,
                         "4_lower_bound_at_least_25": False}
    # Each session's bill matches the CLI's own cost figure, and no session in either arm launched a helper.
    assert all(abs(r["cost_usd"] - r["cli_cost_usd"]) < 1e-4 for r in sessions)
    assert sum(r["helpers"] for r in sessions) == 0
    assert all(r["carpool_notes"] > 0 for r in sessions if r["arm"] == "on")
    assert all(r["carpool_notes"] == 0 and "carpool" not in r["plugins"] for r in sessions if r["arm"] == "off")
    assert {v for r in sessions for v in r["usage"]["versions"]} == {"2.1.341"}
    assert {m for r in sessions for m in r["usage"]["models"]} == {"claude-opus-5-5"}
    # Control: the same sessions with the plugin arm's bills cut by a third would have passed the saving condition.
    cheaper = [r | {"cost": r["cost"] * (2 / 3 if r["arm"] == "on" else 1)} for r in sessions]
    assert ss.compare(cheaper, key="cost")["gate"]["3_saving_at_least_25"]


def test_the_committed_helper_schedule_result_recomputes_from_its_own_sessions():
    data = json.loads((ss.ROOT / "bench" / "optimizer_lab" / "results" / "public-helper-schedule.json").read_text())
    full = data["full_run"]
    sessions = full["sessions"]
    assert ss.compare(sessions, key="cost") == full["compare"]
    assert ss.compare(sessions, key="cost_5m") == full["compare_all_writes_5m"]
    assert ss.compare(sessions, key="U_total") == full["compare_U"]
    c = full["compare"]
    assert c["sessions"] == {"off": 8, "on": 8} and c["resolved"] == {"off": 40, "on": 40} and c["issues_lost"] == []
    assert (c["saving"], c["saving_lower_90"], c["saving_upper_90"]) == (0.2246, 0.1967, 0.2502)
    assert c["gate"] == {"1_resolved_within_2": True, "2_no_issue_lost": True, "3_saving_at_least_25": False,
                         "4_lower_bound_at_least_25": False}
    assert full["compare_U"]["gate_passed"] and not full["compare_all_writes_5m"]["gate_passed"]
    # Each arm followed its prompt: six default helpers per session without the plugin, one helper with six messages with it.
    assert all((r["helpers"], r["messages"]) == ((6, 0) if r["arm"] == "off" else (1, 6)) for r in sessions)
    assert all(abs(r["cost_usd"] - r["cli_cost_usd"]) < 1e-4 for r in sessions)
    assert all(abs(r["split"]["main"] + r["split"]["helpers"] - r["cost"]) < 1e-6 for r in sessions)
    assert {v for r in sessions for v in r["usage"]["versions"]} == {"2.1.341"}
    # The helpers cost about half as much with the plugin; the main conversation cost more.
    part = {(arm, k): sum(r["split"][k] for r in sessions if r["arm"] == arm) for arm in ("off", "on") for k in ("main", "helpers")}
    assert round(1 - part["on", "helpers"] / part["off", "helpers"], 4) == 0.5335
    assert round(part["on", "main"] / part["off", "main"] - 1, 4) == 0.2284
    # Control: the same sessions with the plugin arm's bills cut by a further tenth would have passed the saving condition.
    cheaper = [r | {"cost": r["cost"] * (0.9 if r["arm"] == "on" else 1)} for r in sessions]
    assert ss.compare(cheaper, key="cost")["gate"]["3_saving_at_least_25"]


def test_the_committed_helper_v2_result_recomputes_and_passes_its_gate():
    data = json.loads((ss.ROOT / "bench" / "optimizer_lab" / "results" / "public-helper-v2.json").read_text())
    full = data["full_run"]
    sessions = full["sessions"]
    assert "incomplete" not in full and not any(r.get("api_error") for r in sessions)
    keys = {"cost": "compare", "cost_5m": "compare_all_writes_5m", "U_total": "compare_U"}
    for k, field in keys.items():
        assert ss.compare(sessions, key=k) == full[field]
        for name, pair in full["comparisons"].items():
            treat, base = name.split("_vs_")
            assert ss.compare(sessions, key=k, base=base, treat=treat) == pair[k]
    g = full["comparisons"]["on2_vs_off"]["cost"]
    assert g["sessions"] == {"off": 8, "on": 8} and g["resolved"] == {"off": 44, "on": 44} and g["issues_lost"] == []
    assert (g["saving"], g["saving_lower_90"], g["saving_upper_90"]) == (0.547, 0.5181, 0.5757) and g["gate_passed"]
    v1 = full["comparisons"]["on_vs_off"]["cost"]
    assert (v1["saving"], v1["saving_lower_90"]) == (0.1216, 0.0765) and not v1["gate_passed"]
    assert full["comparisons"]["on2_vs_on"]["cost"]["saving"] == 0.4843
    # Each arm followed its prompt, and each plugin arm ran one plugin text throughout.
    want = {"off": (6, 0), "on": (1, 6), "on2": (1, 0)}
    assert all((r["helpers"], r["messages"]) == want[r["arm"]] for r in sessions)
    assert len({r["plugin_sha256"] for r in sessions if r["arm"] == "on"}) == 1
    assert len({r["plugin_sha256"] for r in sessions if r["arm"] == "on2"}) == 1
    assert {r["plugin_sha256"] for r in sessions if r["arm"] == "off"} == {None}
    assert all(abs(r["cost_usd"] - r["cli_cost_usd"]) < 1e-4 for r in sessions)
    assert {v for r in sessions for v in r["usage"]["versions"]} == {"2.1.341"}
    # The one issue no session resolved fails in every arm alike.
    failed = {(r["arm"], t) for r in sessions for t, ok in r["resolved"].items() if not ok}
    assert failed == {(a, "django__django-11820") for a in ("off", "on", "on2")}
    # Control: had v2's bills been 70% higher, the lower-bound condition would have failed.
    dearer = [r | {"cost": r["cost"] * (1.7 if r["arm"] == "on2" else 1)} for r in sessions]
    assert not ss.compare(dearer, base="off", treat="on2")["gate"]["4_lower_bound_at_least_25"]


def test_the_committed_own_arm_result_recomputes_and_keeps_the_old_comparisons():
    results = ss.ROOT / "bench" / "optimizer_lab" / "results"
    data = json.loads((results / "public-own-arm.json").read_text())
    full = data["full_run"]
    sessions = full["sessions"]
    assert "incomplete" not in full and not any(r.get("api_error") for r in sessions)
    assert len(sessions) == 32 and {r["arm"] for r in sessions} == {"own", "off", "on", "on2"}
    for k, field in {"cost": "compare", "cost_5m": "compare_all_writes_5m", "U_total": "compare_U"}.items():
        assert ss.compare(sessions, key=k) == full[field]
        for name, pair in full["comparisons"].items():
            treat, base = name.split("_vs_")
            assert ss.compare(sessions, key=k, base=base, treat=treat) == pair[k]
    # Adding the own arm changed none of the earlier comparisons: they equal the published helper-v2 result.
    earlier = json.loads((results / "public-helper-v2.json").read_text())["full_run"]
    for name in ("on2_vs_off", "on_vs_off", "on2_vs_on"):
        for k in ("cost", "cost_5m", "U_total"):
            assert full["comparisons"][name][k] == earlier["comparisons"][name][k]
    # The reference arm: Claude Code ran the issues itself, with no helpers and no plugin, and cost less than every other.
    own = [r for r in sessions if r["arm"] == "own"]
    assert len(own) == 8 and all((r["helpers"], r["messages"], r["plugin_sha256"]) == (0, 0, None) for r in own)
    assert all(abs(r["cost_usd"] - r["cli_cost_usd"]) < 1e-4 for r in sessions)
    assert {v for r in sessions for v in r["usage"]["versions"]} == {"2.1.341"}
    cost = {name: full["comparisons"][name]["cost"] for name in ("on2_vs_own", "on_vs_own", "off_vs_own")}
    assert all(c["resolved"]["off"] == c["resolved"]["on"] == 44 and c["issues_lost"] == [] for c in cost.values())
    assert (cost["on2_vs_own"]["saving"], cost["on2_vs_own"]["saving_lower_90"],
            cost["on2_vs_own"]["saving_upper_90"]) == (-0.5016, -0.5918, -0.4179)
    assert all(c["saving"] < 0 and c["saving_upper_90"] < 0 for c in cost.values())  # every other arm cost more
    # Control: had the helper's bills been a third lower, it would have been about as cheap as Claude Code alone.
    cheaper = [r | {"cost": r["cost"] * (2 / 3 if r["arm"] == "on2" else 1)} for r in sessions]
    assert ss.compare(cheaper, base="own", treat="on2")["saving_upper_90"] > -0.05

"""One pipeline for every setup: CallLog shapes, the lever registry, the plan, its delivery and its quality loop."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from junyir import automatic, calllog, certify, code, holdout_arm, levers, plan, rollout
from junyir.cli import main

ROOT = Path(__file__).resolve().parents[1]


class Log:
    """A Claude Code transcript built call by call: each call reads the previous context from the cache."""

    def __init__(self, session="s1", cwd="/work/alpha", entry="cli", agent=None, ttl="5m"):
        self.lines, self.prev, self.n, self.t = [], 0, 0, 0.0
        self.base = {"sessionId": session, "cwd": cwd, "entrypoint": entry}
        if agent:
            self.base.update(agentId=agent, isSidechain=True)
        self.ttl = ttl

    def stamp(self):
        return f"2026-01-01T{10 + int(self.t // 3600):02}:{int(self.t // 60) % 60:02}:{int(self.t % 60):02}Z"

    def prompt(self, text="do it", gap=0.0):
        self.t += gap
        self.lines.append({**self.base, "type": "user", "timestamp": self.stamp(), "message": {"content": text}})

    def call(self, context, *, gap=30.0, uses=(), results=(), end=False, out=100):
        self.t += gap
        self.n += 1
        read = min(self.prev, context)
        w = context - read
        usage = {"input_tokens": 0, "output_tokens": out, "cache_read_input_tokens": read,
                 "cache_creation_input_tokens": w,
                 "cache_creation": {"ephemeral_1h_input_tokens": w if self.ttl == "1h" else 0,
                                    "ephemeral_5m_input_tokens": w if self.ttl == "5m" else 0}}
        content = [{"type": "tool_use", "id": f"{self.base['sessionId']}-{self.n}-{i}", "name": name, "input": inp}
                   for i, (name, inp) in enumerate(uses)]
        self.lines.append({**self.base, "type": "assistant", "timestamp": self.stamp(),
                           "message": {"id": f"{self.base['sessionId']}-m{self.n}", "model": "claude-opus-5-5",
                                       "usage": usage, "stop_reason": "end_turn" if end else "tool_use",
                                       "content": content}})
        for i, extra in enumerate(results):
            block = {"type": "tool_result", "tool_use_id": f"{self.base['sessionId']}-{self.n}-{i}", "content": "ok",
                     **({"is_error": True} if extra == "fail" else {})}
            self.lines.append({**self.base, "type": "user", "timestamp": self.stamp(),
                               "toolUseResult": extra if isinstance(extra, dict) else {"stdout": "ok"},
                               "message": {"content": [block]}})
        self.prev = context

    def write(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(l) for l in self.lines))
        return path


def fanout_session(root: Path, session="s1"):
    main = Log(session)
    main.prompt()
    agents = [f"a{i}" for i in range(4)]
    main.call(20000, uses=[("Agent", {"subagent_type": "general-purpose", "prompt": "x"})] * 4,
              results=[{"agentId": a} for a in agents])
    main.call(24000, end=True)
    folder = root / "proj" / session
    main.write(root / "proj" / f"{session}.jsonl")
    for k, a in enumerate(agents):
        sub = Log(session, agent=a)
        for i in range(4):
            sub.call(15000 + 2000 * i, gap=5 + k)
        sub.write(folder / "subagents" / f"agent-{a}.jsonl")
    return root


# ------------------------------------------------------------------------------------------------ phase 1
def test_shapes_fan_out_loops_lookups_and_queues(tmp_path):
    fanout_session(tmp_path)
    loop = Log("s2", cwd="/work/beta")
    loop.prompt()
    for i in range(6):
        loop.call(20000 + 1000 * i, uses=[("Bash", {"command": f"python3 run.py case{i}"})], results=[None])
    loop.call(26500)  # reads the loop's last result
    loop.call(28000, uses=[("Bash", {"command": "jq .total data/orders.json"})], results=[None])
    loop.call(29000, end=True)
    loop.write(tmp_path / "beta" / "s2.jsonl")
    queued = Log("s3", cwd="/work/beta", entry="sdk-cli")
    queued.prompt()
    queued.call(20000)
    queued.call(21000, end=True)
    queued.write(tmp_path / "beta" / "s3.jsonl")

    log = calllog.load([tmp_path])
    by = {c.key: c for c in log.conversations}
    assert set(by["agent-a0"].shapes) == {"fan-out"} and by["agent-a0"].project == "alpha"
    assert by["s1"].shapes == ["conversation", "conversation"]
    assert by["s2"].shapes[:7] == ["fan-out"] * 7 and by["s2"].shapes[7:] == ["lookup", "lookup"]
    assert set(by["s3"].shapes) == {"queue"}
    rep = calllog.shapes(log)
    assert {r["shape"] for r in rep["shapes"]} == {"conversation", "fan-out", "lookup", "queue"}
    assert sum(r["share"] for r in rep["shapes"]) == pytest.approx(1, abs=1e-3)
    assert "fan-out" in calllog.render_shapes(rep)


def test_usage_logs_are_a_source_too(tmp_path):
    rows = [{"workflow": "invoices", "model": "m", "input_tokens": 500, "output_tokens": 20, "cost_usd": 0.01,
             "item_id": f"i{i}", "ts": 1000 + i} for i in range(5)]
    rows += [{"workflow": "chat", "model": "m", "input_tokens": 100 * (i + 1), "output_tokens": 20, "cost_usd": 0.02,
              "trace_id": "t1", "ts": 2000 + 60 * i} for i in range(3)]
    path = tmp_path / "usage.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    log = calllog.load([path])
    assert len(log.records) == 8 and not log.conversations
    shapes = dict(zip((c.workflow for c in log.records), log.record_shapes))
    assert shapes == {"invoices": "records", "chat": "conversation"}
    rep = calllog.shapes(log)
    assert {r["shape"]: r["usd_list"] for r in rep["shapes"]} == {"conversation": 0.06, "records": 0.05}


# ------------------------------------------------------------------------------------------------ phase 2
def test_one_registry_for_every_kind_and_the_table_comes_from_it():
    kinds = {lv.kind for lv in levers.available()}
    assert kinds == {"records", "conversation", "session"}
    for lv in levers.available():
        assert lv.quality in levers.QUALITY and lv.shapes and set(lv.shapes) <= set(calllog.SHAPES)
    from junyir import claude_levers

    assert [r[0] for r in claude_levers.LEVERS] == [lv.title for lv in plan.session_levers()]
    with pytest.raises(ValueError):
        levers.lever("x", kind="nope")


def test_merge_pays_the_startup_block_once(tmp_path):
    a, b = Log("m1", agent="x"), Log("m1", agent="y")
    for log in (a, b):
        log.call(20000)
        log.call(22000)
    convs = [plan.session_sim.load(a.write(tmp_path / "subagents" / "a.jsonl")),
             plan.session_sim.load(b.write(tmp_path / "subagents" / "b.jsonl"))]
    merged = plan.merge(convs)
    assert [c.context for c in merged["calls"]] == [20000, 22000, 22100, 24100]


def test_plan_keeps_what_the_replay_supports_and_falls_back_to_direct(tmp_path):
    busy = Log("s1", ttl="1h")  # quick turns at a 1-hour cache: 5-minute writes save
    busy.prompt()
    for i in range(8):
        busy.call(30000 + 2000 * i, gap=40, end=True)
    busy.write(tmp_path / "p" / "s1.jsonl")
    rep = plan.report([tmp_path])
    d = rep["projects"]["alpha"]
    rows = {r["lever"]: r for r in d["rows"]}
    assert set(rows) == {lv.name for lv in plan.session_levers()}
    assert rows["cache-5m"]["state"] == "on" and rows["cache-5m"]["saving_of_applied"] > 0.2
    assert rows["trim"]["state"] == "on"
    assert rows["clear"]["state"].startswith(("off", "not deliverable"))
    assert d["plan"]["on"] == ["cache-5m", "trim"] and d["plan"]["replayed_saving"] > 0.2
    assert 0 < d["plan"]["plan_saving"] < 1  # the same replay in plan-meter units
    assert "plan: cache-5m + trim" in plan.render(rep)

    slow = Log("s2", cwd="/work/slow", ttl="1h")  # 30-minute pauses: 5-minute writes cost more
    slow.prompt()
    for i in range(4):
        slow.call(30000 + 100 * i, gap=1800, end=True)
    slow.write(tmp_path / "q" / "s2.jsonl")
    d = plan.report([tmp_path], project="slow")["projects"]["slow"]
    assert "cache-5m" not in d["plan"]["on"]


# ------------------------------------------------------------------------------------------------ phase 3
@pytest.fixture
def home(tmp_path, monkeypatch):
    env = {"JUNYIR_HOME": str(tmp_path / "junyir"), "HOME": str(tmp_path), "PATH": os.environ.get("PATH", "")}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for k in ("JUNYIR_ARM", "JUNYIR_KILL_SWITCH", code.CACHE_5M, "JUNYIR_SESSION", "JUNYIR_CODE"):
        monkeypatch.delenv(k, raising=False)
    return env


def decided(on, trial=(), project="alpha"):
    return {"projects": {project: {"conversations": 5, "plan": {"on": list(on), "trial": list(trial),
                                                                 "replayed_saving": 0.2, "replayed_range": [0.1, 0.3]}}},
            "all_projects": None}


def test_apply_writes_rollout_policies_and_a_session_holdout(home, tmp_path, monkeypatch):
    written = plan.apply(decided(["cache-5m", "trim"]), home)
    assert [p.workflow for p in written] == ["claude-code:alpha"] and written[0].rollout_pct == 95.0
    with pytest.raises(ValueError):
        rollout.PolicyStore(str(holdout_arm.store_path(home))).set(rollout.Policy("x", "session:nope"))
    arms = [holdout_arm.arm(f"sid{i}", "/work/alpha", home) for i in range(200)]
    assert 175 < arms.count("policy") < 200 and set(arms) == {"policy", "control"}
    assert holdout_arm.arm("sid", "/work/other", home) == "none"
    assert holdout_arm.arm("sid", "/work/alpha", {**home, "JUNYIR_KILL_SWITCH": "1"}) == "control"
    # a paired benchmark names the arm; its policy arm gets every plugin lever, with the benchmark's usage profile
    used = tmp_path / "bench-used.json"
    used.write_text(json.dumps({"mcp_tools": ["mcp__s__a"], "mcp_servers": ["s"], "skills": []}))
    bench = {**home, "JUNYIR_ARM": "policy", "JUNYIR_BENCH": "1", "JUNYIR_BENCH_USED": str(used)}
    assert holdout_arm.levers("sid", "/work/alpha", bench) == ("policy", holdout_arm.MOD)
    assert holdout_arm.levers("sid", "/work/alpha", {**bench, "JUNYIR_ARM": "control"}) == ("control", ())
    assert holdout_arm.levers("sid", "/work/alpha", {**bench, "JUNYIR_BENCH": "clear-cold+startup-text+nope"}) == \
        ("policy", ("startup-text", "clear-cold"))
    assert holdout_arm.used_tools(bench) == ["mcp__s__a"] and holdout_arm.used_text(bench)["servers"] == ["s"]
    # the plugin runs the file as a script (python3 -I): every lever's delivery must work there, clear-cold included
    out = subprocess.run([sys.executable, "-I", holdout_arm.__file__, "sid", "/work/alpha"], capture_output=True, text=True,
                         env={**os.environ, **bench}, timeout=60)
    assert out.returncode == 0, out.stderr
    assert sorted(json.loads(out.stdout)["deliver"]) == ["clear_cold", "defer", "keep_warm", "text", "trim"]

    monkeypatch.chdir(tmp_path)
    (tmp_path / "alpha").mkdir()
    monkeypatch.chdir(tmp_path / "alpha")
    seen = {}
    for i in range(400):  # the salt is random: launch until both arms are seen (40 missed control 1.5% of runs)
        monkeypatch.setattr(automatic.uuid, "uuid4", lambda i=i: f"00000000-0000-0000-0000-{i:012}")
        args, env, sid = automatic.launch([], None, compact=True, env=home)
        seen.setdefault(env["JUNYIR_ARM"], (args, env))
        if len(seen) == 2:
            break
    args, env = seen["policy"]
    settings = [json.loads(args[i + 1]) for i, a in enumerate(args) if a == "--settings"]
    assert env[code.CACHE_5M] == "1" and any("permissions" in s or "disallowedTools" in json.dumps(s)
                                             or "env" in s for s in settings)
    assert "hooks" in json.dumps(settings)
    args, env = seen["control"]
    settings = json.dumps([json.loads(args[i + 1]) for i, a in enumerate(args) if a == "--settings"])
    assert code.CACHE_5M not in env and '"FORCE_PROMPT_CACHING_5M": "0"' in settings.replace('":"', '": "')
    assert "hooks" not in settings

    st = plan.apply(decided([]), home)
    assert st == [] and rollout.PolicyStore(str(holdout_arm.store_path(home))).get("claude-code:alpha").enabled is False


def test_hooks_stay_silent_in_the_control_arm(home):
    event = {"session_id": "abc", "cwd": "/work/alpha", "prompt": "Summarize each of these 12 files:\n" +
             "\n".join(f"- f{i}.py" for i in range(12)), "hook_event_name": "UserPromptSubmit"}
    run = lambda env: subprocess.run([sys.executable, str(ROOT / "hooks/prompt_hint.py")], input=json.dumps(event),
                                     capture_output=True, text=True, env={**home, **env}).stdout
    assert "junyir" in run({})
    assert run({"JUNYIR_ARM": "control"}) == ""
    plan.apply(decided(["trim"], trial=["fanout"]), home, trial=True)  # a 50% trial: some sessions are control
    for sid in (f"x{i}" for i in range(20)):
        if holdout_arm.arm(sid, "/work/alpha", home) == "control":
            event["session_id"] = sid
            assert run({}) == ""
            break
    else:
        pytest.fail("no control session in 20")
    from junyir import tool_output

    assert tool_output.plugin_meter({"session_id": event["session_id"], "cwd": "/work/alpha"}, home) is False


# ------------------------------------------------------------------------------------------------ phase 4
def session_log(tmp_path, sid, passed, cwd="/work/alpha"):
    log = Log(sid, cwd=cwd)
    log.prompt()
    log.call(20000, uses=[("Bash", {"command": "python -m pytest -q"})], results=[None if passed else "fail"])
    log.call(21000, end=True)
    return log.write(tmp_path / "logs" / f"{sid}.jsonl")


def test_outcomes_certify_a_trial_and_the_guard_withdraws_a_bad_plan(home, tmp_path):
    assert plan.last_check(session_log(tmp_path, "z0", False)) is False
    assert plan.last_check(session_log(tmp_path, "z1", True)) is True
    plan.apply(decided(["group-output"], trial=["fanout"]), home, trial=True)  # hook levers: silent in the holdout
    store = plan.store(home)
    assert store.get("claude-code:alpha").trial == "fanout" and store.get("claude-code:alpha").rollout_pct == 50
    n = 0
    while store.get("claude-code:alpha").trial and n < 400:  # a 2% margin needs ~135 sessions with tests per arm
        plan.record_session(session_log(tmp_path, f"ok{n}", True), f"ok{n}", "/work/alpha", home)
        n += 1
    pol = store.get("claude-code:alpha")
    assert pol.enabled and pol.trial == "" and pol.rollout_pct == 95 and "certified" in pol.source
    assert 200 < n < 400
    st = plan.status(home)["workflows"]["claude-code:alpha"]
    assert st["arms"]["policy"]["sessions"] + st["arms"]["control"]["sessions"] == 0  # a new version starts clean
    for i in range(80):  # the plan arm now fails its tests: the guard switches the plan off
        sid = f"bad{i}"
        arm = holdout_arm.arm(sid, "/work/alpha", home)
        plan.record_session(session_log(tmp_path, sid, arm != "policy"), sid, "/work/alpha", home)
        if not store.get("claude-code:alpha").enabled:
            break
    pol = store.get("claude-code:alpha")
    assert not pol.enabled and "check pass rate" in pol.disabled_reason
    assert holdout_arm.arm("any", "/work/alpha", home) == "none"
    assert "off (" in plan.render_status(plan.status(home))  # the guard or drift, whichever sees it first


def test_unpaired_bounds():
    lo, hi = certify.newcombe_unpaired(45, 50, 45, 50)
    assert lo < 0 < hi and lo == pytest.approx(-hi, abs=1e-9)
    assert certify.newcombe_unpaired(50, 50, 25, 50)[0] > 0.3
    with pytest.raises(ValueError):
        certify.newcombe_unpaired(3, 2, 1, 1)


def test_cli_plan_apply_and_status(home, tmp_path, capsys):
    fanout_session(tmp_path / "cc")
    assert main(["plan", str(tmp_path / "cc"), "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["format"] == "junyir-plan/1" and "alpha" in rep["projects"]
    assert main(["plan", str(tmp_path / "cc"), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "applied claude-code:alpha" in out or "Nothing applied" in out
    assert main(["plan", "--status", "--review"]) == 0
    capsys.readouterr()


def test_replanning_keeps_evidence_and_uninstall_takes_the_plan_away(home, tmp_path):
    logs = tmp_path / "claude" / "projects"
    for n in range(plan.MIN_PROJECT_CHATS):  # enough chats for a plan of the project's own
        busy = Log(f"s{n}", ttl="1h")
        busy.prompt()
        for i in range(8):
            busy.call(30000 + 2000 * i, gap=40, end=True)
        busy.write(logs / "p" / f"s{n}.jsonl")
    assert plan.auto(home, logs=[logs]) == []  # nothing applied yet: the hook does not start a plan on its own
    first = plan.auto(home, force=True, logs=[logs])
    assert {p.workflow for p in first} == {"claude-code:alpha", "claude-code:*"}
    version = plan.store(home).get("claude-code:alpha").version
    assert plan.auto(home, logs=[logs]) == []  # within a day: no re-plan
    stamp = holdout_arm.folder(home) / "plan-replanned"
    app = holdout_arm.app_path(home)
    app.write_text(json.dumps({"mcp_tools": 9000, "deferrable": 6000}) + "\n")
    now = stamp.stat().st_mtime
    os.utime(stamp, (now - 100,) * 2)
    os.utime(app, (now - 50,) * 2)  # the plugin measured the start-up after the last plan
    plan.auto(home, logs=[logs])
    replanned = stamp.stat().st_mtime
    assert replanned > now - 50  # re-planned at once, not a day on
    plan.auto(home, logs=[logs])
    assert stamp.stat().st_mtime == replanned  # and only once
    stamp.write_text("2026-01-01.1\n")  # a plan made under older rules: re-planned at the next check, not a day on
    plan.auto(home, logs=[logs])
    assert stamp.read_text().strip() == plan.RULES
    assert "startup-audit" in plan.store(home).get("claude-code:alpha").plan  # weighed on that measurement
    version = plan.store(home).get("claude-code:alpha").version
    assert plan.auto(home, force=True, logs=[logs]) == []  # same levers: policies and their evidence untouched
    assert plan.store(home).get("claude-code:alpha").version == version
    plan.store(home).disable("claude-code:alpha", "guard: test")
    plan.auto(home, force=True, logs=[logs])
    assert not plan.store(home).get("claude-code:alpha").enabled  # a guard decision is not undone by a re-plan
    assert set(plan.remove(home)) == {"plan-policies.json", "plan-salt", "plan-replanned"}
    assert holdout_arm.arm("x", "/work/alpha", home) == "none"


def test_session_end_logs_the_outcome_under_a_plan(home, tmp_path):
    from junyir import session_end

    plan.apply(decided(["trim"]), home)
    sid = next(f"s{i}" for i in range(50) if holdout_arm.arm(f"s{i}", "/work/alpha", home) == "policy")
    log = session_log(tmp_path, sid, True)
    session_end.run({"transcript_path": str(log), "session_id": sid, "cwd": "/work/alpha"}, home)
    assert not plan.log_path(home).exists()  # trim needs the launcher: this session got neither arm for sure
    plan.apply(decided(["group-output"]), home)  # a hook lever reaches one arm only, launcher or not
    sid = next(f"s{i}" for i in range(50) if holdout_arm.arm(f"s{i}", "/work/alpha", home) == "policy")
    session_end.run({"transcript_path": str(log), "session_id": sid, "cwd": "/work/alpha"}, home)
    rows = [json.loads(l) for l in plan.log_path(home).read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["arm"] == "policy" and rows[0]["checks_passed"] == 1
    assert set(rows[0]) >= {"cost_usd", "tasks", "checked"} and sid not in json.dumps(rows[0])


# ------------------------------------------------------------------------------------------------ folded commands
def test_tasks_follow_the_queue_plan_and_its_holdout_feeds_the_same_log(home, tmp_path, monkeypatch):
    rep = decided(["trim"])
    rep["projects"]["alpha"]["queue"] = {"plan": {"on": ["trim", "group-output"], "trial": [], "replayed_saving": 0.1}}
    plan.apply(rep, home)
    assert plan.store(home).get("claude-code:alpha/queue").plan == "session:trim+group-output"
    (tmp_path / "alpha").mkdir()
    monkeypatch.chdir(tmp_path / "alpha")
    monkeypatch.setattr(code, "transcript_path", lambda sid, cwd, env=None: tmp_path / "t.jsonl")
    seen = {}

    def runner(cmd, prompt):
        seen["args"] = cmd
        return subprocess.CompletedProcess(cmd, 0, '{"type":"result","total_cost_usd":0.1}')

    records, i = {}, 0
    while len(records) < 2 and i < 200:
        i += 1
        ids = iter([f"run{i}", f"chat{i}"])
        rec = code.run(["one", "two"], runner=runner, enroll=True, new_id=lambda ids=ids: next(ids), out=open(os.devnull, "w"))
        records.setdefault(rec["arm"], (rec, list(seen["args"])))
    pol_rec, pol_args = records["policy"]
    assert pol_rec["trim"] and pol_rec["cache"] == "client default"  # the queue plan has no 5-minute lever
    ctl_rec, ctl_args = records["control"]
    assert not ctl_rec["trim"] and "permissions" not in json.dumps(ctl_args)
    rows = [json.loads(l) for l in plan.log_path(home).read_text().splitlines()]
    assert {r["workflow"] for r in rows} == {"claude-code:alpha/queue"} and {r["arm"] for r in rows} == {"policy", "control"}
    assert all(r["tasks"] == 2 and r["cost_usd"] == 0.1 for r in rows)


def test_a_plan_can_start_the_chat_through_the_relay(home, tmp_path, monkeypatch):
    plan.apply(decided(["keepalive"]), home)
    (tmp_path / "alpha").mkdir()
    monkeypatch.chdir(tmp_path / "alpha")
    sid = next(f"00000000-0000-0000-0000-{i:012}" for i in range(50)
               if holdout_arm.arm(f"00000000-0000-0000-0000-{i:012}", tmp_path / "alpha", home) == "policy")
    monkeypatch.setattr(automatic.uuid, "uuid4", lambda: sid)
    from junyir import keepalive

    called = {}
    monkeypatch.setattr(keepalive, "run", lambda claude, args, **kw: called.update(kw, args=args) or 0)
    assert automatic.interactive(["claude"], [], None, show=False) == 0
    assert not called["keep_ttl"] and called["stop_after_s"] > 0 and called["env"]["JUNYIR_ARM"] == "policy"
    assert '"FORCE_PROMPT_CACHING_5M":"0"' in json.dumps(called["args"]).replace('\\"', '"').replace(" ", "")


def test_a_withdrawn_plan_restores_the_startup_audit(home, tmp_path, monkeypatch):
    from junyir import startup_audit

    settings = tmp_path / "settings.json"
    startup_audit.apply([startup_audit.Unit("tool", "WebFetch", bytes=4000, removable=True)], settings, home)
    assert "WebFetch" in settings.read_text()
    plan.apply(decided(["startup-audit"]), home)
    plan.store(home)  # the guard's decision, as rollout.guard makes it
    monkeypatch.setattr(rollout, "guard", lambda wf, st, lp: st.disable(wf, "guard: test") and
                        {"workflow": wf, "event": "policy disabled by guard"})
    plan.log_path(home).parent.mkdir(parents=True, exist_ok=True)
    plan.log_path(home).write_text("")
    events = plan.review(home)
    assert any(e["event"] == "start-up audit restored" for e in events)
    assert "WebFetch" not in settings.read_text()


def test_the_band_reads_the_arm_the_plan_and_both_realized_arms(home):
    assert holdout_arm.status("sid", "/work/alpha", home)["arm"] == "none"
    pol = plan.apply(decided(["cache-5m", "trim"], trial=["fanout"]), home, trial=True)[0]
    rows = [{"workflow": pol.workflow, "policy_version": pol.version, "arm": a, "sessions": 1, "tasks": 2,
             "checked": 1, "checks_passed": 1, "cost_usd": usd}
            for a, usd in [("policy", 0.6), ("policy", 0.6), ("control", 0.8), ("control", 0.8)]]
    rows.append({**rows[0], "policy_version": "old", "cost_usd": 99})
    (holdout_arm.folder(home) / "plan-realized.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = subprocess.run([sys.executable, "-I", str(Path(holdout_arm.__file__)), "sid", "/work/alpha"],
                         env=home, capture_output=True, text=True, check=True)
    st = json.loads(out.stdout)
    assert st["format"] == "junyir-band/1" and st["arm"] in ("policy", "control")
    assert st["plan"] == ["cache-5m", "trim", "fanout"] and st["trial"] == ["fanout"] and st["share_pct"] == 50.0
    assert st["arms"]["policy"] == {"sessions": 2, "tasks": 4, "checked": 2, "passed": 2, "usd": 1.2}
    assert st["saving"] == 0.25


def test_status_command_prints_the_band_as_text(home, tmp_path, capsys):
    b = plan.bold
    assert b("with $1.50 saves 2%") == "𝘄𝗶𝘁𝗵 $𝟭.𝟱𝟬 𝘀𝗮𝘃𝗲𝘀 𝟮%" and plan.SIGN == "𝗖 𝗔 𝗥 𝗣 𝗢 𝗢 𝗟"
    sid = "now1"
    folder = Path(home["HOME"]) / ".claude" / "projects" / "-work-alpha"
    session_log(tmp_path, sid, True)
    folder.mkdir(parents=True)
    (folder / f"{sid}.jsonl").write_text((tmp_path / "logs" / f"{sid}.jsonl").read_text())
    lines = plan.now(sid, "/work/alpha", home).splitlines()
    assert lines[0] == plan.SIGN and lines[2].endswith(b("getting ready: reading your past chats"))
    rep = decided(["trim"])
    rep["projects"]["alpha"]["rows"] = [
        {"lever": "trim", "title": "startup trim", "saving_usd": 2.0, "saving_of_total": 0.2, "saving_range": [0.1, 0.3],
         "state": "on"},
        {"lever": "clear-cold", "title": "clear old tool results on a cold cache", "saving_usd": 0.5,
         "saving_of_total": 0.05, "saving_range": [0.0, 0.07], "state": "not deliverable in Claude Code"},
        {"lever": "cache-5m", "title": "5-minute cache writes", "saving_usd": -1.0, "saving_of_total": -0.1,
         "state": "off: saves nothing here"}]
    rep["projects"]["alpha"]["rows"] += [{"lever": "queue", "title": "same-chat queue", "state": "no offline replay"}]
    rep["projects"]["alpha"]["app_startup"] = {"tokens": 40000, "saving": 0.18, "range": [0.15, 0.22]}
    plan.apply(rep, home)
    cell = lambda arm: holdout_arm.status(sid, "/work/alpha", {**home, "JUNYIR_ARM": arm})  # noqa: E731
    assert plan.status_text(10.0, cell("policy")).splitlines() == [
        plan.SIGN, b("without   $12.50"), b("with      $10.00   saves 20% (likely 10% to 30%)"), "",
        b("every lever and why: /junyir:status --levers")]
    assert plan.status_text(10.0, cell("policy"), levers=True).splitlines() == [
        plan.SIGN, b("without   $12.50"), b("with      $10.00   saves 20% (likely 10% to 30%)"), "",
        b("applied here:"), b("· startup trim: 20% (likely 10% to 30%), in the plan"), "",
        b("not applied here, so not saved:"),
        b("· clear old tool results on a cold cache: 5.0% (likely 0.0% to 7.0%), Claude Code has no setting for it"),
        b("· start-up the app adds (40k tokens per call): 18% (likely 15% to 22%), at most; start-up audit moves "
          "unused connector tools behind ToolSearch, your connector settings shrink the rest"), "",
        b("off: here they cost more or save almost nothing:"),
        b("· 5-minute cache writes: -10% (range unknown), your pauses outlast 5 minutes, so the cache is written again"),
        "", b("not measured on your history:"),
        b("· same-chat queue: not measured, only for queued tasks: junyir code TASKS")]
    lines = plan.status_text(10.0, cell("control"), levers=True).splitlines()
    assert lines[1:3] == [b("without   $10.00"), b("with      $8.00   would save 20% (likely 10% to 30%)")]
    assert lines[5] == b("· startup trim: 20% (likely 10% to 30%), this session ran plain, as the comparison")
    policy_sid = next(f"p{i}" for i in range(50) if holdout_arm.arm(f"p{i}", "/work/alpha", home) == "policy")
    st = holdout_arm.status(policy_sid, "/work/alpha", home)
    assert st["missing"] == ["trim"]  # started without the launcher: no saving is claimed for it
    lines = plan.status_text(10.0, st, levers=True).splitlines()
    assert lines[2] == b("with      $10.00   saves 0%: the plan did not reach this session")
    assert lines[5] == b("· startup trim: 20% (likely 10% to 30%), the plugin applies it from a session's start; "
                         "this one began before, or its cache was warm")
    pol = plan.store(home).get("claude-code:alpha")
    plan.store(home).disable(pol.workflow, plan.NOTHING_SAVED + "; plain Claude Code")
    plan.apply(rep, home)  # the same plan saves again: back on
    assert plan.store(home).get("claude-code:alpha").enabled
    assert plan.now("missing", "/work/none", home).splitlines()[1] == b("no cost reported for this session yet")
    md = (Path(__file__).parents[1] / "commands" / "status.md").read_text()
    assert "!`junyir plan --now $ARGUMENTS`" in md and "Bash(junyir plan --now), Bash(junyir plan --now --levers)" in md
    assert main(["plan", "--now", "--levers"]) == 0


def test_app_startup_is_what_the_first_call_carries_beyond_the_measured_block(tmp_path):
    convs = []
    for i, first in enumerate((60000, 70000, 80000)):
        log = Log(f"a{i}", cwd="/work/alpha")
        log.prompt()
        log.call(first)
        log.call(first + 2000, end=True)
        convs += calllog.load([log.write(tmp_path / f"a{i}.jsonl")]).conversations
    assert plan.app_startup(convs, plan.PlanContext())["tokens"] is None  # not measured: junyir startup first
    out = plan.app_startup(convs, plan.PlanContext(block_tokens=20000))
    assert out["tokens"] == 50000 and 0 < out["saving"] < 1 and out["range"][0] <= out["saving"] <= out["range"][1]
    assert plan.app_startup(convs, plan.PlanContext(block_tokens=78000)) is None  # under 5k: nothing worth a line


def test_the_plugin_applies_trim_and_the_deferral_and_only_a_session_it_reached_from_the_start_counts(home, tmp_path):
    from junyir import session_end

    used = Log("h1")
    used.prompt()
    used.call(30000, uses=[("mcp__remote__get_environment", {})], results=["ok"])
    used.call(31000, end=True)
    used.write(Path(home["HOME"]) / ".claude" / "projects" / "-work-alpha" / "h1.jsonl")
    plan.apply(decided(["trim", "startup-audit"]), home)
    assert holdout_arm.used_tools(home) == ["mcp__remote__get_environment"]  # the start-up audit's history, per tool
    sid = next(f"s{i}" for i in range(50) if holdout_arm.arm(f"s{i}", "/work/alpha", home) == "policy")
    st = holdout_arm.status(sid, "/work/alpha", home)
    assert st["deliver"] == {"trim": {"tools": list(holdout_arm.TRIM_TOOLS), "skill_chars": 150},
                             "defer": {"keep": ["mcp__remote__get_environment"]}}
    assert code.TRIM_DENY == holdout_arm.TRIM_TOOLS  # the launcher and the plugin hide the same tools
    assert st["missing"] == ["trim", "startup-audit"]  # the plugin has not recorded applying them yet
    path = Path(st["files"]["delivered"])
    assert path.parent.is_dir()  # made for the plugin, which cannot make folders
    path.write_text(json.dumps({"levers": ["trim", "startup-audit"], "from_start": False}))
    assert holdout_arm.missing(sid, "/work/alpha", home) == ["trim", "startup-audit"]  # part-way: no arm's evidence
    path.write_text(json.dumps({"levers": ["trim", "startup-audit"], "from_start": True}))
    assert holdout_arm.missing(sid, "/work/alpha", home) == []
    log = session_log(tmp_path, sid, True)
    session_end.run({"transcript_path": str(log), "session_id": sid, "cwd": "/work/alpha"}, home)
    assert [json.loads(l)["arm"] for l in plan.log_path(home).read_text().splitlines()] == ["policy"]
    # the plan keeps 5% of sessions plain and the salt is random, so 50 ids leave none in the control arm about 1 run in 13
    control = next(f"c{i}" for i in range(1000) if holdout_arm.arm(f"c{i}", "/work/alpha", home) == "control")
    assert holdout_arm.status(control, "/work/alpha", home)["deliver"] == {}


def test_what_the_plugin_measured_of_the_app_start_up_lets_the_plan_replay_the_deferral(home, tmp_path):
    for i in range(3):
        log = Log(f"a{i}", cwd="/work/alpha")
        log.prompt()
        log.call(60000)
        log.call(62000, end=True)
        log.write(tmp_path / f"a{i}.jsonl")
    row = lambda: next(r for r in plan.report([tmp_path], env=home)["projects"]["alpha"]["rows"]
                       if r["lever"] == "startup-audit")
    assert row()["state"] == "not measured yet: the plugin measures it"
    holdout_arm.app_path(home).parent.mkdir(parents=True, exist_ok=True)
    holdout_arm.app_path(home).write_text(json.dumps({"mcp_tools": 44000, "deferrable": 40000}))
    assert row()["state"] == "on" and row()["saving_of_applied"] > 0.3
    # the MCP deferral and trim take out different parts, so the plan's replay counts both
    p = plan.report([tmp_path], env=home)["projects"]["alpha"]
    parts = {r["lever"]: r["saving_of_applied"] for r in p["rows"] if r["lever"] in ("trim", "startup-audit")}
    assert p["plan"]["on"] == ["startup-audit", "trim"]
    assert p["plan"]["replayed_saving"] > parts["startup-audit"] + 0.9 * parts["trim"]


def test_a_starting_plan_for_a_machine_with_no_history(home):
    written = plan.start((0.18, 0.16, 0.36), home, plan_estimate=(0.17, 0.14, 0.33))
    assert [p.workflow for p in written] == ["claude-code:*"] and written[0].rollout_pct == 95.0
    assert written[0].plan == "session:" + "+".join(sorted(plan.START)) and not written[0].trial  # all four, no trial
    sid = next(f"s{i}" for i in range(50) if holdout_arm.arm(f"s{i}", "/work/any", home) == "policy")
    st = holdout_arm.status(sid, "/work/any", home)
    assert st["deliver"]["defer"] == {"keep": []} and "trim" in st["deliver"]  # every MCP tool behind ToolSearch
    assert st["deliver"]["text"] == {"servers": [], "skills": [], "skill_chars": holdout_arm.TEXT_SKILL_CHARS}
    assert st["estimate"]["saving"] == 0.18 and st["estimate"]["range"] == [0.16, 0.36]
    assert st["estimate"]["plan_saving"] == 0.17 and st["estimate"]["plan_range"] == [0.14, 0.33]
    assert st["plan_weights"] == [0.03, 4]  # the band counts this session's tokens with them
    assert plan.start(None, home) == []  # a plan already there is left as it is


def test_a_record_an_older_starting_plan_wrote_gets_the_start_up_text_cut(home):
    plan.start(None, home)
    used = holdout_arm.used_path(home)
    used.write_text(json.dumps({"mcp_tools": [], "sessions": 0, "days": 0}) + "\n", encoding="utf-8")  # before v9
    assert holdout_arm.used_text(home) is None
    assert plan.start(None, home) == []  # the plan stays; the record is mended
    assert holdout_arm.used_text(home) == {"servers": [], "skills": []}
    used.write_text(json.dumps({"mcp_tools": ["mcp__a__b"], "mcp_servers": ["a"], "skills": ["x"], "sessions": 4,
                                "days": 30}) + "\n", encoding="utf-8")
    plan.start(None, home)
    assert holdout_arm.used_text(home) == {"servers": ["a"], "skills": ["x"]}  # a record of real use is left alone


def test_start_up_text_of_unused_connectors_and_skills_is_cut_and_replayed(home, tmp_path):
    from junyir import start_text

    deferred = ["Bash", "mcp__used__a", "mcp__used__b"] + [f"mcp__big_srv__t{i}: tool {i}" for i in range(40)]
    assert start_text.cut_deferred("\n".join(deferred), {"used"}).split("\n") == [
        "Bash", "mcp__used__a", "mcp__used__b", 'mcp__big_srv__* (40 tools; ToolSearch "+big_srv" lists them)']
    notes = "# MCP Server Instructions\n\n## used\nkeep me\n\n## big srv\n" + "y" * 3000 + "\n\n## a-skill\nstays\n"
    cut = start_text.cut_instructions(notes, {"used"}, {"used", "big_srv"})
    assert "keep me" in cut and "stays" in cut and "y" * 50 not in cut and "never used: big srv." in cut
    listing = "- junyir: " + "c" * 200 + "\n- tool-kit:pdf: " + "p" * 200
    assert start_text.cut_skills(listing, {"junyir"}).split("\n") == ["- junyir: " + "c" * 200,
                                                                    "- tool-kit:pdf: " + "p" * 59 + "…"]
    pdf = "- pdf: Use this skill whenever the user wants to do anything with PDF files. This includes reading them."
    assert start_text.cut_skills(pdf, set()) == "- pdf: Do anything with PDF files. This includes reading them."
    assert start_text.cut_skills(pdf, set(), 30) == "- pdf: Do anything with PDF files. T…"  # what it is for, kept
    proj = tmp_path / ".claude" / "projects" / "-work-alpha"
    proj.mkdir(parents=True)
    for i in range(plan.MIN_PROJECT_CHATS):
        log = Log(f"a{i}", cwd="/work/alpha")
        log.prompt()
        log.call(60000)
        log.call(62000, end=True)
        log.write(proj / f"a{i}.jsonl")
        with open(proj / f"a{i}.jsonl", "a") as f:
            f.write("\n" + json.dumps({"type": "attachment", "attachment": {"type": "deferred_tools_delta",
                                                                      "addedLines": deferred}}) + "\n")
            f.write(json.dumps({"type": "attachment", "attachment": {
                "type": "mcp_instructions_delta", "addedNames": ["used", "big srv"],
                "addedBlocks": ["keep me", "y" * 30000]}}) + "\n")
            f.write(json.dumps({"type": "attachment", "attachment": {"type": "skill_listing", "content": listing}}) + "\n")
    other = tmp_path / ".claude" / "projects" / "-work-beta"  # the history: a chat that called one server's tool
    other.mkdir()
    (other / "b.jsonl").write_text(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "x", "name": "mcp__used__a", "input": {}}]}}) + "\n")
    p = plan.report([proj], env=home)["projects"]["alpha"]
    row = next(r for r in p["rows"] if r["lever"] == "startup-text")
    assert row["state"] == "on" and row["saving_of_applied"] > 0.1  # about 10,000 tokens of a 60,000 one
    assert "startup-text" in p["plan"]["on"] and not p["plan"]["trial"]  # tested in paired chats: no trial
    plan.apply({"projects": {"alpha": p}}, home)
    sid = next(f"s{i}" for i in range(80) if holdout_arm.arm(f"s{i}", "/work/alpha", home) == "policy")
    st = holdout_arm.status(sid, "/work/alpha", home)
    assert st["deliver"]["text"] == {"servers": ["used"], "skills": [], "skill_chars": 60}


def test_a_project_with_too_few_chats_follows_the_all_projects_plan(home):
    d = decided(["trim"])
    d["projects"]["alpha"]["conversations"] = 5
    plan.apply(d, home)
    assert plan.store(home).get("claude-code:alpha") is not None
    d["projects"]["alpha"]["conversations"] = plan.MIN_PROJECT_CHATS - 1
    d["all_projects"] = {"conversations": 9, "plan": {"on": ["trim"], "trial": [], "replayed_saving": 0.2,
                                                       "replayed_range": [0.1, 0.3]}}
    plan.apply(d, home)  # one or two chats give no range: its sessions get the plan of all your chats
    assert plan.store(home).get("claude-code:alpha") is None
    assert holdout_arm.policy_for("/work/alpha", home)[0] == "claude-code:*"


def test_the_starting_estimate_stands_until_the_machine_has_chats_enough(home):
    plan.start((0.19, 0.18, 0.27), home, plan_estimate=(0.19, 0.17, 0.37))
    one = {"conversations": 1, "rows": [], "plan": {"on": ["trim"], "trial": ["fanout"],
                                                     "replayed_saving": 0.37, "replayed_range": None}}
    plan.apply({"projects": {}, "all_projects": one}, home)  # a replay on one chat has no range
    sid = next(f"s{i}" for i in range(80) if holdout_arm.arm(f"s{i}", "/work/x", home) == "policy")
    e = holdout_arm.status(sid, "/work/x", home)["estimate"]
    assert (e["saving"], e["range"], e["plan_range"], e["source"]) == (0.19, [0.18, 0.27], [0.17, 0.37], "start")
    # and the starting plan's levers stay, which one chat cannot replay; a trial lever stays out without --trial
    kept = "session:" + "+".join(sorted(plan.START))
    assert plan.store(home).get("claude-code:*").plan == kept and plan.store(home).get("claude-code:*").rollout_pct == 95
    plan.start((0.19, 0.18, 0.27), home)  # run again, as the cloud setup does at every start: no new plan
    assert plan.store(home).get("claude-code:*").plan == kept


def test_the_plugin_makes_the_first_plan_itself(home, tmp_path):
    """Installing the plugin is the whole setup: with no plan and no history it writes the starting plan, with the
    replayed estimate cloud-setup.sh passes; then it leaves the plan alone, and a second session waits for the first."""
    assert plan.first(home, logs=[tmp_path / "no-history"]) == "started"
    s = holdout_arm.status("one", str(tmp_path), env=home)
    assert s["plan"] == sorted(plan.START) and s["enabled"] and s["share_pct"] == 95.0
    assert json.loads(holdout_arm.start_path(home).read_text())["saving"] == plan.START_ESTIMATE[0]
    assert plan.first(home) == "kept"
    holdout_arm.store_path(home).unlink()
    (holdout_arm.folder(home) / "plan-first.lock").touch()
    assert plan.first(home) == "busy"


def test_clear_cold_is_delivered_as_the_plugins_own_rule_and_replayed_as_that_rule():
    assert holdout_arm.deliver(["clear-cold"], {}) == {"clear_cold": {"at": 60_000, "keep": 3}}
    assert holdout_arm.deliver(["keep-warm"], {}) == {"keep_warm": {"max": 12, "lead_s": 30}}
    assert "clear-cold" in holdout_arm.MOD  # recorded by the plugin, so the arm counts it
    assert [p.clear for _, p in plan.CLEAR_COLD] == [(60_000, 3, 1, True)]  # no best-of pick on the same chats


def test_a_lever_whose_range_includes_a_loss_stays_off(monkeypatch):
    """Keep-warm resends and re-reads can cost more than they save: a saving whose one-sided 95% bound is below zero
    is not turned on, however good its point estimate."""
    from types import SimpleNamespace

    monkeypatch.setattr(plan, "_applies", lambda lv, convs: convs)
    monkeypatch.setattr(plan, "chats", len)

    def row(pairs):
        before, after = sum(b for b, _ in pairs), sum(a for _, a in pairs)
        lv = SimpleNamespace(name="keepalive", title="t", shapes=("chat",), quality="cost-only", evidence="e",
                             states=("plan",), replay=lambda applied, ctx: {"before": before, "after": after,
                                                                            "worse": 0, "pairs": pairs})
        return plan._row(lv, ["c1", "c2"], SimpleNamespace(trim_used=False), before)

    mixed = row([(100, 40)] + [(100, 110)] * 4)  # saves 4% overall, but most chats pay more
    assert mixed["saving_of_total"] > plan.MIN_SAVING and mixed["saving_range"][0] < 0
    assert mixed["state"] == "off: may cost more here"
    assert row([(100, 90), (100, 85), (100, 95)])["state"] == "on"


def test_days_leaves_older_chats_out(tmp_path, capsys, monkeypatch):
    for day in ("01", "09"):
        log = Log(session=f"s{day}")
        log.call(20_000)
        log.call(24_000, end=True)
        log.write(tmp_path / f"s{day}.jsonl")
        path = tmp_path / f"s{day}.jsonl"
        path.write_text(path.read_text().replace("2026-01-01T", f"2026-01-{day}T"))
    monkeypatch.setattr(plan.time, "time", lambda: 1768003200.0)  # 2026-01-10
    assert main(["plan", str(tmp_path), "--days", "7", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["projects"]["alpha"]["conversations"] == 1
    assert main(["plan", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["projects"]["alpha"]["conversations"] == 2


@pytest.mark.parametrize("more", [["--days", "0"], ["--days", "7", "--apply"]])
def test_days_only_looks(tmp_path, more):
    with pytest.raises(SystemExit, match="--days"):
        main(["plan", str(tmp_path), *more])


def test_the_first_line_says_how_much_went_to_subagents(tmp_path, capsys):
    main_chat, helper = Log(), Log(agent="a1")
    for log, size in ((main_chat, 30_000), (helper, 10_000)):
        log.call(size)
        log.call(size, end=True)
    main_chat.write(tmp_path / "s1.jsonl")
    helper.write(tmp_path / "s1" / "subagents" / "agent-a1.jsonl")
    main(["plan", str(tmp_path), "--json"])
    share = json.loads(capsys.readouterr().out)["share_of_cost"]
    assert 0.2 < share["subagents"] < 0.35 and share["subagents"] + share["main_chats"] == pytest.approx(1)
    main(["plan", str(tmp_path)])
    assert f"subagents {share['subagents']:.0%}" in capsys.readouterr().out


def test_every_part_uses_the_same_price_for_a_cache_read():
    """One table prices cache reads (junyir/claude_prices.py): the replay, `junyir savings`, the price file and the
    band agree on each model's price, and a call that names no model is priced the same everywhere."""
    from junyir import claude_prices, savings, session_sim

    model = json.loads((ROOT / "bench/suite/prices.anthropic.json").read_text(encoding="utf-8"))["models"]["claude-opus-5-5"]
    assert claude_prices.read_ratio("claude-opus-5-5") == savings.USD["cache_read"] == model["cache_read"] / model["input"]
    assert session_sim.READ == claude_prices.STANDARD_READ == claude_prices.read_ratio(None)
    band = (ROOT / "hooks/register.tsx").read_text(encoding="utf-8")
    assert "readRatio(t.model) * t.cache_read_input_tokens" in band


def test_a_lever_without_a_paired_test_joins_the_plan_only_when_asked(home):
    """Tested levers reach all but the holdout; an untested one runs, in half of sessions, only with --apply --trial,
    and that choice holds for later re-plans until --no-trial."""
    pol = plan.apply(decided(["trim"], trial=["fanout"]), home)[0]
    assert pol.plan == "session:trim" and pol.trial == "" and pol.rollout_pct == 95.0
    st = holdout_arm.status("s", "/work/alpha", home)
    why = {i["title"]: i["why"] for g in holdout_arm.view({**st, "estimate": {"levers": [
        {"lever": "fanout", "title": "merge", "state": "trial"}]}}) for i in g["items"]}
    assert "junyir plan --apply --trial" in why["merge"]
    pol = plan.apply(decided(["trim"], trial=["fanout"]), home, trial=True)[0]
    assert pol.trial == "fanout" and pol.rollout_pct == plan.TRIAL_SHARE
    assert plan.apply(decided(["trim"], trial=["fanout"]), home) == []  # remembered: the same plan, left alone
    pol = plan.apply(decided(["trim"], trial=["fanout"]), home, trial=False)[0]
    assert pol.plan == "session:trim" and pol.rollout_pct == 95.0
    assert plan.apply(decided(["trim"], trial=["fanout"]), home) == []


def test_tested_levers_go_on_and_keep_warm_waits_for_a_paired_test(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(plan, "_applies", lambda lv, convs: convs)
    monkeypatch.setattr(plan, "chats", len)
    pairs = [(100, 90), (100, 85), (100, 95)]
    lv = SimpleNamespace(name="keep-warm", title="t", shapes=("chat",), quality="cost-only", evidence="e",
                         states=("plan",), replay=lambda applied, ctx: {"before": 300, "after": 270, "worse": 0,
                                                                        "pairs": pairs})
    row = plan._row(lv, ["c1", "c2"], SimpleNamespace(trim_used=False), 300)
    assert row["saving_of_applied"] > plan.MIN_SAVING and row["state"] == plan.NOT_AUTO["keep-warm"]
    q = {lv.name: lv.quality for lv in plan.session_levers()}
    assert q["startup-text"] == q["clear-cold"] == "paired" and q["fanout"] == "needs-certify"
    assert set(plan.START) == {"trim", "startup-audit", "startup-text", "clear-cold"} <= set(holdout_arm.MOD)
    assert plan.NOT_AUTO["keep-warm"].startswith("off: not yet tested")

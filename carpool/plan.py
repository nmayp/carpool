"""One plan for every setup: replay every lever on your own calls, decide, deliver, and keep checking.

    carpool plan                         # the shapes of your work, every lever replayed on it, one plan per project
    carpool plan LOGS... --json          # Claude Code transcripts, usage/proxy logs or trace exports
    carpool plan --apply                 # deliver the plan (rollout policies + a per-session holdout)
    carpool plan status                  # realized cost and quality per arm; certify, guard and drift

Pipeline: any source -> CallLog (carpool/calllog.py) -> shapes -> levers (one registry, carpool/levers.py) ->
decision -> delivery -> meter and guard. Every setup is only a source of calls and a way to deliver:

* Cost-only levers are decided from the offline replay of your own conversations (carpool/session_sim.py).
* Levers that can change answers but passed Carpool's paired tests with hidden checks ("paired": startup-text and
  clear-cold, no baseline pass lost over 153 distinct projects) are decided the same way.
* Other levers that can change answers ("needs-certify") go on trial only with `--apply --trial`: they run in a
  randomized half of your sessions and are kept only once the realized check pass rate is certified non-inferior to
  plain Claude Code (`certify.newcombe_unpaired`). The rollout guard and `drift` switch the plan off when quality drops.
* Plain Claude Code (`direct`) is always the fallback: a project whose replay saves nothing gets no plan.

The session levers are registered here, in the same registry as the record and conversation levers. The lever table
(`carpool levers --claude`, docs/reference/CLAUDE-CODE-LEVERS.md) is generated from these registrations.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import time
import uuid
from collections import Counter
from dataclasses import dataclass, replace, field
from pathlib import Path
from typing import Optional

from . import calllog, holdout_arm, session_sim, start_text
from .levers import REGISTRY, lever
from .session_sim import USD_PER_UNIT, Policy, simulate

SETUPS = ("carpool code TASKS", "carpool code (chat)", "carpool install", "plugin")
MIN_SAVING = 0.005          # a cost-only lever must save at least this share of the spend it applies to
MARGIN = 0.02               # a trial lever may lose at most this much check pass rate, certified
MIN_ARM_SESSIONS = 10
NOTHING_SAVED = "carpool plan: the replay saves nothing"
CHUNK = 12                  # tasks per chat, as `carpool code`
DEFAULT_HOLDOUT = 5.0       # percent of sessions kept plain, so the meter and the quality guard have a comparison
TRIAL_SHARE = 50.0          # with --trial: share of sessions that run the plan while a trial lever is uncertified
ON_QUALITY = ("cost-only", "paired")  # levers the plan turns on where the replay shows a saving
# A lever the replay could pick but no paired test has checked: left off, with the reason, until one does
NOT_AUTO = {"keep-warm": "off: not yet tested in paired chats (replayed only)"}
# a project's own plan needs this many of its chats; with fewer its sessions follow the all-projects plan, as one or two
# chats give no range and a saving that rests on them alone
MIN_PROJECT_CHATS = 5
LOG_NAME = "plan-realized.jsonl"
TEST_CMD = re.compile(r"\b(pytest|py\.test|tox|nox|jest|vitest|mocha|rspec|phpunit|ctest|"
                      r"(npm|pnpm|yarn|bun) (run )?test|cargo (nextest|test)|go test|mvn( -\S+)* (test|verify)|"
                      r"gradlew? test|dotnet test|make (test|check)|python3? -m (pytest|unittest))\b")


@dataclass
class PlanContext:
    trim_tokens: int = session_sim.TRIM_TOKENS
    startup_tokens: Optional[int] = None   # what `carpool startup --apply` removes, when it has run
    trim_used: bool = False                # some conversation of the project used a trimmed tool
    block_tokens: Optional[int] = None     # Claude Code's own start-up block, as `carpool startup` measured it
    # whether startup_tokens can include what trim removes: `carpool startup --apply` can deny the same tools, but the
    # plugin's MCP deferral (app-startup.json) moves only MCP tools, which trim never touches
    startup_overlaps_trim: bool = True
    # startup-text: the tokens it takes out of each chat (keyed by transcript path), sized from the chat's own
    # attachments with the servers and skills your history used
    text_tokens: dict = field(default_factory=dict)


@dataclass
class Delivery:
    """What a launcher applies for one session; session levers' deploy functions fill it in."""
    setup: str
    cache_5m: Optional[bool] = None
    trim: Optional[bool] = None
    keepalive: bool = False
    notes: list = field(default_factory=list)


# ------------------------------------------------------------------------------------------------ replays
def _pairs(b: dict, a: dict, key: int = 0) -> list:
    """(before, after) for each chat of one transcript (session_sim.starts): the units of the range."""
    return [(x[key], y[key]) for x, y in zip(b["pieces"], a["pieces"])]


def chats(convs) -> int:
    """How many chats: a transcript that went on past a memory gap counts one for each part."""
    return sum(session_sim.chats(c.conv) for c in convs)


def _dominant(c: calllog.Conversation) -> str:
    return Counter(c.shapes).most_common(1)[0][0] if c.shapes else "conversation"


def _applies(lv, convs):
    return [c for c in convs if _dominant(c) in lv.shapes]


def _policy_replay(**kw):
    def replay(convs, ctx):
        res = {"before": 0.0, "after": 0.0, "n": 0, "worse": 0}
        for c in convs:
            if kw.get("trim") == "startup" and not ctx.startup_tokens:
                return None
            args = dict(kw)
            if args.get("trim") == "startup":
                args["trim"] = ctx.startup_tokens
            elif args.get("trim") == "default":
                args["trim"] = ctx.trim_tokens
            b0, a0 = simulate(c.conv, Policy("client default")), simulate(c.conv, Policy("lever", **args))
            base, after = b0["units"], a0["units"]
            res["before"] += base
            res["after"] += after
            res["n"] += 1
            res["worse"] += after > base * 1.001
            res.setdefault("pairs", []).extend(_pairs(b0, a0))
        return res
    return replay


def _text_replay(convs, ctx):
    """startup-text, replayed on each chat with what its own start-up carried: a chat with no connector notes,
    deferred tool list or skill listing saves nothing."""
    if not ctx.text_tokens:
        return None
    res = {"before": 0.0, "after": 0.0, "n": 0, "worse": 0, "pairs": []}
    for c in convs:
        cut = ctx.text_tokens.get(str(c.path), 0) if c.path else 0
        b0 = simulate(c.conv, Policy("client default"))
        a0 = simulate(c.conv, Policy("lever", text=cut)) if cut else b0
        res["before"] += b0["units"]
        res["after"] += a0["units"]
        res["n"] += 1
        res["pairs"].extend(_pairs(b0, a0))
    return res


def _best_of(policies):
    """The best rule of a family, chosen on the same conversations (an optimistic pick: said in the report)."""
    def replay(convs, ctx):
        best = None
        for name, pol in policies:
            res = {"before": 0.0, "after": 0.0, "n": 0, "worse": 0, "rule": name}
            for c in convs:
                b0, a0 = simulate(c.conv, Policy("client default")), simulate(c.conv, pol)
                base, after = b0["units"], a0["units"]
                res["before"] += base
                res["after"] += after
                res["n"] += 1
                res["worse"] += after > base * 1.001
                res.setdefault("pairs", []).extend(_pairs(b0, a0))
            if best is None or res["after"] < best["after"]:
                best = res
        return best
    return replay


def merge(convs: list) -> dict:
    """One sequential conversation doing the work of several: the start-up block is paid once and every task runs
    on top of everything before it (nothing is dropped between tasks, so this overstates the context a helper that
    summarizes would carry). Calls keep their own gaps; tasks follow each other at once."""
    out, acc, t = [], 0, None
    first = convs[0]["calls"][0]
    base = first.context
    for conv in convs:
        calls = conv["calls"]
        start = calls[0].context
        t0 = calls[0].t
        t = (t + 1.0) if t is not None else t0
        offset = t - t0
        for c in calls:
            ctx_tokens = base + acc + max(c.context - start, 0)
            out.append(session_sim.Call(t=c.t + offset, context=ctx_tokens, out=c.out, written_1h=0,
                                        written=ctx_tokens, cr=first.cr if not out else 0, end_turn=c.end_turn,
                                        rr=c.rr, price=c.price))
        t = calls[-1].t + offset
        acc += max(calls[-1].context - start, 0) + calls[-1].out
    return {"calls": out, "base_ttl": convs[0]["base_ttl"], "trimmed_tools_used": False}


def _merge_replay(groups):
    def replay(convs, ctx):
        res = {"before": 0.0, "after": 0.0, "n": 0, "worse": 0, "groups": 0, "max_context": 0}
        for group in groups(convs):
            if len(group) < 2:
                continue
            before = sum(simulate(c.conv, Policy("client default"))["units"] for c in group)
            merged = merge([c.conv for c in group])
            after = simulate(merged, Policy("client default"))["units"]
            res["before"] += before
            res["after"] += after
            res["n"] += len(group)
            res["groups"] += 1
            res["worse"] += after > before * 1.001
            res["max_context"] = max(res["max_context"], max(c.context for c in merged["calls"]))
        return res if res["groups"] else None
    return replay


def _fanout_groups(convs):
    """Subagent conversations launched together (within the fan-out window) in the same session."""
    subs = sorted((c for c in convs if c.source == "subagent" and _dominant(c) == "fan-out"),
                  key=lambda c: (c.session, c.calls[0].t))
    groups, cur = [], []
    for c in subs:
        if cur and (c.session != cur[-1].session or c.calls[0].t - cur[-1].calls[0].t > calllog.FANOUT_WINDOW):
            groups.append(cur)
            cur = []
        cur.append(c)
    return groups + ([cur] if cur else [])


def _queue_groups(convs):
    """Queued single-task conversations of one project, in order, CHUNK to a chat."""
    q = sorted((c for c in convs if c.source == "claude-code" and _dominant(c) == "queue"
                and len(c.conv.get("prompts", [])) <= 1), key=lambda c: c.calls[0].t)
    return [q[i:i + CHUNK] for i in range(0, len(q), CHUNK)]


# ------------------------------------------------------------------------------------------------ levers
ALL = ("conversation", "queue", "fan-out")
CLEAR = [(f"clear >{t // 1000}k, min {m // 1000}k", Policy("clear", clear=(t, 3, m, False)))
         for t in (60_000, 100_000, 150_000) for m in (20_000, 50_000)]
# The plugin's own rule (hooks/register.tsx CLEAR_AT, CLEAR_KEEP): one rule, so the replay scores what is delivered.
CLEAR_COLD_AT, CLEAR_COLD_KEEP = holdout_arm.CLEAR_COLD_AT, holdout_arm.CLEAR_COLD_KEEP
CLEAR_COLD = [(f"clear on a cold cache >{CLEAR_COLD_AT // 1000}k",
               Policy("clear", clear=(CLEAR_COLD_AT, CLEAR_COLD_KEEP, 1, True)))]


def _session(name, title, help, *, shapes, quality, states, evidence, replay=None):  # noqa: A002
    def deploy(d: Delivery, arg: str = "") -> None:
        d.notes.append(title)
    return lever(name, kind="session", help=help, builtin=True, shapes=shapes, quality=quality, replay=replay,
                 states=states, evidence=evidence, title=title)(deploy)


def _register() -> None:
    if ("session", "cache-5m") in REGISTRY:
        return

    def set_cache(d, arg=""):
        d.cache_5m = True

    def set_trim(d, arg=""):
        d.trim = True

    def set_keep(d, arg=""):
        d.keepalive = True

    lever("cache-5m", kind="session", builtin=True, shapes=ALL, quality="cost-only",
          help="1.25x instead of 2x input price per cache write; pauses over 5 minutes rewrite",
          replay=_policy_replay(ttl="5m"), title="5-minute cache writes",
          states=("on", "plan, else learned pace", "plan, else learned pace", "-"),
          evidence="repriced only: R59 21-26% one-task chats; R63 18.6% four-task chats, 5-7% per later task"
          )(set_cache)
    lever("trim", kind="session", builtin=True, shapes=ALL, quality="cost-only",
          help="4 rarely used tools left out, skill descriptions cut to 150 characters",
          replay=_policy_replay(trim="default"), title="startup trim",
          states=("on, off when a task names a removed tool", "opt-in --trim, or plan", "opt-in --trim", "-"),
          evidence="R62 19.8% (90% range 9.4-32.5%) per resolved issue, with a short-reply request that does not ship"
          )(set_trim)
    _session("group-output", "tool-output grouping and syntax check",
             "groups repeated pytest/cargo/grep lines; parses edited .py/.json", shapes=ALL, quality="cost-only",
             states=("on", "on", "on", "on"), evidence="no dollar estimate yet", replay=_policy_replay(group=True))
    _session("startup-audit", "start-up audit",
             "switches off MCP servers, tools, agents, skills and plugins your history never uses; in a session the "
             "app started, the plugin moves the MCP tools it never called behind ToolSearch", shapes=ALL,
             quality="cost-only", states=("opt-in carpool startup --apply",) * 4,
             evidence="measured in one cloud container: 22.7k to 16.4k tokens per call; replayed 2.3% of one long "
                      "session, 5.0% of subagents", replay=_policy_replay(trim="startup"))
    _session("startup-text", "start-up text cut",
             "for connectors and skills your history never used: their notes left out, their deferred tool names one "
             "line a server, their skill descriptions cut to 60 characters; all stay reachable", shapes=ALL,
             quality="paired", states=("plan, by the plugin",) * 4,
             evidence="paired cloud tests with hidden checks, with every plugin lever: no baseline pass lost over 153 "
                      "distinct projects (results/claude-code-full, results/claude-code-concept); replay sized from each "
                      "chat's own start-up attachments; skill-choice probe, 20 tasks with names hidden: cut descriptions "
                      "picked a valid skill as often as full ones (results/startup-text)", replay=_text_replay)
    _session("queue", "same-chat queue", "later tasks reuse what earlier ones read instead of a new chat each",
             shapes=("queue",), quality="needs-certify", states=("on, 12 tasks per chat", "-", "-", "-"),
             evidence="savings meter v4: range held in 14 of 16 held-out chats", replay=_merge_replay(_queue_groups))
    _session("checked", "checked redo and cheaper first try",
             "--check reruns your check; --cheap/--first-model try cheaper first", shapes=("queue",),
             quality="needs-certify", states=("opt-in", "-", "-", "-"), evidence="none")
    lever("keepalive", kind="session", builtin=True, shapes=("conversation",), quality="cost-only",
          help="a no-output request every 55 minutes keeps the 1-hour cache through a break",
          replay=_policy_replay(ttl="1h", keepalive=True), title="idle keep-warm resends",
          states=("-", "opt-in --keepalive, or plan", "-", "-"),
          evidence="R68 registered check failed; about $0.10 kept, estimated")(set_keep)
    _session("thinking", "old thinking left out after a cold cache",
             "after a break past the cache, old thinking is not rewritten", shapes=("conversation",),
             quality="cost-only", states=("-", "opt-in --keepalive or --no-resends, or plan", "-", "-"),
             evidence="R73 passed (under 1.5% of that chat); R72 failed its size rule")
    _session("keep-warm", "5-minute cache kept through long tool calls",
             "while the main thread waits on a tool call (a test run, a helper agent), a fork just before the "
             "5-minute cache expires reads it, keeping it 5 minutes more; never while the chat is idle",
             shapes=("conversation",), quality="cost-only", states=("plan, by the plugin",) * 4,
             evidence="cloud checks kept the cache; tool-call saving replayed only; idle refreshes lost a paired "
                      "test (v7: 17.5% dearer over a 30-minute pause, 10 pairs) and were taken out",
             replay=_policy_replay(ttl="5m", warm=True))
    _session("clear-cold", "clear old tool results on a cold cache",
             "once the cache has expired anyway, old tool results are dropped before the rewrite",
             shapes=("conversation",), quality="paired", states=("plan, by the plugin",) * 4,
             evidence="paired cloud tests with hidden checks, with every plugin lever: no baseline pass lost over 153 "
                      "distinct projects (results/claude-code-full, results/claude-code-concept); paired check, 3 pairs "
                      "on Sonnet: 54 of 54 answers kept, the cleared chats fetched again what they needed; the replay "
                      "charges a re-read of part of what was cleared",
             replay=_best_of(CLEAR_COLD))
    _session("clear", "clear old tool results always",
             "old tool results are dropped once the context passes a size; breaks the cache from there",
             shapes=("conversation",), quality="needs-certify", states=("-",) * 4,
             evidence="replay only; costs more than it saves on the logs replayed so far",
             replay=_best_of(CLEAR))
    _session("fanout", "grouping and fan-out hints",
             "prompt and subagent hooks suggest one grouped pass over many small tasks", shapes=("fan-out",),
             quality="needs-certify", states=("silent (tasks already split)", "with install or plugin", "on", "on"),
             evidence="plugin alone: -0.3% (CI +-14%) on 12 SWE-bench issues; replayed here as one sequential helper",
             replay=_merge_replay(_fanout_groups))
    _session("mcp", "MCP grouping, verify and exact lookup",
             "one verified request for many items; lookups without a model call", shapes=("lookup", "records"),
             quality="needs-certify", states=("-", "with install", "on", "-"),
             evidence="explicit fan-out: about -80% vs lean calls (ops24, SQuAD48)")
    _session("helper", "skill and /carpool:helper",
             "when to group, verify, and hand small tasks to one low-effort helper", shapes=("fan-out",),
             quality="needs-certify", states=("-", "with install or plugin", "on", "on"),
             evidence="helper -54.7% vs one subagent per issue, but +50.2% vs doing the work yourself")


_register()


def session_levers() -> list:
    return [lv for (k, _), lv in REGISTRY.items() if k == "session"]


def deliver(names, setup: str) -> Delivery:
    """The Delivery for a plan's lever names (unknown names are ignored: a plan written by a newer version)."""
    d = Delivery(setup)
    for n in names:
        lv = REGISTRY.get(("session", n))
        if lv is not None:
            lv.fn(d, "")
    return d


# ------------------------------------------------------------------------------------------------ decide
def _startup_tokens(env=None) -> Optional[int]:
    from . import startup_audit

    try:
        rec = json.loads(startup_audit.record_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError, AttributeError):
        return None
    changes = rec.get("changes", []) if isinstance(rec, dict) else []
    tokens = sum(c.get("tokens_removed", 0) for c in changes if isinstance(c, dict))
    return int(tokens) if tokens > 0 else None


def _deferrable_tokens(env=None) -> Optional[int]:
    """The MCP tool tokens the plugin measured for tools your history never called: what startup-audit moves behind
    ToolSearch in a session the app started."""
    try:
        n = int(json.loads(holdout_arm.app_path(env).read_text(encoding="utf-8"))["deferrable"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return n if n > 0 else None


def _block_tokens(env=None) -> Optional[int]:
    from . import startup_audit

    try:
        return int(json.loads(startup_audit.block_path(env).read_text(encoding="utf-8"))["block_tokens"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _used_units(env=None):
    """The MCP servers and skills your last 30 days used (the start-up audit's history), or None without history."""
    from . import code, startup_audit

    hist = startup_audit.history(code.config_dir(env) / "projects")
    if not hist["sessions"]:
        return None
    servers = sorted({start_text.server(n) for k, n in hist["used"] if k == "mcp"})
    skills = sorted({n for k, n in hist["used"] if k == "skill"})
    return hist, servers, skills


def _text_tokens(convs, env=None) -> dict:
    u = _used_units(env)
    if u is None:
        return {}
    _, servers, skills = u
    out = {}
    for c in convs:
        if c.path and c.source == "claude-code":
            n = start_text.tokens(c.path, set(servers), set(skills), holdout_arm.SKILL_CHARS)
            if n > 0:
                out[str(c.path)] = n
    return out


def app_startup(convs: list, ctx) -> Optional[dict]:
    """What the app running Claude Code adds to every call beyond Claude Code's own start-up block (the cloud app's
    connectors, tool lists and notes): the median first call of your chats minus the measured block, and what
    removing it would save, replayed with its range. An upper bound: part of it is the first message, and only
    connector settings outside the session can shrink the rest."""
    firsts = sorted(c.calls[0].context for c in convs if c.source == "claude-code" and c.calls)
    if not firsts:
        return None
    if not ctx.block_tokens:
        return {"tokens": None, "saving": None, "range": None}
    extra = int(firsts[len(firsts) // 2] - ctx.block_tokens)
    if extra < 5000:
        return None
    pairs = []
    for c in convs:  # never more than the chat's own first call carried beyond the block
        cut = max(0, min(extra, (c.calls[0].context if c.calls else 0) - ctx.block_tokens))
        pairs.extend(_pairs(simulate(c.conv, Policy("client default")), simulate(c.conv, Policy("app", trim=cut))))
    before = sum(b for b, _ in pairs)
    return {"tokens": extra, "saving": round(1 - sum(a for _, a in pairs) / before, 4) if before else None,
            "range": replay_range(pairs)}


def _deliverable(lv) -> bool:
    return any(s != "-" for s in lv.states)


def _row(lv, convs, ctx, spend_units) -> dict:
    applied = _applies(lv, convs) if lv.shapes else []
    res = lv.replay(applied, ctx) if (lv.replay and applied) else None
    row = {"lever": lv.name, "title": lv.title, "shapes": list(lv.shapes), "quality": lv.quality,
           "conversations": chats(applied), "evidence": lv.evidence}
    if res is None:
        row["state"] = ("not measured yet: the plugin measures it" if lv.name == "startup-audit" and applied
                        else "no offline replay" if applied else "no matching work")
        row["applies_usd"] = round(sum(sum(calllog.call_units(k) for k in c.calls) for c in applied) * USD_PER_UNIT, 4)
        return row
    saving = res["before"] - res["after"]
    row.update(applies_usd=round(res["before"] * USD_PER_UNIT, 4), saving_usd=round(saving * USD_PER_UNIT, 4),
               saving_of_applied=round(saving / res["before"], 4) if res["before"] else 0.0,
               saving_of_total=round(saving / spend_units, 4) if spend_units else 0.0, worse=res["worse"])
    for k in ("rule", "groups", "max_context"):
        if k in res:
            row[k] = res[k]
    if res.get("pairs"):
        rest = [c for c in convs if c not in applied]
        same = [(x[0], x[0]) for c in rest for x in simulate(c.conv, Policy("client default"))["pieces"]]
        row["saving_range"] = replay_range(res["pairs"] + same)
    if lv.name == "trim" and ctx.trim_used:
        row["state"] = "off: this work used a removed tool"
    elif row["saving_of_applied"] < MIN_SAVING:
        row["state"] = "off: saves nothing here"
    elif row.get("saving_range") and row["saving_range"][0] < 0:
        # the range's low end is a one-sided 95% bound: a lever that may cost more here (keep-warm resends, re-reads
        # after a clearing) waits until the replay shows it saves
        row["state"] = "off: may cost more here"
    elif not _deliverable(lv):
        row["state"] = "not deliverable in Claude Code"
    elif lv.name in NOT_AUTO:
        row["state"] = NOT_AUTO[lv.name]
    else:
        row["state"] = "on" if lv.quality in ON_QUALITY else "trial"
    return row


def _combined(on: list, convs, ctx) -> tuple:
    """One policy with every chosen cost-only lever, replayed together; levers that do not combine are resolved
    by keeping the one that saved more."""
    names = {r["lever"]: r for r in on}
    if "keep-warm" in names and "cache-5m" in names:  # both write for 5 minutes; keep-warm's replay includes that
        names.pop("keep-warm" if names["cache-5m"]["saving_usd"] >= names["keep-warm"]["saving_usd"] else "cache-5m")
    short = [n for n in ("keep-warm", "cache-5m") if n in names]  # each writes for 5 minutes; keepalive for an hour
    if "keepalive" in names and short:
        best = max(names[n]["saving_usd"] for n in short)
        for n in (short if names["keepalive"]["saving_usd"] > best else ["keepalive"]):
            names.pop(n)
    trim = 0
    if "trim" in names:
        trim = ctx.trim_tokens
    if "startup-audit" in names and ctx.startup_tokens:
        # parts that may overlap are counted once, as the larger; the MCP deferral and trim add up
        trim = max(trim, ctx.startup_tokens) if ctx.startup_overlaps_trim else trim + ctx.startup_tokens
    five = "cache-5m" in names or "keep-warm" in names
    pol = Policy("plan", ttl="5m" if five else ("1h" if "keepalive" in names else "base"),
                 keepalive="keepalive" in names, warm="keep-warm" in names, trim=trim, group="group-output" in names)
    runs = [(simulate(c.conv, Policy("client default")), simulate(c.conv, pol)) for c in convs]
    pairs = [p for b, a in runs for p in _pairs(b, a)]
    plan_pairs = [p for b, a in runs for p in _pairs(b, a, 1)]
    return sorted(names), sum(b for b, _ in pairs), sum(a for _, a in pairs), pairs, plan_pairs


def replay_range(pairs: list, level: float = 0.90, draws: int = 1000, seed: int = 0) -> Optional[list]:
    """The range of a replayed saving (1 - after / before, summed over conversations): a percentile bootstrap over
    the conversations, so a saving that rests on one or two chats gets a wide range. None for fewer than two."""
    import random

    if len(pairs) < 2:
        return None
    rng = random.Random(seed)
    out = []
    for _ in range(draws):
        pick = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        b = sum(x for x, _ in pick)
        if b > 0:
            out.append(1 - sum(y for _, y in pick) / b)
    if not out:
        return None
    out.sort()
    cut = (1 - level) / 2
    return [round(out[int(cut * (len(out) - 1))], 4), round(out[int((1 - cut) * (len(out) - 1))], 4)]


def decide_project(convs: list, ctx: PlanContext) -> dict:
    spend = sum(simulate(c.conv, Policy("client default"))["units"] for c in convs)
    ctx = replace(ctx, trim_used=any(c.conv.get("trimmed_tools_used") for c in convs))
    rows = [_row(lv, convs, ctx, spend) for lv in session_levers()]
    on = [r for r in rows if r["state"] == "on"]
    trial = [r["lever"] for r in rows if r["state"] == "trial"]
    names, before, after, pairs, plan_pairs = _combined(on, convs, ctx) if on else ([], spend, spend, [], [])
    if on and after >= before:
        names, after, pairs, plan_pairs = [], before, [], []
    plan_before = sum(b for b, _ in plan_pairs)
    shapes = Counter()
    for c in convs:
        for k, s in zip(c.calls, c.shapes):
            shapes[s] += calllog.call_units(k)
    return {"conversations": chats(convs), "usd_list": round(spend * USD_PER_UNIT, 4), "app_startup": app_startup(convs, ctx),
            "shapes": {s: round(v / sum(shapes.values()), 4) for s, v in shapes.most_common()} if shapes else {},
            "rows": rows,
            "plan": {"on": names, "trial": trial, "fallback": "direct",
                     "replayed_saving": round(1 - after / before, 4) if before else 0.0,
                     "replayed_range": replay_range(pairs) if names else None,
                     # the same replay in plan-meter units: what a claude.ai plan's usage limits count
                     "plan_saving": round(1 - sum(a for _, a in plan_pairs) / plan_before, 4) if plan_before else None,
                     "plan_range": replay_range(plan_pairs) if names else None,
                     "trial_saving_bound": round(sum(r.get("saving_usd", 0) for r in rows if r["state"] == "trial")
                                                 / (spend * USD_PER_UNIT), 4) if spend else 0.0}}


RECORD_KIND = {"exact duplicates": "dedup", "uncached repeated prefix": "cache", "per-item fan-out": "grouped",
               "model routing": "routed", "costly retries": "retries"}


def decide_records(log: calllog.CallLog, prices=None) -> list:
    """Usage-log workflows: the record levers' own estimates (carpool audit), to certify with `carpool replay`."""
    from . import audit

    if not log.records:
        return []
    rep = audit.audit(log.records, prices)
    out = []
    for c in rep["candidates"]:
        name = RECORD_KIND.get(c["kind"], c["kind"])
        lv = REGISTRY.get(("records", name))
        out.append({"workflow": c["workflow"], "lever": name, "saving_usd": c["usd"], "tokens": c["tokens"],
                    "quality": lv.quality if lv else "needs-certify", "confidence": c["confidence"],
                    "next": c.get("command") or "carpool replay"})
    return out


def report(paths, *, project: Optional[str] = None, subagents: bool = True, prices=None, env=None,
           days: Optional[float] = None) -> dict:
    log = calllog.load(paths, subagents=subagents, prices=prices)
    if days is not None:  # chats started since then, so a change made on that day is not mixed with older work
        since = time.time() - days * 86400
        log.conversations = [c for c in log.conversations if c.calls and c.calls[0].t >= since]
    if not log.conversations and not log.records:
        raise ValueError("no Claude Code conversation or usage log with calls found")
    audit, deferrable = _startup_tokens(env), _deferrable_tokens(env)
    ctx = PlanContext(startup_tokens=max(audit or 0, deferrable or 0) or None, block_tokens=_block_tokens(env),
                      startup_overlaps_trim=(audit or 0) >= (deferrable or 0))
    ctx = replace(ctx, text_tokens=_text_tokens(log.conversations, env))
    by: dict = {}
    for c in log.conversations:
        by.setdefault(c.project, []).append(c)
    projects = {}
    for p, convs in sorted(by.items()):
        if project and p != project:
            continue
        projects[p] = decide_project(convs, ctx)
        queued = [c for c in convs if _dominant(c) == "queue"]
        if queued:  # `carpool code TASKS` and other queued runs get their own plan: their pauses differ from chats
            projects[p]["queue"] = decide_project(queued, ctx)
    everything = decide_project(log.conversations, ctx) if log.conversations and not project else None
    spent = Counter()
    for c in log.conversations if not project else by.get(project, []):
        spent["subagents" if c.source == "subagent" else "main_chats"] += sum(calllog.call_units(x) for x in c.calls)
    total = sum(spent.values())
    return {"format": "carpool-plan/1", "shapes": calllog.shapes(log), "projects": projects,
            "share_of_cost": {k: spent[k] / total for k in ("main_chats", "subagents")} if total else None,
            "all_projects": everything, "records": decide_records(log, prices),
            "limits": ("Replayed on your own logs at each model's list prices, cost only. 'on' levers cannot change "
                       "answers, or passed Carpool's paired tests with hidden checks, and were decided from the "
                       "replay; 'trial' levers can change answers and have no such test: they run only with "
                       "--apply --trial, in a randomized half of your sessions, until that half's check pass rate is "
                       "certified (carpool plan --status). "
                       "Clearing rules are the best of their family on the same logs: an optimistic pick. "
                       "A merged helper keeps every task's full context, so its replay overstates the context.")}


def render(rep: dict) -> str:
    out, share = [calllog.render_shapes(rep["shapes"]), ""], rep.get("share_of_cost")
    if share:
        out += [f"main chats {share['main_chats']:.0%} of the Claude Code cost, subagents {share['subagents']:.0%}", ""]
    items = list(rep["projects"].items())
    if rep.get("all_projects") and len(items) > 1:
        items.append(("all projects (used by carpool install)", rep["all_projects"]))
    for name, d in items:
        p = d["plan"]
        out.append(f"== {name}: {d['conversations']} conversations, ${d['usd_list']:.2f} list")
        out.append(f"   {'lever':42} {'shape':22} {'saving':>8} {'of all':>7}  state")
        for r in d["rows"]:
            sav = f"{r['saving_of_applied']:.1%}" if "saving_of_applied" in r else "-"
            tot = f"{r['saving_of_total']:.1%}" if "saving_of_total" in r else "-"
            extra = f" ({r['rule']})" if r.get("rule") else ""
            shapes = "/".join(r["shapes"])[:22]
            out.append(f"   {r['title'][:42]:42} {shapes:22} {sav:>8} {tot:>7}  {r['state']}{extra}")
        if d.get("queue"):
            q = d["queue"]["plan"]
            out.append(f"   queued runs (carpool code TASKS): {' + '.join(q['on']) or 'its own defaults'}; "
                       f"replayed saving {q['replayed_saving']:.1%} on {d['queue']['conversations']} conversations")
        plan = " + ".join(p["on"]) if p["on"] else "direct (plain Claude Code)"
        out.append(f"   plan: {plan}; replayed saving {p['replayed_saving']:.1%}"
                   + (f"; untested, run only with --apply --trial: {', '.join(p['trial'])} "
                      f"(up to {p['trial_saving_bound']:.1%} more, if certified)" if p["trial"] else ""))
        out.append("")
    if rep["records"]:
        out.append("== usage-log workflows (certify with carpool replay)")
        for r in rep["records"]:
            usd = f"${r['saving_usd']:.2f}" if r["saving_usd"] is not None else "?"
            out.append(f"   {r['workflow'][:30]:30} {r['lever']:10} {usd:>9}  {r['quality']}, {r['confidence']}")
        out.append("")
    out.append(rep["limits"])
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ deliver
def store(env=None):
    from .rollout import PolicyStore

    path = holdout_arm.store_path(env)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    return PolicyStore(str(path))


def log_path(env=None) -> Path:
    return holdout_arm.folder(env) / LOG_NAME


def apply(rep: dict, env=None, *, holdout: float = DEFAULT_HOLDOUT, trial: Optional[bool] = None) -> list:
    """Write each project's plan (and the all-projects plan) as a rollout policy. Returns the policies written.
    Levers on trial join a plan only with `trial` (`carpool plan --apply --trial`, remembered for later re-plans):
    a plan with one runs in TRIAL_SHARE of sessions, so without it every tested lever reaches all but `holdout`."""
    from .rollout import Policy as RolloutPolicy

    if not 0.0 <= holdout < 100.0:
        raise ValueError("holdout must be at least 0 and below 100 percent")
    opted = holdout_arm.folder(env) / "plan-trial"
    if trial is None:
        trial = opted.is_file()
    elif trial:
        opted.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        opted.write_text("carpool plan --apply --trial\n", encoding="utf-8")
    else:
        opted.unlink(missing_ok=True)
    salt = holdout_arm.salt_path(env)
    if not salt.is_file():
        salt.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        salt.write_text(secrets.token_hex(24))
        salt.chmod(0o600)
    _write_used(env)  # before the plan: a chat that starts in between must not lose a tool you use
    st, written, replays = store(env), [], {}
    items = [(holdout_arm.workflow(name), d) for name, d in rep["projects"].items()]
    items += [(holdout_arm.workflow(name, "queue"), d["queue"]) for name, d in rep["projects"].items() if d.get("queue")]
    if rep.get("all_projects"):
        items.append((holdout_arm.workflow(holdout_arm.ALL), rep["all_projects"]))
    young = holdout_arm.start_path(env).is_file()
    for wf, d in items:
        p = d["plan"]
        if not trial and p.get("trial"):  # shown in the report, left out of the plan
            p = d["plan"] = {**p, "trial": [], "left_out": list(p["trial"])}
        old = st.get(wf)
        if young and wf == holdout_arm.workflow(holdout_arm.ALL) and (d.get("conversations") or 0) < MIN_PROJECT_CHATS:
            # too few chats to replay the start-up levers on: keep those the starting plan has, which need no history
            p = d["plan"] = {**p, "on": sorted(set(p["on"]) | (set(START) - set(p.get("trial") or [])))}
        if wf != holdout_arm.workflow(holdout_arm.ALL) and d.get("conversations", MIN_PROJECT_CHATS) < MIN_PROJECT_CHATS:
            st.remove(wf)  # too few chats for a plan of its own: the all-projects plan applies
            continue
        if not p["on"] and not p["trial"]:
            if old and old.enabled:
                st.disable(wf, NOTHING_SAVED + "; plain Claude Code")
            continue
        if old and old.plan == "session:" + "+".join(p["on"] + p["trial"]):
            if not old.enabled and old.disabled_reason.startswith(NOTHING_SAVED):
                old = st.enable(wf)  # off only because an earlier replay saved nothing: this one does
            replays[wf] = _replay_entry(old.version, d)
            continue  # unchanged: keep its evidence, its certification and any guard decision
        pol = RolloutPolicy(workflow=wf, plan="session:" + "+".join(p["on"] + p["trial"]),
                            rollout_pct=TRIAL_SHARE if p["trial"] else 100.0 - holdout,
                            max_unresolved_rate=1.0, max_check_pass_drop=MARGIN, min_records_for_guard=20,
                            source=f"carpool plan {time.strftime('%Y-%m-%d')}: replayed {p['replayed_saving']:.1%}",
                            trial="+".join(p["trial"]))
        written.append(st.set(pol))
        replays[wf] = _replay_entry(written[-1].version, d)
    begun = _json_file(holdout_arm.start_path(env))
    for wf, d in items:  # too few chats of its own to replay: the starting estimate stands until there are enough
        e = replays.get(wf)
        if e and begun and (d.get("conversations") or 0) < MIN_PROJECT_CHATS:
            e.update({k: begun.get(k) for k in ("saving", "range", "plan_saving", "plan_range")}, source="start")
    path = holdout_arm.replay_path(env)
    path.write_text(json.dumps(replays, indent=1) + "\n", encoding="utf-8")
    return written


def _json_file(path):
    try:
        v = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return v if isinstance(v, dict) else None


# the plugin's four levers, which need no history to apply: startup-text acts once a plan has recorded which connectors
# and skills your chats use, and clear-cold only on a cold cache past 60k tokens
START = ("startup-audit", "trim", "startup-text", "clear-cold")


def start(estimate=None, env=None, *, holdout: float = DEFAULT_HOLDOUT, plan_estimate=None) -> list:
    """A starting plan for a machine with no history, such as a fresh cloud container: the plugin's four levers
    (START) for every project, each session placed by the same coin (`holdout` percent run plain). With no history the
    deferral keeps no MCP tool loaded; every one stays reachable through ToolSearch. `estimate` is (saving, low, high)
    replayed elsewhere, shown by /carpool:status as the replay, and `plan_estimate` the same replay in plan-meter units;
    nothing is written where a plan already is. With no history the start-up text cut counts every connector and
    skill as unused: their notes are left out until a chat first reaches for the server."""
    _start_record(env)
    saving, low, high = estimate if estimate else (None, None, None)
    if estimate:  # kept even where a plan already is: it stands until this machine has chats enough to replay
        holdout_arm.folder(env).mkdir(parents=True, mode=0o700, exist_ok=True)
        holdout_arm.start_path(env).write_text(json.dumps({
            "saving": saving, "range": [low, high], "plan_saving": plan_estimate[0] if plan_estimate else None,
            "plan_range": list(plan_estimate[1:]) if plan_estimate else None}) + "\n", encoding="utf-8")
    if store(env).get(holdout_arm.workflow(holdout_arm.ALL)) is not None:
        return []
    rows = [{"lever": lv.name, "title": lv.title, "state": "on"} for lv in session_levers() if lv.name in START]
    d = {"conversations": 0, "rows": rows, "app_startup": None,
         "plan": {"on": list(START), "trial": [], "replayed_saving": saving or 0.0,
                  "replayed_range": [low, high] if low is not None else None,
                  "plan_saving": plan_estimate[0] if plan_estimate else None,
                  "plan_range": list(plan_estimate[1:]) if plan_estimate else None}}
    written = apply({"projects": {}, "all_projects": d}, env, holdout=holdout)
    if estimate is None:  # no number to show: /carpool:status says there is no estimate yet
        path = holdout_arm.replay_path(env)
        r = json.loads(path.read_text(encoding="utf-8"))
        for v in r.values():
            v["saving"] = None
        path.write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    _start_record(env)
    return written


def _start_record(env=None) -> None:
    """A record of use for a machine with no history: nothing used yet. A record an older starting plan wrote, which
    listed no connectors or skills and so left the start-up text cut off (v9), gets the two empty lists."""
    used = holdout_arm.used_path(env)
    if not used.parent.exists():
        return
    try:
        u = json.loads(used.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        u = None
    if u is None and not used.exists():
        u = {"mcp_tools": [], "sessions": 0, "days": 0}
    if not isinstance(u, dict) or u.get("sessions") != 0 or ("mcp_servers" in u and "skills" in u):
        return
    used.write_text(json.dumps({**u, "mcp_servers": u.get("mcp_servers") or [], "skills": u.get("skills") or []}) + "\n",
                    encoding="utf-8")


def _write_used(env=None) -> None:
    """The tools your last 30 days called (the start-up audit's history): trim leaves none of them out, and the plugin moves
    every other MCP tool behind ToolSearch when startup-audit is in the plan. Nothing is written without history."""
    from . import startup_audit

    u = _used_units(env)
    if u is None:
        return
    hist, servers, skills = u
    used = sorted(name for kind, name in hist["used"] if kind == "mcp-tool")
    holdout_arm.used_path(env).write_text(json.dumps({"mcp_tools": used, "tools": sorted(n for k, n in hist["used"] if k == "tool"), "mcp_servers": servers, "skills": skills,
                                                      "sessions": hist["sessions"],
                                                      "days": startup_audit.WINDOW_DAYS}) + "\n", encoding="utf-8")


def _replay_entry(version: str, d: dict) -> dict:
    """What /carpool:status shows as the saving until both arms have measured sessions: the replay on your own
    past conversations, with its range."""
    p = d["plan"]
    levers = [{"lever": r["lever"], "title": r["title"], "saving": r.get("saving_of_total"),
               "range": r.get("saving_range"), "state": r["state"]} for r in d.get("rows", [])]
    return {"version": version, "saving": p["replayed_saving"], "range": p.get("replayed_range"),
            "plan_saving": p.get("plan_saving"), "plan_range": p.get("plan_range"),
            "conversations": d.get("conversations"), "levers": levers, "app_startup": d.get("app_startup")}


REPLAN_EVERY = 24 * 3600.0
# Bumped with each change to how levers are decided: a plan made under other rules is re-planned at the next check,
# not a day on, so a fix reaches every machine at once (the plugin checks at each session start).
RULES = "2026-12-23.1"


# The replay `carpool plan --start` shows on a machine with no chats of its own yet (saving, then its 90% range), in
# dollars and in plan-meter units: the same numbers scripts/cloud-setup.sh has always passed.
START_ESTIMATE = (0.189, 0.183, 0.272)
START_PLAN_ESTIMATE = (0.189, 0.169, 0.375)


def first(env=None, logs=None) -> str:
    """The plugin's first look on a machine with no plan, so that installing it is the whole setup: the plan
    `carpool plan --apply` would write from this machine's Claude Code history, or with no history to replay (a fresh
    container) the starting plan of `carpool plan --start`. Does nothing where a plan already is, or while another
    session is making one. Returns what it did: "kept", "busy", "replayed" or "started"."""
    import os

    env = os.environ if env is None else env
    if env.get("CARPOOL_ARM") or env.get("CARPOOL_KILL_SWITCH") == "1":
        return "kept"  # a launcher or benchmark chose the arm, or the person turned Carpool off: leave the machine as it is
    if holdout_arm.store_path(env).is_file():
        return "kept"
    d = holdout_arm.folder(env)
    d.mkdir(parents=True, mode=0o700, exist_ok=True)
    lock = d / "plan-first.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        try:  # a lock left by a run that died: older than any replay takes
            if time.time() - lock.stat().st_mtime < 600:
                return "busy"
            lock.unlink()
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except OSError:
            return "busy"
    os.close(fd)
    try:
        did = "replayed" if auto(env, force=True, logs=logs) or holdout_arm.store_path(env).is_file() else None
        if did is None:
            start(START_ESTIMATE, env, plan_estimate=START_PLAN_ESTIMATE)
            did = "started"
        # the prompt hook tells the person once what changed and how to undo it (hooks/prompt_hint.py)
        holdout_arm.first_run_path(env).write_text(json.dumps({"told": False}) + "\n", encoding="utf-8")
        return did
    finally:
        lock.unlink(missing_ok=True)


def auto(env=None, *, force: bool = False, logs=None) -> list:
    """Re-plan from the Claude Code history and apply what changed: at `carpool install`, then at most daily from the
    session-end hook and the plugin's session start, at once when the plugin's start-up measurement is newer than the
    last plan or the plan was made under other RULES, and only once a plan has been applied (or with `force`).
    Returns the policies written."""
    import os

    from . import code

    env = os.environ if env is None else env
    stamp = holdout_arm.folder(env) / "plan-replanned"
    if not force:
        if not holdout_arm.store_path(env).is_file():
            return []
        try:
            # the plugin's measurement of the app's start-up came after the last plan: re-plan at once, since
            # startup-audit is weighed on it (the plugin writes it only when it changes)
            fresh = holdout_arm.app_path(env).stat().st_mtime > stamp.stat().st_mtime
        except OSError:
            fresh = False
        try:
            fresh = fresh or stamp.read_text(encoding="utf-8").strip() != RULES  # made under other rules
            if not fresh and time.time() - stamp.stat().st_mtime < REPLAN_EVERY:
                return []
        except OSError:
            pass
    stamp.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    stamp.write_text(RULES + "\n", encoding="utf-8")
    try:
        rep = report(logs or [code.config_dir(env) / "projects"], env=env)
    except ValueError:  # no history yet
        return []
    return apply(rep, env)


def remove(env=None) -> list:
    """`carpool uninstall`: take the plan away (its policies, salt and stamp); the realized log stays yours."""
    gone = []
    for path in (holdout_arm.store_path(env), holdout_arm.salt_path(env), holdout_arm.folder(env) / "plan-replanned"):
        if path.is_file():
            path.unlink()
            gone.append(path.name)
    return gone


def needs_you(names, setup: str) -> list:
    """The plan's levers this setup does not deliver by itself, with what turns each on (an opt-in, or nothing)."""
    i = SETUPS.index(setup)
    out = []
    for n in names:
        lv = REGISTRY.get(("session", n))
        if lv is not None and lv.states and not (lv.states[i] == "on" or "plan" in lv.states[i]):
            out.append((lv.title, lv.states[i]))
    return out


def install_cache(env=None) -> Optional[bool]:
    """For settings shared by every session (carpool install): the all-projects plan's cache choice, or None."""
    from .rollout import KILL_SWITCH

    env = env if env is not None else __import__("os").environ
    pol = store(env).get(holdout_arm.workflow(holdout_arm.ALL)) if holdout_arm.store_path(env).is_file() else None
    if pol is None or not pol.enabled or env.get(KILL_SWITCH) == "1":
        return None
    return bool({"cache-5m", "keep-warm"} & set(pol.plan[len("session:"):].split("+")))  # keep-warm needs it too


# ------------------------------------------------------------------------------------------------ measure
def last_check(path: Path) -> Optional[bool]:
    """Whether the session's last test run passed (its exit status), or None when it ran no tests."""
    tests, result = {}, None
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = e.get("message") if isinstance(e, dict) and isinstance(e.get("message"), dict) else {}
        content = m.get("content") if isinstance(m.get("content"), list) else []
        if e.get("isSidechain"):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Bash":
                cmd = (b.get("input") or {}).get("command")
                if isinstance(cmd, str) and TEST_CMD.search(cmd):
                    tests[b.get("id")] = True
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in tests:
                result = not b.get("is_error", False)
    return result


def outcome(path: Path, arm: str, cwd, env=None) -> Optional[dict]:
    """One realized session in the rollout log's format: counts and dollars only, no text, path or id."""
    if arm not in ("policy", "control"):
        return None
    conv = session_sim.load(path)
    if not conv:
        return None
    units = session_sim.observed(path)
    check = last_check(path)
    wf, pol = holdout_arm.policy_for(cwd, env)
    if pol is None:
        return None
    return {"type": "run", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "run_id": uuid.uuid4().hex[:12],
            "policy_version": pol.get("version", ""), "workflow": wf, "arm": arm, "plan": pol.get("plan", ""),
            "sessions": 1, "tasks": max(len(conv.get("prompts", [])), 1), "checked": int(check is not None),
            "records": int(check is not None), "ok": int(check is not None), "unresolved": 0,
            "checks_passed": int(bool(check)), "requests": len(conv["calls"]),
            "cost_usd": round(units * USD_PER_UNIT, 6), "cost_reported": False}


def record_session(path: Path, session_id, cwd, env=None) -> Optional[dict]:
    """Log a finished session under the plan, then let the guard, certify and drift act on the new evidence."""
    if holdout_arm.missing(session_id, cwd, env):
        return None  # started without the launcher the plan needs: it got neither arm's treatment for sure
    row = outcome(path, holdout_arm.arm(session_id, cwd, env), cwd, env)
    if row is None:
        return None
    lp = log_path(env)
    lp.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with lp.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    review(env)
    return row


def record_run(record: dict, arm: str, cwd, env=None, version: str = "") -> list:
    """Log a `carpool code TASKS` run, one row per chat, under its queue plan (or the experiment that assigned it):
    the cost Claude Code reported, the tasks, and how many passed --check. Then guard, drift and certify act."""
    if arm not in ("policy", "control"):
        return []
    wf, pol = holdout_arm.policy_for(cwd, env, "queue")
    wf = wf or holdout_arm.workflow(holdout_arm.project_of(cwd), "queue")
    rows = []
    for chat in record.get("chats", []):
        if not chat.get("tasks"):
            continue
        checked = chat["tasks"] if record.get("check") else 0
        passed = chat.get("checks_passed", 0) + chat.get("redone", 0) if checked else 0
        rows.append({"type": "run", "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     "run_id": uuid.uuid4().hex[:12], "policy_version": version or (pol or {}).get("version", ""),
                     "workflow": wf, "arm": arm, "plan": (pol or {}).get("plan", ""), "sessions": 1,
                     "tasks": chat["tasks"], "checked": checked, "records": checked, "ok": checked,
                     "unresolved": 0, "checks_passed": passed, "requests": chat["tasks"] + chat.get("retries", 0),
                     "cost_usd": None if chat.get("cost_missing") else round(chat.get("cli_usd", 0.0), 6),
                     "cost_reported": not chat.get("cost_missing")})
    if rows:
        lp = log_path(env)
        lp.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with lp.open("a", encoding="utf-8") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))
        review(env)
    return rows


def _restore_startup(env, events, wf) -> None:
    """A plan withdrawn for quality takes its start-up audit with it: the parts switched off come back."""
    from . import startup_audit

    try:
        done = startup_audit.restore(env)
    except (OSError, ValueError):
        return
    if done:
        events.append({"workflow": wf, "event": "start-up audit restored", "settings": len(done)})


def _rows(env=None) -> list:
    lp = log_path(env)
    if not lp.is_file():
        return []
    out = []
    for line in lp.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _arms(rows, wf, version) -> dict:
    arms = {"policy": {"sessions": 0, "tasks": 0, "checked": 0, "passed": 0, "usd": 0.0, "recs": []},
            "control": {"sessions": 0, "tasks": 0, "checked": 0, "passed": 0, "usd": 0.0, "recs": []}}
    for r in rows:
        if r.get("type") != "run" or r.get("workflow") != wf or r.get("policy_version") != version:
            continue
        a = arms.get(r.get("arm"))
        if a is None:
            continue
        a["sessions"] += r.get("sessions", 1)
        a["tasks"] += r.get("tasks", 1)
        a["checked"] += r.get("checked", 0)
        a["passed"] += r.get("checks_passed", 0)
        a["usd"] += r.get("cost_usd") or 0.0
        a["recs"].append(r)
    return arms


def review(env=None, *, now=None) -> list:
    """Guard, certify and drift on the realized sessions. Returns what changed."""
    from . import certify, drift, rollout

    if not holdout_arm.store_path(env).is_file():
        return []
    st, lp, events = store(env), str(log_path(env)), []
    rows = _rows(env)
    for wf, pol in st.all().items():
        if not pol.plan.startswith("session:") or not pol.enabled:
            continue
        ev = rollout.guard(wf, st, lp)
        if not ev:
            found = drift.check(lp, st, min_records=20, now=now).get("workflows", {}).get(wf, {})
            if found.get("findings"):
                st.disable(wf, "drift: " + "; ".join(found["findings"]))
                ev = {"workflow": wf, "event": "disabled on drift", "reason": found["findings"]}
        if ev:
            events.append(ev)
            if "startup-audit" in pol.plan[len("session:"):].split("+"):
                _restore_startup(env, events, wf)
            continue
        if pol.trial:
            arms = _arms(rows, wf, pol.version)
            p, c = arms["policy"], arms["control"]
            if p["checked"] >= MIN_ARM_SESSIONS and c["checked"] >= MIN_ARM_SESSIONS:
                lo, _ = certify.newcombe_unpaired(p["passed"], p["checked"], c["passed"], c["checked"])
                if lo > -MARGIN:
                    pol.trial, pol.rollout_pct = "", 100.0 - DEFAULT_HOLDOUT
                    pol.source += f"; trial certified (pass-rate difference lower bound {lo:+.3f})"
                    st.set(pol)
                    events.append({"workflow": wf, "event": "trial levers certified", "lower_bound": round(lo, 4)})
    return events


def status(env=None) -> dict:
    from . import certify, saving_holdout

    if not holdout_arm.store_path(env).is_file():
        return {"format": "carpool-plan-status/1", "workflows": {}, "note": "no plan applied (carpool plan --apply)"}
    rows, out = _rows(env), {}
    for wf, pol in store(env).all().items():
        if not pol.plan.startswith("session:"):
            continue
        arms = _arms(rows, wf, pol.version)
        p, c = arms["policy"], arms["control"]
        d = {"plan": pol.plan[len("session:"):].split("+"), "trial": [t for t in pol.trial.split("+") if t],
             "enabled": pol.enabled, "disabled_reason": pol.disabled_reason, "policy_share_pct": pol.rollout_pct,
             "arms": {k: {x: v[x] for x in ("sessions", "tasks", "checked", "passed")} | {"usd": round(v["usd"], 4)}
                      for k, v in arms.items()}}
        if p["checked"] and c["checked"]:
            lo, hi = certify.newcombe_unpaired(p["passed"], p["checked"], c["passed"], c["checked"])
            enough = min(p["checked"], c["checked"]) >= MIN_ARM_SESSIONS
            d["pass_rate_difference"] = {"low": round(lo, 4), "high": round(hi, 4), "margin": -MARGIN,
                                         "certified": lo > -MARGIN and enough}
        recs = [saving_holdout.record("carpool" if r["arm"] == "policy" else "solo", r.get("tasks", 1),
                                      calls=r.get("requests", 0), usd=r.get("cost_usd") or 0.0)
                for a in arms.values() for r in a["recs"]]
        try:
            d["saving"] = saving_holdout.estimate_saving(recs, currency="usd")
        except (ValueError, ImportError):
            d["saving"] = None
        out[wf] = d
    return {"format": "carpool-plan-status/1", "workflows": out}


def render_status(st: dict) -> str:
    from . import saving_holdout

    if not st["workflows"]:
        return st.get("note", "no plan applied")
    out = []
    for wf, d in st["workflows"].items():
        state = "on" if d["enabled"] else f"off ({d['disabled_reason']})"
        out.append(f"{wf}: {state}; levers {' + '.join(d['plan']) or '-'}"
                   + (f"; on trial: {', '.join(d['trial'])}" if d["trial"] else "")
                   + f"; {d['policy_share_pct']:.0f}% of sessions get the plan")
        for arm, a in d["arms"].items():
            out.append(f"   {arm:8} {a['sessions']:>4} sessions  {a['checked']:>4} with tests, {a['passed']:>4} passed"
                       f"  ${a['usd']:.2f}")
        if "pass_rate_difference" in d:
            q = d["pass_rate_difference"]
            out.append(f"   pass rate, plan minus plain: {q['low']:+.1%} to {q['high']:+.1%} (95% one-sided ends); "
                       + ("certified" if q["certified"] else
                          f"not certified yet (needs the low end above {q['margin']:+.0%} and "
                          f"{MIN_ARM_SESSIONS} sessions with tests per arm)"))
        if d.get("saving"):
            out.append(f"   saving per task: {saving_holdout.format_saving(d['saving'])}")
        else:
            out.append("   saving per task: needs two sessions in each arm")
    return "\n".join(out)


SIGN = "𝗖 𝗔 𝗥 𝗣 𝗢 𝗢 𝗟"


def bold(text: str) -> str:
    """Letters and digits in Unicode's bold sans-serif, the look of the Carpool sign; other characters as they are."""
    out = []
    for ch in text:
        o = ord(ch)
        out.append(chr(0x1D5D4 + o - 65) if 65 <= o <= 90 else chr(0x1D5EE + o - 97) if 97 <= o <= 122
                   else chr(0x1D7EC + o - 48) if 48 <= o <= 57 else ch)
    return "".join(out)


def _share(x: float) -> str:
    return f"{x:.1%}" if abs(x) < 0.1 else f"{x:.0%}"


def _likely(r) -> str:
    return f"likely {_share(r[0])} to {_share(r[1])}" if r else "range unknown"


LEVERS_HINT = "every lever and why: /carpool:status --levers"


def status_text(usd: Optional[float], st: Optional[dict], levers: bool = False) -> str:
    """/carpool:status, the same words as the band mod's statusText (hooks/register.tsx): what this session cost with
    Carpool's plan and without it, the saving always with its 90% range, and what could not be applied here."""
    out = [SIGN]
    if usd is None:
        return "\n".join(out + [bold("no cost reported for this session yet")])
    st = st or {}
    e = st.get("estimate") or {}
    live = bool(st.get("plan") and not st.get("kill_switch") and st.get("enabled"))
    without = with_plan = usd
    if not live or e.get("saving") is None:
        note = ("getting ready: reading your past chats" if not st.get("plan")
                else "kill switch on: plain Claude Code" if st.get("kill_switch")
                else f"plan off: {st.get('reason') or 'disabled'}" if not st.get("enabled")
                else "no estimate for this plan yet")
    elif st.get("arm") == "policy" and st.get("missing"):
        note = ("saves 0%: the plan did not reach this session" if set(st["missing"]) >= set(st["plan"])
                else "part of the plan did not reach this session; its saving here is not estimated")
    elif st.get("arm") == "policy":
        without = usd / (1 - e["saving"])
        note = f"saves {_share(e['saving'])} ({_likely(e.get('range'))})"
    else:
        with_plan = usd * (1 - e["saving"])
        note = f"would save {_share(e['saving'])} ({_likely(e.get('range'))})"
    out += [bold(f"without   ${without:.2f}"), bold(f"with      ${with_plan:.2f}   {note}")]
    if not levers:
        return "\n".join(out + ["", bold(LEVERS_HINT)] if st.get("view") else out)
    for group in st.get("view") or []:
        out += ["", bold(group["heading"] + ":")]
        for i in group["items"]:
            amount = (f"{_share(i['saving'])} ({_likely(i.get('range'))})" if i.get("saving") is not None
                      else "not measured")
            out.append(bold(f"· {i['title']}: {amount}, {i['why']}"))
    return "\n".join(out)


def now(session_id: str = "", cwd=None, env=None, levers: bool = False) -> str:
    """/carpool:status where the band mod does not answer it: this session's spend at list price from its own
    transcript and subagents, with and without Carpool's plan."""
    from . import code

    env = os.environ if env is None else env
    cwd = str(cwd or os.getcwd())
    session_id = session_id or env.get("CLAUDE_CODE_SESSION_ID", "")
    path = code.transcript_path(session_id, cwd, env) if session_id else None
    if path is None:
        try:
            path = code.latest_transcript(cwd, env)
        except ValueError:
            path = None
        session_id = path.stem if path else session_id
    usd = None
    if path is not None:
        sub = path.with_suffix("") / "subagents"
        log = calllog.load([path] + ([sub] if sub.is_dir() else []))
        usd = sum(calllog.call_units(k) for c in log.conversations for k in c.calls) * session_sim.USD_PER_UNIT
    return status_text(usd, holdout_arm.status(session_id, cwd, env), levers)
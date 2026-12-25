"""One record of model calls from every source, and the shapes of work in it.

Every way of using Carpool is only a source of calls here:

* Claude Code transcripts (`~/.claude/projects`), subagent logs included, which covers plain `claude`, `carpool code`,
  `carpool install` and the plugin;
* usage logs that `carpool.audit` reads: Carpool's own usage logs, proxy and gateway logs, OpenAI/Anthropic-style
  request logs, LiteLLM, and OTLP/Langfuse/Helicone/LangSmith exports.

Each call is labelled with the shape of the work it belongs to, because levers attach to shapes, not to setups:

* ``conversation``: an interactive thread, one task growing over many turns;
* ``queue``: tasks one after another without a person in between (`claude -p`, `carpool code TASKS`, scripts);
* ``fan-out``: several similar independent subtasks: three or more subagents launched within three minutes, five or
  more consecutive calls running the same command over different targets, or bursts of same-prefix requests;
* ``lookup``: tool calls that only read or count data files (CSV, JSON, logs, databases);
* ``records``: a pipeline that sends one request per record (an item id, or one shared prompt prefix).

Spend is list price. Claude Code calls are priced with Claude Opus 5.5 ratios (the same model as
`carpool session simulate`); usage-log calls use the cost the log reports or a `--prices` table. Nothing leaves the
machine and no prompt or reply text is kept: tool targets stay in memory to compare calls and are never reported.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Iterable, Optional

from . import session_sim
from .session_sim import OUT, USD_PER_UNIT, W1, W5

SHAPES = ("conversation", "queue", "fan-out", "lookup", "records")
FANOUT_MIN, FANOUT_WINDOW = 3, 180.0      # as the fan-out hint: three launches within three minutes
LOOP_MIN = 5
QUEUE_GAP = 15.0                          # a person takes longer than this between a reply and the next prompt
LOOKUP_CMD = re.compile(r"(^|[\s|;&(])(jq|sqlite3|duckdb|csvcut|csvgrep|csvstat|csvsql|xsv|mlr)\b")
READERS = {"cat", "head", "tail", "grep", "rg", "wc", "awk", "cut", "sort", "uniq", "less", "zcat"}
NON_INTERACTIVE = ("sdk", "print", "headless", "github-action")


@dataclass
class Conversation:
    key: str                # file stem; local only
    project: str            # the last folder of the working directory
    source: str             # claude-code | subagent
    conv: dict              # session_sim.load output
    shapes: list = field(default_factory=list)   # one shape per call
    agent_id: str = ""
    session: str = ""
    path: Optional[Path] = None

    @property
    def calls(self) -> list:
        return self.conv["calls"]


@dataclass
class CallLog:
    conversations: list = field(default_factory=list)
    records: list = field(default_factory=list)      # audit.Call from usage logs
    record_shapes: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def projects(self) -> list[str]:
        return sorted({c.project for c in self.conversations} | {r.workflow for r in self.records})


def call_units(c: session_sim.Call) -> float:
    """List-price units (USD_PER_UNIT) of one recorded Claude Code call, at its own model's prices and write lifetimes."""
    plain = max(c.context - c.cr - c.written, 0)
    return (plain + c.cr * c.rr + c.written_1h * W1 + (c.written - c.written_1h) * W5 + c.out * OUT) * c.price


def _is_transcript(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            for _, line in zip(range(30), f):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and "sessionId" in e:
                    return True
    except OSError:
        return False
    return False


def _project(cwd: str) -> str:
    return Path(cwd).name or "(root)" if cwd else "(unknown)"


def load(paths: Iterable[Path], *, subagents: bool = True, prices=None) -> CallLog:
    """Read every source under `paths` (files or folders) into one CallLog, with shapes."""
    from . import audit

    log = CallLog()
    usage_files = []
    for p in paths:
        p = Path(p).expanduser()
        files = sorted(p.rglob("*.jsonl")) if p.is_dir() else [p]
        for f in files:
            if not f.is_file():
                continue
            if _is_transcript(f):
                if not subagents and "subagents" in f.parts:
                    continue
                try:
                    conv = session_sim.load(f)
                except (OSError, ValueError, KeyError, TypeError):
                    conv = None
                if conv:
                    meta = conv.get("meta", {})
                    sub = "subagents" in f.parts
                    agent = meta.get("agentId") or (f.stem[len("agent-"):] if f.stem.startswith("agent-") else "")
                    log.conversations.append(Conversation(
                        key=f.stem, project=_project(meta.get("cwd", "")), source="subagent" if sub else "claude-code",
                        conv=conv, agent_id=agent if sub else "", session=meta.get("sessionId", f.stem), path=f))
            else:
                usage_files.append(str(f))
    owner = {c.session: c.project for c in log.conversations if c.source == "claude-code"}
    for c in log.conversations:  # a subagent belongs to the project of the session that launched it
        if c.source == "subagent" and c.session in owner:
            c.project = owner[c.session]
    if usage_files:
        calls, warns = audit.load_calls(usage_files)
        audit._price_calls(calls, prices)
        log.records, log.warnings = calls, warns
    label(log)
    return log


# ------------------------------------------------------------------------------------------------ shapes
def _clusters(times: list[tuple[float, str]]) -> list[list[str]]:
    out, cur, last = [], [], None
    for t, ident in sorted(times):
        if last is not None and t - last > FANOUT_WINDOW:
            out.append(cur)
            cur = []
        cur.append(ident)
        last = t
    if cur:
        out.append(cur)
    return out


def _lookup_use(name: str, tgt: str) -> bool:
    if name in ("Read", "Grep", "Glob") and tgt.lower().endswith(session_sim.DATA):
        return True
    if name == "Bash":
        words = tgt.split()
        if not words or ">" in tgt:
            return False
        return bool(LOOKUP_CMD.search(tgt)) or (
            words[0] in READERS and any(w.lower().endswith(session_sim.DATA) for w in words[1:]))
    return False


def _loop_key(use: tuple) -> str:
    name, tgt = use
    if name == "Bash":
        return "Bash " + " ".join(tgt.split()[:2])
    return name


def _interactive(c: Conversation) -> bool:
    entry = c.conv.get("meta", {}).get("entrypoint", "") or ""
    if any(entry.startswith(n) for n in NON_INTERACTIVE):
        return False
    calls, prompts = c.calls, c.conv.get("prompts", [])
    if len(prompts) < 3:
        return True
    ends = [k.t for k in calls if k.end_turn]
    gaps = []
    for t in prompts[1:]:
        before = [e for e in ends if e <= t]
        if before:
            gaps.append(t - before[-1])
    return not gaps or median(gaps) >= QUEUE_GAP


def label_conversation(c: Conversation, fanout_agents: set) -> list[str]:
    calls = c.calls
    if c.source == "subagent":
        return ["fan-out" if c.agent_id in fanout_agents else "queue"] * len(calls)
    base = "conversation" if _interactive(c) else "queue"
    shapes = [base] * len(calls)
    # loops: the same command over different targets, one call after another
    i = 0
    while i < len(calls):
        j = i
        if len(calls[i].uses) == 1:
            key = _loop_key(calls[i].uses[0])
            targets = set()
            while j < len(calls) and len(calls[j].uses) == 1 and _loop_key(calls[j].uses[0]) == key \
                    and calls[j].uses[0][1] not in targets:
                targets.add(calls[j].uses[0][1])
                j += 1
        if j - i >= LOOP_MIN:
            end = min(j + 1, len(calls))  # the call after the last one reads its result
            shapes[i:end] = ["fan-out"] * (end - i)
            i = j
        else:
            i += 1
    # lookups: a call whose tool calls only read data, and the call that reads their results
    for i, k in enumerate(calls):
        if k.uses and all(_lookup_use(*u) for u in k.uses) and shapes[i] == base:
            shapes[i] = "lookup"
            if i + 1 < len(calls) and shapes[i + 1] == base and not calls[i + 1].uses:
                shapes[i + 1] = "lookup"
    return shapes


def label(log: CallLog) -> None:
    fan: set = set()
    by_session: dict = defaultdict(list)
    seen_from_main: set = set()
    for c in log.conversations:
        if c.source == "claude-code":
            launches = [(c.calls[i].t, a) for i, a in c.conv.get("agents", [])]
            seen_from_main |= {a for _, a in launches}
            for group in _clusters(launches):
                if len(group) >= FANOUT_MIN:
                    fan |= set(group)
        elif c.agent_id:
            by_session[c.session].append((c.calls[0].t, c.agent_id))
    for sess, launches in by_session.items():  # subagent logs whose main log is not here: cluster by start time
        orphans = [x for x in launches if x[1] not in seen_from_main]
        for group in _clusters(orphans):
            if len(group) >= FANOUT_MIN:
                fan |= set(group)
    for c in log.conversations:
        c.shapes = label_conversation(c, fan)
    log.record_shapes = label_records(log.records)


def label_records(calls: list) -> list[str]:
    shapes = [""] * len(calls)
    by_wf: dict = defaultdict(list)
    for i, c in enumerate(calls):
        by_wf[c.workflow].append(i)
    for wf, idx in by_wf.items():
        cs = [calls[i] for i in idx]
        items = {c.item_id for c in cs if c.item_id}
        prefixes = Counter(c.prefix_hash for c in cs if c.prefix_hash)
        records = len(items) >= 3 or (prefixes and prefixes.most_common(1)[0][1] >= 20)
        traces: dict = defaultdict(list)
        for i in idx:
            if calls[i].trace_id:
                traces[calls[i].trace_id].append(i)
        for i in idx:
            shapes[i] = "records" if records else "queue"
        if records:
            continue
        for ids in traces.values():  # a trace whose input grows from call to call is a conversation
            ins = [calls[i].input_tokens or 0 for i in sorted(ids, key=lambda i: calls[i].ts or 0)]
            if len(ins) >= 2 and all(b >= a for a, b in zip(ins, ins[1:])) and ins[-1] > ins[0]:
                for i in ids:
                    shapes[i] = "conversation"
        by_prefix: dict = defaultdict(list)
        for i in idx:
            if calls[i].prefix_hash and calls[i].ts:
                by_prefix[calls[i].prefix_hash].append((calls[i].ts, str(i)))
        for launches in by_prefix.values():
            for group in _clusters(launches):
                if len(group) >= FANOUT_MIN:
                    for i in group:
                        shapes[int(i)] = "fan-out"
    return shapes


# ------------------------------------------------------------------------------------------------ report
def _record_usd(c) -> Optional[float]:
    return c.cost_usd


def shapes(log: CallLog) -> dict:
    """Spend by shape and by project. Claude Code at Opus 5.5 list price; usage logs as reported or priced."""
    rows: dict = defaultdict(lambda: {"calls": 0, "usd": 0.0, "usd_unknown_calls": 0, "sources": Counter()})
    proj: dict = defaultdict(lambda: defaultdict(float))
    for c in log.conversations:
        for k, s in zip(c.calls, c.shapes):
            usd = call_units(k) * USD_PER_UNIT
            r = rows[s]
            r["calls"] += 1
            r["usd"] += usd
            r["sources"][c.source] += 1
            proj[c.project][s] += usd
    for k, s in zip(log.records, log.record_shapes):
        r = rows[s]
        r["calls"] += 1
        r["sources"]["usage-log"] += 1
        usd = _record_usd(k)
        if usd is None:
            r["usd_unknown_calls"] += 1
        else:
            r["usd"] += usd
            proj[k.workflow][s] += usd
    total = sum(r["usd"] for r in rows.values()) or 1.0
    out = []
    for s in SHAPES:
        if s in rows:
            r = rows[s]
            out.append({"shape": s, "calls": r["calls"], "usd_list": round(r["usd"], 4),
                        "share": round(r["usd"] / total, 4), "usd_unknown_calls": r["usd_unknown_calls"],
                        "sources": dict(r["sources"])})
    return {"format": "carpool-calllog/1", "conversations": len(log.conversations),
            "subagent_conversations": sum(1 for c in log.conversations if c.source == "subagent"),
            "usage_log_calls": len(log.records), "usd_list": round(sum(r["usd"] for r in rows.values()), 4),
            "shapes": out,
            "projects": {p: {s: round(v, 4) for s, v in d.items()} for p, d in sorted(proj.items())},
            "warnings": log.warnings[:10]}


def render_shapes(rep: dict) -> str:
    lines = [f"{rep['conversations']} Claude Code conversations ({rep['subagent_conversations']} subagent), "
             f"{rep['usage_log_calls']} usage-log calls, ${rep['usd_list']:.2f} at list price.", "",
             f"{'shape':14} {'calls':>7} {'list $':>10} {'share':>7}  sources"]
    for r in rep["shapes"]:
        src = ", ".join(f"{k} {v}" for k, v in sorted(r["sources"].items()))
        unk = f"; {r['usd_unknown_calls']} calls without a cost" if r["usd_unknown_calls"] else ""
        lines.append(f"{r['shape']:14} {r['calls']:>7} {r['usd_list']:>10.2f} {r['share']:>7.1%}  {src}{unk}")
    return "\n".join(lines)

"""Replay logged conversations (chat, RAG, agent turns) under cheaper configurations, judged for quality.

    carpool convo-replay convos.json --backend claude-lean:claude-sonnet-5-5 --cheap-backend claude-lean:claude-haiku-5-5 \\
        --judge-backend claude-lean:claude-sonnet-5-5 --calibration judge-cal.json \\
        --plans baseline,model:cheap,effort:low,cache,trim-system:800,compress-context:0.5,history:2

A conversation workload is a JSON file naming a JSONL of conversations:

    {"id": "c1", "system": "...", "messages": [{"role": "user", "content": "..."}, ...],   # ends with the user turn
     "context": ["retrieved passage", ...],     # optional (RAG): shown to the model after the system prompt
     "reference": "a good answer"}               # optional: shown to the judge, never to the model

Every plan runs on the same held-out conversations (split by a hash of the id). The baseline runs as the
conversation was configured, and by default runs a second time (`baseline (rerun)`): the judge's verdict
on the baseline against itself is the noise floor for every other row. Each other plan's answer is judged
against the baseline's answer with `carpool.judge` (both orders, a verdict only when they agree). A plan
qualifies when its answer is at least as good as the baseline's (win or tie) for `min_noninferior` of the
conversations, costs at least `min_saving` less, and stays within the latency limit, and the judge
itself agrees with humans well enough (`--calibration`). Otherwise the recommendation is the baseline.

Plans are `baseline` or conversation levers joined with `+` (see `carpool levers`):

  model:<name>         run on another backend: cheap (--cheap-backend) or an --extra-backend name
  effort:<level>       lower (or higher) reasoning effort, where the backend supports it
  cache                mark the stable prefix (system prompt and context) for provider prompt caching
  trim-system:<n>      keep the first n characters of the system prompt; trim-system:file=<path> replaces it
  compress-context:<r> compress retrieved passages to about r of their length (extractive, query-aware)
  history:<k>          keep only the last k exchanges before the current user turn
"""
from __future__ import annotations

from .jsonl import lines as _jsonl_lines

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .judge import Judge, noninferior
from .replay import display_path
from .levers import lever
from .ledger import Ledger
from .types import CachedPrompt, Completion


# ------------------------------------------------------------------- data
@dataclass
class Conversation:
    id: str
    messages: list
    system: str = ""
    context: list = field(default_factory=list)
    reference: Optional[str] = None
    meta: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "Conversation":
        msgs = list(d.get("messages") or [])
        system = d.get("system") or ""
        if msgs and msgs[0].get("role") in ("system", "developer"):
            system = system or msgs[0].get("content", "")
            msgs = msgs[1:]
        if not msgs or msgs[-1].get("role") != "user":
            raise ValueError(f"conversation {d.get('id')!r} must end with a user turn")
        return cls(str(d["id"]), msgs, system, list(d.get("context") or []), d.get("reference"),
                   {k: v for k, v in d.items() if k not in ("id", "messages", "system", "context", "reference")})


@dataclass
class ConvoWorkload:
    name: str
    conversations: list
    provenance: dict = field(default_factory=dict)
    path: Optional[str] = None


def load_convos(path: str) -> ConvoWorkload:
    p = Path(path)
    d = json.loads(p.read_text())
    rows = [json.loads(l) for l in _jsonl_lines((p.parent / d["conversations"]).read_text())]
    convs = [Conversation.from_dict(r) for r in rows]
    if len({c.id for c in convs}) != len(convs):
        raise ValueError("conversation ids must be unique")
    return ConvoWorkload(d.get("name", p.stem), convs, d.get("provenance", {}), str(p))


def render(c: Conversation, tag: str = "") -> CachedPrompt:
    """The prompt for a text backend. The prefix (run tag, system prompt, retrieved context) is what does not
    change between turns and is what provider prompt caching can reuse."""
    pre = []
    if tag:
        pre.append(tag)
    if c.system:
        pre.append(f"[system]\n{c.system}")
    if c.context:
        pre.append("[context]\n" + "\n\n".join(f"<doc {i + 1}>\n{t}" for i, t in enumerate(c.context)))
    prefix = "\n\n".join(pre) + ("\n\n" if pre else "")
    turns = "\n\n".join(f"[{m.get('role')}]\n{m.get('content')}" for m in c.messages)
    return CachedPrompt(prefix, turns + "\n\n[assistant]\n")


def context_text(c: Conversation) -> str:
    """What the judge sees as the conversation so far (the full, original conversation)."""
    parts = []
    if c.context:
        parts.append("[retrieved context]\n" + "\n\n".join(c.context))
    parts += [f"[{m.get('role')}]\n{m.get('content')}" for m in c.messages]
    return "\n\n".join(parts)


# ------------------------------------------------------------------- conversation levers
@dataclass
class ConvoContext:
    plan: str
    conv: Conversation
    backend: str = "primary"
    effort: Optional[str] = None
    cache: bool = False


@lever("model", kind="conversation", help="run on another backend: model:cheap or model:<extra backend name>",
       builtin=True,
       shapes=("conversation", "queue", "fan-out"), quality="needs-certify")
def _model(ctx: ConvoContext, arg: str) -> None:
    ctx.backend = arg or "cheap"


@lever("effort", kind="conversation", help="reasoning effort: effort:low | medium | high", builtin=True,
       shapes=("conversation", "queue", "fan-out"), quality="needs-certify")
def _effort(ctx: ConvoContext, arg: str) -> None:
    ctx.effort = arg or "low"


@lever("cache", kind="conversation", help="mark the stable prefix for provider prompt caching", warm_rows=True,
       builtin=True,
       shapes=("conversation", "queue"), quality="cost-only")
def _ccache(ctx: ConvoContext, arg: str) -> None:
    ctx.cache = True


@lever("trim-system", kind="conversation", help="trim-system:<chars> or trim-system:file=<path>", builtin=True,
       shapes=("conversation", "queue"), quality="needs-certify")
def _trim(ctx: ConvoContext, arg: str) -> None:
    if arg.startswith("file="):
        ctx.conv.system = Path(arg[5:]).read_text()
    else:
        n = int(arg or 1000)
        s = ctx.conv.system
        if len(s) > n:
            cut = s.rfind("\n", 0, n)
            ctx.conv.system = s[: cut if cut > n // 2 else n]


@lever("compress-context", kind="conversation", help="compress retrieved passages: compress-context:<ratio>",
       builtin=True,
       shapes=("conversation",), quality="needs-certify")
def _compress_ctx(ctx: ConvoContext, arg: str) -> None:
    from .compress import extractive

    if not ctx.conv.context:
        return
    query = str(ctx.conv.messages[-1].get("content", ""))
    comp = extractive(float(arg or 0.5), min_chars=200)
    ctx.conv.context = [comp(t, query) for t in ctx.conv.context]


@lever("history", kind="conversation", help="keep the last k exchanges: history:<k>", builtin=True,
       shapes=("conversation",), quality="needs-certify")
def _history(ctx: ConvoContext, arg: str) -> None:
    k = int(arg or 1)
    msgs = ctx.conv.messages
    last, earlier = msgs[-1], msgs[:-1]
    ctx.conv.messages = (earlier[-2 * k:] if k > 0 else []) + [last]


def apply_levers(plan: str, conv: Conversation) -> ConvoContext:
    from .levers import get

    c = Conversation(conv.id, [dict(m) for m in conv.messages], conv.system, list(conv.context), conv.reference,
                     conv.meta)
    ctx = ConvoContext(plan, c)
    if plan in ("baseline", "baseline (rerun)"):
        return ctx
    for part in plan.split("+"):
        name, _, arg = part.partition(":")
        lv = get(name, "conversation")
        if lv is None:
            raise ValueError(f"unknown conversation lever {name!r} in {plan!r} (see `carpool levers`)")
        lv.fn(ctx, arg)
    return ctx


def plan_uses_cache(plan: str) -> bool:
    from .levers import get

    if plan in ("baseline", "baseline (rerun)"):
        return False
    for part in plan.split("+"):
        lv = get(part.partition(":")[0], "conversation")
        if lv is not None and lv.warm_rows:
            return True
    return False


# ------------------------------------------------------------------- backends
@dataclass
class ConvoBackends:
    """`make(name, effort)` returns a backend: name is "primary", "cheap" or an extra name."""

    make: Callable[[str, Optional[str]], Callable]
    describe: dict = field(default_factory=dict)


def backends_from_specs(primary: str, cheap: Optional[str] = None, extra: Optional[dict] = None) -> ConvoBackends:
    specs = {"primary": primary, **({"cheap": cheap} if cheap else {}), **(extra or {})}

    def make(name: str, effort: Optional[str]) -> Callable:
        if name not in specs:
            raise ValueError(f"no backend named {name!r} (have {sorted(specs)})")
        return backend_with_effort(specs[name], effort)

    return ConvoBackends(make, {"kind": "live", **specs})


def backend_with_effort(spec: str, effort: Optional[str]) -> Callable:
    from .backends import AnthropicBackend, make_backend

    if not effort:
        return make_backend(spec)
    name, _, model = spec.partition(":")
    if name in ("claude-code", "claude-lean"):
        from .agents import ClaudeCodeBackend

        lean = '--tools "" --system-prompt "Answer the user\'s tasks exactly as instructed."' if name == "claude-lean" else ""
        return ClaudeCodeBackend(model or None, extra=f"{lean} --effort {effort}".strip())
    if name == "anthropic":
        return AnthropicBackend(model or "claude-opus-5-5", effort=effort)
    raise ValueError(f"effort is not supported for backend {spec!r}")


# ------------------------------------------------------------------- the harness
@dataclass
class ConvoRow:
    plan: str
    cache_state: str
    n: int
    requests: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    cost_usd: Optional[float]
    cost_per_conversation: Optional[float]
    saving: Optional[float]
    elapsed_seconds: float
    wins: int = 0
    ties: int = 0
    losses: int = 0
    inconsistent: int = 0
    noninferior: Optional[float] = None
    noninferior_ci: Optional[list] = None
    failed: int = 0
    judge_cost_usd: float = 0.0
    grades: Optional[dict] = None
    note: str = ""


@dataclass
class ConvoThresholds:
    min_noninferior: float = 0.8      # absolute floor: as good as the baseline in at least this share
    max_gap_to_noise_floor: float = 0.05  # and within this of the baseline-vs-itself rate, when it was measured
    min_noninferior_without_floor: float = 0.9  # stricter absolute bar when there is no noise floor
    use_bounds: bool = False          # require the lower bound, not the point estimate, to clear min_noninferior
    min_saving: float = 0.05
    max_elapsed_ratio: Optional[float] = None
    min_conversations: int = 30
    min_judge_agreement: float = 0.7  # lower bound of the judge's non-inferiority agreement with humans
    allow_uncalibrated_judge: bool = False
    allow_warm: bool = False


def split_ids(convs: list, holdout: float, seed: int) -> tuple[list, list]:
    def u(c):
        return int(hashlib.sha256(f"{seed}:{c.id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF

    if holdout >= 1:
        return [], list(convs)
    return [c for c in convs if u(c) >= holdout], [c for c in convs if u(c) < holdout]


def _price(calls: list, prices) -> Optional[float]:
    total = 0.0
    for c in calls:
        if prices is not None:
            usd, _ = prices.cost(c)
        else:
            usd = c.cost_usd if c.cost_usd else None
        if usd is None:
            return None
        total += usd
    return total


def run_config(plan: str, convs: list, backends: ConvoBackends, *, tag: str, workers: int,
               instances: Optional[dict] = None) -> tuple[dict, Ledger, float, dict]:
    """Answers {conv id: text or None}, the calls, wall seconds, and the backend instances used."""
    inst = instances if instances is not None else {}
    ledger = Ledger()
    answers: dict = {}
    ctxs = [apply_levers(plan, c) for c in convs]
    for ctx in ctxs:
        key = (ctx.backend, ctx.effort)
        if key not in inst:
            inst[key] = backends.make(ctx.backend, ctx.effort)

    def one(ctx: ConvoContext):
        p = render(ctx.conv, tag)
        prompt = p if ctx.cache else str(p)
        try:
            c = inst[(ctx.backend, ctx.effort)](prompt)
        except Exception as e:  # noqa: BLE001
            return ctx.conv.id, None, Completion(text="", estimated=True), str(e)
        return ctx.conv.id, c.text.strip(), c, None

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max(1, workers)) as ex:
        for cid, text, c, err in ex.map(one, ctxs):
            answers[cid] = text if text else None
            if err is None:
                ledger.add(c)
    return answers, ledger, time.perf_counter() - t0, inst


def convo_replay(w: ConvoWorkload, plans: list[str], backends: ConvoBackends, judge: Judge, *, holdout: float = 0.7,
                 seed: int = 0, prices=None, thresholds: Optional[ConvoThresholds] = None, workers: int = 6,
                 noise_floor: bool = True, grade: bool = False, isolate_cache: Optional[bool] = None) -> dict:
    from .replay import wilson

    t = thresholds or ConvoThresholds()
    if isolate_cache is None:
        isolate_cache = not str(backends.describe.get("kind", "")).startswith("simulated")
    run_id = hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:10]
    tune, held = split_ids(w.conversations, holdout, seed)
    if not held:
        raise ValueError("no held-out conversations")
    plans = [p for p in plans if p != "baseline"]
    order = ["baseline"] + (["baseline (rerun)"] if noise_floor else []) + plans

    def tag(p: str) -> str:
        return f"[replay run {run_id}-{hashlib.sha256(p.encode()).hexdigest()[:6]}]" if isolate_cache else ""

    results, rows = {}, []
    for p in order:
        ans, led, wall, inst = run_config(p, held, backends, tag=tag(p), workers=workers)
        results[(p, "cold" if plan_uses_cache(p) else "none")] = (ans, led, wall)
        if plan_uses_cache(p):
            ans2, led2, wall2, _ = run_config(p, held, backends, tag=tag(p), workers=workers, instances=inst)
            results[(p, "warm")] = (ans2, led2, wall2)
    base_ans, base_led, base_wall = results[("baseline", "none")]
    base_cost = _price(base_led.calls, prices)
    byid = {c.id: c for c in held}
    judge_cost_before = judge.ledger.cost_usd
    for (p, state), (ans, led, wall) in results.items():
        cost = _price(led.calls, prices)
        n = len(held)
        row = ConvoRow(p, state, n, led.n_calls, led.input_tokens, led.cached_input_tokens, led.output_tokens,
                       None if cost is None else round(cost, 6),
                       None if cost is None else round(cost / n, 8),
                       None if cost is None or not base_cost else round(1 - cost / base_cost, 4),
                       round(wall, 2), failed=sum(1 for v in ans.values() if v is None))
        if p != "baseline":
            jc0 = judge.ledger.cost_usd

            def cmp(cid):
                a, b = base_ans.get(cid), ans.get(cid)
                if a is None or b is None:
                    return None
                return judge.compare(context_text(byid[cid]), a, b, byid[cid].reference)

            with ThreadPoolExecutor(max(1, workers)) as ex:
                verdicts = list(ex.map(cmp, list(byid)))
            vs = [v for v in verdicts if v is not None]
            row.wins = sum(1 for v in vs if v.winner == "B")
            row.ties = sum(1 for v in vs if v.winner == "tie")
            row.losses = sum(1 for v in vs if v.winner == "A") + row.failed
            row.inconsistent = sum(1 for v in vs if not v.consistent)
            ok = sum(1 for v in vs if noninferior(v))
            row.noninferior = round(ok / n, 4)
            row.noninferior_ci = [round(x, 4) for x in wilson(ok, n)]
            row.judge_cost_usd = round(judge.ledger.cost_usd - jc0, 6)
        if grade and any(c.reference for c in held):
            scores = [judge.grade(context_text(byid[cid]), ans[cid], byid[cid].reference)
                      for cid in byid if ans.get(cid) and byid[cid].reference]
            scores = [s for s in scores if s]
            row.grades = {"mean": round(sum(scores) / len(scores), 3) if scores else None, "n": len(scores)}
        if state == "warm":
            row.note = "same backends right after the cold run"
        rows.append(row)
    rec = recommend_convo(rows, t, judge.calibration)
    from . import __version__

    return {
        "workload": w.name, "kind": "conversations",
        "conversations": {"total": len(w.conversations), "held_out": len(held), "tuning": len(tune),
                          "holdout_fraction": holdout, "seed": seed},
        "provenance": {"carpool": __version__, "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "workload_file": display_path(w.path), "dataset": w.provenance, "backends": backends.describe,
                       "judge": {"name": judge.name, "both_orders": judge.both_orders,
                                 "calibration": judge.calibration},
                       "judge_cost_usd": round(judge.ledger.cost_usd - judge_cost_before, 6),
                       "prices": prices.source if prices else "costs reported by the backend",
                       "cache_isolation": "per-plan run tag in every prompt" if isolate_cache else "off",
                       "thresholds": asdict(t)},
        "rows": [asdict(r) for r in rows],
        "recommendation": rec,
    }


def recommend_convo(rows: list, t: ConvoThresholds, calibration: Optional[dict]) -> dict:
    base = next(r for r in rows if r.plan == "baseline")
    floor = next((r for r in rows if r.plan == "baseline (rerun)"), None)
    judge_note = None
    if calibration is None:
        if not t.allow_uncalibrated_judge:
            return {"plan": "baseline", "fallback": True, "verdicts": [],
                    "reason": "the judge was not calibrated against human labels (--calibration); keep the baseline"}
        judge_note = "judge not calibrated: verdicts unverified"
    else:
        lo = (calibration.get("agreement_noninferiority_ci") or [0, 0])[0]
        if lo < t.min_judge_agreement:
            return {"plan": "baseline", "fallback": True, "verdicts": [],
                    "reason": f"judge agreement with humans could be as low as {lo:.0%} "
                              f"(need {t.min_judge_agreement:.0%}); keep the baseline"}
    verdicts = []
    for r in rows:
        if r.plan in ("baseline", "baseline (rerun)"):
            continue
        why = []
        if r.n < t.min_conversations:
            why.append(f"only {r.n} held-out conversations (need {t.min_conversations})")
        score = (r.noninferior_ci or [0])[0] if t.use_bounds else (r.noninferior or 0)
        if floor is not None and floor.noninferior is not None:
            need = max(t.min_noninferior, floor.noninferior - t.max_gap_to_noise_floor)
            basis = f"noise floor {floor.noninferior:.0%} minus {t.max_gap_to_noise_floor:.0%}"
        else:
            need, basis = t.min_noninferior_without_floor, "no noise floor measured"
        if score < need - 1e-9:
            why.append(f"as good as the baseline in {r.noninferior:.0%} of conversations"
                       + (f" (lower bound {r.noninferior_ci[0]:.0%})" if t.use_bounds else "")
                       + f", need {need:.0%} ({basis})")
        if r.saving is None:
            why.append("cost unknown")
        elif r.saving < t.min_saving:
            why.append(f"saves {r.saving:.1%} (need {t.min_saving:.0%})")
        if t.max_elapsed_ratio is not None and base.elapsed_seconds and \
                r.elapsed_seconds > t.max_elapsed_ratio * base.elapsed_seconds:
            why.append(f"elapsed {r.elapsed_seconds / base.elapsed_seconds:.1f}x the baseline")
        if r.cache_state == "warm" and not t.allow_warm:
            why.append("warm-cache row")
        verdicts.append({"plan": r.plan, "cache_state": r.cache_state, "qualifies": not why, "reasons": why})
    ok = [(r, v) for r, v in zip([r for r in rows if r.plan not in ("baseline", "baseline (rerun)")], verdicts)
          if v["qualifies"]]
    out = {"verdicts": verdicts,
           "noise_floor": None if floor is None else {"noninferior": floor.noninferior, "wins": floor.wins,
                                                       "ties": floor.ties, "losses": floor.losses}}
    if floor is not None and floor.noninferior is not None and floor.noninferior < t.min_noninferior:
        # the baseline does not reliably match itself: the test cannot tell a small loss from noise
        out["inconclusive"] = True
        out["inconclusive_reason"] = (
            f"the baseline was judged as good as its own rerun in only {floor.noninferior:.0%} of conversations, "
            f"below the {t.min_noninferior:.0%} bar, so this run cannot separate a small quality loss from noise. "
            "Options: more conversations, references and graded scoring (--grade), a judge with less variance, "
            "or deciding on the gap to the noise floor alone (--min-noninferior 0)")
    if not ok:
        return {**out, "plan": "baseline", "cache_state": "none", "fallback": True,
                "reason": ("inconclusive: keep the baseline" if out.get("inconclusive") else
                           "no cheaper configuration was judged as good often enough; keep the baseline")}
    best = min(ok, key=lambda x: -x[0].saving)[0]
    reason = (f"largest saving ({best.saving:.1%}) among configurations judged at least as good as the baseline in "
              f"{best.noninferior:.0%} of conversations")
    if judge_note:
        reason += f"; {judge_note}"
    return {**out, "plan": best.plan, "cache_state": best.cache_state, "fallback": False, "saving": best.saving,
            "reason": reason}


def render_report(rep: dict) -> str:
    L = [f"convo-replay · {rep['workload']} · {rep['conversations']['held_out']} held-out conversations"]
    cal = rep["provenance"]["judge"].get("calibration")
    if cal:
        L.append(f"judge {rep['provenance']['judge']['name']}: agrees with humans on 'is B at least as good as A' "
                 f"{cal['agreement_noninferiority']:.0%} [{cal['agreement_noninferiority_ci'][0]:.0%}, "
                 f"{cal['agreement_noninferiority_ci'][1]:.0%}] (n={cal['n']}); judge spend this run "
                 f"${rep['provenance']['judge_cost_usd']:.2f}")
    else:
        L.append("judge NOT calibrated against human labels")
    cols = ["plan", "cache", "req.", "tokens in/cached/out", "cost", "saving", "as good as baseline [95%]",
            "win/tie/loss", "order-flips", "elapsed s"]
    rows = []
    for r in rep["rows"]:
        ni = "—" if r["noninferior"] is None else f"{r['noninferior']:.0%} [{r['noninferior_ci'][0]:.0%},{r['noninferior_ci'][1]:.0%}]"
        rows.append([r["plan"], r["cache_state"], str(r["requests"]),
                     f"{r['input_tokens']:,}/{r['cached_input_tokens']:,}/{r['output_tokens']:,}",
                     "unknown" if r["cost_usd"] is None else f"${r['cost_usd']:.4f}",
                     "—" if r["saving"] is None or r["plan"] == "baseline" else f"{r['saving']:+.1%}",
                     ni, "—" if r["plan"] == "baseline" else f"{r['wins']}/{r['ties']}/{r['losses']}",
                     "—" if r["plan"] == "baseline" else str(r["inconsistent"]), f"{r['elapsed_seconds']:.1f}"])
    w = [max(len(c), *(len(x[i]) for x in rows)) for i, c in enumerate(cols)]
    L += ["", "  ".join(c.ljust(w[i]) for i, c in enumerate(cols)), "  ".join("-" * x for x in w)]
    L += ["  ".join(v.ljust(w[i]) for i, v in enumerate(x)) for x in rows]
    rec = rep["recommendation"]
    L += ["", ("RECOMMEND: " if not rec["fallback"] else "KEEP BASELINE: ") + rec["plan"] + f" — {rec['reason']}"]
    for v in rec.get("verdicts", []):
        if v["reasons"]:
            L.append(f"  {v['plan']} [{v['cache_state']}]: " + "; ".join(v["reasons"]))
    if rec.get("inconclusive"):
        L.append("INCONCLUSIVE: " + rec["inconclusive_reason"])
    if rec.get("noise_floor"):
        nf = rec["noise_floor"]
        L.append(f"noise floor: the baseline judged against its own rerun was as good in {nf['noninferior']:.0%} "
                 f"(win/tie/loss {nf['wins']}/{nf['ties']}/{nf['losses']})")
    return "\n".join(L)


# ------------------------------------------------------------------- simulated chat model and judge (offline)
class MockChat:
    """Answers with the reference if every fact it needs is still in the prompt, else hedges. `facts`:
    {conversation id: [strings the answer depends on]}. `quality`: chance a capable answer is given at all."""

    def __init__(self, references: dict, facts: dict, model: str = "mock-large", quality: float = 1.0,
                 price: tuple = (3.0, 15.0), overhead: int = 400, latency: float = 1.0, seed: int = 0):
        self.refs, self.facts, self.model, self.quality = references, facts, model, quality
        self.price, self.overhead, self.latency, self.seed = price, overhead, latency, seed
        self._seen: set = set()

    def __call__(self, prompt: str) -> Completion:
        import re

        from .backends import estimate_tokens
        from .mockllm import _u

        m = re.search(r"\[conv:(\S+?)\]", prompt)
        cid = m.group(1) if m else ""
        need = self.facts.get(cid, [])
        good = all(f.casefold() in prompt.casefold() for f in need) and \
            _u(self.seed, self.model, cid, "q") < self.quality
        text = self.refs.get(cid, "") if good else "I am not certain; it depends on details I do not have."
        inp = estimate_tokens(prompt) + self.overhead
        cached = 0
        if isinstance(prompt, CachedPrompt):
            k = hashlib.sha256(prompt.prefix.encode()).hexdigest()
            if k in self._seen:
                cached = estimate_tokens(prompt.prefix)
            self._seen.add(k)
        out = estimate_tokens(text)
        pin, pout = self.price
        cost = ((inp - cached) * pin + cached * pin * 0.1 + out * pout) / 1e6
        return Completion(text, inp, cached, out, seconds=self.latency, estimated=True, cost_usd=cost, model=self.model)


class MockJudge:
    """Prefers the answer that matches a known good answer; ties when both or neither do."""

    def __init__(self, good: set):
        self.good, self.model = good, "mock-judge"

    def __call__(self, prompt: str) -> Completion:
        import re

        a = re.search(r"=== ANSWER A ===\n(.*?)\n=== ANSWER B ===", prompt, re.S)
        b = re.search(r"=== ANSWER B ===\n(.*?)\n(?:=== REFERENCE|Reply with ONLY)", prompt, re.S)
        ga = bool(a) and a.group(1).strip() in self.good
        gb = bool(b) and b.group(1).strip() in self.good
        w = "A" if ga and not gb else "B" if gb and not ga else "tie"
        return Completion(json.dumps({"winner": w, "reason": "mock"}), 500, 0, 10, cost_usd=0.0001, model=self.model)


def redecide(rep: dict, t: ConvoThresholds) -> dict:
    """Decide again from a saved report's rows with other thresholds. No model calls."""
    rows = [ConvoRow(**r) for r in rep["rows"]]
    old = rep.get("recommendation")
    rep = dict(rep)
    rep["recommendation"] = recommend_convo(rows, t, rep["provenance"]["judge"].get("calibration"))
    rep["provenance"] = {**rep["provenance"], "thresholds": asdict(t)}
    rep.setdefault("decision_history", []).append({"previous": old, "redecided_at":
                                                   time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    return rep

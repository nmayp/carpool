"""Levers: the ways a plan can change how work is run, as plugins of one planner.

A lever is a named function that adjusts one plan's run. Record levers adjust a `carpool.extract` call
(`carpool replay`), conversation levers adjust one replayed chat request (`carpool convo-replay`), session levers
change how Claude Code runs (`carpool plan`, see carpool/plan.py). Every lever also says which shapes of work it
applies to (carpool/calllog.py), whether it can change answers (`quality`: "cost-only" levers are decided from an
offline replay, "paired" ones passed Carpool's paired tests with hidden checks and are decided the same way,
"needs-certify" ones only after paired evidence) and, for session levers, how each setup delivers it.
The built-in ones are registered here and in carpool/plan.py; teams add their own with `@lever`:

    from carpool.levers import lever

    @lever("finetuned", kind="records", help="answer with our fine-tuned model")
    def finetuned(ctx, arg):
        ctx.backend = ctx.backends.extra["finetuned"]()     # from --extra-backend finetuned=openai:ft:...

    # then: carpool replay w.json --plans direct,grouped+finetuned --levers mypkg.levers

Plugins load from `--levers module[,module]`, from the CARPOOL_LEVERS environment variable, and from the
`carpool.levers` entry-point group of installed packages. `carpool levers` lists what is available.
"""
from __future__ import annotations

import importlib
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class Lever:
    name: str
    kind: str  # "records" | "conversation"
    fn: Callable
    help: str = ""
    warm_rows: bool = False  # the planner also reports a warm-cache row for plans using it
    builtin: bool = False
    shapes: tuple = ()  # calllog.SHAPES it applies to
    quality: str = "needs-certify"  # "cost-only" | "paired" | "needs-certify"
    replay: Optional[Callable] = None  # replay(CallLog, PlanContext) -> dict or None: the counterfactual cost
    states: tuple = ()  # session levers: how each claude_levers.SETUPS delivers it
    evidence: str = ""
    title: str = ""  # session levers: the name in the lever table


REGISTRY: dict[tuple[str, str], Lever] = {}
_LOADED: set[str] = set()


KINDS = ("records", "conversation", "session")
QUALITY = ("cost-only", "paired", "needs-certify")


def lever(name: str, kind: str = "records", help: str = "", warm_rows: bool = False,  # noqa: A002
          builtin: bool = False, *, shapes: tuple = (), quality: str = "needs-certify",
          replay: Optional[Callable] = None, states: tuple = (), evidence: str = "", title: str = "") -> Callable:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if quality not in QUALITY:
        raise ValueError(f"quality must be one of {QUALITY}")

    def wrap(fn: Callable) -> Callable:
        default = {"records": ("records",), "conversation": ("conversation",), "session": ()}[kind]
        REGISTRY[(kind, name)] = Lever(name, kind, fn, help, warm_rows, builtin, tuple(shapes) or default, quality,
                                       replay,
                                       tuple(states), evidence, title or name)
        return fn

    return wrap


def get(name: str, kind: str = "records") -> Optional[Lever]:
    load_plugins()
    return REGISTRY.get((kind, name))


def load_plugins(modules: Optional[str] = None) -> list[str]:
    """Import plugin modules (they register levers on import). Returns the modules loaded this call."""
    names = [m for m in ((modules or "") + "," + os.environ.get("CARPOOL_LEVERS", "")).split(",") if m.strip()]
    done = []
    for m in names:
        m = m.strip()
        if m not in _LOADED:
            importlib.import_module(m)
            _LOADED.add(m)
            done.append(m)
    if "entry-points" not in _LOADED:
        _LOADED.add("entry-points")
        try:
            from importlib.metadata import entry_points

            for ep in entry_points(group="carpool.levers"):
                ep.load()
                done.append(ep.name)
        except Exception:  # noqa: BLE001 - a broken third-party plugin must not break carpool
            pass
    return done


def builtins() -> None:
    """Register the conversation and session levers, which live in their own modules."""
    from . import convo, plan  # noqa: F401


def available(kind: Optional[str] = None) -> list[Lever]:
    builtins()
    load_plugins()
    return sorted((v for (k, _), v in REGISTRY.items() if kind is None or k == kind), key=lambda v: (v.kind, v.name))


# ------------------------------------------------------------------- record levers (carpool replay)
@dataclass
class RecordContext:
    """What a record lever can change. `kwargs` go to carpool.extract; `backend` / `retry_backend` are the
    backends it will use; `inst` holds backend instances (reused for warm-cache rows)."""

    plan: Any
    workload: Any
    backends: Any
    inst: dict
    backend: Callable
    kwargs: dict = field(default_factory=dict)
    compiled: Optional[Callable] = None
    compressor: Optional[Callable] = None
    threshold: Optional[int] = None
    tuning: list = field(default_factory=list)  # records outside the held-out set (labelled ones may serve as examples)


def _instance(ctx: RecordContext, key: str, factory) -> Callable:
    if key not in ctx.inst:
        ctx.inst[key] = factory()
    return ctx.inst[key]


@lever("dedup", help="extract records with identical text once", builtin=True,
       shapes=("records", "fan-out"), quality="cost-only")
def _dedup(ctx: RecordContext, arg: str) -> None:
    ctx.kwargs["dedup"] = True


@lever("cache", help="mark the shared prefix for provider prompt caching (cold and warm rows)", warm_rows=True,
       builtin=True, shapes=("records", "fan-out"), quality="cost-only")
def _cache(ctx: RecordContext, arg: str) -> None:
    ctx.kwargs["cache"] = True


@lever("batch", help="send through the batch backend (asynchronous batch API)", builtin=True,
       shapes=("records",), quality="cost-only")
def _batch(ctx: RecordContext, arg: str) -> None:
    if ctx.backends.batch is None:
        raise ValueError(f"plan {ctx.plan.name}: no batch backend configured")
    ctx.backend = _instance(ctx, "batch", ctx.backends.batch)


@lever("routed", help="cheap model first, failures escalate (routed:threshold learns a length cut-off; routed:agree escalates when two cheap passes disagree)",
       builtin=True, shapes=("records", "fan-out"), quality="needs-certify")
def _routed(ctx: RecordContext, arg: str) -> None:
    if ctx.backends.cheap is None:
        raise ValueError(f"plan {ctx.plan.name}: routing needs a cheap backend (--cheap-backend)")
    ctx.kwargs["retry_backend"] = ctx.backend
    ctx.backend = _instance(ctx, "cheap", ctx.backends.cheap)
    if (arg or "cascade") == "threshold" and ctx.threshold is not None:
        ctx.kwargs["strong_first"] = lambda r, t=ctx.threshold: len(r.text) >= t


@lever("compress", help="compress record text on the first attempt (extractive or LLMLingua)", builtin=True,
       shapes=("records",), quality="needs-certify")
def _compress(ctx: RecordContext, arg: str) -> None:
    if ctx.compressor is None:
        raise ValueError(f"plan {ctx.plan.name}: needs a compressor")
    ctx.kwargs["compress"] = ctx.compressor


@lever("compiled", help="compiled code answers first; its answers are validated", builtin=True,
       shapes=("records", "lookup"), quality="needs-certify")
def _compiled(ctx: RecordContext, arg: str) -> None:
    if ctx.compiled is None:
        raise ValueError(f"plan {ctx.plan.name}: needs --compiled")
    ctx.kwargs["compiled"] = ctx.compiled


@lever("backend", help="run on a named extra backend (backend:<name>, from --extra-backend name=spec)",
       builtin=True, shapes=("records",), quality="needs-certify")
def _backend(ctx: RecordContext, arg: str) -> None:
    extra = getattr(ctx.backends, "extra", {}) or {}
    if arg not in extra:
        raise ValueError(f"plan {ctx.plan.name}: no extra backend {arg!r} (have {sorted(extra)})")
    ctx.backend = _instance(ctx, f"extra:{arg}", extra[arg])


@lever("shots", help="put the k nearest labelled tuning-split examples in each request (shots:4); tuning-split only",
       builtin=True, shapes=("records",), quality="needs-certify")
def _shots(ctx: RecordContext, arg: str) -> None:
    from .shots import ShotIndex, with_shots

    k = int(arg or 4)
    idx = ShotIndex(ctx.tuning)
    if not idx.items:
        raise ValueError(f"plan {ctx.plan.name}: shots needs labelled tuning records (a held-out fraction below 1, "
                         "and expected answers)")
    prev = ctx.kwargs.get("compress")
    ctx.kwargs["compress"] = lambda text, inst, i=idx, k=k, p=prev: with_shots(i, p(text, inst) if p else text, k)

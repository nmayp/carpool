"""Graded quality for open-ended answers: a model judge, checked against human labels before it is trusted.

    from carpool.judge import Judge, calibrate
    j = Judge(backend)                                       # any carpool backend
    v = j.compare(context, answer_a, answer_b)               # "A" | "B" | "tie"
    cal = calibrate(j, labelled)                             # agreement with humans, with a 95% interval

* `compare` asks which of two answers serves the user better, in both orders (A/B, then B/A). A verdict
  stands only if both orders agree; otherwise it is a tie, so the judge's position bias cancels out instead
  of deciding the result. The run records how often the two orders disagreed.
* `noninferior(verdict)` is the question the planner asks of a cheaper configuration: is its answer (B)
  at least as good as the baseline's (A)? That is, B wins or it is a tie.
* `calibrate` runs the judge on pairs that humans already labelled and reports agreement (three-way and on
  the non-inferiority question), its Wilson 95% interval, Cohen's kappa and a confusion matrix.
  `carpool convo-replay` refuses to recommend a cheaper configuration with a judge whose non-inferiority
  agreement's lower bound is below the threshold, or that was never calibrated, unless told otherwise.
* `grade` scores one answer from 1 to 5 against a reference answer, for workloads that have references.

`carpool judge-calibrate` builds a labelled set from MT-Bench human judgments (LMSYS, CC BY 4.0), or reads
your own: JSONL of {"context", "answer_a", "answer_b", "human": "A"|"B"|"tie"}.
"""
from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Optional

from .ledger import Ledger

PAIRWISE = """You are judging two answers to the same request. Decide which answer serves the user better:
correctness first, then whether it does what was asked, then clarity. Length is not quality. If they are
about equally good, say tie.

=== CONVERSATION SO FAR ===
{context}
=== ANSWER A ===
{a}
=== ANSWER B ===
{b}
{reference}
Reply with ONLY a JSON object: {{"winner": "A" | "B" | "tie", "reason": "<one sentence>"}}"""

GRADE = """Grade the answer against the reference on a 1-5 scale (5: as good as the reference or better,
3: partly right or incomplete, 1: wrong or unhelpful).

=== CONVERSATION SO FAR ===
{context}
=== REFERENCE ANSWER ===
{reference}
=== ANSWER ===
{answer}
Reply with ONLY a JSON object: {{"score": <1-5>, "reason": "<one sentence>"}}"""


def _parse(text: str) -> dict:
    t = re.sub(r"```(?:json)?", "", text or "")
    a, b = t.find("{"), t.rfind("}")
    try:
        return json.loads(t[a: b + 1]) if a != -1 and b > a else {}
    except json.JSONDecodeError:
        return {}


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n // 2] + "\n[...]\n" + s[-n // 2:]


@dataclass
class Verdict:
    winner: str  # "A" | "B" | "tie"
    first: str  # verdict with A shown first
    second: str  # verdict with the order swapped, mapped back to A/B
    consistent: bool
    reasons: list = field(default_factory=list)


class Judge:
    def __init__(self, backend: Callable, both_orders: bool = True, max_chars: int = 12000, name: str = ""):
        self.backend, self.both_orders, self.max_chars = backend, both_orders, max_chars
        self.name = name or getattr(backend, "model", "") or type(backend).__name__
        self.ledger = Ledger()
        self._lock = threading.Lock()
        self.calibration: Optional[dict] = None

    def _ask(self, prompt: str) -> dict:
        c = self.backend(prompt)
        with self._lock:
            self.ledger.add(c)
        return _parse(c.text)

    def _one(self, context: str, a: str, b: str, reference: Optional[str]) -> tuple[str, str]:
        ref = f"=== REFERENCE ANSWER (for your judgement; not shown to the user) ===\n{_clip(reference, 3000)}\n" \
            if reference else ""
        d = self._ask(PAIRWISE.format(context=_clip(context, self.max_chars), a=_clip(a, self.max_chars // 2),
                                      b=_clip(b, self.max_chars // 2), reference=ref))
        w = str(d.get("winner", "")).strip().upper()
        w = {"A": "A", "B": "B", "TIE": "tie"}.get(w, "tie")
        return w, str(d.get("reason", ""))

    def compare(self, context: str, a: str, b: str, reference: Optional[str] = None) -> Verdict:
        first, r1 = self._one(context, a, b, reference)
        if not self.both_orders:
            return Verdict(first, first, first, True, [r1])
        swapped, r2 = self._one(context, b, a, reference)
        second = {"A": "B", "B": "A", "tie": "tie"}[swapped]
        consistent = first == second
        return Verdict(first if consistent else "tie", first, second, consistent, [r1, r2])

    def grade(self, context: str, answer: str, reference: str) -> Optional[int]:
        d = self._ask(GRADE.format(context=_clip(context, self.max_chars), reference=_clip(reference, 4000),
                                   answer=_clip(answer, self.max_chars // 2)))
        try:
            s = int(d.get("score"))
        except (TypeError, ValueError):
            return None
        return s if 1 <= s <= 5 else None


def noninferior(v: Verdict) -> bool:
    """B is at least as good as A."""
    return v.winner in ("B", "tie")


def _kappa(pairs: list[tuple[str, str]], labels=("A", "B", "tie")) -> Optional[float]:
    n = len(pairs)
    if not n:
        return None
    po = sum(1 for h, j in pairs if h == j) / n
    pe = sum((sum(1 for h, _ in pairs if h == l) / n) * (sum(1 for _, j in pairs if j == l) / n) for l in labels)
    return None if pe == 1 else round((po - pe) / (1 - pe), 4)


def calibrate(judge: Judge, labelled: list[dict], workers: int = 4) -> dict:
    """Agreement between the judge and human labels. `labelled`: dicts with context, answer_a, answer_b,
    human ("A" | "B" | "tie")."""
    from .replay import wilson

    def run(x):
        return judge.compare(x["context"], x["answer_a"], x["answer_b"], x.get("reference"))

    with ThreadPoolExecutor(max(1, workers)) as ex:
        verdicts = list(ex.map(run, labelled))
    pairs = [(x["human"], v.winner) for x, v in zip(labelled, verdicts)]
    n = len(pairs)
    agree3 = sum(1 for h, j in pairs if h == j)
    ni = [((h in ("B", "tie")), (j in ("B", "tie"))) for h, j in pairs]  # the question the planner asks
    agree_ni = sum(1 for h, j in ni if h == j)
    no_tie = [(h, j) for h, j in pairs if h != "tie" and j != "tie"]
    confusion = {h: {j: sum(1 for x, y in pairs if x == h and y == j) for j in ("A", "B", "tie")}
                 for h in ("A", "B", "tie")}
    rep = {
        "judge": judge.name, "n": n,
        "agreement_3way": round(agree3 / n, 4) if n else None,
        "agreement_3way_ci": [round(v, 4) for v in wilson(agree3, n)] if n else None,
        "agreement_noninferiority": round(agree_ni / n, 4) if n else None,
        "agreement_noninferiority_ci": [round(v, 4) for v in wilson(agree_ni, n)] if n else None,
        "agreement_without_ties": round(sum(1 for h, j in no_tie if h == j) / len(no_tie), 4) if no_tie else None,
        "pairs_without_ties": len(no_tie),
        "kappa": _kappa(pairs), "confusion_human_by_judge": confusion,
        "order_inconsistent_rate": round(sum(1 for v in verdicts if not v.consistent) / n, 4) if n else None,
        "judge_calls": judge.ledger.n_calls, "judge_cost_usd": round(judge.ledger.cost_usd, 6),
    }
    judge.calibration = rep
    return rep


# ------------------------------------------------------------------- MT-Bench human judgments
def mt_bench_pairs(n: int = 80, seed: int = 0, split: str = "human", turn: int = 1) -> list[dict]:
    """Labelled pairs from lmsys/mt_bench_human_judgments (CC BY 4.0, Zheng et al. 2023), via the Hugging Face
    datasets server. One judgment per (question, model pair), sampled with a fixed seed."""
    import random
    import time
    import urllib.request

    def page(offset: int) -> list:
        u = ("https://datasets-server.huggingface.co/rows?dataset=lmsys%2Fmt_bench_human_judgments&config=default"
             f"&split={split}&offset={offset}&length=100")
        for i in range(5):
            try:
                return json.load(urllib.request.urlopen(u, timeout=60))["rows"]
            except Exception:  # noqa: BLE001
                time.sleep(2 * (i + 1))
        raise RuntimeError("could not reach the Hugging Face datasets server")

    rows = []
    for off in range(0, 3400, 100):
        got = page(off)
        if not got:
            break
        rows += [r["row"] for r in got]
    seen, out = set(), []
    rng = random.Random(seed)
    rng.shuffle(rows)
    for r in rows:
        if int(r["turn"]) != turn:
            continue
        key = (r["question_id"], tuple(sorted((r["model_a"], r["model_b"]))))
        if key in seen:
            continue
        seen.add(key)
        ca, cb = r["conversation_a"], r["conversation_b"]
        # turn 1: [user, assistant]; the context is everything before the judged answer
        cut = 2 * turn - 1
        context = "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in ca[:cut])
        human = {"model_a": "A", "model_b": "B"}.get(r["winner"], "tie")
        out.append({"id": f"q{r['question_id']}-{r['model_a']}-{r['model_b']}-{r['judge']}", "context": context,
                    "answer_a": ca[cut]["content"], "answer_b": cb[cut]["content"], "human": human,
                    "models": [r["model_a"], r["model_b"]], "annotator": r["judge"]})
        if len(out) >= n:
            break
    return out

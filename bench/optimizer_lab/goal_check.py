"""Goal accounting: which mechanisms pass their pre-registered quality rules, and what the replay sets then save.

Inputs are the committed aggregates: the replay components per set (`combined-estimate.json`) and the paired local-model
reports (`local_paired_report` output). Each mechanism is credited only if its paired test shows no harm under the rule
written before the run:

  thinking drop (B)  no harm in every model tested: sign test p >= 0.05 and B's regressions at most C's + 5
  stubs (S)          sign test p >= 0.05 and S's regressions at most C's + 3
  effort (E)         same as S; credited as thinking share x measured thinking cut (accepted-in-both pairs)
  caps (R)           same as S; credited as replay component x measured realisation if realisation >= 0.25
                     (flagged weak below 0.5)

  stack (--stack-arm X with --stack FAMILY=REPORT ...)  credited only if X has 0 paired regressions against A and at
                     least 90% acceptance in every family: thinking cut = the smallest cut across families (replaces E's);
                     arms with V or K add those steps at their replay shares (--step-transfer), never their fixture savings
  escalation stack (the arm has X or Y; --phase failure-phase.json): the thinking credit is share_real x f2 x c, where f2 is
                     the set's rewrite-weighted thinking before a task's 2nd failure signal and c = 1 - (arm thinking per
                     step before escalation) / (A thinking per step), the smallest c across families; minus a step-inflation
                     penalty (1 - share_real) x max(0, s - 1), s = arm steps per episode / A's, the largest across
                     families; for X also minus the escalation rate x the set's break cost at the nearest measured
                     position (--escalation-cost). Diary 2026-12-09 08:20.

The byte-identical stack is credited without a quality test (it does not change what the model sees) but still needs a
live cache check. Totals are replay estimates whose quality gates come from local-model measurements on open models; they
are labelled as such and are not live measurements.

    python -m bench.optimizer_lab.goal_check --replay bench/optimizer_lab/results/combined-estimate.json \
        --drop R1.json [R2.json ...] --arms ARMS.json --cap CAP.json [CAP2.json] --out bench/optimizer_lab/results/goal-check.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

TARGET = 0.25


def harm(report, arm, margin):
    """(harmed, detail) for `arm` against A with C as the null, under the given regression margin."""
    tag = arm + ("_null" if arm == "C" else "")
    paired = report.get(f"paired_{tag}_vs_A")
    null = report.get("paired_C_null_vs_A")
    if paired is None:
        return None, "arm not in report"
    reg = len(paired["regressions"])
    null_reg = len(null["regressions"]) if null else None
    p = paired["sign_test_p_harm"]
    harmed = p < 0.05 or (null_reg is not None and reg > null_reg + margin)
    return harmed, {"regressions": reg, "improvements": len(paired["improvements"]), "sign_p": p, "null_regressions": null_reg,
                    "margin": margin, "pairs": paired.get("pairs")}


def thinking_cut(report, arm):
    """1 - arm thinking / A thinking over all episodes of each arm (both arms ran the same task-seed grid)."""
    a, x = report["A"], report[arm]
    if not a["thinking_tokens"] or not a["episodes"] or not x["episodes"]:
        return None
    return 1 - (x["thinking_tokens"] / x["episodes"]) / (a["thinking_tokens"] / a["episodes"])


def realisation(reports):
    vals = [r.get("R_saving_vs_A", {}).get("cap_realisation_accepted_in_both", {}).get("pct") for r in reports]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) / 100 if vals else None


def stack_gate(stacks, arm):
    """(pass, thinking cut, detail): arm X against A in each family report; the cut is the smallest across families."""
    detail, cuts = {}, []
    for family, report in stacks.items():
        paired = report.get(f"paired_{arm}_vs_A")
        if paired is None or arm not in report:
            detail[family] = "arm not in report"
            continue
        cut = thinking_cut(report, arm)
        cuts.append(cut if cut is not None else 0.0)
        detail[family] = {"regressions": len(paired["regressions"]), "acceptance": report[arm]["acceptance"],
                          "a_acceptance": report["A"]["acceptance"], "thinking_cut": cut, "pairs": paired.get("pairs")}
    ok = bool(stacks) and all(isinstance(d, dict) and d["regressions"] == 0 and d["acceptance"] >= 0.90 for d in detail.values())
    return ok, (min(cuts) if cuts and ok else None), detail


def escalation_terms(stacks, arm):
    """(c, s, rate, position) for an escalation stack arm: worst case across families (smallest c, largest s and rate)."""
    cs, ss, rates, positions = [], [], [], []
    for report in stacks.values():
        a, x = report["A"], report.get(arm)
        if not x or not a["steps"] or not a["thinking_tokens"]:
            continue
        a_per_step = a["thinking_tokens"] / a["steps"]
        pre_steps = x.get("steps_before_escalation") or 0
        cs.append(1 - (x.get("thinking_before_escalation", 0) / pre_steps) / a_per_step if pre_steps else 0.0)
        ss.append((x["steps"] / x["episodes"]) / (a["steps"] / a["episodes"]))
        rates.append(x.get("escalated", 0) / x["episodes"])
        if x.get("escalation_position_median") is not None:
            positions.append(x["escalation_position_median"])
    if not cs:
        return None
    return min(cs), max(ss), max(rates), (sorted(positions)[len(positions) // 2] if positions else 0.5)


def break_cost(cost_set, position):
    """The set's break cost (share of U if every multi-call task escalated once) at the nearest measured position."""
    keys = {float(k.rsplit("_", 1)[1]): k for k in cost_set if k.startswith("share_if_all_pct_at_")}
    return cost_set[keys[min(keys, key=lambda p: abs(p - position))]] / 100


def check(replay, drops, arms, caps, exclude=(), stacks=None, stack_arm=None, transfer=None, phase=None, escalation_cost=None):
    gates = {}
    drop_detail = [harm(r, "B", 5) for r in drops]
    gates["B"] = {"pass": bool(drops) and all(h is False for h, _ in drop_detail), "detail": [d for _, d in drop_detail]}
    for arm in ("S", "E"):
        h, d = harm(arms, arm, 3) if arms else (None, "no report")
        gates[arm] = {"pass": h is False, "detail": d}
    gates["E"]["thinking_cut"] = thinking_cut(arms, "E") if arms and "E" in arms else None
    cap_detail = [harm(r, "R", 3) for r in caps]
    real = realisation(caps)
    gates["R"] = {"pass": bool(caps) and all(h is False for h, _ in cap_detail) and real is not None and real >= 0.25,
                  "weak": real is not None and real < 0.5, "realisation": real, "detail": [d for _, d in cap_detail]}
    for arm in exclude:  # withheld by a decision recorded in the diary (e.g. a failure mode the rule's margin let through)
        gates[arm]["pass"], gates[arm]["excluded"] = False, True
    cut = gates["E"]["thinking_cut"] if gates["E"]["pass"] and gates["E"]["thinking_cut"] else 0.0
    steps = {}
    if stack_arm:
        ok, stack_cut, detail = stack_gate(stacks or {}, stack_arm)
        gates["stack"] = {"arm": stack_arm, "pass": ok, "thinking_cut": stack_cut, "detail": detail}
        if ok:  # the stack's measured cut replaces E's (the stack carries its own budget)
            cut = stack_cut
            gates["E"]["thinking_cut"], gates["E"]["pass"] = stack_cut, True
            gates["E"]["source"] = f"stack arm {stack_arm}"
            for s in (transfer or {}).get("sets", []):
                steps[s["set"]] = (s["v_upper_share_pct"] / 100 if "V" in stack_arm else 0.0) + \
                                  (s["k_named_reads_share_pct"] / 100 if "K" in stack_arm else 0.0)
    esc = None
    if stack_arm and gates["stack"]["pass"] and ("X" in stack_arm or "Y" in stack_arm):
        if not phase:
            raise SystemExit("an escalation stack needs --phase (failure-phase.json)")
        terms = escalation_terms(stacks, stack_arm)
        if terms:
            c_cut, s_ratio, rate, position = terms
            esc = {"c": c_cut, "steps_ratio": s_ratio, "escalation_rate": rate, "position": position,
                   "f2": {r["set"]: r["before_2_share_of_thinking_real_pct"] / 100 for r in phase["sets"]},
                   "break": {r["set"]: break_cost(r, position) for r in (escalation_cost or {}).get("sets", [])}}
            gates["stack"]["escalation"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in esc.items()
                                            if k not in ("f2", "break")}
    rows = []
    for s in replay["sets"]:
        c = s["components"]
        share = s.get("thinking_share_real", s["thinking_share_p0"])
        if esc is not None:  # the effective cut of an escalation stack: only thinking before the 2nd signal is cut
            cut = esc["f2"].get(s["set"], 0.0) * esc["c"]
        credit = {"byte_identical": c["byte_identical"],
                  # a thinking cut leaves less earlier thinking for a drop to remove, so the drop credit shrinks with it
                  "thinking_drops": (c["thinking_drops"] * (1 - cut) if gates["B"]["pass"] else 0.0),
                  "stubs_first_write": c["stubs_first_write"] if gates["S"]["pass"] else 0.0,
                  "caps_first_write": c["caps_first_write"] * gates["R"]["realisation"] if gates["R"]["pass"] else 0.0,
                  # thinking's share of U including its cache-miss rewrites (share_real; diary 2026-12-09, correction)
                  "thinking_cut": (share * gates["E"]["thinking_cut"]
                                   if gates["E"]["pass"] and gates["E"]["thinking_cut"] else 0.0)}
        if esc is not None:
            credit["thinking_cut"] = share * cut
            credit["step_inflation"] = -(1 - share) * max(0.0, esc["steps_ratio"] - 1)
            if "X" in stack_arm:
                if s["set"] not in esc["break"]:
                    raise SystemExit("an X stack needs --escalation-cost covering every set")
                credit["escalation_breaks"] = -esc["escalation_rate"] * esc["break"][s["set"]]
        if s["set"] in steps:
            credit["steps_v_k"] = steps[s["set"]]
        total = sum(credit.values())
        rows.append({"set": s["set"], "credited": {k: round(v, 4) for k, v in credit.items()}, "total": round(total, 4),
                     "meets_target": total >= TARGET})
    return {"label": "replay estimate per set; mechanisms credited only where their paired local-model test (open models) "
                     "passed its pre-registered rule; not a live measurement", "target": TARGET, "gates": gates, "sets": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--drop", type=Path, nargs="*", default=[])
    parser.add_argument("--arms", type=Path)
    parser.add_argument("--cap", type=Path, nargs="*", default=[])
    parser.add_argument("--exclude", nargs="*", default=[], choices=("B", "S", "E", "R"),
                        help="mechanisms withheld by a recorded decision even if their rule passed")
    parser.add_argument("--stack-arm", help="a stack arm credited from its family reports (e.g. TRHF)")
    parser.add_argument("--stack", nargs="*", default=[], help="FAMILY=REPORT.json (local_paired_report output)")
    parser.add_argument("--step-transfer", type=Path, help="step_transfer output (replay shares of V's and K's steps)")
    parser.add_argument("--phase", type=Path, help="failure_phase output (an escalation stack's f2 per set)")
    parser.add_argument("--escalation-cost", type=Path, help="escalation_cost output (an X stack's break cost per set)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    load = lambda p: json.loads(p.read_text())
    stacks = {f: load(Path(p)) for f, p in (x.split("=", 1) for x in args.stack)}
    result = check(load(args.replay), [load(p) for p in args.drop], load(args.arms) if args.arms else None,
                   [load(p) for p in args.cap], exclude=args.exclude, stacks=stacks, stack_arm=args.stack_arm,
                   transfer=load(args.step_transfer) if args.step_transfer else None,
                   phase=load(args.phase) if args.phase else None,
                   escalation_cost=load(args.escalation_cost) if args.escalation_cost else None)
    text = json.dumps(result, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()

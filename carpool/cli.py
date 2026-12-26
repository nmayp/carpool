"""carpool CLI.

  carpool prompt tasks.jsonl            # print ONE batched prompt (paste into any chat app)
  carpool parse  tasks.jsonl reply.txt  # validate the pasted reply, list what needs a retry
  carpool run    tasks.jsonl --backend anthropic | cmd:"claude -p"
  carpool bench  [tasks.jsonl]          # offline: 24 calls vs 1 carpool, mock model
  carpool stats  results/run.json       # summarise a saved benchmark (bench/real.py output)
  carpool code "fix A" "fix B" "fix C"  # tasks one after another in one Claude Code conversation, then the saving
  carpool savings                       # the saving of the last `carpool code` run (or a log path, or --latest)
  carpool compile calls.jsonl --task "..." --out compiled/solve.py   # logged model calls -> a plain function
  carpool extract workload.json --backend mock --out results.jsonl   # bulk structured extraction
  carpool audit usage.jsonl --prices prices.json --json audit.json    # read-only spend audit
  carpool replay workload.json --backend mock --plans direct,grouped,grouped+cache   # compare execution plans
  carpool policy set|disable|enable|list ...  /  carpool rollout run|report|feedback ...   # gradual rollout
  carpool mock-gateway workload.json --port 4010   # local OpenAI-compatible endpoint (simulated model)
"""
from __future__ import annotations

from .jsonl import lines as _jsonl_lines

import argparse
import os
import json
import sys
from pathlib import Path

from .backends import MockBackend, make_backend
from .batch import build_batch_prompt, parse_batch
from .compact import preflight
from .ledger import pct_change, regressions, score
from .router import run_carpool, run_individual
from .types import Task

FIXTURE = Path(__file__).parent / "data" / "ops24.jsonl"


def load_tasks(path: str | None) -> list[Task]:
    p = Path(path) if path else FIXTURE
    return [Task.from_dict(json.loads(l)) for l in _jsonl_lines(p.read_text())]


def _items(tasks, compact):
    out = []
    for t in tasks:
        s = preflight(t) if compact else None
        out.append((t, [s] if s else t.sources))
    return out


def cmd_prompt(a):
    print(build_batch_prompt(_items(load_tasks(a.tasks), not a.full)), end="")


def cmd_parse(a):
    tasks = load_tasks(a.tasks)
    ok, bad = parse_batch(Path(a.reply).read_text(), _items(tasks, not a.full))
    for tid, (ans, src) in ok.items():
        print(json.dumps({"id": tid, "answer": ans, "source": src}))
    for tid, why in bad.items():
        print(f"RETRY {tid}: {why}", file=sys.stderr)
    return 1 if bad else 0


def _table(rows):
    cols = list(rows[0])
    w = {c: max(len(c), *(len(str(r[c])) for r in rows)) for c in cols}
    line = "  ".join(c.ljust(w[c]) for c in cols)
    print(line + "\n" + "-" * len(line))
    for r in rows:
        print("  ".join(str(r[c]).ljust(w[c]) for c in cols))


def cmd_stats(a):
    d = json.loads(Path(a.results).read_text())
    runs = d["runs"]
    base = runs[0]

    def acc(r):
        return int(str(r["accepted"]).split("/")[0]) or 1

    rows = []
    for r in runs:
        row = {"route": r["route"], "calls": r["calls"], "accepted": r["accepted"],
               "total_tokens": f"{r['total_tokens']:,}", "usd": f"{r.get('usd', 0):.3f}"}
        if r is base:
            row["Δ usd/acc"] = row["Δ tokens/acc"] = "—"
            row["regressions"] = "—"
        else:
            bu = base.get("usd") or 0
            row["Δ usd/acc"] = f"{pct_change(bu / acc(base), r.get('usd', 0) / acc(r)):+.1f}%" if bu else "n/a"
            row["Δ tokens/acc"] = f"{pct_change(base['total_tokens'] / acc(base), r['total_tokens'] / acc(r)):+.1f}%"
            row["regressions"] = len(r.get("regressions") or [])
        rows.append(row)
    print(f"{d.get('tasks')} · {d.get('n')} tasks · backend {d.get('backend')}\n")
    _table(rows)
    if a.card:
        from .share_card import write_card

        try:
            write_card(d, a.card)
        except (KeyError, OSError, TypeError, ValueError) as exc:
            sys.exit(f"carpool stats: {exc}")
        print(f"\nWrote {a.card}")
    spent = sum(r.get("usd") or 0 for r in runs)
    if spent:
        print(f"\ntotal spend in this file: ${spent:.2f} (list price)")


def cmd_setup(a):
    from .setup import setup_agents

    try:
        session = getattr(a, "session", False) and os.name != "nt"
        done = setup_agents(a.agent, remove=a.remove, backup=not a.no_backup,
                            status_line=a.status_line or session, skill=not a.no_skill, session=session,
                            trim=getattr(a, "trim", False))
        if getattr(a, "plugin_dir", None):
            from . import code
            from .setup import plugin_dir

            plugin_dir(code.config_dir(), a.plugin_dir, remove=a.remove)
            print(f"claude: plugin {'no longer ' if a.remove else ''}loaded from {Path(a.plugin_dir).resolve()}, watched")
        return done
    except (OSError, ValueError) as exc:
        sys.exit(f"carpool setup: {exc}")


def cmd_savings(a):
    import time
    from . import automatic, code, insights, savings

    try:
        if sum((a.log is not None, a.latest, a.demo, a.month)) > 1:
            raise ValueError("choose one log or one of --latest, --demo and --month, not both")
        title = "Conversation report"
        if a.month:
            result = savings.month(code.project_dir(Path.cwd()), time.time() - 30 * 86400)
            title, text = "Last 30 days", savings.render_month(result)
        elif a.demo:
            result = savings.report(Path(savings.__file__).parent / "data" / "savings-demo.jsonl")
            result["demo"] = True
            title, text = "Synthetic example", savings.render(result)
        elif a.log is not None or a.latest:
            log = code.latest_transcript(Path.cwd()) if a.latest else a.log
            result = code.log_report(log)
            hooks = automatic.plugin_note(log)
            text = savings.render(result) + ("\n" + hooks if hooks else "")
        else:
            result = code.chat_estimates(code.last_run())
            text = code.render_chats(result)
        if a.html:
            insights.write_new(a.html, insights.page(title, text, result))
    except (OSError, ValueError) as e:
        sys.exit(f"carpool savings: {e}")
    print(json.dumps(result, indent=1) if a.json else text)
    if a.latest and not a.json:
        from . import share

        try:
            line = share.mention(share.root())
        except (OSError, ValueError):  # no git project here, or git is not installed
            line = ""
        if line:
            print(line)
    return 0


def cmd_local(a):
    from . import insights

    try:
        data = insights.diagnostics()
    except (OSError, ValueError) as e:
        sys.exit(f"carpool {a.cmd}: {e}")
    print(json.dumps(data, indent=1) if a.json else "\n".join(f"{k} · {v}" for k, v in data.items()))
    if a.cmd == "doctor" and not a.json:
        print("Run carpool savings --demo offline. Only live tasks require an authenticated Claude Code CLI.")
        print("A 5m request is verified only by the recorded cache write lifetimes.")


def cmd_experiment(a):
    from . import experiment, insights

    try:
        if a.action == "start":
            experiment.start(a.sessions)
        elif a.action in ("stop", "delete"):
            if a.action == "delete" and not a.yes:
                raise ValueError("deleting trial data is permanent. Use delete --yes to confirm")
            experiment.stop(delete=a.action == "delete")
        elif a.action == "results":
            data = (json.loads(a.from_file.read_text(encoding="utf-8")) if a.from_file else experiment.snapshot())
            report = experiment.results(data)
            text = experiment.render(report)
            if a.export:
                insights.write_new(a.export, json.dumps(data, indent=1))
            if a.html:
                insights.write_new(a.html, insights.page("Shared chat experiment", text, report))
            print(json.dumps(report, indent=1) if a.json else text)
            return
        print(experiment.status())
    except (OSError, ValueError) as exc:
        sys.exit(f"carpool experiment: {exc}")


def cmd_code(a):
    import tempfile

    try:
        with tempfile.TemporaryDirectory(prefix="carpool-") as directory:
            meter = Path(directory).resolve() / "counts"
            meter.touch(mode=0o600)
            return _code_session(a, meter)
    except FileNotFoundError as e:
        if e.filename == "claude":
            sys.exit("Carpool needs Claude Code installed and signed in on this computer.")
        sys.exit(f"carpool code: {e}")
    except (OSError, ValueError) as e:
        sys.exit(f"carpool code: {e}")


def _code_session(a, meter):
    import shlex

    from . import automatic, code

    claude = shlex.split(a.claude)
    if not claude:
        raise ValueError("missing Claude Code executable")
    tasks = list(a.tasks)
    if a.verify_usd is not None:
        if (tasks or a.file or a.claude_args or a.profile or a.check or a.cheap or a.first_model or a.no_trim
                or a.long_cache or a.trim or a.no_resends or a.keep_thinking or a.keepalive or a.no_savings
                or a.compact_output or a.raw_output):
            raise ValueError("--verify-usd runs the fixed paired pilot on its own")
        from . import code_pilot
        return code_pilot.run(claude, a.verify_usd)
    if not tasks and not a.file:
        batch_only = [f for f, on in (("--profile", a.profile), ("--check", a.check), ("--cheap", a.cheap),
                                      ("--first-model", a.first_model), ("--no-trim", a.no_trim)) if on]
        if batch_only:
            raise ValueError(f"{', '.join(batch_only)} only apply when tasks are given")
        custom = code.flag_value(a.claude_args, "--settings") is not None
        compact = a.compact_output or not (a.raw_output or custom)
        # The relay: idle resends with --keepalive; --no-resends keeps only the cold-cache thinking drop. A plan can
        # turn either on too. Without them Claude Code keeps its thinking anyway, so --keep-thinking alone is direct.
        relay = "keepalive" if a.keepalive else "no-resends" if a.no_resends else None
        return automatic.interactive(claude, a.claude_args, meter, trim=a.trim, show=not a.no_savings,
                                     compact=compact, use_short=not a.long_cache, relay=relay,
                                     drop_thinking=not a.keep_thinking)
    if a.no_resends:
        raise ValueError("--no-resends applies only to interactive chats")
    if a.trim or a.keep_thinking or a.keepalive:
        raise ValueError("--trim and --keep-thinking only apply to the interactive chat, as does --keepalive")
    if a.file:
        tasks += code.read_tasks_file(Path(a.file).read_text(encoding="utf-8"))
    if a.profile and (a.no_trim or a.cheap or a.first_model or a.long_cache):
        raise ValueError("choose a profile or individual tuning flags")
    if a.profile == "aggressive" and not a.check:
        raise ValueError("the aggressive profile requires --check")
    overrides = any(k in os.environ for k in automatic.CACHE_KEYS)
    auto = not (a.profile or a.raw_output or a.no_trim or a.cheap or a.first_model or a.long_cache)
    record = code.run(tasks, claude=claude, extra=a.claude_args, per_chat=a.max_per_chat,
                      check=a.check, cheap=a.cheap or a.profile == "aggressive", first_model=a.first_model,
                      long_cache=a.long_cache, trim=not a.no_trim and a.profile != "safe",
                      enroll=not a.profile and not overrides and not a.raw_output,
                      compact=a.compact_output, auto_meter=meter if auto or a.compact_output else None)
    print("\n" + code.summary(record))
    if not a.no_savings:
        note = automatic.usage_note(meter)
        if note:
            print(note)
        print("\n" + code.savings_report(record))
    if record.get("interrupted"):
        return 130
    return 1 if any(c["failed"] for c in record["chats"]) else 0


def cmd_code_bench(a):
    from . import bench_code
    out = Path(a.out)
    if a.report:
        if not out.exists():
            print(f"no results at {out}: run the bench with --out {out} first", file=sys.stderr)
            return 1
        print(bench_code.report(out))
        return 0
    repo = Path(a.repo)
    arms = [x for x in a.arms.split(",") if x]
    modes = [x for x in a.modes.split(",") if x]
    only = [x for x in a.tasks.split(",") if x]
    bad = [x for x in arms if x not in bench_code.ARMS] + [x for x in modes if x not in bench_code.MODES]
    try:
        rows = bench_code.load_plan(Path(a.plan)) if a.plan else None
    except (OSError, ValueError) as e:
        print(f"cannot read the plan: {e}", file=sys.stderr)
        return 2
    if bad:
        print(f"unknown arm or mode: {', '.join(bad)}", file=sys.stderr)
        return 2
    if a.published_code and (rows is None or any(not r.get("sha") for r in rows)):
        print("--published-code needs --plan with a results folder's frozen plan, which names each chat's commit",
              file=sys.stderr)
        return 2
    n = len(rows) if rows is not None else len(arms) * len(modes) * len(bench_code.pick(bench_code.tasks(repo), only))
    print(f"{n} chats, about ${n * bench_code.LIST_USD_PER_CHAT:.0f} at list price (Sonnet 5.6); interactive chats "
          f"wait {a.pause:g} minutes between steps, open ones {a.open_pause:g}. Results: {out}")
    if not a.yes and input("Start? [y/N] ").strip().lower() != "y":
        return 1
    try:
        bench_code.run(repo, out, arms=arms, modes=modes, only=only, pause_min=a.pause, jobs=a.jobs, claude=a.claude,
                       model=a.model, plan_rows=rows, open_min=a.open_pause, published_code=a.published_code)
    except ValueError as e:
        print(f"cannot run the plan: {e}", file=sys.stderr)
        return 2
    print(bench_code.report(out))


def cmd_usage(a):
    import runpy

    script = Path(__file__).with_name("usage_split.py")  # a program of its own: the guides print it whole
    argv, sys.argv = sys.argv, [script.name, str(a.days)]
    try:
        runpy.run_path(str(script))
    finally:
        sys.argv = argv
    return 0


def cmd_startup(a):
    import shlex
    import subprocess

    from . import startup_audit as sa

    try:
        if a.restore:
            done = sa.restore()
            if not done:
                print("Nothing to restore: carpool startup --apply has not changed any settings.")
            for change in done:
                print(f"Restored {change['settings']}: {len(change['deny'])} deny rules and "
                      f"{len(change['skills'])} skill overrides taken back.")
            return 0
        rep = sa.audit(shlex.split(a.claude), days=a.days)
        print(json.dumps(sa.as_json(rep), indent=1) if a.json else sa.render(rep))
        if a.apply:
            if not rep["off"]:
                print("Nothing switched off.")
                return 0
            path = sa.settings_path(Path.cwd() if a.project else None)
            done = sa.apply_checked(rep["off"], path, shlex.split(a.claude))
            if done["no_effect"]:
                print(f"{len(done['no_effect'])} settings removed nothing in this Claude Code version and were taken "
                      "back.")
            print(f"Switched off {len(done['kept'])} parts in {path}. Measured again: the start-up block went from "
                  f"about {rep['block_tokens']:,} to {done['block_tokens_after']:,} tokens. New Claude Code sessions "
                  "start without them; `carpool startup --restore` undoes it.")
            from . import plan

            for pol in plan.auto(force=True) if plan.holdout_arm.store_path().is_file() else []:
                print(f"Plan updated for {pol.workflow}: {pol.plan[len('session:'):]} (the guard restores these "
                      "parts if the plan is withdrawn)")
        return 0
    except subprocess.TimeoutExpired:
        sys.exit("carpool startup: Claude Code did not finish its local start-up request in time")
    except FileNotFoundError:
        sys.exit("carpool startup: needs Claude Code installed (the `claude` command)")
    except (OSError, ValueError) as exc:
        sys.exit(f"carpool startup: {exc}")


def cmd_share(a):
    import shlex
    import subprocess

    from . import code, share

    try:
        project = share.root()
        if a.undo:
            share.undo(project)
            print("Took back what carpool share added. Commit .claude/ so your team gets the change.")
            return 0
        used = [] if a.keep_tools else share.used_here(project)
        keep = code.TRIM_DENY if a.keep_tools else used
        after, record = share.propose(share._read(project / share.SETTINGS), keep=keep, note=not a.no_note)
        measured = None if a.no_measure else share.measure(after, shlex.split(a.claude))
        print(share.render(record, measured, used))
        if not a.apply:
            print("Nothing written. Add --apply to write it to .claude/settings.json and .claude/carpool/.")
            return 0
        share.apply(project, keep=keep, note=not a.no_note, measured=measured)
        print("Written. Tell your team and commit .claude/settings.json and .claude/carpool/ so they get it.")
        if share.ignored(project):
            print("Git ignores .claude/settings.json here, so it will not reach them until you change that rule.")
        return 0
    except subprocess.TimeoutExpired:
        sys.exit("carpool share: Claude Code did not finish its local request in time; --no-measure skips it")
    except FileNotFoundError:
        sys.exit("carpool share: measuring needs Claude Code (the `claude` command); --no-measure skips it")
    except (OSError, ValueError) as exc:
        sys.exit(f"carpool share: {exc}")


def cmd_plan(a):
    from . import code, plan

    try:
        if a.now:
            print(plan.now(levers=a.levers))
            return 0
        if a.start:
            est, plan_est = (tuple(float(x) for x in v.split(",")) if v else None for v in (a.estimate, a.plan_estimate))
            if any(e is not None and len(e) != 3 for e in (est, plan_est)):
                raise ValueError("--estimate and --plan-estimate take SAVING,LOW,HIGH, e.g. 0.18,0.16,0.36")
            written = plan.start(est, holdout=a.holdout, plan_estimate=plan_est)
            print(f"started {written[0].workflow}: {'+'.join(plan.START)} for {written[0].rollout_pct:.0f}% of sessions"
                  if written else "a plan is already applied: left as it is")
            return 0
        if a.status:
            if a.review:
                for ev in plan.review():
                    print(f"{ev['workflow']}: {ev['event']}")
            st = plan.status()
            print(json.dumps(st, indent=1) if a.json else plan.render_status(st))
            return 0
        prices = None
        if a.prices:
            from .pricing import PriceTable

            prices = PriceTable.load(a.prices)
        logs = a.logs or [code.config_dir() / "projects"]
        if a.detail:  # every cache-lifetime and clearing variant, conversation by conversation statistics
            from . import session_sim

            rep = session_sim.report(logs, subagents=not a.no_subagents)
            print(json.dumps(rep, indent=1) if a.json else session_sim.render(rep))
            return 0
        if a.days is not None and (a.days <= 0 or a.apply):
            raise ValueError("--days takes a number above zero, and only looks: use it without --apply")
        rep = plan.report(logs, project=a.project, subagents=not a.no_subagents, prices=prices, days=a.days)
        print(json.dumps(rep, indent=1) if a.json else plan.render(rep))
        if a.apply:
            written = plan.apply(rep, holdout=a.holdout, trial=a.trial)
            for pol in written:
                share = f"{pol.rollout_pct:.0f}% of sessions"
                names = pol.plan[len("session:"):].split("+")
                print(f"applied {pol.workflow}: {'+'.join(names)} for {share}"
                      + (f"; on trial: {pol.trial}" if pol.trial else ""))
                setup = "carpool install" if pol.workflow.endswith(":*") else "carpool code (chat)"
                for title, how in plan.needs_you(names, setup):
                    print(f"   {setup} does not turn on {title} by itself: {how if how != '-' else 'not available'}")
            if not written:
                print("Nothing applied: plain Claude Code is the plan everywhere.")
            else:
                print("`carpool plan --status` shows the realized arms; CARPOOL_KILL_SWITCH=1 or "
                      "`carpool policy disable <workflow> --store ~/.carpool/plan-policies.json` turns a plan off.")
        return 0
    except (OSError, ValueError) as exc:
        sys.exit(f"carpool plan: {exc}")


def cmd_keepalive(a):
    import shlex

    from . import keepalive

    if not 1 <= a.every < 60:
        sys.exit("carpool keepalive: --every must be at least 1 and under 60 minutes (the cache lasts 60)")
    if a.stop_after <= 0:
        sys.exit("carpool keepalive: --stop-after must be above 0 hours")
    return keepalive.run(shlex.split(a.claude), a.claude_args, upstream=a.upstream, keep_ttl=a.keep_ttl,
                         every_s=a.every * 60, stop_after_s=a.stop_after * 3600, drop_thinking=not a.keep_thinking)


def cmd_session(a):
    from . import session

    try:
        if a.action == "simulate":
            from . import code, session_sim

            logs = a.logs or [code.config_dir() / "projects"]
            rep = session_sim.report(logs, subagents=not a.no_subagents, trim=a.trim_tokens)
            print(json.dumps(rep, indent=1) if a.json else session_sim.render(rep))
            return 0
        if a.action == "check":
            import subprocess

            name = session.label(a.name)
            command = a.command[1:] if a.command[:1] == ["--"] else a.command
            if not command:
                raise ValueError("supply a check command after --")
            completed = subprocess.run(command, stdout=sys.stderr, check=False)
            passed = completed.returncode == 0
            print(json.dumps({name: passed}))
            return 0 if passed else 1
        if a.action == "measure":
            checks = {}
            for path in a.check_result:
                supplied = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(supplied, dict) or checks.keys() & supplied.keys():
                    raise ValueError("check result files must provide distinct check IDs in JSON objects")
                checks.update(supplied)
            for value in a.check:
                name, _, result = value.partition("=")
                if result not in ("pass", "fail") or name in checks:
                    raise ValueError("give each --check a distinct NAME=pass or NAME=fail")
                checks[name] = result == "pass"
            source = sys.stdin if a.log == Path("-") else a.log
            report = session.measure(source, a.client, a.task, checks, model=a.model,
                                     revision=a.revision, effort=a.effort, cache=a.cache)
        else:
            baseline = [json.loads(path.read_text(encoding="utf-8")) for path in a.baseline]
            candidate = [json.loads(path.read_text(encoding="utf-8")) for path in a.candidate]
            if a.share:
                print(session.share_comparison(baseline, candidate))
                return
            report = session.compare(baseline, candidate)
    except (OSError, UnicodeError):
        sys.exit("carpool session: could not read an input file or start the check command")
    except ValueError as exc:
        sys.exit(f"carpool session: {exc}")
    print(json.dumps(report, indent=2))


def cmd_session_status(a):
    from .session_status import run

    if a.baseline is not None and a.candidate is None:
        sys.exit("carpool session status: --baseline requires --candidate")
    if a.client is not None and a.log is None:
        sys.exit("carpool session status: --client requires --log")
    run(a)


def _compiled(a):
    if not getattr(a, "compiled", None):
        return None
    from .compile import CompiledTasks

    try:
        return CompiledTasks.from_file(a.compiled, a.compiled_fn)
    except (OSError, ValueError) as e:
        sys.exit(f"carpool: --compiled: {e}")


def cmd_run(a):
    tasks = load_tasks(a.tasks)
    compiled = _compiled(a)
    if a.adaptive:
        from .sizing import run_adaptive

        res, sizes = run_adaptive(tasks, make_backend(a.backend), start=min(8, a.max_batch),
                                  max_size=a.max_batch, compact=not a.full, compiled=compiled)
        print(f"group sizes used: {sizes}", file=sys.stderr)
    else:
        res = run_carpool(tasks, make_backend(a.backend), compact=not a.full, max_batch=a.max_batch,
                          compiled=compiled)
    for t in tasks:
        ans = res.answers[t.id]
        print(json.dumps({"id": t.id, "answer": ans.answer, "source": ans.source_id,
                          "route": ans.route, "fallback": ans.fallback_reason}))
    L = res.ledger
    est = " (estimated)" if L.estimated else ""
    n_code = sum(1 for x in res.answers.values() if x.route == "compiled")
    code = f" ({n_code} answered by compiled code)" if compiled is not None else ""
    print(f"\n{len(tasks)} tasks{code}, {L.n_calls} calls, {L.total_tokens:,} tokens{est}", file=sys.stderr)


def _load_pairs(log, answers, a):
    """Logged (input, output) pairs from a JSONL log, or from a tasks file plus the answers `carpool run` printed."""
    pairs = []
    if answers:
        from .compile import task_input

        given = {}
        for line in _jsonl_lines(Path(answers).read_text()):
            if line.strip():
                d = json.loads(line)
                if d.get("id") is not None and str(d.get("answer", "")).strip():
                    given[str(d["id"])] = d["answer"]
        pairs = [(task_input(t, 2), given[t.id]) for t in load_tasks(log) if t.id in given]
        print(f"{len(pairs)} of the tasks in {log} have a logged answer", file=sys.stderr)
    else:
        for n, line in enumerate(_jsonl_lines(Path(log).read_text()), 1):
            if line.strip():
                d = json.loads(line)
                if a.input_key not in d or a.output_key not in d:
                    sys.exit(f"{log}:{n}: each line needs \"{a.input_key}\" and \"{a.output_key}\" keys")
                pairs.append((d[a.input_key], d[a.output_key]))
    return pairs


def cmd_compile(a):
    from .compile import Gate, compile_log, render

    match = a.match or ("loose" if a.answers else "exact")
    pairs = _load_pairs(a.log, a.answers, a)
    held = None
    if a.held_out:
        held = _load_pairs(a.held_out, a.held_out_answers if a.answers else None, a)
    context = Path(a.context_file).read_text() if a.context_file else ""
    if a.answers and not context:
        from .compile import TASK_CONTEXT

        context = TASK_CONTEXT
    gate = Gate(a.min_precision, a.min_lower_bound, a.min_coverage)
    try:
        r = compile_log(pairs, make_backend(a.backend), a.task, fn=a.func, context=context,
                        val_frac=a.val, seed=a.seed, gate=gate, match=match, held_out=held)
    except ValueError as e:
        sys.exit(f"carpool compile: {e}")
    p = "n/a" if r.precision is None else f"{r.precision:.1%}"
    print(f"learned from {r.n_train} logged calls, checked on {r.n_held_out} it had not seen ({r.split}; {r.match} match)")
    print(f"answers {r.coverage:.0%} of calls; {r.agreed}/{r.answered} match the logged output "
          f"(precision {p}, 95% lower bound {r.lower_bound:.1%})")
    print(f"cost to compile: ${r.cost_usd:.3f} in {r.calls} calls" if r.cost_usd else f"{r.calls} model calls to compile")
    if a.call_cost and r.coverage > 0:
        print(f"break-even: about {r.cost_usd / (a.call_cost * r.coverage):,.0f} calls at ${a.call_cost}/call")
    print(("PROMOTED: " if r.promoted else "NOT PROMOTED: ") + r.reason)
    if r.promoted:
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render(r))
        print(f"wrote {out}. Read it before you deploy it: it runs as you. It returns None when unsure; "
              f"send those inputs to the model (carpool.compile.Cascade does this).")
    if a.json:
        Path(a.json).write_text(json.dumps(r.report(), indent=2))
    return 0 if r.promoted else 2


def cmd_bench(a):
    tasks = load_tasks(a.tasks)
    if a.backend == "mock":
        gold = {t.id: t.answers[0] for t in tasks}
        backend = MockBackend(gold, overhead=a.overhead)
    else:
        backend = make_backend(a.backend)
    base = run_individual(tasks, backend)
    pool = run_carpool(tasks, backend, compact=not a.full, max_batch=a.max_batch)
    r0 = score("one call per task", tasks, base.answers, base.ledger)
    r1 = score("carpool", tasks, pool.answers, pool.ledger)
    compiled = _compiled(a)
    both = run_carpool(tasks, backend, compact=not a.full, max_batch=a.max_batch, compiled=compiled) if compiled else None
    r2 = score("carpool + compiled", tasks, both.answers, both.ledger) if both else None
    _table([r0.row(), r1.row()] + ([r2.row()] if r2 else []))
    regs = regressions(tasks, base.answers, pool.answers)
    d_tot = pct_change(r0.per_accepted(base.ledger.total_tokens), r1.per_accepted(pool.ledger.total_tokens))
    d_unc = pct_change(r0.per_accepted(base.ledger.uncached_tokens), r1.per_accepted(pool.ledger.uncached_tokens))
    routes = {}
    for ans in pool.answers.values():
        routes[ans.route] = routes.get(ans.route, 0) + 1
    print(f"\ntokens per accepted answer: {d_tot:+.1f}%   uncached+output per accepted: {d_unc:+.1f}%")
    print(f"paired regressions: {len(regs)} {regs if regs else ''}")
    print(f"carpool routes: {routes}   fallbacks: {pool.fallbacks or 'none'}")
    if both:
        regs2 = regressions(tasks, base.answers, both.answers)
        d2 = pct_change(r0.per_accepted(base.ledger.total_tokens), r2.per_accepted(both.ledger.total_tokens))
        routes2 = {}
        for ans in both.answers.values():
            routes2[ans.route] = routes2.get(ans.route, 0) + 1
        print(f"with compiled code first: tokens per accepted answer {d2:+.1f}% against one call per task; "
              f"paired regressions: {len(regs2)} {regs2 if regs2 else ''}; routes: {routes2}")
    if base.ledger.estimated:
        print("note: token counts are estimated (chars/4 + per-call overhead). Run with a real backend for real numbers.")
    if a.json:
        out = {"baseline": r0.row(), "carpool": r1.row(), "regressions": regs}
        if both:
            out["carpool_compiled"] = r2.row()
            out["regressions_compiled"] = regressions(tasks, base.answers, both.answers)
        Path(a.json).write_text(json.dumps(out, indent=2))


def cmd_extract(a):
    from .extract import extract, score
    from .workload import load_workload, make_extract_backend

    try:
        w = load_workload(a.workload, a.records)
        if a.plan:
            from .levers import load_plugins
            from .replay import parse_plan, run_plan

            _check_plan_spend(a)
            load_plugins(a.levers)
            plan = parse_plan(a.plan, a.max_batch)
            compiled, compressor = _record_assets(a, plan)
            tuning = load_workload(a.workload) if a.records and any(name == "shots" for name, _ in plan.levers) else w
            res, _ = run_plan(plan, tuning, w.records, _rollout_backends(a, w), compiled=compiled, compressor=compressor,
                              threshold=a.threshold, workers=a.workers)
        else:
            backend = make_extract_backend(a.backend, w)
            res = extract(w.records, w.instructions, w.schema, backend, checks=w.checks, group_key=w.group_key,
                          max_batch=a.max_batch, retries=a.retries, workers=a.workers, dedup=a.dedup, cache=a.cache)
    except (ImportError, OSError, ValueError, KeyError) as e:
        sys.exit(f"carpool extract: {e}")
    lines = [json.dumps({"id": r.id, "status": r.status, "data": r.data, "route": r.route, "attempts": r.attempts,
                         "errors": r.errors}, ensure_ascii=False) for r in res]
    if a.out:
        Path(a.out).write_text("\n".join(lines) + "\n")
    else:
        print("\n".join(lines))
    s = res.summary()
    est = " (estimated)" if s["tokens_estimated"] else ""
    print(f"\n{s['records']} records: {s['ok']} ok, {s['unresolved']} unresolved; {s['requests']} requests "
          f"({s['retry_requests']} retries), {s['input_tokens'] + s['output_tokens']:,} tokens{est}, "
          f"${s['cost_usd']:.4f}", file=sys.stderr)
    if w.expected:
        sc = score(res, w.expected)
        print(f"against expected answers: {sc['correct']}/{sc['n']} correct, {sc['schema_valid']} schema-valid "
              "(schema-valid is not correct)", file=sys.stderr)
    for r in res.unresolved:
        print(f"UNRESOLVED {r.id}: {r.errors[-1] if r.errors else 'no answer'}", file=sys.stderr)
    return 1 if res.unresolved else 0


def cmd_audit(a):
    from .audit import audit, export_workload, load_calls, public, render_text
    from .pricing import PriceTable

    try:
        calls, warnings = load_calls(a.logs)
        prices = PriceTable.load(a.prices) if a.prices else None
    except (OSError, ValueError, TypeError) as e:
        sys.exit(f"carpool audit: {e}")
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if not calls:
        sys.exit("carpool audit: no calls found in the input")
    rep = audit(calls, prices, group_size=a.group_size)
    print(render_text(rep, top=a.top, snippets=a.show_snippets))
    if a.json:
        Path(a.json).write_text(json.dumps(public(rep, a.show_snippets), indent=2) + "\n")
        print(f"\nwrote {a.json}", file=sys.stderr)
    if a.export_workload:
        if not a.out_dir:
            sys.exit("carpool audit: --export-workload needs --out-dir")
        try:
            spec = export_workload(calls, a.export_workload, a.out_dir)
        except ValueError as e:
            sys.exit(f"carpool audit: {e}")
        print(f"\nwrote {a.out_dir}/workload.json and records.jsonl ({spec['provenance']['records']} records). "
              "These files contain prompt text from your logs. Expected answers are logged outputs: a replay "
              "against them measures agreement with production, not accuracy.", file=sys.stderr)


DEFAULT_PLANS = "direct,direct-unchecked,plain,grouped,grouped+cache,grouped+routed"


def _model_of(spec):
    return spec.split(":", 1)[1].split(",")[0] if spec and ":" in spec else spec


def cmd_replay(a):
    from .pricing import PriceTable
    from .replay import Backends, Thresholds, estimate, load_compiled_fn, mock_backends, parse_plan, render, replay
    from .workload import load_workload

    try:
        from .levers import load_plugins

        load_plugins(a.levers)
        w = load_workload(a.workload, a.records)
        plans = [parse_plan(x, a.k) for x in a.plans.split(",") if x.strip()]
        prices = PriceTable.load(a.prices) if a.prices else None
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"carpool replay: {e}")
    mock = a.backend == "mock" or a.backend.startswith("mock:")
    if a.estimate or not mock:
        if prices is None:
            if not mock and not a.yes:
                sys.exit("carpool replay: real backends spend money. Give --prices to see an estimate first, "
                         "then re-run with --yes.")
        else:
            try:
                est = estimate(w, plans, prices, _model_of(a.backend), _model_of(a.cheap_backend),
                               holdout=a.holdout, seed=a.seed, overhead=a.overhead)
            except ValueError as e:
                sys.exit(f"carpool replay: {e}")
            print(f"estimated cost of this replay: ${est['total_usd']:.2f} for {est['held_out']} held-out records "
                  f"(chars/4 tokens, {est['assumptions']['retry_rate']:.0%} retries assumed; prices: {prices.source})")
            for x in est["plans"]:
                print(f"  {x['plan']:28s} {x['requests']:5d} requests x{x['runs']}  ~${x['usd']:.4f}")
            if a.estimate:
                return 0
            if not a.yes:
                print("re-run with --yes to spend it")
                return 2
    if not mock and prices is None:
        print("warning: no --prices. Rows whose backend reports no cost will show cost unknown and cannot be "
              "recommended.", file=sys.stderr)
    if mock:
        backends = mock_backends(w, sleep=a.sleep)
    else:
        from .backends import make_backend
        from .workload import make_extract_backend

        backends = Backends(primary=lambda: make_extract_backend(a.backend, w),
                            cheap=(lambda: make_backend(a.cheap_backend)) if a.cheap_backend else None,
                            batch=(lambda: make_backend(a.batch_backend)) if a.batch_backend else None,
                            describe={"kind": "live", "primary": a.backend, "cheap": a.cheap_backend,
                                      "batch": a.batch_backend})
    for spec in a.extra_backend or []:
        name, _, bspec = spec.partition("=")
        if not bspec:
            sys.exit(f"carpool replay: --extra-backend wants name=spec, got {spec!r}")
        from .workload import make_extract_backend as _mk

        backends.extra[name] = (lambda s_=bspec: _mk(s_, w))
        backends.describe.setdefault("extra", {})[name] = bspec
    compiled = load_compiled_fn(a.compiled, a.compiled_fn) if a.compiled else None
    compressor = None
    if any(p.compress for p in plans):
        from .compress import extractive, llmlingua

        if a.compressor == "llmlingua":
            compressor = llmlingua(a.compress_ratio, model_name=a.llmlingua_model, use_llmlingua2=True,
                                   device_map=a.llmlingua_device)
        else:
            compressor = extractive(a.compress_ratio)
    t = Thresholds(min_quality=a.min_quality, max_quality_drop=a.max_quality_drop,
                   max_regressions=a.max_regressions, max_unresolved_rate=a.max_unresolved,
                   max_elapsed_s=a.max_elapsed, max_elapsed_ratio=a.max_elapsed_ratio, min_records=a.min_records,
                   min_saving=a.min_saving, allow_warm=a.allow_warm, use_bounds=a.use_bounds,
                   max_regression_rate=a.max_regression_rate, noninferiority_margin=a.noninferiority_margin,
                   noninferiority_alpha=a.noninferiority_alpha)
    if t.noninferiority_margin is not None and not (0 < t.noninferiority_margin < 1 and 0 < t.noninferiority_alpha < 0.5):
        sys.exit("carpool replay: --noninferiority-margin must be between 0 and 1 (0.02 = 2 points) and --noninferiority-alpha between 0 and 0.5")
    try:
        rep = replay(w, plans, backends, holdout=a.holdout, seed=a.seed, prices=prices, thresholds=t,
                     compiled=compiled, compressor=compressor, local_usd_per_hour=a.local_usd_per_hour,
                     workers=a.workers)
    except ValueError as e:
        sys.exit(f"carpool replay: {e}")
    print(render(rep))
    if mock:
        print("\nSimulated backends: these numbers test the harness, not carpool's savings.")
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(rep, indent=2) + "\n")
        print(f"wrote {a.json}", file=sys.stderr)
    return 0


def _rollout_backends(a, w):
    from .replay import Backends
    from .workload import make_extract_backend

    if a.backend == "mock":
        from .replay import mock_backends

        backends = mock_backends(w)
    else:
        backends = Backends(primary=lambda: make_extract_backend(a.backend, w), describe={"primary": a.backend})
    if a.cheap_backend:
        backends.cheap = lambda: make_extract_backend(a.cheap_backend, w)
    if a.batch_backend:
        backends.batch = lambda: make_extract_backend(a.batch_backend, w)
    for spec in a.extra_backend or []:
        name, _, backend = spec.partition("=")
        if not name or not backend:
            raise ValueError("--extra-backend expects name=spec")
        backends.extra[name] = lambda b=backend: make_extract_backend(b, w)
    return backends


def _check_plan_spend(a):
    specs = [a.backend, a.cheap_backend, a.batch_backend, *(s.partition("=")[2] for s in a.extra_backend or [])]
    if not a.yes and any(s and s != "mock" and not s.startswith("mock:") for s in specs):
        raise ValueError("real backends spend money; re-run with --yes")


def _record_assets(a, plan):
    from .compress import extractive, llmlingua
    from .replay import load_compiled_fn

    if plan and plan.routed == "threshold" and (a.threshold is None or a.threshold <= 0):
        raise ValueError("routed:threshold needs the measured length threshold")
    if plan and plan.k == "auto":
        raise ValueError("deploy grouped:k=<size> using the group size measured by replay")
    if plan and plan.compiled and not a.compiled:
        raise ValueError("+compiled requires --compiled")
    compiled = load_compiled_fn(a.compiled, a.compiled_fn) if plan and plan.compiled and a.compiled else None
    compressor = None
    if plan and plan.compress:
        compressor = (extractive if a.compressor == "extractive" else llmlingua)(a.compress_ratio)
    return compiled, compressor


def _record_plan_options(parser):
    parser.add_argument("--cheap-backend")
    parser.add_argument("--batch-backend")
    parser.add_argument("--extra-backend", action="append", metavar="NAME=SPEC")
    parser.add_argument("--levers", help="plugin modules for record plans")
    parser.add_argument("--compiled", help="trusted compiled function for +compiled plans")
    parser.add_argument("--compiled-fn", default="solve")
    parser.add_argument("--compressor", choices=("extractive", "llmlingua"), default="extractive")
    parser.add_argument("--compress-ratio", type=float, default=0.5)
    parser.add_argument("--threshold", type=int, help="replay's length threshold for routed:threshold")
    parser.add_argument("--yes", action="store_true", help="confirm spending on a real backend")


def cmd_policy(a):
    from .rollout import Policy, PolicyStore

    store = PolicyStore(a.store)
    try:
        if a.action == "set":
            p = store.set(Policy(a.workflow, a.plan, a.rollout, True, a.max_unresolved, a.max_check_pass_drop,
                                 a.min_records_for_guard, a.source or ""))
            print(f"{p.workflow}: {p.plan} for {p.rollout_pct:g}% of records (guard after "
                  f"{p.min_records_for_guard} records)")
        elif a.action == "disable":
            store.disable(a.workflow, a.reason or "disabled by hand")
            print(f"{a.workflow}: disabled; every record goes to direct calls")
        elif a.action == "enable":
            store.enable(a.workflow)
            print(f"{a.workflow}: enabled")
        else:
            for p in store.all().values():
                state = "on " if p.enabled else "OFF"
                print(f"{state} {p.workflow:24s} {p.plan:24s} {p.rollout_pct:5.1f}%  {p.disabled_reason}")
    except (KeyError, ValueError) as e:
        sys.exit(f"carpool policy: {e}")


def cmd_rollout(a):
    from .rollout import KILL_SWITCH, PolicyStore, record_feedback, render_report, report, run_workflow
    from .workload import load_workload

    if a.action == "report":
        rep = report(a.target)
        print(render_report(rep))
        if a.json:
            Path(a.json).write_text(json.dumps(rep, indent=2) + "\n")
        return 0
    if a.action == "feedback":
        rows = [json.loads(l) for l in _jsonl_lines(Path(a.target).read_text())]
        for r in rows:
            record_feedback(a.log, r["workflow"], str(r["id"]), bool(r["correct"]), r.get("note", ""))
        print(f"recorded {len(rows)} feedback lines in {a.log}")
        return 0
    if not a.workflow:
        sys.exit("carpool rollout run: --workflow is required")
    w = load_workload(a.target, a.records)
    from .levers import load_plugins
    from .pricing import PriceTable

    try:
        _check_plan_spend(a)
        load_plugins(a.levers)
        store = PolicyStore(a.store)
        policy = store.get(a.workflow)
        active = policy is not None and policy.enabled and policy.rollout_pct > 0 and os.environ.get(KILL_SWITCH, "") in ("", "0")
        plan = policy.plan_obj() if active else None
        compiled, compressor = _record_assets(a, plan)
        tuning = load_workload(a.target) if a.records and plan and any(name == "shots" for name, _ in plan.levers) else w
        res = run_workflow(a.workflow, tuning, _rollout_backends(a, w), store, a.log, records=w.records, workers=a.workers,
                           prices=PriceTable.load(a.prices) if a.prices else None, compressor=compressor,
                           compiled=compiled, threshold=a.threshold)
    except (ImportError, OSError, ValueError, KeyError) as e:
        sys.exit(f"carpool rollout: {e}")
    for arm, s in res.arms.items():
        print(f"{arm:28s} {s['records']:5d} records  ok {s['ok']}  unresolved {s['unresolved']}  "
              f"requests {s['requests']}  ${s['cost_usd']:.4f}")
    for e in res.events:
        print(f"EVENT: {e['event']}: {e['reason']}")
    if a.out:
        Path(a.out).write_text("\n".join(json.dumps({"id": r.id, "status": r.status, "data": r.data})
                                          for r in res.results.values()) + "\n")
    return 0


def cmd_mock_gateway(a):
    import time as _time

    from .mock_gateway import gateway_for_workload
    from .workload import load_workload

    gw = gateway_for_workload(load_workload(a.workload), port=a.port, log_path=a.log, host=a.host).start()
    print(f"mock gateway on {gw.url} (models: mock-large, mock-small; simulated, no provider calls). Ctrl-C stops it.")
    try:
        while True:
            _time.sleep(3600)
    except KeyboardInterrupt:
        gw.stop()


def cmd_serve(a):
    from .proxy_policy import ProxyPolicies
    from .serve import AnthropicUpstream, BackendUpstream, Carpooler, HTTPUpstream, make_server

    if bool(a.upstream) == bool(a.backend):
        sys.exit("carpool serve: give exactly one of --upstream URL or --backend SPEC")
    if a.api == "anthropic" and (not a.upstream or a.max_batch > 1):
        sys.exit("carpool serve: --api anthropic requires --upstream and uses one request per call")
    if a.cache_system and a.api != "anthropic":
        sys.exit("carpool serve: --cache-system requires --api anthropic")
    if a.policies and (a.max_batch > 1 or a.cache_system):
        sys.exit("carpool serve: --policies defines its own grouping and caching")
    try:
        policies = ProxyPolicies(a.policies) if a.policies else None
    except (ImportError, OSError, TypeError, ValueError, KeyError) as e:
        sys.exit(f"carpool serve: {e}")
    if a.upstream:
        key = os.environ.get(a.upstream_key_env) if a.upstream_key_env else None
        if a.api == "anthropic":
            up = AnthropicUpstream(a.upstream, key, cache_system=a.cache_system)
        else:
            up = HTTPUpstream(a.upstream, key)
    else:
        up = BackendUpstream(make_backend(a.backend), spec=a.backend)
    cp = Carpooler(up, max_batch=a.max_batch, max_wait_ms=a.max_wait_ms, log_path=a.log, policies=policies)
    srv = make_server(cp, a.host, a.port)
    print(f"carpool serve on http://{a.host}:{srv.server_address[1]}/v1 -> {a.upstream or a.backend} "
          f"(max batch {a.max_batch}, max wait {a.max_wait_ms:g} ms). Ctrl-C stops it.", file=sys.stderr)
    if policies is not None:
        for workflow, status in policies.status.items():
            print(f"{workflow}: {', '.join(status)}", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        cp.close()


def cmd_import(a):
    from .importers import convert, detect

    out_lines = []
    for path in a.files:
        text = Path(path).read_text()
        docs = []
        try:
            docs = [json.loads(text)]
        except json.JSONDecodeError:
            docs = [json.loads(l) for l in _jsonl_lines(text)]
        n = 0
        for d in docs:
            conv = convert(d)
            if conv is None and isinstance(d, dict):
                continue
            n += len(conv or [])
            out_lines += conv or []
        print(f"{path}: {n} calls ({detect(docs[0]) if docs else 'empty'})", file=sys.stderr)
    if not a.keep_text:
        for l in out_lines:
            l.pop("prompt", None)
            l.pop("response", None)
    Path(a.out).write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in out_lines))
    print(f"wrote {len(out_lines)} carpool usage lines to {a.out}"
          + ("" if a.keep_text else " (prompts dropped; --keep-text keeps them for prefix analysis)"), file=sys.stderr)


def cmd_suggest_checks(a):
    from .suggest import apply, suggest
    from .workload import load_workload, make_extract_backend

    if not a.backend.startswith("mock") and not a.yes:
        sys.exit("carpool suggest-checks: makes one real model call (a few cents); re-run with --yes")
    w = load_workload(a.workload)
    rep = suggest(w, make_extract_backend(a.backend, w), a.sample, a.seed)
    if "error" in rep:
        sys.exit(f"carpool suggest-checks: {rep['error']}")
    for e in rep["evaluations"]:
        if not e.get("valid"):
            print(f"  invalid  {json.dumps(e['check'])}: {e['error']}")
            continue
        mark = "KEEP" if e["keep"] else "drop"
        print(f"  {mark}  {json.dumps(e['check'])}: rejects {e['false_rejections']}/{e['records']} correct answers, "
              f"catches {e['caught']}/{e['corrupted_answers']} corrupted ones")
    print(f"{len(rep['kept'])} of {rep['proposed']} proposed checks kept (tested on {rep['tested_on']} known answers)")
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=2) + "\n")
    if a.write:
        print(f"wrote {apply(a.workload, rep['kept'], a.write if a.write != '-' else None)}")


def cmd_submit(a):
    from .board import submission_from_file, validate, write

    try:
        sub = submission_from_file(a.replay, task=a.task, kind=a.kind, data=a.data, by=a.by, notes=a.notes or "")
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"carpool submit: {e}")
    errs = validate(sub)
    if errs:
        sys.exit("carpool submit: " + "; ".join(errs))
    path = write(sub, a.out)
    print(f"wrote {path}. Read it before you share it: it has no prompts or record IDs, but it does name your "
          "models, settings and task.")


def cmd_board(a):
    from .board import board

    md, errs = board(a.dir)
    for e in errs:
        print(f"invalid: {e}", file=sys.stderr)
    if a.check:
        return 1 if errs else 0
    Path(a.out).write_text(md)
    print(f"wrote {a.out}")
    return 1 if errs else 0


def cmd_levers(a):
    if a.claude:
        from .claude_levers import document, render

        print(document() if a.markdown else render(), end="" if a.markdown else "\n")
        return 0
    from .levers import available, load_plugins

    load_plugins(a.levers)
    for lv in available():
        shapes = "/".join(lv.shapes) or "-"
        print(f"{lv.kind:12s} {lv.name:16s} {'built-in' if lv.builtin else 'plugin  '}  {lv.quality:13s} "
              f"{shapes:28s} {lv.help}")
    print("proxy        tool-context   built-in  keep query-relevant excerpts from native Python file reads")


def cmd_judge_calibrate(a):
    from .backends import make_backend
    from .judge import Judge, calibrate, mt_bench_pairs

    if a.labelled:
        labelled = [json.loads(l) for l in _jsonl_lines(Path(a.labelled).read_text())]
        source = a.labelled
    else:
        labelled = mt_bench_pairs(a.n, a.seed)
        source = f"lmsys/mt_bench_human_judgments (CC BY 4.0), human split, turn 1, {len(labelled)} pairs, seed {a.seed}"
    if not a.yes:
        print(f"judging {len(labelled)} labelled pairs in both orders makes {2 * len(labelled)} model calls; "
              "re-run with --yes")
        return 2
    j = Judge(make_backend(a.judge_backend), name=a.judge_backend)
    rep = calibrate(j, labelled, workers=a.workers)
    rep["source"] = source
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=2) + "\n")
    print(f"judge {a.judge_backend}: three-way agreement with humans {rep['agreement_3way']:.0%} "
          f"[{rep['agreement_3way_ci'][0]:.0%}, {rep['agreement_3way_ci'][1]:.0%}]; on 'is B at least as good as A' "
          f"{rep['agreement_noninferiority']:.0%} [{rep['agreement_noninferiority_ci'][0]:.0%}, "
          f"{rep['agreement_noninferiority_ci'][1]:.0%}]; without ties {rep['agreement_without_ties']}; "
          f"kappa {rep['kappa']}; order flips {rep['order_inconsistent_rate']:.0%}; ${rep['judge_cost_usd']:.2f}")
    print(f"wrote {a.out}")


def cmd_convo_replay(a):
    from .backends import make_backend
    from .convo import ConvoThresholds, backends_from_specs, convo_replay, load_convos, render_report
    from .judge import Judge
    from .levers import load_plugins
    from .pricing import PriceTable

    load_plugins(a.levers)
    w = load_convos(a.workload)
    plans = [p.strip() for p in a.plans.split(",") if p.strip()]
    extra = dict(x.split("=", 1) for x in (a.extra_backend or []))
    if not a.yes:
        n = round(len(w.conversations) * min(1.0, a.holdout))
        runs = 1 + (0 if a.no_noise_floor else 1) + sum(2 if "cache" in p else 1 for p in plans if p != "baseline")
        print(f"about {n * runs} model calls for answers and {n * 2 * (runs - 1)} judge calls "
              f"({n} held-out conversations, {runs} runs). Re-run with --yes.")
        return 2
    backends = backends_from_specs(a.backend, a.cheap_backend, extra)
    j = Judge(make_backend(a.judge_backend), name=a.judge_backend)
    if a.calibration:
        j.calibration = json.loads(Path(a.calibration).read_text())
    t = ConvoThresholds(min_noninferior=a.min_noninferior, max_gap_to_noise_floor=a.max_gap_to_noise_floor,
                        use_bounds=a.use_bounds, min_saving=a.min_saving,
                        max_elapsed_ratio=a.max_elapsed_ratio, min_conversations=a.min_conversations,
                        min_judge_agreement=a.min_judge_agreement, allow_uncalibrated_judge=a.allow_uncalibrated_judge)
    rep = convo_replay(w, plans, backends, j, holdout=a.holdout, seed=a.seed,
                       prices=PriceTable.load(a.prices) if a.prices else None, thresholds=t, workers=a.workers,
                       noise_floor=not a.no_noise_floor, grade=a.grade)
    print(render_report(rep))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(rep, indent=2) + "\n")


def cmd_certify(a):
    from .certify import certify_report

    try:
        rep = json.loads(Path(a.report).read_text())
        margins = [float(x) for x in a.margins.split(",")]
        rows = certify_report(rep, margins, a.alpha, a.min_saving)
    except (OSError, ValueError, KeyError, TypeError) as e:
        sys.exit(f"carpool certify: {e}")
    if a.json:
        print(json.dumps(rows, indent=1))
        return
    print(f"one-sided {1 - a.alpha:.0%} paired non-inferiority against direct, {rows[0]['n'] if rows else 0} records (conservative: Newcombe and Tango must both clear the margin)")
    for r in rows:
        print(f"\n{r['plan']}: lost {r['lost']}, gained {r['gained']}, difference {r['difference']:+.1%}, bounds [{r.get('lower', 0):+.1%}, {r.get('upper', 0):+.1%}], saving "
              + ("unknown" if r["saving"] is None else f"{r['saving']:.0%}"))
        for k, call in r["calls"].items():
            need = r["required_records"].get(k)
            extra = ""
            if need:
                extra = f"; if exactly as good it needs ~{need['n']} records ({need['x_this_report']}x this report)"
                if need["cost_in_direct_runs_of_this_report"] is not None:
                    extra += f", costs ~{need['cost_in_direct_runs_of_this_report']}x a direct run of this report"
                if need["break_even_production_records"] is not None:
                    extra += f", paid back after ~{need['break_even_production_records']} production records"
            print(f"  margin {k:>5s}: {call}{' and cheap enough: works' if r['works'][k] else ''}{extra}")


def cmd_convo_decide(a):
    from .convo import ConvoThresholds, redecide, render_report

    rep = json.loads(Path(a.report).read_text())
    t = ConvoThresholds(min_noninferior=a.min_noninferior, max_gap_to_noise_floor=a.max_gap_to_noise_floor,
                        use_bounds=a.use_bounds, min_saving=a.min_saving, max_elapsed_ratio=a.max_elapsed_ratio,
                        min_conversations=a.min_conversations, min_judge_agreement=a.min_judge_agreement,
                        allow_uncalibrated_judge=a.allow_uncalibrated_judge, allow_warm=a.allow_warm)
    rep = redecide(rep, t)
    print(render_report(rep))
    if a.write:
        Path(a.report).write_text(json.dumps(rep, indent=2) + "\n")


def cmd_drift(a):
    from .drift import check, compare_replays, render
    from .rollout import PolicyStore

    store = PolicyStore(a.store) if a.store else None
    if a.action == "check":
        rep = check(a.log, store, window_days=a.window_days, baseline_days=a.baseline_days, tolerance=a.tolerance,
                    min_records=a.min_records)
        flagged = rep["drift"]
    else:
        if not (a.target and a.source and a.backend and (a.workflow or a.plan)):
            sys.exit("carpool drift replay: needs a fresh workload, --source, --backend and --workflow or --plan")
        plan = a.plan or (store.get(a.workflow).plan if store and store.get(a.workflow) else None)
        if not plan:
            sys.exit(f"carpool drift replay: no policy for {a.workflow!r} and no --plan")
        if not a.yes:
            print(f"re-runs {plan} and the baseline on up to {a.sample} fresh items (real calls); add --yes")
            return 2
        source = json.loads(Path(a.source).read_text())
        if a.convo:
            import random

            from .backends import make_backend as _mb
            from .convo import backends_from_specs, convo_replay, load_convos
            from .judge import Judge

            w = load_convos(a.target)
            random.Random(a.seed).shuffle(w.conversations)
            w.conversations = w.conversations[: a.sample]
            j = Judge(_mb(a.judge_backend or a.backend), name=a.judge_backend or a.backend)
            j.calibration = source["provenance"]["judge"].get("calibration")
            fresh = convo_replay(w, [plan], backends_from_specs(a.backend, a.cheap_backend), j, holdout=1.0,
                                 noise_floor=True)
        else:
            import random

            from .replay import Backends, parse_plan, replay
            from .workload import load_workload, make_extract_backend

            w = load_workload(a.target)
            ids = [r.id for r in w.records]
            random.Random(a.seed).shuffle(ids)
            w = w.subset(ids[: a.sample])
            mk = (lambda s: (lambda: make_extract_backend(s, w)))
            b = Backends(primary=mk(a.backend), cheap=mk(a.cheap_backend) if a.cheap_backend else None,
                         describe={"kind": "mock" if a.backend.startswith("mock") else "live", "primary": a.backend})
            if a.backend.startswith("mock"):
                from .replay import mock_backends

                b = mock_backends(w)
            fresh = replay(w, [parse_plan(plan)], b, holdout=1.0)
        rep = compare_replays(source, fresh, plan, a.tolerance)
        rep["fresh_replay"] = fresh
        flagged = [a.workflow or plan] if rep["drift"] else []
    print(render(rep))
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=2) + "\n")
    if flagged and a.disable_on_drift and store:
        for wf in flagged:
            if store.get(wf):
                store.disable(wf, "drift: " + "; ".join((rep.get("workflows", {}).get(wf, {}) or {}).get("findings", [])
                                                        or rep.get("findings", [])))
                print(f"disabled the policy for {wf}")
    return 3 if flagged else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    passed = []
    if argv[:1] in (["code"], ["keepalive"]) and "--" in argv:
        # `carpool code TASK ... -- CLAUDE OPTIONS`: everything after -- goes to claude unchanged.
        i = argv.index("--")
        argv, passed = argv[:i], argv[i + 1:]
    p = argparse.ArgumentParser(prog="carpool", description="Many agent tasks, one ride.")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("prompt", help="print one batched prompt for a tasks file")
    s.add_argument("tasks", nargs="?")
    s.add_argument("--full", action="store_true", help="disable compact evidence")
    s.set_defaults(fn=cmd_prompt)

    s = sub.add_parser("parse", help="validate a reply to `carpool prompt`")
    s.add_argument("tasks")
    s.add_argument("reply")
    s.add_argument("--full", action="store_true")
    s.set_defaults(fn=cmd_parse)

    s = sub.add_parser("run", help="run tasks through a backend")
    s.add_argument("tasks")
    s.add_argument("--backend", default="anthropic",
                   help='anthropic | anthropic-batch (50%% price, async) | claude-code | codex | ollama:<model> | cmd:"..."')
    s.add_argument("--max-batch", type=int, default=24)
    s.add_argument("--adaptive", action="store_true", help="learn the group size from observed redo rates")
    s.add_argument("--full", action="store_true")
    s.add_argument("--compiled", help="a file made by `carpool compile`: tasks it answers skip the model")
    s.add_argument("--compiled-fn", default="solve")
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("stats", help="summarise a saved benchmark results file")
    s.add_argument("results")
    s.add_argument("--card", type=Path, help="write a 1200 × 630 PNG share card")
    s.set_defaults(fn=cmd_stats)

    for name in ("install", "uninstall"):
        s = sub.add_parser(name, help=f"{name} the optional Claude Code MCP entry and skill")
        s.add_argument("--status-line", action="store_true", help="also manage the optional status line")
        s.add_argument("--no-skill", action="store_true", help="use the plugin's skill instead")
        s.add_argument("--plugin-dir", help="load the Carpool plugin from this folder in every session, watched, so a "
                       "change to it reloads the mod (a cloud container's checkout)")
        s.add_argument("--minimal", dest="session", action="store_false",
                       help="only the MCP entry and skill: no hooks, cache setting or status line in Claude Code")
        if name == "install":
            s.add_argument("--trim", action="store_true",
                           help="also the shorter startup tool list (removes Workflow, ScheduleWakeup, ReportFindings, ListAgents)")
        s.set_defaults(fn=cmd_setup, agent=["claude"], remove=name == "uninstall", no_backup=False, session=True)
    for name in ("doctor", "status"):
        s = sub.add_parser(name, help="check the local Claude Code setup without calling Claude")
        s.add_argument("--json", action="store_true")
        s.set_defaults(fn=cmd_local)

    s = sub.add_parser("experiment", help="a fixed-size 50/50 trial of carpool code TASKS in this folder; its runs also feed "
                       "carpool plan --status")
    s.set_defaults(fn=cmd_experiment)
    trials = s.add_subparsers(dest="action", required=True)
    t = trials.add_parser("start", help="randomly assign upcoming default queues to client defaults or Carpool")
    t.add_argument("--sessions", type=int, default=30, help="fixed enrollment target (4–500, default 30)")
    trials.add_parser("status", help="show enrollment and assignment policy")
    trials.add_parser("stop", help="stop enrolling sessions, keep results")
    t = trials.add_parser("delete", help="erase this folder's trial data")
    t.add_argument("--yes", action="store_true")
    t = trials.add_parser("results", help="show both arms, including losses, missing costs and failed tasks")
    t.add_argument("--json", action="store_true")
    t.add_argument("--from-file", type=Path, help="recompute an exported trial offline")
    t.add_argument("--export", type=Path, help="save counts for replication, no task text")
    t.add_argument("--html", type=Path, help="write a standalone local report")

    s = sub.add_parser("savings", help="show recorded usage and estimated reuse against fresh chats")
    s.add_argument("--demo", action="store_true", help="read the offline synthetic example")
    s.add_argument("--month", action="store_true", help="whole project logs modified in the past 30 days")
    s.add_argument("--html", type=Path, help="write a standalone local report")
    s.add_argument("log", type=Path, nargs="?",
                   help="Claude Code transcript (JSONL) of the conversation that ran the tasks; for a subagent, its "
                        "subagents/agent-*.jsonl. Without it: the last `carpool code` run")
    s.add_argument("--latest", action="store_true", help="the newest Claude Code conversation of this folder")
    s.add_argument("--json", action="store_true", help="print the result as JSON")
    s.set_defaults(fn=cmd_savings)

    s = sub.add_parser("code", help="start an optimized Claude Code session with a local usage report",
                       description="Open Claude Code or queue tasks in a shared chat. Automatically group repeated "
                                   "tool output, check Python and JSON syntax after edits and report usage. "
                                   "Queued tasks use acceptEdits unless you set a permission mode, and a smaller startup when appropriate. "
                                   "No idle requests by default. Options after -- go to Claude Code.")
    s.add_argument("--verify-usd", type=float, metavar="USD",
                   help="run a separate paid, paired pilot with a target list-price budget. "
                        "A final model call may exceed the target. No normal session is started.")
    s.add_argument("--profile", choices=["safe", "balanced", "aggressive"],
                   help="queued tasks only. Safe keeps tools, balanced trims, aggressive adds checked low effort")
    s.add_argument("tasks", nargs="*", help="one task per argument; none for the interactive chat")
    s.add_argument("--file", help="tasks file: one per line, or separated by lines holding only ---")
    s.add_argument("--max-per-chat", type=int, default=12,
                   help="start a new conversation after this many tasks (default 12, the most tested)")
    s.add_argument("--claude", default="claude", help="the Claude Code command (default: claude)")
    s.add_argument("--no-savings", action="store_true", help="skip the report at the end")
    s.add_argument("--long-cache", action="store_true",
                   help="leave cache duration to Claude Code (default here requests 5m)")
    s.add_argument("--check", metavar="CMD",
                   help="run CMD after each task; if it fails, ask Claude once to fix it, at normal settings")
    s.add_argument("--cheap", action="store_true",
                   help="first try of each task at low effort (needs --check: a failed check is redone normally)")
    s.add_argument("--first-model", metavar="MODEL",
                   help="first try of each task on MODEL; the redo uses your --model after -- (needs --check)")
    output = s.add_mutually_exclusive_group()
    output.add_argument("--compact-output", action="store_true",
                        help="also group test and search results when overriding the automatic settings")
    output.add_argument("--raw-output", action="store_true", help="disable grouping and syntax hooks")
    s.add_argument("--no-trim", action="store_true",
                   help="with tasks: keep the full start-up block (by default four unused tools are left out and "
                        "skill descriptions are cut to 150 characters)")
    relay = s.add_mutually_exclusive_group()
    relay.add_argument("--keepalive", action="store_true",
                       help="interactive only. Use the local relay and allow paid idle resends")
    relay.add_argument("--no-resends", action="store_true",
                   help="interactive only. Disable paid idle resends and leave cache duration to Claude Code")
    s.add_argument("--trim", action="store_true",
                   help="interactive chat: also use the smaller start-up block (turns off workflows, /loop timers, "
                        "review findings and the session list)")
    s.add_argument("--keep-thinking", action="store_true",
                   help="interactive chat: keep old thinking even after the cache has expired")
    s.set_defaults(fn=cmd_code, claude_args=[])

    s = sub.add_parser("keepalive", help="run Claude Code with its prompt cache kept warm through breaks (the keep-warm "
                       "lever; carpool code --keepalive, or a plan, runs it with session logging)",
                       description="Run Claude Code through a local relay that resends its last request with "
                                   "max_tokens 0 every 55 minutes while you are away, so a break of more than an "
                                   "hour does not write the whole conversation to the cache again. Anything after "
                                   "-- goes to claude unchanged.")
    s.add_argument("--claude", default="claude", help="the Claude Code command (default: claude)")
    s.add_argument("--every", type=float, default=55, metavar="MIN",
                   help="resend this many minutes after the last request (default 55; the cache lasts 60)")
    s.add_argument("--stop-after", type=float, default=4, metavar="HOURS",
                   help="stop resending after this long with no requests (default 4)")
    s.add_argument("--keep-ttl", action="store_true",
                   help="leave Claude Code's cache length alone (default: ask for the 1-hour cache, which an API "
                        "key does not get by default; with a 5-minute cache nothing is resent)")
    s.add_argument("--upstream", help="where to forward (default: $ANTHROPIC_BASE_URL or https://api.anthropic.com)")
    s.add_argument("--keep-thinking", action="store_true",
                   help="keep old thinking even after a break the resends did not bridge")
    s.set_defaults(fn=cmd_keepalive, claude_args=[])

    s = sub.add_parser("setup", help="register carpool with installed agents")
    s.add_argument("--agent", action="append", choices=["claude", "codex", "cursor", "gemini", "opencode"],
                   help="configure this agent (repeatable; defaults to detected agents)")
    s.add_argument("--remove", action="store_true", help="remove carpool configuration")
    s.add_argument("--no-backup", action="store_true", help="skip .carpool.bak files")
    s.add_argument("--status-line", action="store_true", help="enable live tokens with --agent claude if no display is configured")
    s.add_argument("--no-skill", action="store_true",
                   help="skip the user-level carpool skill (the Claude Code plugin already has it)")
    s.add_argument("--session", action="store_true",
                   help="with --agent claude: Carpool's hooks and adaptive cache setting in Claude Code's settings")
    s.add_argument("--trim", action="store_true", help="with --session: the shorter startup tool list")
    s.set_defaults(fn=cmd_setup)

    s = sub.add_parser("session", help="measure and compare recorded subscription coding sessions")
    actions = s.add_subparsers(dest="action", required=True)
    measure = actions.add_parser("measure", help="read a Codex CLI or Claude Code log and output aggregate usage")
    measure.add_argument("log", type=Path, help="local session JSON or JSONL, or - for Codex JSONL on stdin")
    measure.add_argument("--client", choices=("codex", "claude-code"), required=True)
    measure.add_argument("--task", required=True, help="anonymous task ID shared by both runs")
    measure.add_argument("--model", help="model ID, for logs that omit it")
    measure.add_argument("--check", action="append", default=[], help="manual quality check as NAME=pass or NAME=fail")
    measure.add_argument("--check-result", type=Path, action="append", default=[], help="JSON from session check (repeatable)")
    measure.add_argument("--revision", help="starting Git commit hash")
    measure.add_argument("--effort", help="effort setting used by the session")
    measure.add_argument("--cache", help="label for starting cache conditions")
    check = actions.add_parser("check", help="run a local check and write only its named pass or fail result to stdout")
    check.add_argument("name", help="check ID shared by both runs")
    check.add_argument("command", nargs=argparse.REMAINDER, help="local command and arguments after --")
    comparison = actions.add_parser("compare", help="compare tokens and quality on matching tasks")
    comparison.add_argument("--baseline", type=Path, required=True, action="append", help="baseline measurement JSON (repeatable)")
    comparison.add_argument("--candidate", type=Path, required=True, action="append", help="candidate measurement JSON (repeatable)")
    comparison.add_argument("--share", action="store_true", help="write aggregate-only Markdown for matched, checked runs")
    simulate = actions.add_parser("simulate", help="replay recorded Claude Code conversations under each cost lever, "
                                  "offline (no model calls, cost only); the same as carpool plan --detail")
    simulate.add_argument("logs", nargs="*", type=Path, help="conversation logs or folders (default ~/.claude/projects)")
    simulate.add_argument("--no-subagents", action="store_true", help="leave subagent conversations out")
    simulate.add_argument("--trim-tokens", type=int, default=6380, help="tokens the startup trim removes per call")
    simulate.add_argument("--json", action="store_true", help="print the aggregate report as JSON")
    status = actions.add_parser("status", help="show local token usage or a completed comparison")
    source = status.add_mutually_exclusive_group(required=True)
    source.add_argument("--claude-statusline", action="store_true", help="read Claude Code status-line JSON on stdin")
    source.add_argument("--codex-session-end", action="store_true", help="read Codex SessionEnd JSON on stdin")
    source.add_argument("--configured-reports", action="store_true", help="compare reports in CARPOOL_SESSION_REPORT_DIR")
    source.add_argument("--log", type=Path, help="local session log")
    source.add_argument("--candidate", type=Path, help="finished candidate measurement JSON")
    status.add_argument("--baseline", type=Path, help="finished baseline measurement JSON, with --candidate")
    status.add_argument("--client", choices=("codex", "claude-code"), help="client for --log (default: codex)")
    s.set_defaults(fn=cmd_session)
    status.set_defaults(fn=cmd_session_status)

    s = sub.add_parser("compile", help="turn logged model calls into a plain function, behind a gate")
    s.add_argument("log", help='JSONL of logged calls: {"input": ..., "output": ...} per line')
    s.add_argument("--task", required=True, help="one sentence saying what the model call does")
    s.add_argument("--out", default="compiled/solve.py")
    s.add_argument("--backend", default="claude-lean", help="the model that writes the function (any carpool backend)")
    s.add_argument("--fn", dest="func", default="solve", help="name of the generated function")
    s.add_argument("--context-file", help="text added to the prompt, such as the list of allowed answers")
    s.add_argument("--answers", help="treat LOG as a tasks file and read the logged answers from this file "
                   "(JSONL with id and answer, as `carpool run` prints)")
    s.add_argument("--match", choices=["exact", "loose"],
                   help='how an answer is compared with the logged one (default: loose with --answers, else exact; '
                        '"loose" ignores case, articles and a unit word: "7" agrees with "7 days")')
    s.add_argument("--held-out", help="judge on these calls (same format as LOG) instead of a random share of LOG")
    s.add_argument("--held-out-answers", help="with --answers: the answers file for --held-out")
    s.add_argument("--input-key", default="input")
    s.add_argument("--output-key", default="output")
    s.add_argument("--val", type=float, default=0.3, help="share of logged calls held out to judge the function")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--min-precision", type=float, default=0.95)
    s.add_argument("--min-lower-bound", type=float, default=0.85)
    s.add_argument("--min-coverage", type=float, default=0.10)
    s.add_argument("--call-cost", type=float, help="what one model call costs you, in USD, to estimate break-even")
    s.add_argument("--json", help="write the report here")
    s.set_defaults(fn=cmd_compile)

    s = sub.add_parser("extract", help="bulk structured extraction from a workload file")
    s.add_argument("workload", help="workload JSON (instructions, schema, checks, records); see carpool/workload.py")
    s.add_argument("--records", help="use this records JSONL instead of the one the workload names")
    s.add_argument("--backend", default="mock", help="mock | anthropic[:model] | openai:<model> | litellm:<model> | ...")
    s.add_argument("--max-batch", type=int, default=16)
    s.add_argument("--retries", type=int, default=2)
    s.add_argument("--workers", type=int, default=8)
    s.add_argument("--dedup", action="store_true", help="extract identical records once")
    s.add_argument("--cache", action="store_true", help="mark the shared prefix for provider prompt caching")
    s.add_argument("--plan", help="run a record plan selected by replay")
    _record_plan_options(s)
    s.add_argument("--out", help="write results JSONL here (default: stdout)")
    s.set_defaults(fn=cmd_extract)

    s = sub.add_parser("audit", help="read-only spend audit of usage logs or traces")
    s.add_argument("logs", nargs="+", help="JSONL usage logs: carpool, OpenAI-style, Anthropic-style or LiteLLM payloads")
    s.add_argument("--prices", help="price file (see carpool/pricing.py) for calls whose log has no cost")
    s.add_argument("--json", help="also write the machine-readable report here")
    s.add_argument("--top", type=int, default=10, help="candidates to show")
    s.add_argument("--group-size", type=int, default=10, help="records per request assumed by fan-out estimates")
    s.add_argument("--show-snippets", action="store_true", help="show the first 120 characters of shared prefixes, redacted")
    s.add_argument("--export-workload", metavar="WORKFLOW", help="write this workflow's calls as a replay workload")
    s.add_argument("--out-dir", help="directory for --export-workload")
    s.set_defaults(fn=cmd_audit)

    s = sub.add_parser("replay", help="compare execution plans on held-out records and recommend one")
    s.add_argument("workload")
    s.add_argument("--records", help="records JSONL instead of the workload's")
    s.add_argument("--plans", default=DEFAULT_PLANS, help=f"comma-separated plans (default {DEFAULT_PLANS}); "
                   "see carpool/replay.py for the grammar")
    s.add_argument("--k", type=int, default=10, help="records per request for grouped plans")
    s.add_argument("--backend", default="mock", help="mock | anthropic:<model> | openai:<model> | litellm:<model> | ...")
    s.add_argument("--cheap-backend", help="cheaper model for routed plans")
    s.add_argument("--batch-backend", help="batch API backend for +batch plans, e.g. anthropic-batch:<model>")
    s.add_argument("--prices", help="price file; needed for an estimate and for backends that report no cost")
    s.add_argument("--estimate", action="store_true", help="print the estimated cost and exit (sends nothing)")
    s.add_argument("--overhead", type=int, default=0, help="fixed tokens per request assumed by --estimate")
    s.add_argument("--yes", action="store_true", help="confirm spending money on a real backend")
    s.add_argument("--holdout", type=float, default=0.7, help="share of records held out for the comparison")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--workers", type=int, default=8)
    s.add_argument("--min-quality", type=float)
    s.add_argument("--max-quality-drop", type=float, default=0.0, help="allowed drop below direct (0.02 = 2 points)")
    s.add_argument("--max-regressions", type=int)
    s.add_argument("--max-unresolved", type=float, default=0.05)
    s.add_argument("--max-elapsed", type=float, help="seconds")
    s.add_argument("--max-elapsed-ratio", type=float, help="versus direct")
    s.add_argument("--min-records", type=int, default=30)
    s.add_argument("--min-saving", type=float, default=0.05)
    s.add_argument("--allow-warm", action="store_true", help="let warm-cache rows be recommended")
    s.add_argument("--use-bounds", action="store_true",
                   help="judge on 95%% bounds: the saving's lower bound must clear --min-saving")
    s.add_argument("--max-regression-rate", type=float,
                   help="with --use-bounds: the regression rate's 95%% upper bound must be below this")
    s.add_argument("--noninferiority-margin", type=float, metavar="M",
                   help="opt in to a statistical rule: a plan qualifies only if a paired one-sided test shows its accuracy is not more than M below "
                        "direct's (0.02 = 2 points); replaces --min-records and --max-quality-drop (docs/REPLAY.md)")
    s.add_argument("--noninferiority-alpha", type=float, default=0.05,
                   help="one-sided error budget across the comparisons used for recommendation")
    s.add_argument("--levers", help="plugin modules that register levers (comma-separated); see carpool levers")
    s.add_argument("--extra-backend", action="append", metavar="NAME=SPEC",
                   help="a named backend for the backend:<name> lever and plugins (repeatable)")
    s.add_argument("--compiled", help="compiled file for +compiled plans: solve(text) -> dict or JSON, or None")
    s.add_argument("--compiled-fn", default="solve")
    s.add_argument("--compress-ratio", type=float, default=0.5)
    s.add_argument("--compressor", choices=["extractive", "llmlingua"], default="extractive",
                   help="llmlingua needs `pip install llmlingua` (LLMLingua-2; downloads its model on first use)")
    s.add_argument("--llmlingua-model", default="microsoft/llmlingua-2-bert-base-multilingual-cased-meetingbank")
    s.add_argument("--llmlingua-device", default="cpu")
    s.add_argument("--local-usd-per-hour", type=float, default=0.0, help="price of local processing time")
    s.add_argument("--sleep", action="store_true", help="mock: really wait out simulated latency")
    s.add_argument("--json", help="write the full report here")
    s.set_defaults(fn=cmd_replay)

    s = sub.add_parser("policy", help="per-workflow rollout policies")
    s.add_argument("action", choices=["set", "disable", "enable", "list"])
    s.add_argument("workflow", nargs="?")
    s.add_argument("--store", default="carpool-policies.json")
    s.add_argument("--plan", default="grouped")
    s.add_argument("--rollout", type=float, default=10.0, help="percent of records in the policy arm")
    s.add_argument("--max-unresolved", type=float, default=0.05)
    s.add_argument("--max-check-pass-drop", type=float, default=0.02)
    s.add_argument("--min-records-for-guard", type=int, default=50)
    s.add_argument("--source", help="what justified it, e.g. the replay report path")
    s.add_argument("--reason")
    s.set_defaults(fn=cmd_policy)

    s = sub.add_parser("rollout", help="run a workflow under its policy, or report realized results")
    s.add_argument("action", choices=["run", "report", "feedback"])
    s.add_argument("target", help="run: workload JSON · report: realized log · feedback: JSONL of {workflow, id, correct}")
    s.add_argument("--workflow")
    s.add_argument("--records")
    s.add_argument("--store", default="carpool-policies.json")
    s.add_argument("--log", default="carpool-realized.jsonl")
    s.add_argument("--backend", default="mock")
    _record_plan_options(s)
    s.add_argument("--workers", type=int, default=8)
    s.add_argument("--prices", help="run: price table JSON, to cost calls whose backend reports no price (raw APIs)")
    s.add_argument("--out", help="run: write results JSONL here")
    s.add_argument("--json", help="report: also write JSON here")
    s.set_defaults(fn=cmd_rollout)

    s = sub.add_parser("mock-gateway", help="serve a simulated OpenAI-compatible endpoint for a workload")
    s.add_argument("workload")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=4010)
    s.add_argument("--log", help="append a usage line per request here (for carpool audit)")
    s.set_defaults(fn=cmd_mock_gateway)

    s = sub.add_parser("serve", help="proxy Chat Completions, Responses or Messages with optional workload policies")
    s.add_argument("--upstream", help="upstream API base URL, e.g. https://api.openai.com/v1")
    s.add_argument("--upstream-key-env", help="env var with the upstream key for clients without provider credentials")
    s.add_argument("--api", choices=("openai", "anthropic"), default="openai", help="upstream API (default openai)")
    s.add_argument("--cache-system", action="store_true", help="enable native system-prefix caching for Anthropic")
    s.add_argument("--policies", help="workload policy JSON for native API requests")
    s.add_argument("--backend", help="instead of --upstream: any carpool backend spec (e.g. claude-lean:<model>)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=4020)
    s.add_argument("--max-batch", type=int, default=1, help="maximum group size (default 1 passes calls through)")
    s.add_argument("--max-wait-ms", type=float, default=200, help="longest a request waits for others to join")
    s.add_argument("--log", help="append one usage line per upstream call (for carpool audit)")
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("import", help="convert OTLP GenAI spans, Langfuse, Helicone or LangSmith exports to usage logs")
    s.add_argument("files", nargs="+")
    s.add_argument("--out", required=True)
    s.add_argument("--keep-text", action="store_true", help="keep prompt and response text (needed for prefix analysis)")
    s.set_defaults(fn=cmd_import)

    s = sub.add_parser("suggest-checks", help="a model drafts per-record checks; keep the ones that hold up")
    s.add_argument("workload")
    s.add_argument("--backend", default="mock")
    s.add_argument("--sample", type=int, default=12, help="labelled records shown to the model")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--json", help="write the full evaluation here")
    s.add_argument("--write", nargs="?", const="-", help="add the kept checks to the workload (or write a copy here)")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(fn=cmd_suggest_checks)

    s = sub.add_parser("submit", help="turn a replay report into a shareable community submission")
    s.add_argument("replay")
    s.add_argument("--task", required=True, help="what the workload does, in a few words")
    s.add_argument("--kind", required=True, choices=["extraction", "classification", "long-context", "agent-fanout",
                                                       "summarisation", "other"])
    s.add_argument("--data", required=True, help='where the records came from, e.g. "real, internal" or "synthetic"')
    s.add_argument("--by", required=True, help="who ran it (a handle or organisation)")
    s.add_argument("--notes")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_submit)

    s = sub.add_parser("board", help="build the results board from community submissions")
    s.add_argument("dir", nargs="?", default="results/community")
    s.add_argument("--out", default="docs/BOARD.md")
    s.add_argument("--check", action="store_true", help="validate the submissions only")
    s.set_defaults(fn=cmd_board)

    s = sub.add_parser("usage", help="show which share of your Claude Code cost goes to start-up, subagents and long chats, "
                       "from the logs on this computer (read-only)")
    s.add_argument("--days", type=float, default=30, help="history window in days (default 30)")
    s.set_defaults(fn=cmd_usage)

    s = sub.add_parser("startup", help="measure the start-up block every Claude Code call reads, and switch off "
                       "what your history never uses (the start-up audit lever of carpool plan)")
    s.add_argument("--apply", action="store_true", help="switch off the unused parts (deny rules, skill overrides)")
    s.add_argument("--project", action="store_true", help="with --apply: this folder's .claude/settings.local.json")
    s.add_argument("--restore", action="store_true", help="take back exactly what --apply added")
    s.add_argument("--days", type=float, default=30, help="history window in days (default 30)")
    s.add_argument("--claude", default="claude", help="Claude Code command")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_startup)

    s = sub.add_parser("share", help="put the start-up trim in this project, so your team gets it with nothing to install")
    s.add_argument("--apply", action="store_true", help="write it (the default only shows the change)")
    s.add_argument("--undo", action="store_true", help="take back exactly what --apply added")
    s.add_argument("--keep-tools", action="store_true", help="leave every tool in; only shorten skill descriptions")
    s.add_argument("--no-note", action="store_true", help="do not show each person one line about it")
    s.add_argument("--no-measure", action="store_true", help="skip the local size check")
    s.add_argument("--claude", default="claude", help="Claude Code command")
    s.set_defaults(fn=cmd_share)

    s = sub.add_parser("plan", help="replay every lever on your own Claude Code and usage logs, by shape of work, "
                       "and deliver one plan per project")
    s.add_argument("logs", nargs="*", type=Path, help="transcripts, usage logs or folders (default: Claude Code's)")
    s.add_argument("--project", help="only this project (the last folder of its working directory)")
    s.add_argument("--days", type=float, help="only Claude Code chats started in the last DAYS days, to see whether a "
                   "change you made then shows (for example a rule about subagents in CLAUDE.md)")
    s.add_argument("--no-subagents", action="store_true", help="leave subagent conversations out")
    s.add_argument("--prices", help="price table JSON for usage logs without costs")
    s.add_argument("--apply", action="store_true", help="deliver the plan: rollout policies and a per-session holdout")
    s.add_argument("--holdout", type=float, default=5.0,
                   help="percent of sessions kept plain, so the saving and the pass rate are measured (default 5)")
    s.add_argument("--trial", action="store_true", default=None,
                   help="with --apply, also run the levers not yet tested in paired chats, in half of sessions, until "
                        "their pass rate is certified (remembered for later re-plans)")
    s.add_argument("--no-trial", dest="trial", action="store_false", help="with --apply, stop running trial levers")
    s.add_argument("--detail", action="store_true", help="every replayed policy variant (as carpool session simulate)")
    s.add_argument("--status", action="store_true", help="realized cost and quality per arm of an applied plan")
    s.add_argument("--now", action="store_true", help="this session's cost without and with Carpool's plan, as "
                   "/carpool:status shows it")
    s.add_argument("--levers", action="store_true", help="with --now: every lever, its saving, range and why")
    s.add_argument("--start", action="store_true", help="a starting plan for a machine with no history (a fresh cloud "
                   "container): the plugin's four levers, with the holdout")
    s.add_argument("--estimate", help="with --start: SAVING,LOW,HIGH replayed elsewhere, shown until both arms measure")
    s.add_argument("--plan-estimate", help="with --start: the same replay in plan-meter units, for claude.ai plans")
    s.add_argument("--review", action="store_true", help="with --status: run the guard, drift and certify now")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_plan)

    s = sub.add_parser("levers", help="list the levers plans can use, built-in and plugins")
    s.add_argument("--levers", help="plugin modules to load first")
    s.add_argument("--claude", action="store_true", help="the Claude Code levers each setup turns on")
    s.add_argument("--markdown", action="store_true", help="with --claude: the generated reference page")
    s.set_defaults(fn=cmd_levers)

    s = sub.add_parser("judge-calibrate", help="measure a model judge's agreement with human labels")
    s.add_argument("--judge-backend", required=True)
    s.add_argument("--labelled", help="JSONL of {context, answer_a, answer_b, human: A|B|tie}; default MT-Bench humans")
    s.add_argument("--n", type=int, default=80)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--workers", type=int, default=4)
    s.add_argument("--out", default="judge-calibration.json")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(fn=cmd_judge_calibrate)

    s = sub.add_parser("convo-replay", help="replay logged conversations under cheaper configurations, judged")
    s.add_argument("workload")
    s.add_argument("--plans", default="model:cheap,effort:low,cache")
    s.add_argument("--backend", required=True)
    s.add_argument("--cheap-backend")
    s.add_argument("--extra-backend", action="append", metavar="NAME=SPEC")
    s.add_argument("--judge-backend", required=True)
    s.add_argument("--calibration", help="output of carpool judge-calibrate")
    s.add_argument("--levers", help="plugin modules with conversation levers")
    s.add_argument("--prices")
    s.add_argument("--holdout", type=float, default=0.7)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--workers", type=int, default=6)
    s.add_argument("--min-noninferior", type=float, default=0.8, help="absolute floor for 'as good as baseline'")
    s.add_argument("--max-gap-to-noise-floor", type=float, default=0.05,
                   help="a plan must be within this of the baseline-vs-itself rate")
    s.add_argument("--use-bounds", action="store_true")
    s.add_argument("--min-saving", type=float, default=0.05)
    s.add_argument("--max-elapsed-ratio", type=float)
    s.add_argument("--min-conversations", type=int, default=30)
    s.add_argument("--min-judge-agreement", type=float, default=0.7)
    s.add_argument("--allow-uncalibrated-judge", action="store_true")
    s.add_argument("--no-noise-floor", action="store_true", help="skip the baseline rerun")
    s.add_argument("--grade", action="store_true", help="also grade every answer 1-5 against references")
    s.add_argument("--json")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(fn=cmd_convo_replay)

    s = sub.add_parser("certify", help="certify plans in a saved replay report as no worse than direct, with a paired test (no model calls)")
    s.add_argument("report", help="a file written by carpool replay --json")
    s.add_argument("--margins", default="0.02,0.03,0.05", help="allowed accuracy drop below direct, comma-separated (0.02 = 2 points)")
    s.add_argument("--alpha", type=float, default=0.05, help="one-sided error rate")
    s.add_argument("--min-saving", type=float, default=0.60, help="saving needed to call a certified plan 'works'")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_certify)

    s = sub.add_parser("convo-decide", help="decide again from a saved convo-replay report (no model calls)")
    s.add_argument("report")
    s.add_argument("--min-noninferior", type=float, default=0.8)
    s.add_argument("--max-gap-to-noise-floor", type=float, default=0.05)
    s.add_argument("--use-bounds", action="store_true")
    s.add_argument("--min-saving", type=float, default=0.05)
    s.add_argument("--max-elapsed-ratio", type=float)
    s.add_argument("--min-conversations", type=int, default=30)
    s.add_argument("--min-judge-agreement", type=float, default=0.7)
    s.add_argument("--allow-uncalibrated-judge", action="store_true")
    s.add_argument("--allow-warm", action="store_true")
    s.add_argument("--write", action="store_true", help="save the new decision into the report")
    s.set_defaults(fn=cmd_convo_decide)

    s = sub.add_parser("drift", help="flag when a rolled-out change starts costing quality (exit 3 on drift)")
    s.add_argument("action", choices=["check", "replay"])
    s.add_argument("target", nargs="?", help="replay: a fresh workload (records or, with --convo, conversations)")
    s.add_argument("--log", default="carpool-realized.jsonl", help="check: the rollout's realized log")
    s.add_argument("--store", help="policy file (check: only active policies; --disable-on-drift)")
    s.add_argument("--workflow")
    s.add_argument("--plan", help="replay: the plan to re-measure (default: the workflow's policy)")
    s.add_argument("--source", help="replay: the replay report that approved the plan")
    s.add_argument("--backend")
    s.add_argument("--cheap-backend")
    s.add_argument("--judge-backend")
    s.add_argument("--convo", action="store_true")
    s.add_argument("--sample", type=int, default=60)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--window-days", type=float, default=7)
    s.add_argument("--baseline-days", type=float, default=28)
    s.add_argument("--tolerance", type=float, default=0.03)
    s.add_argument("--min-records", type=int, default=50)
    s.add_argument("--disable-on-drift", action="store_true")
    s.add_argument("--json")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(fn=cmd_drift)

    s = sub.add_parser("code-bench", help="paid, paired benchmark of the Claude Code plugin on bench/claude-code: "
                       "each task once per arm (control, text, all) in a throwaway copy, hidden checks run here")
    s.add_argument("--repo", default=".", help="a checkout of this repository (default: here)")
    s.add_argument("--arms", default="control,text,all", help="from control, text, all, lean (startup-audit and "
                   "startup-text only), all5m (every lever and a 5-minute cache, as Carpool ships)")
    s.add_argument("--plan", help="replay a frozen plan instead of --arms/--modes/--tasks, e.g. "
                   "bench/claude-code/plans/five-minute.jsonl or results/claude-code-full/frozen/runplan.jsonl")
    s.add_argument("--published-code", action="store_true", help="with a results folder's frozen plan: run each chat "
                   "on the commit the plan names for it, as published, not on this checkout's code")
    s.add_argument("--modes", default="queued,interactive", help="from queued, interactive and open")
    s.add_argument("--tasks", default="pilot", help="pilot (the two projects' 10 tasks), exercism (145 exercises), "
                   "all, or task ids, comma-separated")
    s.add_argument("--pause", type=float, default=65, help="minutes between an interactive chat's two steps")
    s.add_argument("--open-pause", type=float, default=30, help="minutes an open chat (mode open: one Claude Code "
                   "process for both steps, as a terminal) stays idle between them")
    s.add_argument("--jobs", type=int, default=6, help="chats at a time")
    s.add_argument("--claude", default="claude")
    s.add_argument("--model", help="model for every chat (default: your Claude Code default)")
    s.add_argument("--out", default="code-bench.jsonl", help="results, one line a chat; appended")
    s.add_argument("--report", action="store_true", help="only print the report of --out")
    s.add_argument("--yes", action="store_true", help="start without asking: this spends money or plan quota")
    s.set_defaults(fn=cmd_code_bench)

    s = sub.add_parser("bench", help="baseline vs carpool, paired")
    s.add_argument("tasks", nargs="?")
    s.add_argument("--backend", default="mock")
    s.add_argument("--overhead", type=int, default=16_000, help="mock per-call harness tokens")
    s.add_argument("--max-batch", type=int, default=24)
    s.add_argument("--full", action="store_true")
    s.add_argument("--compiled", help="also run carpool with this compiled file answering first")
    s.add_argument("--compiled-fn", default="solve")
    s.add_argument("--json")
    s.set_defaults(fn=cmd_bench)

    a = p.parse_args(argv)
    if a.cmd in ("code", "keepalive"):
        a.claude_args = passed
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())

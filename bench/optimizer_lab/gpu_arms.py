"""Paired protocol arms on a GPU (vLLM), run as independent episodes with continuous batching. Local-model measurement.

Arms (same prompts, tools, cache simulation and acceptance check as `local_paired.py` / `gpu_paired.py`):
  A  baseline: previous thinking carried, thinking budget THINK_BUDGET
  B  previous-step thinking dropped (server-side `clear_thinking` with `keep: thinking_turns` analogue)
  C  null control: A with a fresh random stream from step 3 on
  S  stub: a write_file call's content is replaced by a one-line stub the first time the call is sent back (a deterministic
     function of the history, so legal under preserved-thinking prefix binding); the model must re-read to see it
  E  effort analogue: thinking budget halved (forced close after THINK_BUDGET // 2 thinking tokens)
  T  tighter effort analogue: thinking budget THINK_BUDGET // 3
  Q  tightest effort analogue: thinking budget THINK_BUDGET // 6
  R  result cap at ingestion: every tool result over large_tools.CAP characters is cut to head and tail (large toolset)
  H  stop hook for this arm (HOOK_NUDGES nudges when the agent stops while the tests fail), and the full thinking budget
     from the first nudge on (the nudge is a new user turn, where a per-message effort change takes effect)
  F  escalate on repeated failure: the full thinking budget from the request after the FAIL_ESCALATE-th failed test run.
     That change comes after a tool-result turn, so it is charged as a cache break (the messages are written again; the
     system prompt and tools are still read)
  K  files the task names are attached to the first user message (as a client attaches @-mentioned files), in the order
     named, while their total stays within ATTACH_CHARS; numbered like read_file's output in the large toolset
  P  one fixed sentence in the system prompt (PROMPT_P): read before reasoning about unseen code
  V  verify on change (as a post-tool hook would): after a reply that changes a file, the harness runs the tests once and
     appends a compact report (failures and the summary; per-test PASSED lines left out, like pytest -q) to the result of
     that reply's last change, unless the reply ran them itself after the change; one system sentence (SYSTEM_V) says so
  W  large toolset only: a replace_lines tool and one system sentence preferring edits to whole-file rewrites
  G  guarded stubs: as S, with a stub that reads as a note about the history (GUARD_MARK ...), and write_file / edit_file
     refuse any text that contains it (the S failure was the model copying its stub into a new write)
  N  no thinking by default: each request ends with an empty thinking block (the model's non-thinking mode, as an effort
     level that thinks little) until the arm escalates; then the full budget
  X  escalate on failure signals: the full thinking budget from the request after the FAIL_ESCALATE-th failure signal (a
     failed test run or a tool result that is an error), or once X_STEPS_LEFT steps remain without a passing test run.
     Charged as a cache break, like F
  Y  the same trigger as X, escalating at a new user turn instead: the tool-result turn carries PAUSE_TEXT; if the reply has
     no tool call, a user turn (CONTINUE_TEXT) follows with the full budget, which per the per-message effort rule applies
     to the reply to a user turn with new input and keeps the cache (no break charged). Not answered: asked once more
Arms combine by letters (e.g. BSER applies all four); A and C stand alone.
Arms are compared with A; C (matched up to --null-from, default step 3) and A at a neighbouring seed (independent from
step 1) are the nulls. `--toolset large` uses `large_tools` (line-range reads, search, edits; for `fixtures/bugfix_large`).

Each episode advances as soon as its own request finishes (vLLM engine add_request/step), so one long generation does not
hold back the others. Requests with the same (prompt tokens, seed, thinking budget) are generated once and shared, so arms
are token-identical until their prompts, seeds or budgets differ. If the engine API is unavailable, a step-batched
fallback gives the same results more slowly.

    python -m bench.optimizer_lab.gpu_arms run --model Qwen/Qwen3-4B --label qwen3-4b-vllm-fp16 --arms A C S E \
        --tasks bench/optimizer_lab/fixtures/bugfix --seeds 0 1 2 3 4 --work OUT
    python -m bench.optimizer_lab.gpu_arms bundle --job Qwen/Qwen3-4B,1,LABEL --arms A C S E --seeds 0 1 2 3 4 --out k.py
    python -m bench.optimizer_lab.gpu_arms run --model Qwen/Qwen3-4B --label L --arms A C R --toolset large --null-from 2 \
        --tasks bench/optimizer_lab/fixtures/bugfix_large --seeds 0 1 2 3 4 --work OUT
    python -m bench.optimizer_lab.gpu_paired finalize OUT --tasks bench/optimizer_lab/fixtures/bugfix
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

from bench.optimizer_lab import large_tools
from bench.optimizer_lab.gpu_paired import MAX_MODEL_LEN, Episode
from bench.optimizer_lab.local_paired import (FORCE_TEXT, MAX_NEW, MAX_STEPS, MISS_RATES, THINK_BUDGET, TOOL_CALL, render,
                                              run_tool, simulate, split_output, step_seed, system_text)

STUB_CHARS = 120
NEW_EPISODE_TOKENS, STEP_GROWTH = 1500, 1000  # admission estimates: a new episode's first prompt; one step's growth
STOP_HOOK_TEXT = "Stop hook: the tests in test_solution.py still fail. Continue until they pass."
HOOK_NUDGES = 2
FAIL_ESCALATE = 2  # arms F and X: failed test runs (F) or failure signals (X) before the thinking budget is restored
X_STEPS_LEFT = 4  # arm X also escalates when this many steps remain and no test run has passed
EMPTY_THINK = "<think>\n\n</think>\n\n"
PAUSE_TEXT = ("Pause: the last attempts did not work. Before the next change, reply with one line saying what you will try "
              "next, without a tool call.")
CONTINUE_TEXT = "Continue until the tests pass."
PAUSE_REQUESTS = 2  # arm Y: pause requests per episode before it gives up escalating  # arm N: the model's non-thinking generation prompt
PROMPT_P = ("Do not guess what code or output contains: when a step depends on something you have not seen, call the tool "
            "that shows it first, and keep your reasoning short until you have it.")
SYSTEM_V = ("After each reply that changes a file, the tests run automatically and their output is added to the result of "
            "that reply's last change.")
CHANGE_TOOLS = ("write_file", "edit_file", "replace_lines")
ATTACH_CHARS = 12000  # arm K: attachment budget for the files a task names
NAMED_FILE = re.compile(r"\b[\w.-]+\.py\b")


def attach_named(text, workdir: Path, numbered_lines):
    """Arm K: the first user message with the files it names attached (in the order named, within ATTACH_CHARS)."""
    parts, used = [], 0
    for name in dict.fromkeys(NAMED_FILE.findall(text)):
        path = workdir / name
        if not path.is_file():
            continue
        body = path.read_text()
        body = large_tools.numbered(body).rstrip("\n") if numbered_lines else body.rstrip("\n")
        if used + len(body) > ATTACH_CHARS:
            break
        parts.append(f"<file path=\"{name}\">\n{body}\n</file>")
        used += len(body)
    return text + ("\n\nAttached files:\n" + "\n".join(parts) if parts else "")
AUTO_TEST_HEADER = "\n\nTests after this change (run automatically):\n"
RUN_TESTS_CALL = '{"name": "run_tests", "arguments": {}}'
PASSED_LINE = re.compile(r"^\S+::\S+ PASSED\s+\[\s*\d+%\]\s*$")


def compact_report(text):
    """Arm V's report: the test output without its per-test PASSED lines (failures and the summary stay)."""
    return "\n".join(line for line in text.splitlines() if not PASSED_LINE.match(line))
CALL_BLOCK = re.compile(r"(<tool_call>\s*)(.*?)(\s*</tool_call>)", re.S)


def arm_seed(task, seed, step, arm, null_from=3):
    if arm == "C" and step >= null_from:
        return step_seed(task + "#C", seed, step)
    return step_seed(task, seed, step)


def arm_budget(arm, escalated=False):
    """Thinking tokens before a forced close; 0 means no thinking (arm N: the request ends with EMPTY_THINK)."""
    if escalated:
        return THINK_BUDGET
    if "N" in arm:
        return 0
    if "Q" in arm:
        return THINK_BUDGET // 6
    if "T" in arm:
        return THINK_BUDGET // 3
    return THINK_BUDGET // 2 if "E" in arm else THINK_BUDGET


STUB_FIELDS = {"write_file": "content", "edit_file": "new_string"}  # the generated text a coding agent re-sends


GUARD_MARK = "[history note:"  # arm G: the stub's prefix, which the write tools refuse as content


def guarded_stub(lines):
    return f"{GUARD_MARK} the {lines} lines of this argument are not repeated in the history; read the file for its text]"


def stub_writes(content, guarded=False):
    """Replace the generated text of write_file (content) and edit_file (new_string) calls longer than STUB_CHARS by a
    stub; everything else is left byte-identical. `guarded` (arm G) uses a note that cannot pass for file text."""
    def one(m):
        try:
            spec = json.loads(m.group(2))
            args = spec.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
        except (ValueError, AttributeError):
            return m.group(0)
        field = STUB_FIELDS.get(spec.get("name"))
        body = args.get(field) if field and isinstance(args, dict) else None
        if not isinstance(body, str) or len(body) <= STUB_CHARS:
            return m.group(0)
        lines = body.count("\n") + (0 if body.endswith("\n") else 1)
        text = guarded_stub(lines) if guarded else f"<{lines} lines written; read the file to see them>"
        stub = {"name": spec["name"], "arguments": args | {field: text}}
        return m.group(1) + json.dumps(stub, ensure_ascii=False) + m.group(3)
    return CALL_BLOCK.sub(one, content)


def arm_system(system, arm):
    """Arms P and V add one sentence each to the system prompt's instructions (fixed for the whole episode, so the cache is
    unaffected)."""
    extra = [text for letter, text in (("P", PROMPT_P), ("V", SYSTEM_V)) if letter in arm]
    if not extra:
        return system
    i = system.index("\n\n# Tools")
    return system[:i] + " " + " ".join(extra) + system[i:]


def render_arm(messages, arm, system=None):
    if "S" in arm or "G" in arm:
        messages = [m | {"content": stub_writes(m["content"], guarded="G" in arm)} if m["role"] == "assistant" else m
                    for m in messages]
    return render(messages, drop_old_thinking=("B" in arm), system=system)


def guard_refusal(call):
    """Arm G: a write or edit whose text contains the history note is refused (the model copied the stub, not file text)."""
    try:
        name, args = large_tools._args(call)
    except (ValueError, AttributeError):
        return None
    field = STUB_FIELDS.get(name)
    if field and GUARD_MARK in str(args.get(field, "")):
        return name, (f"Error: {field} contains the history note {GUARD_MARK} ...], which stands for text that is not repeated "
                      f"in the history. Nothing was written. Read the file and send the real text.")
    return None


def ingest(result, arm):
    """What the model is shown for a tool result: arm R caps it at ingestion; other arms see it whole."""
    return large_tools.cap_result(result) if "R" in arm else result


class ContinuousEngine:
    """vLLM engine with add_request/step: requests finish independently."""

    def __init__(self, llm):
        self.engine, self.n = llm.llm_engine, 0

    def submit(self, ids, params):
        self.n += 1
        rid = f"r{self.n}"
        self.engine.add_request(rid, {"prompt_token_ids": ids}, params)
        return rid

    def poll(self):
        if not self.engine.has_unfinished_requests():
            return []
        return [(o.request_id, list(o.outputs[0].token_ids), o.outputs[0].finish_reason, o.outputs[0].stop_reason)
                for o in self.engine.step() if o.finished]


class BatchEngine:
    """Fallback: all submitted requests run in one llm.generate call per poll."""

    def __init__(self, llm):
        self.llm, self.n, self.pending = llm, 0, []

    def submit(self, ids, params):
        self.n += 1
        rid = f"r{self.n}"
        self.pending.append((rid, ids, params))
        return rid

    def poll(self):
        from vllm.inputs import TokensPrompt
        batch, self.pending = self.pending, []
        if not batch:
            return []
        outs = self.llm.generate([TokensPrompt(prompt_token_ids=ids) for _, ids, _ in batch], [p for _, _, p in batch],
                                 use_tqdm=False)
        return [(rid, list(o.outputs[0].token_ids), o.outputs[0].finish_reason, o.outputs[0].stop_reason)
                for (rid, _, _), o in zip(batch, outs)]


class Scheduler:
    """Shared generation with the CPU sampler's semantics: a thinking block still open after `budget` tokens gets FORCE_TEXT
    injected once (second request continues from it); `max_new` (default MAX_NEW) counts every new token."""

    def __init__(self, engine, make_params, stop_ids, think_close, force_ids, max_new=MAX_NEW):
        self.engine, self.make_params, self.max_new = engine, make_params, max_new
        self.stop_ids, self.think_close, self.force_ids = stop_ids, think_close, force_ids
        self.results, self.waiting, self.inflight = {}, {}, {}

    def request(self, key, ids, seed, budget, callback):
        if key in self.results:
            callback(*self.results[key])
            return
        self.waiting.setdefault(key, []).append(callback)
        if len(self.waiting[key]) == 1:
            if budget == 0:  # no thinking: the prompt already closed the thinking block; one request, no forced close
                rid = self.engine.submit(ids, self.make_params(self.max_new, seed))
                self.inflight[rid] = (key, ids, seed, budget, 2, [], False)
                return
            rid = self.engine.submit(ids, self.make_params(budget, seed))
            self.inflight[rid] = (key, ids, seed, budget, 1, [], False)

    def _finish(self, key, new, forced):
        self.results[key] = (new, forced)
        for callback in self.waiting.pop(key):
            callback(new, forced)

    def pump(self):
        done = self.engine.poll()
        for rid, ids_out, reason, stop_reason in done:
            key, ids, seed, budget, phase, head, forced = self.inflight.pop(rid)
            stopped = reason == "stop"
            if stopped and (not ids_out or ids_out[-1] not in self.stop_ids):
                ids_out.append(stop_reason if isinstance(stop_reason, int) else min(self.stop_ids))
            if phase == 2:
                self._finish(key, head + ids_out, forced)
                continue
            if stopped or len(ids_out) < budget:
                self._finish(key, ids_out, False)
                continue
            forced = self.think_close not in ids_out
            head = ids_out + (self.force_ids if forced else [])
            seed2 = int(hashlib.sha256(f"{seed}:2".encode()).hexdigest()[:8], 16)
            rid2 = self.engine.submit(ids + head, self.make_params(max(1, self.max_new - len(head)), seed2))
            self.inflight[rid2] = (key, ids, seed, budget, 2, head, forced)
        return len(done)


def run(args):
    from vllm import LLM, SamplingParams

    manifest = json.loads((args.tasks / "tasks.json").read_text())
    names = [n for n in manifest if not args.only or n in args.only]
    large_tools.HARNESS = getattr(args, "harness", "v2")
    for name, default in (("max_active", None), ("max_model_len", MAX_MODEL_LEN), ("gpu_mem", 0.9), ("kv_tokens", None)):
        if not hasattr(args, name):  # older callers
            setattr(args, name, default)
    llm = LLM(args.model, dtype="half", tensor_parallel_size=args.tp, gpu_memory_utilization=args.gpu_mem,
              enable_prefix_caching=True, max_model_len=args.max_model_len, seed=0)
    tok = llm.get_tokenizer()
    enc = lambda text: tok.encode(text, add_special_tokens=False)
    vocab = tok.get_vocab()
    stop_ids = {vocab["<|im_end|>"], vocab["<|endoftext|>"]}
    think_close = vocab["</think>"]
    force_ids = enc(FORCE_TEXT)
    large = args.toolset == "large"
    system = large_tools.system_text() if large else system_text()
    base_system = lambda arm: large_tools.system_text(edit_lines="W" in arm) if large else system
    tool_runner = large_tools.run_tool if large else run_tool
    max_steps = args.max_steps or (large_tools.MAX_STEPS if large else MAX_STEPS)
    max_new = large_tools.MAX_NEW if large else MAX_NEW
    late_steps = getattr(args, "late_steps", None) or X_STEPS_LEFT  # X and Y: steps left that count as late
    sys_lens = {}

    def sys_len_of(arm):
        if arm not in sys_lens:
            sys_lens[arm] = len(enc(arm_system(base_system(arm), arm)))
        return sys_lens[arm]

    def make_params(n, seed):
        params = SamplingParams(temperature=0.6, top_p=0.95, top_k=20, max_tokens=n, seed=seed, stop_token_ids=sorted(stop_ids))
        try:  # only the final output of each request is needed
            from vllm.sampling_params import RequestOutputKind
            params.output_kind = RequestOutputKind.FINAL_ONLY
        except (ImportError, AttributeError):
            pass
        return params

    try:
        engine = ContinuousEngine(llm)
        engine.engine.has_unfinished_requests()
        mode = "continuous"
    except AttributeError:
        engine, mode = BatchEngine(llm), "batch"
    sched = Scheduler(engine, make_params, stop_ids, think_close, force_ids, max_new)
    args.work.mkdir(parents=True, exist_ok=True)
    episodes = [Episode(t, manifest[t]["issue"], s, a, args.tasks, args.work) for s in args.seeds for t in names for a in args.arms]
    for e in episodes:
        e.nudges, e.escalated, e.failed_runs, e.breaks, e.signals = 0, False, 0, [], 0
        e.pause_pending, e.pause_requests = False, 0
    if large:
        for e in episodes:
            e.messages = [{"role": "user", "content": large_tools.first_message(manifest[e.task])}]
    for e in episodes:
        if "K" in e.arm:
            e.messages[0]["content"] = attach_named(e.messages[0]["content"], e.workdir, large)
    started, finished, active, closing = time.time(), [], [], []

    def advance(e):
        step = len(e.calls) + 1
        if step > max_steps:
            finish(e, "max_steps")
            return
        text, (a_start, a_end) = render_arm(e.messages, e.arm, arm_system(base_system(e.arm), e.arm))
        budget = arm_budget(e.arm, e.escalated)
        turn_end = len(text)  # the end of the last input turn, where a provider's cache breakpoint would sit
        if budget == 0:
            text += EMPTY_THINK
        ids = enc(text)
        if len(ids) + max_new > args.max_model_len:
            finish(e, "context_limit")
            return
        # cache entries: the last assistant message's start and end, and (harness v3, non-thinking request) the prompt before
        # its empty think block, which the next prompt no longer repeats
        marks = (a_start, a_end) + ((turn_end,) if budget == 0 and large_tools.HARNESS == "v3" else ())
        span = tuple(len(enc(text[:p])) if p is not None else None for p in marks)
        seed = arm_seed(e.task, e.seed, step, e.arm, args.null_from)
        key = (hashlib.sha256(json.dumps(ids).encode()).hexdigest(), seed, budget)
        sched.request(key, ids, seed, budget, lambda new, forced: on_output(e, step, ids, span, new, forced, budget == 0))

    def on_output(e, step, ids, span, new, did_force, no_think=False):
        reasoning, content = split_output(tok.decode(new))
        e.prompts.append(ids)
        e.spans.append(span)
        e.outputs.append(len(new))
        e.messages.append({"role": "assistant", "reasoning": reasoning, "content": content} |
                          ({"empty_think": True} if no_think else {}))
        tool_calls = TOOL_CALL.findall(content)
        thinking = 0 if no_think else (new.index(think_close) if think_close in new else len(new))
        record = {"step": step, "prompt_tokens": len(ids), "output_tokens": len(new), "capped_chars": 0, "cap_naive_tokens": 0,
                  "thinking_tokens": thinking, "no_think": no_think,
                  "forced_think_close": did_force, "retry_step": e.failed_test_seen, "tools": [], "result_tokens": {}}
        order = large_tools.execution_order(tool_calls) if large else list(range(len(tool_calls)))
        outs = {}
        for i in order:  # run in execution order (replace_lines bottom-up), report in call order
            refused = guard_refusal(tool_calls[i]) if "G" in e.arm else None
            if refused:
                e.counters["guard_refusals"] = e.counters.get("guard_refusals", 0) + 1
            name, full = refused or tool_runner(tool_calls[i], e.workdir, e.runner, e.counters)
            outs[i] = (name, full, name == "run_tests" and e.counters["last_test_passed"] is False)
        if "V" in e.arm:  # verify on change: one harness test run after the reply's last successful change
            changed = [i for i in order if outs[i][0] in CHANGE_TOOLS and not outs[i][1].startswith("Error")]
            if changed and not any(outs[i][0] == "run_tests" for i in order[order.index(changed[-1]) + 1:]):
                _, test_out = tool_runner(RUN_TESTS_CALL, e.workdir, e.runner, e.counters)
                test_out = compact_report(test_out)
                e.counters["test_runs"] -= 1  # a harness run, counted apart from the agent's own runs
                e.counters["auto_test_runs"] = e.counters.get("auto_test_runs", 0) + 1
                last = max(changed)  # attached to the reply's last change in call order
                name, full, failed = outs[last]
                outs[last] = (name, full + AUTO_TEST_HEADER + test_out, failed or e.counters["last_test_passed"] is False)
                record["auto_test_tokens"] = len(enc(AUTO_TEST_HEADER + test_out))
        for i in range(len(tool_calls)):
            name, full, failed = outs[i]
            result = ingest(full, e.arm)
            record["capped_chars"] += len(full) - len(result)
            if large:  # tokens a cap would remove from this result with no change in behaviour (the replay's credit)
                record["cap_naive_tokens"] += len(enc(full)) - len(enc(large_tools.cap_result(full)))
            record["tools"].append(name)
            record["result_tokens"][name] = record["result_tokens"].get(name, 0) + len(enc(result))
            e.messages.append({"role": "tool", "content": result})
            if failed:
                e.failed_test_seen = True
                e.failed_runs += 1
            if failed or full.startswith("Error"):
                e.signals += 1
        e.calls.append(record)
        late = step >= max_steps - late_steps and not e.counters.get("last_test_passed")
        if "X" in e.arm and not e.escalated and (e.signals >= FAIL_ESCALATE or late) and tool_calls:
            e.escalated = True  # as for F: a thinking change after a tool-result turn is charged as a cache break
            e.breaks.append(len(e.prompts))
            record["escalated_after"] = True
        if "F" in e.arm and not e.escalated and e.failed_runs >= FAIL_ESCALATE:
            # the next request runs with the full budget; a thinking change after tool results breaks the messages cache
            e.escalated = True
            e.breaks.append(len(e.prompts))
            record["escalated_after"] = True
        if "Y" in e.arm and not tool_calls and e.pause_pending:
            # the pause was answered without a tool call: a new user turn, where the full budget applies (cache-safe)
            e.pause_pending = False
            if tests_pass(e):
                finish(e, "no_tool_call")
                return
            e.escalated = True
            e.messages.append({"role": "user", "content": CONTINUE_TEXT})
            record["escalated_after"] = record["pause_answered"] = True
            advance(e)
            return
        if "Y" in e.arm and tool_calls and not e.escalated:
            passed = e.counters.get("last_test_passed")
            due = (e.signals >= FAIL_ESCALATE or step >= max_steps - late_steps) and not passed
            if e.pause_requests < PAUSE_REQUESTS and (due or e.pause_pending):
                e.pause_requests += 1
                e.pause_pending = True
                e.messages.append({"role": "user", "content": PAUSE_TEXT})
                record["pause_request"] = True
            else:
                e.pause_pending = False
        hook_limit = max(args.stop_hook, HOOK_NUDGES if "H" in e.arm else 0)
        if not tool_calls and e.nudges < hook_limit and not tests_pass(e):
            # Stop hook (as a client hook would): the agent stopped while the tests fail, so it is told to continue
            e.nudges += 1
            e.escalated = e.escalated or "H" in e.arm
            e.messages.append({"role": "user", "content": STOP_HOOK_TEXT})
            record["stop_hook"] = True
            advance(e)
        elif not tool_calls:
            finish(e, "no_tool_call")
        else:
            advance(e)

    def tests_pass(e):
        done = subprocess.run([sys.executable, str(e.runner), str(e.workdir)], capture_output=True, text=True, timeout=60)
        return done.returncode == 0

    pending = list(episodes)  # not started yet, in (seed, task, arm) order, so a pair's arms start together

    def kv_room():
        # with --kv-tokens: admit while the active episodes' latest contexts (plus room for the next) fit in 90% of the pool
        if not args.kv_tokens:
            return True
        live = [e for e in active if not e.done]
        used = sum((len(e.prompts[-1]) if e.prompts else NEW_EPISODE_TOKENS) + STEP_GROWTH for e in live)
        return not live or used + NEW_EPISODE_TOKENS + STEP_GROWTH <= 0.9 * args.kv_tokens

    def start_more():
        # admission control: at most --max-active episodes hold KV at once (beyond the pool, requests only preempt each other)
        while (pending and not closing and sum(not e.done for e in active) < (args.max_active or len(episodes))
               and kv_room()):
            e = pending.pop(0)
            active.append(e)
            advance(e)

    def finish(e, reason, incomplete=False):
        e.done, e.stop_reason = True, reason
        finished.append(e)
        write_result(e, incomplete)
        start_more()

    def write_result(e, incomplete):
        sys_len = sys_len_of(e.arm)
        rows = simulate(e.prompts, e.spans, e.outputs, sys_len, set(e.breaks))
        shutil.copy(args.tasks / e.task / "test_solution.py", e.workdir / "test_solution.py")
        check = subprocess.run([sys.executable, str(e.runner), str(e.workdir)], capture_output=True, text=True, timeout=60)
        expected = {n: sum(r["written"] + r["out"] + p * max(0, r["read"] - sys_len) for r in rows) for n, p in MISS_RATES.items()}
        result = {"task": e.task, "seed": e.seed, "arm": e.arm, "model": args.label, "accepted": check.returncode == 0,
                  "accepted_source": "run_tests.py on the GPU machine (finalize re-checks with carpool)",
                  "incomplete": incomplete, "seconds": round(time.time() - started, 1),
                  "steps": len(e.calls), "stop_reason": e.stop_reason, "reached_step_3": len(e.calls) >= 3,
                  "u_p0": sum(r["written"] + r["out"] for r in rows), "expected_u": expected,
                  "output_tokens": sum(e.outputs), "thinking_tokens": sum(c["thinking_tokens"] for c in e.calls),
                  "forced": sum(c["forced_think_close"] for c in e.calls), "retry_steps": sum(c["retry_step"] for c in e.calls),
                  "test_runs": e.counters["test_runs"], "stop_hook_nudges": e.nudges, "escalated": e.escalated,
                  "failed_test_runs": e.failed_runs, "cache_breaks": e.breaks,
                  "auto_test_runs": e.counters.get("auto_test_runs", 0),
                  "auto_test_tokens": sum(c.get("auto_test_tokens", 0) for c in e.calls),
                  "retrieval_tokens": sum(c["result_tokens"].get("read_file", 0) + c["result_tokens"].get("search", 0)
                                          for c in e.calls),
                  "capped_chars": sum(c["capped_chars"] for c in e.calls), "toolset": args.toolset,
                  "cap_naive_tokens": sum(c["cap_naive_tokens"] for c in e.calls),
                  "verification_tokens": sum(c["result_tokens"].get("run_tests", 0) for c in e.calls),
                  "unparsed_calls": sum(c["tools"].count("unparsed") for c in e.calls),
                  "harness": large_tools.HARNESS, "repaired_calls": e.counters.get("repaired_calls", 0),
                  "tolerant_edits": e.counters.get("tolerant_edits", 0), "failure_signals": e.signals,
                  "no_think_steps": sum(c.get("no_think", False) for c in e.calls),
                  "escalated_at_step": next((c["step"] for c in e.calls if c.get("escalated_after") or c.get("stop_hook")), None),
                  "pause_requests": e.pause_requests, "guard_refusals": e.counters.get("guard_refusals", 0),
                  "calls": e.calls, "cache": rows}
        (e.dir / "result.json").write_text(json.dumps(result, indent=1) + "\n")
        (e.dir / "messages.json").write_text(json.dumps(e.messages, indent=1) + "\n")

    start_more()
    last_report = time.time()
    while len(finished) < len(episodes):
        if args.deadline_s and time.time() - started > args.deadline_s:
            # out of time: record what is unfinished as incomplete (the report drops any pair with an incomplete arm)
            closing.append(True)
            for e in episodes:
                if not e.done:
                    finish(e, "deadline", incomplete=True)
            break
        if not sched.pump() and not sched.inflight:
            raise RuntimeError("scheduler idle with unfinished episodes")
        if time.time() - last_report > 60:
            last_report = time.time()
            print(json.dumps({"elapsed_s": round(time.time() - started), "finished": len(finished), "of": len(episodes),
                              "inflight": len(sched.inflight), "mode": mode}), flush=True)
    (args.work / "run_log.json").write_text(json.dumps({"model": args.label, "mode": mode, "arms": args.arms,
                                                        "toolset": args.toolset, "null_from": args.null_from,
                                                        "incomplete": sum(e.stop_reason == "deadline" for e in episodes),
                                                        "seconds": round(time.time() - started, 1)}, indent=1) + "\n")


KERNEL = '''import base64, io, json, os, subprocess, sys, tarfile, time
KERNEL_START = time.time()
SRC = "/tmp/src"
tarfile.open(fileobj=io.BytesIO(base64.b64decode(BUNDLE)), mode="r:gz").extractall(SRC)
print(subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader", shell=True, capture_output=True,
                     text=True).stdout, flush=True)
t = time.time()
subprocess.run(VLLM_INSTALL, shell=True)
print("install_s", round(time.time() - t, 1), flush=True)
for model in SMOKE:  # load-and-decode check of another model (KV cache size and throughput appear in the log)
    try:
        subprocess.run([sys.executable, "-c", SMOKE_CODE, model], cwd=SRC, timeout=1500)
    except subprocess.TimeoutExpired:
        print("smoke timeout", model, flush=True)
for k, (model, tp, label, tasks) in enumerate(JOBS):
    work = "/tmp/runs-" + label
    # time left, shared equally by the jobs not yet run; margin: model load is inside the run, packing is after it
    left = (SESSION_S - (time.time() - KERNEL_START) - 1200) / (len(JOBS) - k)
    cmd = lambda tp, left: [sys.executable, "-m", "bench.optimizer_lab.gpu_arms", "run", "--model", model, "--tp", str(tp),
                            "--deadline-s", str(max(600, left)),
                            "--label", label, "--tasks", tasks, "--seeds", *map(str, SEEDS), "--arms", *ARMS,
                            "--toolset", TOOLSET, "--null-from", str(NULL_FROM), "--work", work, *EXTRA]
    done = subprocess.run(cmd(tp, left), cwd=SRC)
    print(label, "exit", done.returncode, flush=True)
    if os.path.isdir(work):
        try:
            sys.path.insert(0, SRC)
            from bench.optimizer_lab.gpu_arms import summarize
            print("summary", label, json.dumps(summarize(work)), flush=True)
        except Exception as exc:
            print("summary failed", label, exc, flush=True)
    if done.returncode != 0 and tp > 1 and not os.path.isdir(work):  # tensor parallel failed before any episode: one GPU
        left = (SESSION_S - (time.time() - KERNEL_START) - 1200) / (len(JOBS) - k)
        done = subprocess.run(cmd(1, left), cwd=SRC)
        print(label, "retry tp 1 exit", done.returncode, flush=True)
    if os.path.isdir(work):
        with tarfile.open(f"/kaggle/working/{label}.tar.gz", "w:gz") as out:
            out.add(work, arcname=label)
'''


SMOKE_CODE = '''import sys, time
from vllm import LLM, SamplingParams
from vllm.inputs import TokensPrompt
t = time.time()
llm = LLM(sys.argv[1], dtype="half", max_model_len=20480, gpu_memory_utilization=0.9, enable_prefix_caching=True, seed=0)
print("smoke_load_s", sys.argv[1], round(time.time() - t, 1), flush=True)
tok = llm.get_tokenizer()
ids = tok.encode("<|im_start|>user\\nWrite a Python function that merges two sorted lists, then tests for it.<|im_end|>\\n"
                 "<|im_start|>assistant\\n", add_special_tokens=False)
t = time.time()
outs = llm.generate([TokensPrompt(prompt_token_ids=ids)] * 32, SamplingParams(max_tokens=512, temperature=0.6, seed=1), use_tqdm=False)
n = sum(len(o.outputs[0].token_ids) for o in outs)
print("smoke_decode", sys.argv[1], n, "tokens", round(time.time() - t, 1), "s", flush=True)
'''


def summarize(work):
    """One line per finished job for the live log (outputs download only when a kernel ends): per arm, episodes, accepted
    (GPU-machine check), U at p = 0 per accepted, thinking per episode, and paired regressions/improvements against A."""
    runs = {}
    for f in Path(work).glob("*/result.json"):
        r = json.loads(f.read_text())
        if not r.get("incomplete"):
            runs[(r["task"], r["seed"], r["arm"])] = r
    arms = sorted({k[2] for k in runs})
    out = {}
    for arm in arms:
        rs = [r for k, r in runs.items() if k[2] == arm]
        acc = sum(r["accepted"] for r in rs)
        pairs = [(runs[(t, s, "A")], r) for (t, s, a), r in runs.items() if a == arm and (t, s, "A") in runs]
        out[arm] = {"episodes": len(rs), "accepted": acc, "u_per_accepted": round(sum(r["u_p0"] for r in rs) / acc, 1) if acc else None,
                    "thinking_per_episode": round(sum(r["thinking_tokens"] for r in rs) / len(rs), 1),
                    "regressions": sum(a["accepted"] and not x["accepted"] for a, x in pairs),
                    "improvements": sum(x["accepted"] and not a["accepted"] for a, x in pairs), "pairs": len(pairs)}
    return out


def bundle(args):
    repo = Path(__file__).resolve().parents[2]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in ("bench/optimizer_lab/local_paired.py", "bench/optimizer_lab/gpu_paired.py", "bench/optimizer_lab/gpu_arms.py",
                    "bench/optimizer_lab/large_tools.py", "bench/optimizer_lab/fixtures/bugfix",
                    "bench/optimizer_lab/fixtures/bugfix_large", "bench/optimizer_lab/fixtures/implement"):
            tar.add(repo / rel, arcname=rel, filter=lambda ti: None if "__pycache__" in ti.name else ti)
    jobs = [(j[0], int(j[1]), j[2], j[3] if len(j) > 3 else str(args.tasks)) for j in (x.split(",") for x in args.job)]
    extra = (["--stop-hook", str(args.stop_hook)] if args.stop_hook else []) + (["--max-steps", str(args.max_steps)] if args.max_steps else [])
    extra += ["--max-active", str(args.max_active)] if args.max_active else []
    extra += ["--kv-tokens", str(args.kv_tokens)] if args.kv_tokens else []
    extra += ["--max-model-len", str(args.max_model_len), "--gpu-mem", str(args.gpu_mem), "--harness", args.harness]
    extra += ["--late-steps", str(args.late_steps)] if args.late_steps else []
    args.out.write_text(f"BUNDLE = {base64.b64encode(buf.getvalue()).decode()!r}\nJOBS = {jobs!r}\nSEEDS = {list(args.seeds)!r}\n"
                        f"ARMS = {list(args.arms)!r}\nVLLM_INSTALL = {args.install!r}\nTASKS = {str(args.tasks)!r}\n"
                        f"TOOLSET = {args.toolset!r}\nNULL_FROM = {args.null_from!r}\nSESSION_S = {args.session_s!r}\n"
                        f"EXTRA = {extra!r}\nSMOKE = {list(args.smoke)!r}\nSMOKE_CODE = {SMOKE_CODE!r}\n" + KERNEL)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--model", required=True), r.add_argument("--tp", type=int, default=1), r.add_argument("--label", required=True)
    r.add_argument("--tasks", type=Path, required=True), r.add_argument("--seeds", type=int, nargs="+", default=[0])
    r.add_argument("--arms", nargs="+", default=["A", "C", "S", "E"]), r.add_argument("--only", nargs="*")
    r.add_argument("--work", type=Path, required=True)
    r.add_argument("--toolset", choices=("small", "large"), default="small"), r.add_argument("--null-from", type=int, default=3)
    r.add_argument("--stop-hook", type=int, default=0, help="times per episode a stop with failing tests is answered with "
                                                            "STOP_HOOK_TEXT (0: off)")
    r.add_argument("--max-steps", type=int, help="override the toolset's step limit")
    r.add_argument("--max-active", type=int, help="episodes in progress at once (default: all)")
    r.add_argument("--max-model-len", type=int, default=MAX_MODEL_LEN)
    r.add_argument("--kv-tokens", type=int, help="KV pool size from the vLLM log; admission keeps live contexts within it")
    r.add_argument("--gpu-mem", type=float, default=0.9)
    r.add_argument("--deadline-s", type=float, help="stop after this many seconds; unfinished episodes are written as incomplete")
    r.add_argument("--late-steps", type=int, help=f"X and Y escalate once this many steps remain without a passing test "
                   f"run (default {X_STEPS_LEFT})")
    r.add_argument("--harness", choices=("v1", "v2", "v3"), default="v2", help="v1: strict JSON and exact-match edits (runs "
                   "before 2026-12-09); v2: repaired JSON, whitespace-tolerant edits, errors naming lines (large_tools.run_tool); "
                   "v3: v2, and non-thinking turns are shown later without their empty think block")
    b = sub.add_parser("bundle")
    b.add_argument("--job", action="append", required=True, help="MODEL,TP,LABEL[,TASKS] (repeatable, run in order)")
    b.add_argument("--arms", nargs="+", required=True), b.add_argument("--seeds", type=int, nargs="+", required=True)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--install", default="pip install --progress-bar off vllm")
    b.add_argument("--tasks", default="bench/optimizer_lab/fixtures/bugfix")
    b.add_argument("--toolset", choices=("small", "large"), default="small"), b.add_argument("--null-from", type=int, default=3)
    b.add_argument("--stop-hook", type=int, default=0), b.add_argument("--max-steps", type=int)
    b.add_argument("--max-active", type=int), b.add_argument("--max-model-len", type=int, default=MAX_MODEL_LEN)
    b.add_argument("--gpu-mem", type=float, default=0.9), b.add_argument("--kv-tokens", type=int)
    b.add_argument("--smoke", action="append", default=[], help="model to load-and-decode check before the jobs")
    b.add_argument("--session-s", type=int, default=14400, help="the Kaggle session timeout the kernel will be pushed with")
    b.add_argument("--harness", choices=("v1", "v2", "v3"), default="v2"), b.add_argument("--late-steps", type=int)
    args = parser.parse_args()
    {"run": run, "bundle": bundle}[args.cmd](args)


if __name__ == "__main__":
    main()

"""Run paired, tool-using coding tasks with a total spending limit."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import runpy
import subprocess
import sys
import uuid
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from carpool.anthropic_cache import CACHE_CONVERSATION
from carpool.pricing import PriceTable
from carpool.proxy_policy import MESSAGES, ProxyPolicies, ProxyPolicy, transform_conversation
from carpool.qualification import REPORT_KIND, assessment, fingerprint, summarize
from carpool.serve import AnthropicUpstream, CarpoolServer, _json_object

# Import the sibling script even when Python runs in isolated mode.
traffic = runpy.run_path(str(Path(__file__).with_name("dev_traffic.py")))
edits = runpy.run_path(str(Path(__file__).with_name("dev_edits.py")))
answer_usage = traffic["answer_usage"]
UPSTREAM = traffic["UPSTREAM"]
WORKFLOW = "dev-review"
PLAN = "tool-context:0.65"
MODEL = "claude-sonnet-5-5"
MAX_OUTPUT = 384
MAX_TURNS = 4
MAX_AGENT_TURNS = 9
MAX_AGENT_OUTPUT = 1536
READ = {"name": "Read", "description": "Read the specified repository file with original line numbers.",
        "input_schema": {"type": "object", "properties": {"file_path": {"type": "string"},
                                                          "offset": {"type": "integer", "minimum": 1},
                                                          "limit": {"type": "integer", "minimum": 1}},
                         "required": ["file_path"]}}


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, maximum, price):
        self.maximum = maximum
        self.price = price
        self.used = 0.0
        self.calls = 0

    def reserve(self, client, body):
        fields = {k: body[k] for k in traffic["COUNT_FIELDS"] if k in body}
        count = client.messages.count_tokens(model=body["model"], messages=body["messages"], extra_body=fields).input_tokens
        high_input_rate = max(self.price.input, self.price.cache_write or self.price.input * 1.25, self.price.input * 2)
        estimate = (math.ceil(count * 1.1) * high_input_rate + body["max_tokens"] * self.price.output) / 1e6
        if self.used + estimate > self.maximum:
            raise BudgetExceeded
        self.used += estimate
        self.calls += 1
        return estimate

    def settle(self, estimate, cost):
        self.used += cost - estimate


class CheckedUpstream(AnthropicUpstream):
    """Verify the submitted body is the one preflighted for the budget."""
    expected = None
    forwarded = 0

    def open_request(self, path, data, headers, query=""):
        if path != MESSAGES or self.expected is None or _json_object(data) != self.expected:
            raise OSError("request differs from its preflight")
        self.expected = None
        self.forwarded += 1
        return super().open_request(path, data, headers, query)


def load_suite(path, roots):
    suite = json.loads(path.read_text(encoding="utf-8"))
    sources = {}
    for alias, repo in suite["repositories"].items():
        if alias not in roots:
            raise ValueError(f"supply --repo {alias}=PATH")
        sha = subprocess.check_output(["git", "-C", roots[alias], "rev-parse", repo["commit"]], text=True).strip()
        if sha != repo["commit"]:
            raise ValueError(f"{alias}: expected the pinned public commit")
        sources[alias] = repo["name"]
    for row in suite["tasks"]:
        alias = row["repo"]
        row["repository"] = sources[alias]
        fixture = None
        if "repair" in row:
            fixture = edits["REPAIRS"][row["repair"]]
        elif "verify" in row:
            fixture = edits["VERIFICATIONS"][row["verify"]]
        if fixture is not None:
            if fixture.path not in row.get("files", []):
                raise ValueError(f"task {row['id']} must include {fixture.path}")
            row["fixture"] = fixture, roots[alias], suite["repositories"][alias]["commit"]
        files = {}
        for name in row.get("files", []):
            if not re.fullmatch(r"(?:[\w.-]+/)*[\w.-]+\.py", name) or ".." in name.split("/"):
                raise ValueError("a benchmark file must name a Python source in its pinned repository")
            raw = subprocess.check_output(["git", "-C", roots[alias], "show", f"{suite['repositories'][alias]['commit']}:{name}"])
            text = raw.decode("utf-8")
            files[name] = edits["numbered"](text)
        row["source"] = files
    ids = [row["id"] for row in suite["tasks"]]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("task identifiers must be unique and nonempty")
    return suite["tasks"]


def answer_object(text):
    text = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    try:
        got = json.loads(fenced[1] if fenced else text)
    except ValueError:
        return None
    return got if isinstance(got, dict) else None


def answer_passes(text, expected):
    got = answer_object(text)
    if not isinstance(got, dict) or set(got) != set(expected):
        return False
    for name, options in expected.items():
        value = got[name]
        if isinstance(value, str):
            value = value.strip().strip("`").removesuffix("()")
        if not any(answer_matches(value, want) for want in options):
            return False
    return True


def answer_matches(value, expected):
    if type(value) is not type(expected):
        return False
    if not isinstance(value, str):
        return value == expected
    value, expected = value.casefold().strip(), expected.casefold().strip()
    if value == expected:
        return True
    # Accept a bare symbol or the same symbol qualified by its module or class.
    return (re.fullmatch(r"[a-z_]\w*", expected) is not None
            and re.fullmatch(r"(?:[a-z_]\w*\.)+" + re.escape(expected), value) is not None)


def initial_body(task, tag, model, thinking, plan):
    # Distinct fixed-length tags before the cache markers isolate cold sessions without changing the user task.
    context = f"Evaluation session {tag}. Complete the developer task."
    if "repair" in task:
        context += " The checkout contains one planted literal regression. Read the file, make the targeted Edit, "
        context += "then call Test. Once the checks pass, give a short summary. Use a valid Python literal in the Edit."
    elif "verify" in task:
        context += " Read the source, then use Test to independently check its behavior. "
        context += "Report the outcome after seeing the test result."
    else:
        context += " Return a JSON object with exactly these keys: " + ", ".join(task["expect"]) + "."
        context += " Give bare names or tokens, numbers, or booleans. Keep file or class prefixes out of bare names."
    if "fixture" in task:
        context += ' Begin the final response with "Checks passed" if the test succeeds.'
    tools = []
    if task["source"]:
        context += " Inspect these repository files before answering: " + ", ".join(task["source"]) + "."
        context += " You can request the complete files in the same step."
        tools.append(READ)
    if "repair" in task:
        tools.append(edits["EDIT"])
    if "fixture" in task:
        tools.append(edits["TEST"])
    types = {str: "string", bool: "boolean", int: "integer", float: "number"}
    properties = {name: {"type": types[type(options[0])]} for name, options in task.get("expect", {}).items()}
    schema = {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}
    output = {"effort": "medium"}
    if properties:
        output["format"] = {"type": "json_schema", "schema": schema}
    user = {"type": "text", "text": task["prompt"]}
    if plan != CACHE_CONVERSATION:
        user["cache_control"] = {"type": "ephemeral"}
    body = {"model": model, "max_tokens": MAX_AGENT_OUTPUT if thinking == "adaptive" else MAX_OUTPUT,
            "stream": True, "output_config": output, "thinking": {"type": thinking},
            "system": context, "messages": [{"role": "user", "content": [user]}]}
    if task.get("client_cache_mode") == "breakpoints":
        body["system"] = [{"type": "text", "text": context, "cache_control": {"type": "ephemeral"}}]
    elif task.get("client_cache"):
        body["cache_control"] = {"type": "ephemeral"}
    if tools:
        body["tools"] = tools
    return body


def tool_results(message, files, read, edit_session, cache_results):
    results = []
    for block in message.content:
        if block.type != "tool_use":
            continue
        name = block.input.get("file_path") if isinstance(block.input, dict) else None
        if block.name == "Read" and isinstance(name, str) and name in files:
            content = edit_session.read() if edit_session and edit_session.repair.path == name else files[name]
            offset, limit = block.input.get("offset", 1), block.input.get("limit")
            lines = content.split("\n")
            valid = (type(offset) is int and 1 <= offset <= len(lines)
                     and (limit is None or type(limit) is int and limit > 0))
            if valid:
                read.add(name)
                stop = offset - 1 + limit if limit is not None else None
                content = "\n".join(lines[offset - 1:stop])
            else:
                content = "The requested line range is unavailable."
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": not valid})
        elif edit_session and block.name == "Edit" and isinstance(block.input, dict):
            ok = edit_session.edit(block.input)
            content = "Applied the edit." if ok else "Edit rejected. Check the numbered source and the Python literal."
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": not ok})
        elif edit_session and block.name == "Test":
            ok = edit_session.test()
            content = "Behavioral checks passed." if ok else "Behavioral checks failed. The requested behavior is still broken."
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": not ok})
        else:
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": "Unavailable file or tool.", "is_error": True})
    if results and cache_results:
        results[-1]["cache_control"] = {"type": "ephemeral"}
    return results


def assistant_history(message):
    history = []
    for block in message.content:
        if block.type == "text":
            if block.text.strip():
                history.append({"type": "text", "text": block.text})
        elif block.type == "tool_use":
            history.append({"type": "tool_use", "id": block.id, "name": block.name, "input": block.input})
        else:
            history.append(block.model_dump(exclude_none=True))
    return history


def session(client, direct, task, prefix, args, budget, work, policy=None, upstream=None, review=None, arm="baseline"):
    from anthropic import APIError

    body = initial_body(task, prefix, args.model, args.thinking, args.plan)
    final_output = body["output_config"]
    edit_session = edits["EditSession"](*task["fixture"], work) if "fixture" in task else None
    usage, read = [], set()
    signed_replays = 0
    changed = False
    passed = False
    error = None
    outcome = "turn limit"
    for _ in range(MAX_AGENT_TURNS if args.thinking == "adaptive" else MAX_TURNS):
        # A client-controlled moving breakpoint can retain the history across tool calls.
        marker = body["messages"][-1]["content"][-1] if task.get("client_cache_mode") == "breakpoints" else None
        if marker is not None:
            marker["cache_control"] = {"type": "ephemeral"}
        # Require the evidence the task calls for before allowing a final answer. A model can
        # ask for several files together or choose the order in which it inspects them.
        if read != set(task["source"]):
            if args.thinking == "disabled" and edit_session is None:
                body["tool_choice"] = {"type": "any"}
            body["output_config"] = {"effort": final_output["effort"]}
        else:
            body.pop("tool_choice", None)
            body["output_config"] = final_output
        actual = transform_conversation(MESSAGES, body, policy)[0] if policy else body
        changed |= actual != body
        try:
            reserved = budget.reserve(direct, actual)
        except APIError as exc:
            error = f"token count {type(exc).__name__}"
            if review is not None:
                review.write(json.dumps({"task": task["id"], "arm": arm, "error": str(exc)}) + "\n")
            break
        if upstream is not None:
            upstream.expected = actual
        try:
            with client.messages.stream(model=args.model, messages=body["messages"], max_tokens=body["max_tokens"],
                                        extra_body=body) as stream:
                response = stream.get_final_message()
        except APIError as exc:
            # Keep the entire reservation when usage is unavailable.
            error = f"generation {type(exc).__name__}"
            if review is not None:
                review.write(json.dumps({"task": task["id"], "arm": arm, "error": str(exc)}) + "\n")
            break
        used = answer_usage(response, budget.price)
        usage.append(used)
        budget.settle(reserved, used["cost_usd"])
        if marker is not None:
            marker.pop("cache_control")
        signed_replays += any(isinstance(block, dict) and block.get("type") == "thinking" and block.get("signature")
                              for turn in body["messages"] if turn["role"] == "assistant" for block in turn["content"])
        blocks = tool_results(response, task["source"], read, edit_session, args.plan != CACHE_CONVERSATION)
        if not blocks:
            text = "".join(b.text for b in response.content if b.type == "text")
            if review is not None:
                review.write(json.dumps({"task": task["id"], "arm": arm, "answer": text}) + "\n")
                review.flush()
            if response.stop_reason != "end_turn":
                outcome = "incomplete response"
            elif read != set(task["source"]):
                outcome = "missing required read"
            elif edit_session is not None:
                confirmed = text.strip().lstrip("*").casefold().startswith("checks passed")
                passed = edit_session.passed and confirmed and ("repair" not in task or edit_session.edited)
                outcome = "behavioral checks passed" if passed else "behavioral checks failed"
            else:
                passed = answer_passes(text, task["expect"])
                outcome = "checked answer" if passed else "answer check failed"
            break
        body["messages"].extend([{"role": "assistant", "content": assistant_history(response)},
                                 {"role": "user", "content": blocks}])
    return {"passed": passed, "changed": changed, "calls": len(usage), "error": error, "outcome": outcome,
            "cost_usd": round(sum(u["cost_usd"] for u in usage), 8),
            "signed_replays": signed_replays,
            "input_tokens": sum(u["input_tokens"] for u in usage),
            "output_tokens": sum(u["output_tokens"] for u in usage),
            "cache_hit_calls": sum(u["cache_reads"] > 0 for u in usage),
            "cache_reads": sum(u["cache_reads"] for u in usage), "cache_writes": sum(u["cache_writes"] for u in usage)}


def write_report(path, report):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def live(tasks, suite_hash, args):
    from anthropic import Anthropic

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ValueError("set ANTHROPIC_API_KEY for the test workspace")
    if os.environ.get("CARPOOL_KILL_SWITCH", "") not in ("", "0"):
        raise ValueError("clear CARPOOL_KILL_SWITCH for the trial")
    prices = PriceTable.load(args.prices)
    price = prices.get(args.model)
    if price is None or any(v is not None and (not math.isfinite(v) or v < 0)
                            for v in (price.input, price.output, price.cache_read, price.cache_write)):
        raise ValueError("supply valid current model rates")
    budget = Budget(args.max_usd, price)
    trial = ProxyPolicy(args.workflow, args.model, args.plan)
    report = {"kind": REPORT_KIND, "mode": "live", "complete": False, "suite_sha256": suite_hash,
              "path": MESSAGES, "upstream": UPSTREAM, "model": args.model, "plan": args.plan, "workflow": args.workflow,
              "thinking": args.thinking, "price_source": prices.source, "client_cache_mode": args.client_cache,
              "fingerprint": fingerprint(args.workflow, args.model, args.plan, MESSAGES, UPSTREAM),
              "tasks": []}
    # Reserve the destination before any spend, including resumed attempts after an interrupted run.
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(report, f)
    with ExitStack() as stack:
        work = stack.enter_context(TemporaryDirectory())
        direct = stack.enter_context(Anthropic(api_key=key, base_url=UPSTREAM.removesuffix("/v1"),
                                               max_retries=0, timeout=60))
        review = stack.enter_context(traffic["private_file"](args.review)) if args.review else None
        config = Path(work) / "trial.json"
        config.write_text(json.dumps({"trial": True, "default_workflow": args.workflow,
                                      "policies": {args.workflow: {"model": args.model, "plan": args.plan}}}))
        upstream = CheckedUpstream(UPSTREAM, timeout=60)
        with CarpoolServer(upstream, policies=ProxyPolicies(config)) as proxy:
            with Anthropic(api_key=key, base_url=proxy.url.removesuffix("/v1"), max_retries=0, timeout=60) as optimized:
                nonce = uuid.uuid4().hex[:8]
                for i, task in enumerate(tasks):
                    result = {"task": task["id"], "category": task["category"], "repository": task["repository"],
                              "client_cache": task.get("client_cache", False)}
                    # Alternate which arm goes first while isolating the provider cache by session.
                    arms = [("baseline", direct, None, None), ("candidate", optimized, trial, upstream)]
                    if i % 2:
                        arms.reverse()
                    try:
                        for label, client, plan, checked in arms:
                            worktree = Path(work) / f"{i:02d}-{label}"
                            result[label] = session(client, direct, task, f"{nonce}-{i:02d}-{label[0]}", args,
                                                    budget, worktree, plan, checked, review, label)
                    except BudgetExceeded:
                        report["stop_reason"] = "spending limit"
                        break
                    report["tasks"].append(result)
                    report["calls"] = budget.calls
                    report["budget_used_usd"] = round(budget.used, 8)
                    write_report(args.out, report)
                    print(f"{task['id']}: {result['baseline']['passed']}/{result['candidate']['passed']} "
                          f"changed={result['candidate']['changed']} spent=${budget.used:.3f}", file=sys.stderr, flush=True)
                    if any(result[a]["error"] for a in ("baseline", "candidate")):
                        report["stop_reason"] = "provider call failed"
                        break
    report["calls"] = budget.calls
    report["budget_used_usd"] = round(budget.used, 8)
    report["proxy_forwarded"] = upstream.forwarded
    report["proxy_policy_requests"] = proxy.carpooler.snapshot()["policy_requests"]
    report["complete"] = len(report["tasks"]) == len(tasks) and "stop_reason" not in report
    passed, reasons, summary = assessment(report)
    report.update(qualified=passed, reasons=reasons, summary=summary or summarize([row for row in report["tasks"]
                  if all(row[a]["calls"] > 0 for a in ("baseline", "candidate"))]))
    write_report(args.out, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path, nargs="+")
    parser.add_argument("--repo", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--plan", choices=(PLAN, CACHE_CONVERSATION), default=PLAN)
    parser.add_argument("--workflow")
    parser.add_argument("--client-cache", choices=("automatic", "breakpoints"),
                        help="give every arm the same existing Anthropic cache policy")
    parser.add_argument("--prices", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--review", type=Path, help="optional private JSONL of final answers")
    parser.add_argument("--yes", action="store_true", help="make paid model calls")
    parser.add_argument("--max-usd", type=float)
    args = parser.parse_args(argv)
    args.thinking = "adaptive" if args.plan == CACHE_CONVERSATION else "disabled"
    args.workflow = args.workflow or ("dev-agent" if args.plan == CACHE_CONVERSATION else WORKFLOW)
    try:
        if args.client_cache and args.plan != CACHE_CONVERSATION:
            raise ValueError("--client-cache requires --plan cache-conversation")
        roots = dict(value.split("=", 1) for value in args.repo)
        tasks = [task for suite in args.suite for task in load_suite(suite, roots)]
        if len({task["id"] for task in tasks}) != len(tasks):
            raise ValueError("task identifiers must be unique across suites")
        if args.client_cache:
            for task in tasks:
                task.update(client_cache=True, client_cache_mode=args.client_cache)
        digest = hashlib.sha256(b"\0".join(suite.read_bytes() for suite in args.suite)).hexdigest()
        if not args.yes:
            print(json.dumps({"mode": "plan", "model": args.model, "tasks": len(tasks), "client_cache_mode": args.client_cache,
                              "categories": sorted({t["category"] for t in tasks}),
                              "max_calls": 2 * len(tasks) * (MAX_AGENT_TURNS if args.thinking == "adaptive" else MAX_TURNS),
                              "suite_sha256": digest}, indent=2))
            return 0
        if args.out is None or args.prices is None or args.max_usd is None or not math.isfinite(args.max_usd) or args.max_usd <= 0:
            raise ValueError("paid runs require --out, --prices and a positive --max-usd")
        report = live(tasks, digest, args)
        print(json.dumps({k: report[k] for k in ("complete", "qualified", "calls", "budget_used_usd", "summary", "reasons")}, indent=2))
        return 0 if report["complete"] else 2
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"dev workflows: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

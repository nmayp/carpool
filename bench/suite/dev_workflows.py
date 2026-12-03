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

from carpool.pricing import PriceTable
from carpool.proxy_policy import MESSAGES, ProxyPolicies, ProxyPolicy, transform_conversation
from carpool.qualification import REPORT_KIND, assessment, fingerprint, summarize
from carpool.serve import AnthropicUpstream, CarpoolServer, _json_object

# Import the sibling script even when Python runs in isolated mode.
traffic = runpy.run_path(str(Path(__file__).with_name("dev_traffic.py")))
answer_usage = traffic["answer_usage"]
UPSTREAM = traffic["UPSTREAM"]
WORKFLOW = "dev-review"
PLAN = "tool-context:0.65"
MODEL = "claude-sonnet-5-5"
MAX_OUTPUT = 384
MAX_TURNS = 4
READ = {"name": "Read", "description": "Read the specified repository file with original line numbers.",
        "input_schema": {"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]}}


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
        files = {}
        for name in row.get("files", []):
            if not re.fullmatch(r"(?:[\w.-]+/)*[\w.-]+\.py", name) or ".." in name.split("/"):
                raise ValueError("a benchmark file must name a Python source in its pinned repository")
            raw = subprocess.check_output(["git", "-C", roots[alias], "show", f"{suite['repositories'][alias]['commit']}:{name}"])
            text = raw.decode("utf-8")
            files[name] = "\n".join(f"{i}\t{s}" for i, s in enumerate(text.split("\n"), 1))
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


def initial_body(task, tag, model):
    # Distinct fixed-length tags before the cache markers isolate cold sessions without changing the user task.
    context = f"Evaluation session {tag}. Answer the developer task. Return a JSON object with exactly these keys: "
    context += ", ".join(task["expect"]) + ". Each value must be just the requested name, token, number, or boolean. "
    context += "Use bare identifiers without a file or class prefix. Give no explanation, markdown, or citation in the values."
    tools = []
    if task["source"]:
        context += " Inspect these repository files before answering: " + ", ".join(task["source"]) + "."
        context += " You can request the complete files in the same step."
        tools.append(READ)
    types = {str: "string", bool: "boolean", int: "integer", float: "number"}
    properties = {name: {"type": types[type(options[0])]} for name, options in task["expect"].items()}
    schema = {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}
    output = {"effort": "medium", "format": {"type": "json_schema", "schema": schema}}
    return {"model": model, "max_tokens": MAX_OUTPUT, "stream": True, "output_config": output,
            "thinking": {"type": "disabled"},
            "system": context, "messages": [{"role": "user", "content": [{"type": "text", "text": task["prompt"],
                                                                           "cache_control": {"type": "ephemeral"}}]}],
            **({"tools": tools} if tools else {})}


def tool_results(message, files, read):
    results = []
    for block in message.content:
        if block.type != "tool_use":
            continue
        name = block.input.get("file_path") if isinstance(block.input, dict) else None
        if block.name == "Read" and isinstance(name, str) and name in files:
            read.add(name)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": files[name]})
        else:
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": "Unavailable file or tool.", "is_error": True})
    if results:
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


def session(client, direct, task, prefix, model, budget, policy=None, upstream=None, review=None, arm="baseline"):
    from anthropic import APIError

    body = initial_body(task, prefix, model)
    final_output = body["output_config"]
    usage, read = [], set()
    changed = False
    passed = False
    error = None
    outcome = "turn limit"
    for _ in range(MAX_TURNS):
        # Require the evidence the task calls for before allowing a final answer. A model can
        # ask for several files together or choose the order in which it inspects them.
        if read != set(task["source"]):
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
            with client.messages.stream(model=model, messages=body["messages"], max_tokens=MAX_OUTPUT,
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
        blocks = tool_results(response, task["source"], read)
        if not blocks:
            text = "".join(b.text for b in response.content if b.type == "text")
            if review is not None:
                review.write(json.dumps({"task": task["id"], "arm": arm, "answer": text}) + "\n")
                review.flush()
            if response.stop_reason != "end_turn":
                outcome = "incomplete response"
            elif read != set(task["source"]):
                outcome = "missing required read"
            else:
                passed = answer_passes(text, task["expect"])
                outcome = "checked answer" if passed else "answer check failed"
            break
        body["messages"].extend([{"role": "assistant", "content": assistant_history(response)},
                                 {"role": "user", "content": blocks}])
    return {"passed": passed, "changed": changed, "calls": len(usage), "error": error, "outcome": outcome,
            "cost_usd": round(sum(u["cost_usd"] for u in usage), 8),
            "input_tokens": sum(u["input_tokens"] for u in usage),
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
    price = PriceTable.load(args.prices).get(args.model)
    if price is None or any(v is not None and (not math.isfinite(v) or v < 0)
                            for v in (price.input, price.output, price.cache_read, price.cache_write)):
        raise ValueError("supply valid current model rates")
    budget = Budget(args.max_usd, price)
    trial = ProxyPolicy(WORKFLOW, args.model, PLAN)
    report = {"kind": REPORT_KIND, "mode": "live", "complete": False, "suite_sha256": suite_hash,
              "path": MESSAGES, "upstream": UPSTREAM, "model": args.model, "plan": PLAN, "workflow": WORKFLOW,
              "fingerprint": fingerprint(WORKFLOW, args.model, PLAN, MESSAGES, UPSTREAM), "tasks": []}
    # Reserve the destination before any spend, including resumed attempts after an interrupted run.
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(report, f)
    with ExitStack() as stack:
        work = stack.enter_context(TemporaryDirectory())
        direct = stack.enter_context(Anthropic(api_key=key, base_url=UPSTREAM.removesuffix("/v1"),
                                               max_retries=0, timeout=60))
        review = stack.enter_context(traffic["private_file"](args.review)) if args.review else None
        config = Path(work) / "trial.json"
        config.write_text(json.dumps({"trial": True, "default_workflow": WORKFLOW,
                                      "policies": {WORKFLOW: {"model": args.model, "plan": PLAN}}}))
        upstream = CheckedUpstream(UPSTREAM, timeout=60)
        with CarpoolServer(upstream, policies=ProxyPolicies(config)) as proxy:
            with Anthropic(api_key=key, base_url=proxy.url.removesuffix("/v1"), max_retries=0, timeout=60) as optimized:
                nonce = uuid.uuid4().hex[:8]
                for i, task in enumerate(tasks):
                    result = {"task": task["id"], "category": task["category"], "repository": task["repository"]}
                    # Alternate which arm goes first while isolating the provider cache by session.
                    arms = [("baseline", direct, None, None), ("candidate", optimized, trial, upstream)]
                    if i % 2:
                        arms.reverse()
                    try:
                        for label, client, plan, checked in arms:
                            result[label] = session(client, direct, task, f"{nonce}-{i:02d}-{label[0]}", args.model,
                                                    budget, plan, checked, review, label)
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
    report["complete"] = len(report["tasks"]) == len(tasks) and "stop_reason" not in report
    passed, reasons, summary = assessment(report)
    report.update(qualified=passed, reasons=reasons, summary=summary or summarize([row for row in report["tasks"]
                  if all(row[a]["calls"] > 0 for a in ("baseline", "candidate"))]))
    write_report(args.out, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("--repo", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--prices", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--review", type=Path, help="optional private JSONL of final answers")
    parser.add_argument("--yes", action="store_true", help="make paid model calls")
    parser.add_argument("--max-usd", type=float)
    args = parser.parse_args(argv)
    try:
        tasks = load_suite(args.suite, dict(value.split("=", 1) for value in args.repo))
        digest = hashlib.sha256(args.suite.read_bytes()).hexdigest()
        if not args.yes:
            print(json.dumps({"mode": "plan", "model": args.model, "tasks": len(tasks), "categories": sorted({t["category"] for t in tasks}),
                              "max_calls": 2 * len(tasks) * MAX_TURNS, "suite_sha256": digest}, indent=2))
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

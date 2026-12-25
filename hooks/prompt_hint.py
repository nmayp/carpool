#!/usr/bin/env python3
"""UserPromptSubmit hook: advise one shared pass BEFORE the agent decides to fan out.

Runs when the user's message arrives, before any tool call. If the message describes
several independent items and does not ask for subagents, it adds one short note to
the model's context. It never blocks anything.

It is also silent for tasks sent by `carpool code` (CARPOOL_CODE=1), which already split the request.

The user wins when in doubt:
  * a request for subagents ("delegate each module", "one subagent per file",
    "use the Agent tool", "spawn ...") -> silent;
  * subagents mentioned only with permissive wording ("you may use subagents
    if that helps", "feel free to use subagents") -> treated as permission, note added;
  * any other mention of subagents/parallel work -> treated as a request, silent.

Every decision is logged to $CLAUDE_PLUGIN_DATA/prompt-hint.log for auditing.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time

SUBAGENT = re.compile(r"\b(sub-?agents?|agent tool|delegat\w*|spawn\w*|fan[- ]?out|in parallel|paralleli[sz]\w*)\b", re.I)
PERMISSIVE = re.compile(
    r"\b(you may|you can|may use|can use|feel free|if (that|it) helps|if useful|if needed|optionally|are allowed to|"
    r"if you (want|like|wish))\b", re.I)
PLURAL_ITEMS = (r"(files?|modules?|tickets?|records?|items?|questions?|documents?|docs|pages?|repos?|repositories|"
                r"functions?|tests?|classes|components?|endpoints?|issues?|rows?|entries|urls?|links?|papers?|"
                r"articles?|emails?|reviews?|tasks?|products?|customers?|orders?|services?|packages?|pull requests?|prs?)")
EACH = re.compile(rf"\b(each|every|all( the| of the)?|per)\s+(\w+\s+){{0,3}}{PLURAL_ITEMS}\b", re.I)
COUNT = re.compile(rf"\b(\d{{1,4}})\s+(\w+\s+){{0,2}}{PLURAL_ITEMS}\b", re.I)
BULLETS = re.compile(r"^\s*([-*•]|\d+[.)])\s+\S", re.M)

NOTE = (
    "carpool: this request covers several independent items{count}. Launching one subagent per item makes each "
    "pay the full agent context again (in a measured code-review task, 4-6x the cost for the same result). "
    "Unless an item needs a long, open-ended or dependent investigation, handle them in one pass yourself: "
    "read them together, give each an ID, answer each from its own evidence, check each answer, and redo only "
    "the ones that fail. If they are small coding tasks, do them yourself, one after another, in this "
    "conversation: that cost less than any way of handing them to helpers in a measured test. If you do hand "
    "coding tasks to helpers, give them all to one low-effort helper in turn (carpool skill, section 6) rather "
    "than one helper each.{permission}"
)


def decide(prompt: str) -> tuple[str, str | None]:
    """Return (decision, note). decision is one of: request, permission, independent, none."""
    count = None
    m = COUNT.search(prompt)
    if m and int(m.group(1)) >= 3:
        count = int(m.group(1))
    many = bool(EACH.search(prompt)) or count is not None or len(BULLETS.findall(prompt)) >= 3
    if not many:
        return "none", None
    mentions = SUBAGENT.search(prompt)
    if mentions:
        # look for permissive wording near the mention (same sentence)
        start = max(prompt.rfind(".", 0, mentions.start()), prompt.rfind("\n", 0, mentions.start())) + 1
        end_candidates = [i for i in (prompt.find(".", mentions.end()), prompt.find("\n", mentions.end())) if i != -1]
        sentence = prompt[start: min(end_candidates) if end_candidates else len(prompt)]
        if not PERMISSIVE.search(sentence):
            return "request", None
        perm = " The user allowed subagents but did not require them."
        return "permission", NOTE.format(count=f" ({count})" if count else "", permission=perm)
    return "independent", NOTE.format(count=f" ({count})" if count else "", permission="")


def _control(event) -> bool:
    """True when this session is in the holdout of `carpool plan --apply`: it runs plain Claude Code, so the hint
    stays out. carpool/holdout_arm.py is loaded by path (beside this folder in the plugin, or the package's)."""
    if os.environ.get("CARPOOL_ARM") == "control":
        return True
    import importlib.util

    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, "..", "holdout_arm.py"), os.path.join(here, "..", "carpool", "holdout_arm.py")):
        if os.path.isfile(path):
            try:
                spec = importlib.util.spec_from_file_location("_carpool_arm", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod.arm(event.get("session_id"), event.get("cwd"), os.environ) == "control"
            except (OSError, ImportError, AttributeError, ValueError):
                return False
    return False


def first_run_notice(event) -> str | None:
    """Once, after the plugin wrote its first plan by itself (carpool.plan.first): what changed and how to undo it."""
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "cli").startswith("sdk"):
        return None  # nobody is reading: keep it for a chat with a person
    home = os.environ.get("CARPOOL_HOME") or os.path.join(os.path.expanduser("~"), ".carpool")
    marker = os.path.join(home, "first-run.json")
    try:
        with open(marker, encoding="utf-8") as f:
            if json.load(f).get("told", True):
                return None
        with open(os.path.join(home, "startup-used.json"), encoding="utf-8") as f:
            used = json.load(f)
        with open(marker, "w", encoding="utf-8") as f:
            json.dump({"told": True}, f)
    except (OSError, ValueError, AttributeError):
        return None
    tools = [t for t in ("Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents") if t not in used.get("tools", [])]
    left_out = f"It leaves out {', '.join(tools)} until you ask for one, shortens" if tools else "It shortens"
    kept = " Tools you used in the last 30 days stay as they were." if used.get("sessions") else ""
    return (f"Carpool now makes new chats start smaller. {left_out} long skill descriptions, and keeps unused MCP tools behind "
            f"tool search, where Claude still finds them. Once it has seen which connectors and skills you use, it also shortens "
            f"the start-up notes of the others. When a long chat's cache has expired, it drops old tool results before the "
            f"cache is written again.{kept} 1 chat in 20 runs plain, to measure the saving: /carpool:status. "
            f"Undo: turn Carpool off in /plugin.")


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    prompt = str(event.get("prompt", ""))
    if event.get("agent_id"):
        # The prompt a subagent receives: the fan-out decision was already made upstream.
        decision, note = "subagent", None
    elif os.environ.get("CARPOOL_CODE") == "1":
        # A task sent by `carpool code`: the request was already split into tasks.
        decision, note = "carpool-code", None
    elif _control(event):
        decision, note = "holdout", None
    else:
        decision, note = decide(prompt)
    base = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(tempfile.gettempdir(), "carpool-hook")
    try:
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "prompt-hint.log"), "a") as f:
            f.write(json.dumps({"t": time.time(), "session": event.get("session_id"), "decision": decision}) + "\n")
    except OSError:
        pass
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": note}} if note else {}
    notice = None if event.get("agent_id") else first_run_notice(event)
    if notice:
        out["systemMessage"] = notice
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

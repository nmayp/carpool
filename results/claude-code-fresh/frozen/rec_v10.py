"""Record v10 rows from the running chat's own transcript (its list_events results), never from retyped numbers.

python3 rec_v10.py CHAT [CHAT ...]
Reads runplan-v10.jsonl and sessions-v10.jsonl (chat, session, t_grade: when the grade message was sent), and the Claude
Code transcripts under ~/.claude/projects. Appends one row per chat to results-v10.jsonl; skips chats already there.
"""
import glob
import json
import sys
from pathlib import Path

B = Path(__file__).resolve().parent
T = str(Path.home() / ".claude" / "projects" / "*" / "*.jsonl")
PLAN = {r["chat"]: r for r in map(json.loads, open(B / "runplan-v10.jsonl"))}
SES = {}
for r in map(json.loads, open(B / "sessions-v10.jsonl")):
    SES.setdefault(r["chat"], {}).update({k: v for k, v in r.items() if v is not None})
OUT = B / "results-v10.jsonl"
HAVE = {json.loads(l)["chat"] for l in open(OUT)} if OUT.exists() else set()


def usage(m):
    return {k: {"in": v["inputTokens"], "read": v["cacheReadInputTokens"], "w1h": v["cacheCreationEphemeral1hInputTokens"],
                "w5m": v["cacheCreationEphemeral5mInputTokens"], "out": v["outputTokens"], "cost": v["costUSD"]}
            for k, v in m.items()}


want = {SES[c]["session"]: c for c in map(int, sys.argv[1:]) if c in SES and c not in HAVE}
res, usr = {}, {}
for path in glob.glob(T):
    calls = {}
    for line in open(path):
        if "list_events" not in line and "ccr" not in line:
            continue  # only the list_events calls and their results
        content = json.loads(line).get("message", {}).get("content")
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_use" and b.get("name", "").endswith("list_events"):
                calls[b["id"]] = b["input"]
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                i = calls[b["tool_use_id"]]
                if i.get("session_id") not in want:
                    continue
                t = b["content"] if isinstance(b["content"], str) else "".join(x.get("text", "") for x in b["content"])
                try:
                    data = json.JSONDecoder().raw_decode(t[t.index('{"ccr"'):])[0]["ccr"]["data"]
                except (ValueError, KeyError):
                    continue
                into = res if i.get("kinds") == ["result"] else usr
                for e in data:
                    into.setdefault(i["session_id"], {})[e.get("created_at")] = e
for s, c in sorted(want.items(), key=lambda kv: kv[1]):
    p, meta = PLAN[c], SES[c]
    ev = [e["result"]["internal_anthropic_catchall"] | {"at": e["created_at"]}
          for _, e in sorted(res.get(s, {}).items()) if "result" in e]
    before = [e for e in ev if e["at"] < meta.get("t_grade", "9")]
    text, levers = None, None
    for _, e in sorted(usr.get(s, {}).items(), reverse=True):
        cont = e.get("user", {}).get("internal_anthropic_catchall", {}).get("message", {}).get("content")
        for b in cont if isinstance(cont, list) else []:
            x = b.get("content")
            x = x if isinstance(x, str) else "".join(y.get("text", "") for y in x or [] if isinstance(y, dict))
            for l in reversed(x.strip().splitlines()):
                if levers is None and l.startswith("carpool-levers "):
                    try:
                        levers = json.loads(l[len("carpool-levers "):]) or {"levers": []}
                    except ValueError:
                        levers = {"unreadable": l}
                if l.startswith('{"task":"' + p["task"] + '"'):
                    text = l
                    break
            if text:
                break
        if text:
            break
    if not before or "t_grade" not in meta or not text:
        print(c, "not ready:", "results before grade", len(before), "t_grade" in meta, "grade line", bool(text))
        continue
    row = {"chat": c, "task": p["task"], "family": p["family"], "mode": p["mode"], "arm": p["arm"], "session": s,
           "results": len(ev), "grade_text": text, "levers": levers, "steps": usage(before[-1]["modelUsage"]),
           "final": usage(ev[-1]["modelUsage"])}
    with open(OUT, "a") as f:
        f.write(json.dumps(row) + "\n")
    HAVE.add(c)
    print(c, p["task"], p["arm"], "pass" if json.loads(text)["pass"] else "FAIL",
          round(sum(v["cost"] for v in row["steps"].values()), 4), (levers or {}).get("levers"))

"""Composition of the new tokens in public software-repair agent trajectories.

Input: a parquet shard of ``SWE-bench/SWE-smith-trajectories`` (SWE-agent text protocol: one fenced command per
assistant message, observations returned as user messages). Output: aggregates only, never message text.

Accounting follows ``session_tokens.py``. With native prefix caching a token is paid in full when it is new to
the context, so the system and task prompt count once, each observation once and each assistant message
twice (generated, then re-sent as input). Bytes are converted to tokens at a stated bytes-per-token ratio.

    python bench/optimizer_lab/trajectory_tokens.py shard.parquet --out results/trajectory-tokens-smith0.json
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

FENCE = re.compile(r"```(?:\w+)?\n(.*?)```", re.S)
LINE_NO = re.compile(r"^\s*\d+\t")
MIN_LINE = 20
BIG_OBSERVATION = 8000   # bytes, roughly 2,000 tokens
EDIT_KINDS = {"str_replace", "create", "insert", "undo_edit"}


def text_of(message) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False) if content is not None else ""


def split_assistant(text: str):
    """(prose bytes, command text) of an assistant message; the command is the last fenced block."""
    blocks = FENCE.findall(text)
    command = blocks[-1].strip() if blocks else ""
    prose = FENCE.sub("", text)
    return len(prose.encode()), command


def classify(command: str):
    """(kind, old_bytes, new_bytes): the edit tool's replaced and replacement text where it applies."""
    if command.startswith("str_replace_editor"):
        parts = command.split(None, 2)
        verb = parts[1] if len(parts) > 1 else "?"
        if verb == "str_replace":
            old_at, new_at = command.find("--old_str"), command.find("--new_str")
            if old_at >= 0 and new_at > old_at:
                return "str_replace", len(command[old_at:new_at].encode()), len(command[new_at:].encode())
        if verb in ("create", "insert"):
            return verb, 0, len(command.encode())
        return verb, 0, len(command.encode())
    core = command.split("&&")[-1].strip() if "&&" in command else command
    word = core.split()[0] if core.split() else "?"
    # classic SWE-agent commands (the nebius shard): line-range edits, a windowed file viewer
    if word == "edit":
        return "str_replace", 0, len(command.encode())
    if word in ("open", "goto", "scroll_down", "scroll_up"):
        return "view", 0, len(command.encode())
    if word in ("search_dir", "search_file", "find_file"):
        return "search", 0, len(command.encode())
    if word == "create":
        return "create", 0, len(command.encode())
    if word in ("find", "grep", "ls", "rg", "tree"):
        return "search", 0, len(command.encode())
    if word in ("python", "python3", "pytest", "pip", "make", "tox", "bash", "sh"):
        return "run", 0, len(command.encode())
    if word == "submit":
        return "submit", 0, len(command.encode())
    return "other", 0, len(command.encode())


def lines_of(text: str):
    out = []
    for raw in text.replace("\r", "").splitlines():
        line = LINE_NO.sub("", raw).strip()
        if len(line) >= MIN_LINE:
            out.append(line)
    return out


def trajectory_stats(messages):
    prompt = sum(len(text_of(m).encode()) for m in messages if m["role"] in ("system",))
    assistant_prose = assistant_cmd = 0
    kinds = defaultdict(lambda: {"calls": 0, "cmd_bytes": 0, "obs_bytes": 0, "old": 0, "new": 0})
    obs_total = big = exact_repeat = 0
    seen_obs_lines, seen_any_lines = set(), set()
    repeat_obs_line_bytes = obs_line_bytes = known_echo_bytes = 0
    seen_obs_text = set()
    steps = 0
    pending = None
    first_user = True
    for m in messages:
        role, text = m["role"], text_of(m)
        n = len(text.encode())
        if role == "system":
            continue
        if role == "user" and first_user:
            prompt += n
            first_user = False
            continue
        if role == "assistant":
            steps += 1
            prose, command = split_assistant(text)
            assistant_prose += prose
            assistant_cmd += n - prose
            kind, old, new = classify(command) if command else ("none", 0, 0)
            k = kinds[kind]
            k["calls"] += 1
            k["cmd_bytes"] += n - prose
            k["old"] += old
            k["new"] += new
            pending = kind
            seen_any_lines.update(lines_of(command))
        elif role == "user":
            obs_total += n
            kinds[pending or "none"]["obs_bytes"] += n
            if n > BIG_OBSERVATION:
                big += n
            body = text.split("\n", 1)[1] if text.startswith("OBSERVATION:") else text
            if body in seen_obs_text:
                exact_repeat += n
            seen_obs_text.add(body)
            for line in lines_of(body):
                size = len(line.encode())
                obs_line_bytes += size
                if line in seen_obs_lines:
                    repeat_obs_line_bytes += size
                if line in seen_any_lines:
                    known_echo_bytes += size
            seen_obs_lines.update(lines_of(body))
            seen_any_lines.update(lines_of(body))
    return {"steps": steps, "prompt": prompt, "assistant_prose": assistant_prose, "assistant_command": assistant_cmd,
            "observation": obs_total, "observation_big": big, "observation_exact_repeat": exact_repeat,
            "obs_line_bytes": obs_line_bytes, "obs_line_bytes_seen_in_earlier_observation": repeat_obs_line_bytes,
            "obs_line_bytes_seen_earlier_anywhere": known_echo_bytes,
            "kinds": {k: dict(v) for k, v in kinds.items()}}


def add(total, part):
    for key, value in part.items():
        if isinstance(value, dict):
            sub = total.setdefault(key, {})
            add(sub, value)
        else:
            total[key] = total.get(key, 0) + value


def metric_shares(t, obs_bpt):
    """Token shares of M = prompt + 2 x assistant + observation at the given bytes per token."""
    prompt = t["prompt"] / 4
    prose = 2 * t["assistant_prose"] / 4
    command = 2 * t["assistant_command"] / 4
    obs = t["observation"] / obs_bpt
    total = prompt + prose + command + obs
    return {"M_tokens": round(total), "prompt": round(prompt / total, 4), "assistant_prose": round(prose / total, 4),
            "assistant_command": round(command / total, 4), "observation": round(obs / total, 4)}


def summarize(path, limit=None):
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    groups = defaultdict(dict)
    count = defaultdict(int)
    names = pf.schema_arrow.names
    columns = ["messages", "resolved", "model"] if "messages" in names else ["trajectory", "target", "model_name"]
    for batch in pf.iter_batches(batch_size=64, columns=columns):
        for row in batch.to_pylist():
            if "messages" in row:
                messages = json.loads(row["messages"])
            else:  # nebius layout: role "ai", text field; resolved flag is "target"
                messages = [{"role": {"ai": "assistant"}.get(m["role"], m["role"]), "content": m.get("text") or ""}
                            for m in row["trajectory"]]
                row["resolved"], row["model"] = row["target"], row["model_name"]
            stats = trajectory_stats(messages)
            for key in ("all", f"resolved={row['resolved']}", f"model={row['model']}"):
                add(groups[key], stats)
                count[key] += 1
            if limit and count["all"] >= limit:
                break
        if limit and count["all"] >= limit:
            break
    out = {"file_rows_read": count["all"], "groups": {}}
    for key, total in groups.items():
        n = count[key]
        obs = total["observation"]
        lines = total["obs_line_bytes"] or 1
        edits = {k: v for k, v in total["kinds"].items() if k in EDIT_KINDS}
        sr = total["kinds"].get("str_replace", {"old": 0, "new": 0})
        out["groups"][key] = {
            "trajectories": n, "mean_steps": round(total["steps"] / n, 1),
            "bytes": {k: total[k] for k in ("prompt", "assistant_prose", "assistant_command", "observation")},
            "metric_shares_obs_at_3_bytes_per_token": metric_shares(total, 3.0),
            "metric_shares_obs_at_3.5": metric_shares(total, 3.5),
            "metric_shares_obs_at_4": metric_shares(total, 4.0),
            "observation_in_results_over_8KB": round(total["observation_big"] / obs, 4),
            "observation_exact_repeat": round(total["observation_exact_repeat"] / obs, 4),
            "long_line_bytes_seen_in_earlier_observation": round(total["obs_line_bytes_seen_in_earlier_observation"] / lines, 4),
            "long_line_bytes_seen_earlier_anywhere": round(total["obs_line_bytes_seen_earlier_anywhere"] / lines, 4),
            "str_replace_old_share_of_arguments": round(sr["old"] / max(1, sr["old"] + sr["new"]), 4),
            "by_action": {k: {"calls": v["calls"], "command_bytes": v["cmd_bytes"], "observation_bytes": v["obs_bytes"]}
                          for k, v in sorted(total["kinds"].items(), key=lambda kv: -kv[1]["obs_bytes"])},
            "edit_command_bytes": sum(v["cmd_bytes"] for v in edits.values()),
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet")
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    result = summarize(args.parquet, args.limit)
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result["groups"]["all"].items() if k != "by_action"}, indent=1))


if __name__ == "__main__":
    main()

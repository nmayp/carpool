"""Render local session measurements as compact terminal text."""
import json
import os
import sys
from pathlib import Path

from . import session


def _quality(checks: dict[str, bool]) -> str:
    if not checks:
        return "checks pending"
    result = f"{sum(checks.values())}/{len(checks)} checks passed"
    failed = sorted(name for name, passed in checks.items() if not passed)
    if failed:
        result += " · failed: " + ", ".join(failed)
    return result


def _load(path: Path) -> dict:
    if not path.is_file():
        raise OSError("report unavailable")
    return json.loads(path.read_text(encoding="utf-8"))


def _summary(candidate_path: Path, baseline_path: Path | None) -> str:
    try:
        candidate = _load(candidate_path)
        validated = next(iter(session._reports([candidate]).values()))
    except (OSError, ValueError):
        return "candidate report missing or invalid"
    checks = validated["checks"]
    usage = validated["usage"]
    tokens = usage.input_tokens + usage.output_tokens
    measured = f"{tokens:,} tokens used · {_quality(checks)}"
    if baseline_path is None:
        return f"{measured} · comparison unavailable (baseline report required)"
    try:
        baseline = _load(baseline_path)
    except (OSError, ValueError):
        return f"{measured} · comparison unavailable (baseline report missing or invalid)"
    try:
        comparison = session.compare([baseline], [candidate], require_conditions=True)
    except ValueError as exc:
        return f"{measured} · comparison unavailable ({exc})"
    quality = comparison["quality"]
    savings = comparison["total_token_savings_pct"]
    if not tokens or savings is None:
        return f"{measured} · comparison unavailable (nonzero usage required)"
    if not quality["checks"]:
        return f"{measured} · comparison unavailable (quality checks required)"
    direction = "fewer" if savings >= 0 else "more"
    regressions = len(quality["regressions"])
    regression_label = "regression" if regressions == 1 else "regressions"
    token_change = f"{abs(savings):g}% {direction} tokens" if savings else "same token use"
    return f"{token_change} · {_quality(checks)} · {regressions} {regression_label}"


def _live(log: Path | None, client: str) -> str:
    if log is None:
        return "tokens unavailable (no transcript) · checks pending"
    try:
        measured = session.measure(log, client, "live", {}, live=True)
    except (OSError, UnicodeError):
        return "tokens unavailable (transcript unreadable) · checks pending"
    except ValueError as exc:
        return f"tokens unavailable ({exc}) · checks pending"
    return f"{measured['usage']['total_tokens']:,} tokens used · checks pending"


def configured_report_dir() -> Path | None:
    value = os.environ.get("CARPOOL_SESSION_REPORT_DIR")
    if value:
        path = Path(value)
        if path.is_absolute():
            return path
    return None


def configured_summary(report_dir: Path | None) -> str:
    if report_dir is None:
        return "carpool · comparison unavailable (configure CARPOOL_SESSION_REPORT_DIR)"
    return "carpool · " + _summary(report_dir / "candidate.json", report_dir / "baseline.json")


def run(args) -> None:
    if args.candidate is not None:
        status = _summary(args.candidate, args.baseline)
    elif args.configured_reports:
        print(configured_summary(configured_report_dir()))
        return
    elif args.claude_statusline or args.codex_session_end:
        try:
            payload = json.load(sys.stdin)
        except (ValueError, OSError):
            payload = None
        transcript = payload.get("transcript_path") if isinstance(payload, dict) else None
        log = Path(transcript) if isinstance(transcript, str) and transcript else None
        client = "claude-code" if args.claude_statusline else "codex"
        if args.codex_session_end and (
            not isinstance(payload, dict) or payload.get("hook_event_name") != "SessionEnd"
        ):
            log = None
        status = _live(log, client)
    else:
        status = _live(args.log, args.client or "codex")
    print(f"carpool · {status}")

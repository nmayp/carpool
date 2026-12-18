"""Run untrusted project code (test suites, graders) without network, credentials or the user's files.

A new network, mount and PID namespace; /root and /home are replaced by empty tmpfs mounts; the environment is
cleared. As root the command also runs as `nobody` with no new privileges; otherwise inside a user namespace. The
project is copied to a fresh directory first, so the original is never touched. Linux only: elsewhere, or where
namespaces are not allowed, `available()` is False and the benchmark refuses to run untrusted code unprotected.
"""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

NOBODY = 65534
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def _root() -> bool:
    return os.geteuid() == 0


def available() -> bool:
    if os.name != "posix" or not hasattr(os, "geteuid") or not shutil.which("unshare"):
        return False
    if _root():
        return bool(shutil.which("setpriv"))
    probe = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "--mount", "true"],
                           capture_output=True, timeout=10)
    return probe.returncode == 0


def run(project: Path, command: str, timeout: float = 300, env: dict | None = None) -> tuple[int | None, str]:
    """Run `command` in a sandboxed copy of `project`. Returns (exit code or None on timeout, combined output)."""
    if not available():
        raise RuntimeError("no sandbox available (needs Linux namespaces); refusing to run project code")
    base = Path(tempfile.mkdtemp(prefix="carpool-sandbox-", dir="/tmp"))
    try:
        work = base / "p"
        shutil.copytree(project, work, symlinks=True)
        (base / "h").mkdir()
        if _root():
            for p in [base, *base.rglob("*")]:
                os.lchown(p, NOBODY, NOBODY)
        variables = {"PATH": PATH, "HOME": str(base / "h"), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
                     **(env or {})}
        drop = f"setpriv --reuid={NOBODY} --regid={NOBODY} --clear-groups --no-new-privs " if _root() else ""
        inner = (f"mount -t tmpfs none /root && mount -t tmpfs none /home && cd {shlex.quote(str(work))} && "
                 f"exec {drop}env -i {' '.join(shlex.quote(f'{k}={v}') for k, v in variables.items())} "
                 f"sh -c {shlex.quote(command)}")
        user = [] if _root() else ["--user", "--map-root-user"]
        try:
            done = subprocess.run(["unshare", *user, "--net", "--mount", "--pid", "--fork", "--mount-proc", "sh", "-c",
                                   inner],
                                  capture_output=True, text=True, timeout=timeout, env={"PATH": PATH})
            return done.returncode, done.stdout + done.stderr
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout or ""
            return None, out.decode(errors="replace") if isinstance(out, bytes) else out
    finally:
        shutil.rmtree(base, ignore_errors=True)

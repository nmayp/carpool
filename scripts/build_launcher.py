"""Build the standalone Claude Code entry point with only the Python standard library."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = '''"""Carpool for Claude Code."""
import sys
import tempfile
import zipfile
from pathlib import Path

if sys.version_info < (3, 10):
    raise SystemExit("Carpool needs Python 3.10 or later.")

# Python's isolated hook interpreter needs a real script file. Give this invocation a
# private directory and discard it when Claude exits. Never install a persistent hook.
with tempfile.TemporaryDirectory(prefix="carpool-app-") as directory:
    root = Path(directory).resolve()
    with zipfile.ZipFile(sys.argv[0]) as z:
        for name in z.namelist():
            if name.startswith("carpool/") and name.endswith((".py", ".json", ".jsonl")):
                target = (root / name).resolve()
                if not target.is_relative_to(root):
                    raise SystemExit("Invalid launcher")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(name))
    sys.path.insert(0, str(root))
    sys.dont_write_bytecode = True
    from carpool.cli import main
    sys.exit(main(["code", *sys.argv[1:]]))
'''


def build(path):
    def put(name, data):
        dest.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("wb") as stream:
        stream.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(stream, "w") as dest:
            put("__main__.py", MAIN)
            put("LICENSE", (ROOT / "LICENSE").read_bytes())
            for pattern in ("carpool/*.py", "carpool/data/savings_calibration*.json"):
                for file in sorted(ROOT.glob(pattern)):
                    put(file.relative_to(ROOT).as_posix(), file.read_bytes())
    Path(path).chmod(0o755)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "dist/carpool.pyz")

"""Subprocess side of check_reuse: a pytest plugin and a probe replayer.

Plugin mode is loaded with ``-p check_reuse_worker`` and configured by the
environment (CR_ROOT, CR_OUT, optional CR_SELECT, CR_COVER, CR_RECORD).
Probe mode is ``python check_reuse_worker.py probe CONFIG.json`` and prints one
JSON object. Both run inside a throw-away copy of a Carpool tree and never read
the independent check outcomes.
"""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import re
import signal
import sys

ADDRESS = re.compile(r"0x[0-9a-fA-F]{4,}")
TEST_TIMEOUT = 30
CALL_TIMEOUT = 5
MAX_PICKLE = 100_000


def nearby(value):
    """Cheap perturbations of one argument, as in the earlier repair-probe lab."""
    if type(value) is bool:
        return [not value]
    if type(value) in (int, float):
        return [0, value - 1, value + 1, -value]
    if type(value) is str:
        return ["", value[::-1], value[:1], value + "a"]
    if type(value) in (list, tuple):
        return [value[:0], value[:1], value[1:], value[::-1], value + value[:1]]
    if type(value) is dict:
        first = list(value.items())[:1]
        return [{}, dict(first)]
    return []


# --------------------------------------------------------------------------- plugin
_state = {"cur": None, "outcomes": {}, "entered": {}, "recorded": {}, "totals": {}}
_root = os.environ.get("CR_ROOT", "")
_record = {}
if os.environ.get("CR_RECORD"):
    with open(os.environ["CR_RECORD"]) as handle:
        _record = {tuple(key.split("::", 1)): cap for key, cap in json.load(handle).items()}
_cover = os.environ.get("CR_COVER") == "1"
_counts = {}
_line_keys = {}
if os.environ.get("CR_LINES"):
    with open(os.environ["CR_LINES"]) as handle:
        for item in json.load(handle):
            rel, qual = item.split("::", 1)
            _line_keys.setdefault(rel, []).append(qual)
_code_key = {}
_state["lines"] = {}
_state["spawned"] = set()
_state["fix"] = None
_state["fixture_entered"] = {}
_state["fixture_lines"] = {}
_state["fixtures"] = {}
if os.environ.get("CR_SPAWN") == "1":
    import subprocess as _subprocess
    _original_init = _subprocess.Popen.__init__

    def _spawn_init(self, *args, **kwargs):
        if _state["cur"]:
            _state["spawned"].add(_state["cur"])
        return _original_init(self, *args, **kwargs)

    _subprocess.Popen.__init__ = _spawn_init


def _line_key(code, rel):
    key = _code_key.get(code)
    if key is None:
        key = False
        for qual in _line_keys.get(rel, ()):
            if code.co_qualname == qual or code.co_qualname.startswith(qual + ".<locals>."):
                key = rel + "::" + qual
                break
        _code_key[code] = key
    return key


def _on_line(code, line):
    cur = _state["cur"]
    if cur is None:
        return None
    key = _code_key.get(code)
    if key:
        _state["lines"].setdefault(key, {}).setdefault(cur, set()).add(line)
        if _state["fix"]:
            _state["fixture_lines"].setdefault(_state["fix"], {}).setdefault(key, set()).add(line)
    return None


def _on_start(code, offset):
    cur = _state["cur"]
    name = code.co_filename
    if not name.startswith(_root + os.sep + "carpool" + os.sep):
        return sys.monitoring.DISABLE
    if cur is None:
        return None
    rel = os.path.relpath(name, _root)
    key = (rel, code.co_qualname)
    if _line_keys and rel in _line_keys and _line_key(code, rel):
        sys.monitoring.set_local_events(4, code, sys.monitoring.events.PY_START | sys.monitoring.events.LINE)
    if _cover:
        _state["entered"].setdefault(cur, set()).add(key)
        if _state["fix"]:
            _state["fixture_entered"].setdefault(_state["fix"], set()).add(key)
    cap = _record.get(key)
    if cap is not None and (key, cur) not in _counts:
        _counts[(key, cur)] = 0
    if cap is not None:
        _state["totals"].setdefault("::".join(key), {}).setdefault(cur, 0)
        _state["totals"]["::".join(key)][cur] += 1
    if cap is not None and _counts[(key, cur)] < cap:
        flags = code.co_flags
        if flags & 0x0C:  # *args or **kwargs
            return None
        frame = sys._getframe(1)
        names = code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]
        try:
            blob = pickle.dumps(tuple(frame.f_locals[n] for n in names))
        except Exception:
            return None
        if len(blob) <= MAX_PICKLE:
            _counts[(key, cur)] += 1
            _state["recorded"].setdefault("::".join(key), []).append([cur, list(names), blob.hex()])
    return None


def pytest_configure(config):
    if _cover or _record or _line_keys:
        sys.monitoring.use_tool_id(4, "check_reuse")
        sys.monitoring.register_callback(4, sys.monitoring.events.PY_START, _on_start)
        sys.monitoring.register_callback(4, sys.monitoring.events.LINE, _on_line)
        sys.monitoring.set_events(4, sys.monitoring.events.PY_START)


def pytest_collection_modifyitems(config, items):
    path = os.environ.get("CR_SELECT")
    if not path:
        return
    with open(path) as handle:
        keep = set(json.load(handle))
    chosen = [item for item in items if item.nodeid in keep]
    config.hook.pytest_deselected(items=[item for item in items if item.nodeid not in keep])
    items[:] = chosen


def _alarm(signum, frame):
    raise TimeoutError("check exceeded the per-test limit")


def pytest_runtest_protocol(item, nextitem):
    _state["cur"] = item.nodeid
    _state["fixtures"][item.nodeid] = list(getattr(getattr(item, "_fixtureinfo", None), "names_closure", []))
    signal.signal(signal.SIGALRM, _alarm)
    signal.setitimer(signal.ITIMER_REAL, TEST_TIMEOUT)
    return None  # let the default protocol run; cleared in logreport


def pytest_runtest_logreport(report):
    if report.when == "teardown":
        signal.setitimer(signal.ITIMER_REAL, 0)
        _state["cur"] = None
    rank = {"passed": 0, "skipped": 1, "failed": 2}
    new = "failed" if report.failed else "skipped" if report.skipped else "passed"
    previous = _state["outcomes"].get(report.nodeid, "passed")
    _state["outcomes"][report.nodeid] = new if rank[new] > rank[previous] else previous


try:
    import pytest

    @pytest.hookimpl(hookwrapper=True)
    def pytest_fixture_setup(fixturedef, request):
        previous = _state["fix"]
        _state["fix"] = fixturedef.argname
        try:
            yield
        finally:
            _state["fix"] = previous
except ImportError:  # probe mode does not need pytest
    pass


def pytest_sessionfinish(session, exitstatus):
    sys.monitoring.set_events(4, 0) if (_cover or _record or _line_keys) else None
    out = os.environ.get("CR_OUT")
    if not out:
        return
    # A test depends on everything its fixtures executed, even when a sibling test built the fixture.
    merged, via_fixture = {}, {}
    for test, names in _state["fixtures"].items():
        own = set(_state["entered"].get(test, set()))
        shared = set()
        for name in names:
            shared |= _state["fixture_entered"].get(name, set())
        merged[test] = own | shared
        via_fixture[test] = shared
    lines = {}
    for key, tests in _state["lines"].items():
        for test, found in tests.items():
            lines.setdefault(key, {})[test] = set(found)
    for test, names in _state["fixtures"].items():
        for name in names:
            for key, found in _state["fixture_lines"].get(name, {}).items():
                lines.setdefault(key, {}).setdefault(test, set()).update(found)
    payload = {"outcomes": _state["outcomes"],
               "entered": {k: sorted(v) for k, v in merged.items()},
               "via_fixture": {k: sorted(v) for k, v in via_fixture.items()},
               "recorded": _state["recorded"], "totals": _state["totals"],
               "spawned": sorted(_state["spawned"]),
               "lines": {k: {t: sorted(v) for t, v in tests.items()} for k, tests in lines.items()}}
    with open(out, "w") as handle:
        json.dump(payload, handle)


# --------------------------------------------------------------------------- probes
def _clean(text):
    return ADDRESS.sub("0x?", text)


def _digest(parts):
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:16]


def _state_of(value, depth=0):
    """Digest of observable state: pickle if possible, else a shallow attribute snapshot."""
    try:
        return hashlib.sha256(pickle.dumps(value)).hexdigest()[:12]
    except Exception:
        pass
    if depth >= 3:
        return _clean(repr(value))[:200]
    if isinstance(value, dict):
        return _digest(sorted((repr(k)[:80], _state_of(v, depth + 1)) for k, v in value.items()))
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [_state_of(v, depth + 1) for v in value]
        return _digest(items if not isinstance(value, (set, frozenset)) else sorted(items))
    attrs = {}
    if hasattr(value, "__dict__"):
        attrs.update(vars(value))
    for cls in type(value).__mro__:
        for name in getattr(cls, "__slots__", ()) or ():
            if hasattr(value, name):
                attrs[name] = getattr(value, name)
    if attrs:
        return _digest((type(value).__name__, sorted((k, _state_of(v, depth + 1)) for k, v in attrs.items())))
    return _clean(repr(value))[:200]


HARNESS = re.compile(r"not callable|positional argument|keyword argument|required")


def _run_call(function, args):
    def alarm(signum, frame):
        raise TimeoutError("probe exceeded the call limit")
    signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, CALL_TIMEOUT)
    try:
        result = function(*args)
        if hasattr(result, "__next__"):
            result = [item for _, item in zip(range(100), result)]
        outcome = ("ret", _state_of(result))
    except BaseException as error:  # noqa: BLE001 - behavior under probe is the signal
        if isinstance(error, TypeError) and HARNESS.search(str(error)):
            outcome = ("harness",)
        else:
            outcome = ("exc", type(error).__name__, _clean(str(error))[:200])
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    return (outcome, _state_of(args))


def probe(config):
    sys.path.insert(0, config["root"])
    os.chdir(config["root"])
    import importlib
    module = importlib.import_module(config["module"])
    target = module
    for part in config["qualname"].split("."):
        target = getattr(target, part)
    cls = None
    if "." in config["qualname"]:
        cls = module
        for part in config["qualname"].split(".")[:-1]:
            cls = getattr(cls, part)
        target = cls.__dict__[config["qualname"].split(".")[-1]]
        if isinstance(target, property):
            target = target.fget
        elif hasattr(target, "func") and not callable(target):
            target = target.func
        elif isinstance(target, staticmethod):
            target = target.__func__
        elif isinstance(target, classmethod):
            target = None
    if target is None:
        return {"error": "classmethod"}
    rows = []
    for item in config["probes"]:
        base = pickle.loads(bytes.fromhex(item["args"]))
        variants = [("orig", base)]
        if config.get("perturb"):
            for position, value in enumerate(base):
                for index, alternative in enumerate(nearby(value)):
                    changed = list(base)
                    changed[position] = alternative
                    variants.append((f"p{position}.{index}", tuple(changed)))
        for label, args in variants:
            try:
                fresh = pickle.loads(pickle.dumps(args))
            except Exception:
                continue
            result = _run_call(target, fresh)
            rows.append([item["id"], label, "HARNESS" if result[0] == ("harness",) else _digest(result)])
    return {"rows": rows}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "probe":
        with open(sys.argv[2]) as handle:
            config = json.load(handle)
        print(json.dumps(probe(config)))

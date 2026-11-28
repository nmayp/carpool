import json
import sys
from pathlib import Path

import pytest

from carpool.cli import main
from carpool.levers import available, get, lever
from carpool.replay import mock_backends, parse_plan, replay
from carpool.workload import load_workload

ROOT = Path(__file__).resolve().parents[1]
INV = str(ROOT / "bench/suite/data/invoices/workload.json")


def test_builtins_are_registered_levers():
    names = {lv.name for lv in available("records") if lv.builtin}
    assert names >= {"dedup", "cache", "batch", "routed", "compress", "compiled", "backend"}
    assert get("cache").warm_rows and not get("dedup").warm_rows


def test_a_team_lever_plugs_into_the_planner():
    calls = []

    @lever("tiny-groups-test", help="test lever")
    def tiny(ctx, arg):
        calls.append(arg)
        ctx.kwargs["max_batch"] = int(arg)

    w = load_workload(INV)
    rep = replay(w, [parse_plan("grouped+tiny-groups-test:3")], mock_backends(w))
    row = next(r for r in rep["rows"] if r["plan"] == "grouped+tiny-groups-test:3")
    assert calls == ["3"] and row["requests"] >= rep["records"]["held_out"] // 3
    with pytest.raises(ValueError, match="unknown modifier"):
        parse_plan("grouped+no-such-lever")


def test_backend_lever_and_cli_plugins(tmp_path, capsys):
    w = load_workload(INV)
    b = mock_backends(w)
    b.extra["other"] = b.cheap
    rep = replay(w, [parse_plan("grouped+backend:other")], b)
    row = next(r for r in rep["rows"] if r["plan"] == "grouped+backend:other")
    assert set(row["models"]) == {"mock-small"}
    sys.path.insert(0, str(ROOT))
    out = tmp_path / "r.json"
    main(["replay", INV, "--plans", "grouped+small-groups:4,grouped+finetuned", "--levers",
          "examples.levers.my_levers", "--extra-backend", "finetuned=mock:mock-small", "--json", str(out)])
    rows = {r["plan"]: r for r in json.loads(out.read_text())["rows"]}
    assert rows["grouped+small-groups:4"]["requests"] > rows["direct"]["requests"] // 4
    assert set(rows["grouped+finetuned"]["models"]) == {"mock-small"}
    main(["levers", "--levers", "examples.levers.my_levers"])
    listing = capsys.readouterr().out
    assert "small-groups" in listing and "plugin" in listing and "built-in" in listing


def test_backend_spec_effort_option():
    from carpool.backends import AnthropicBackend, make_backend

    class _C:  # no network: the client is never called
        pass

    import carpool.backends as b

    orig = b.AnthropicBackend.__init__
    seen = {}

    def spy(self, model="x", effort=None, **kw):
        seen.update(model=model, effort=effort)
        self.model, self.effort = model, effort

    b.AnthropicBackend.__init__ = spy
    try:
        make_backend("anthropic:claude-haiku-5-5,effort=low")
        assert seen == {"model": "claude-haiku-5-5", "effort": "low"}
        try:
            make_backend("anthropic:claude-haiku-5-5,effort=bogus")
            assert False
        except ValueError:
            pass
    finally:
        b.AnthropicBackend.__init__ = orig

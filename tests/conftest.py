import pytest


@pytest.fixture(autouse=True)
def _no_real_junyir_home(tmp_path_factory, monkeypatch):
    """No test reads or writes the real ~/.junyir: a plan applied on this machine must not change results."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("JUNYIR_HOME", str(home / ".junyir"))

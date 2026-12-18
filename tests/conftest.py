import pytest


@pytest.fixture(autouse=True)
def _no_real_carpool_home(tmp_path_factory, monkeypatch):
    """No test reads or writes the real ~/.carpool: a plan applied on this machine must not change results."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CARPOOL_HOME", str(home / ".carpool"))

import pytest
from hypothesis import settings
from unittest.mock import patch

settings.register_profile("repeatable", derandomize=True, database=None, deadline=None)
settings.load_profile("repeatable")


def pytest_configure(config):
    config.addinivalue_line("markers", "real_verdict: the test exercises the freshness classifier itself")
    config.addinivalue_line("markers", "real_embeddings: the test exercises the vector fill itself")


@pytest.fixture(autouse=True)
def stable_verdict(request):
    """Every turn classifies as stable unless the test opts into the real classifier (item 35j)."""
    if request.node.get_closest_marker("real_verdict"):
        yield
        return
    with patch("core.freshness.classify", new=lambda user_input: "stable"):
        yield


@pytest.fixture(autouse=True)
def no_embeddings(request):
    """Every turn fills no vectors and its meaning search fails unless the test opts into the real calls, both on the common path."""
    if request.node.get_closest_marker("real_embeddings"):
        return (yield)
    with patch("core.embeddings.fill_missing_vectors", new=lambda db_path, user_id: 0), \
            patch("core.embeddings.post_embeddings", new=lambda *args, **kwargs: (None, "not called", 0.0)):
        yield


@pytest.fixture(autouse=True)
def no_kept_unrecorded_sends(monkeypatch):
    """A reminder kept as sent but not recorded never leaks into another test's database."""
    import core.schedule
    monkeypatch.setattr(core.schedule, "_unrecorded", {}, raising=False)
    monkeypatch.setattr("channels.discord_ch._retrying", set(), raising=False)

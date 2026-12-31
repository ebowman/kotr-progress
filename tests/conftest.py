import fixed_config
import pytest

from kotr_progress import config

_NAMES = [name for name in vars(fixed_config) if name.isupper()]


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "live_config: check the values in kotr_progress.config itself"
    )


@pytest.fixture(autouse=True)
def test_configuration(request, monkeypatch):
    """Run each test against ``fixed_config``, unless it is marked ``live_config``."""
    if request.node.get_closest_marker("live_config"):
        return
    for name in _NAMES:
        value = getattr(fixed_config, name)
        # A copy, so that a test changing the page cannot affect the next one.
        monkeypatch.setattr(config, name, dict(value) if isinstance(value, dict) else value)

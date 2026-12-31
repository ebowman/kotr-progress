import pytest

from kotr_progress import config

# Taken at import, before any fixture patches them. Compared by identity, because
# the live values may well equal the ones in fixed_config.
LIVE_SEASONS, LIVE_PAGE = config.SEASONS, config.PAGE


def test_an_unmarked_test_sees_the_fixed_config():
    assert config.SEASONS is not LIVE_SEASONS
    assert config.PAGE is not LIVE_PAGE


@pytest.mark.live_config
def test_a_live_config_test_sees_the_real_config():
    assert config.SEASONS is LIVE_SEASONS
    assert config.PAGE is LIVE_PAGE

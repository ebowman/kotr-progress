"""Checks on the user's own config.py that hold for any sensible set of values."""

from datetime import date

import pytest

from kotr_progress import config, privacy

pytestmark = pytest.mark.live_config


def test_seasons():
    assert config.SEASONS
    for season in config.SEASONS:
        assert isinstance(season.label, str) and season.label.strip()
        assert isinstance(season.first_date, date)
        assert isinstance(season.event_date, date)
        assert season.first_date < season.event_date
    labels = [season.label for season in config.SEASONS]
    assert len(set(labels)) == len(labels)
    events = [season.event_date for season in config.SEASONS]
    assert events[0] == max(events), "the current season goes first"
    assert config.EVENT_EXTRA_DAYS >= 0


def test_page():
    assert config.PAGE["title"].strip()
    assert isinstance(config.PAGE["subtitle"], str)
    for name in ("fundraising_url", "repo_url"):
        url = config.PAGE[name]
        assert url == "" or url.startswith(("https://", "http://")), name
    assert privacy.validate({"page": config.PAGE}) == []


def test_rules():
    assert 0 <= config.EF_MIN_INTENSITY < config.EF_MAX_INTENSITY <= 2
    assert config.EF_MIN_MINUTES >= 0
    assert config.EF_MAX_VARIABILITY_INDEX >= 1
    assert config.EF_ROLLING_DAYS >= 1
    assert config.EF_ROLLING_MIN_RIDES >= 1
    assert config.POWER_ROLLING_DAYS >= 1
    assert 0 <= config.MAX_STREAM_FAILURE_SHARE <= 1

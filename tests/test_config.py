"""Checks on the user's own config.py that hold for any sensible set of values."""

from datetime import date

import fixed_config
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
        url = config.PAGE.get(name, "")  # a deleted link is the same as an empty one
        assert url == "" or url.startswith(("https://", "http://")), name
    assert privacy.validate({"page": config.PAGE}) == []


def test_page_notes():
    for note in config.PAGE_NOTES:
        assert isinstance(note["panel"], str)
        assert isinstance(note["text"], str) and note["text"].strip()
    assert privacy.validate({"page": {"notes": list(config.PAGE_NOTES)}}) == []


def test_rules():
    assert 0 <= config.EF_MIN_INTENSITY < config.EF_MAX_INTENSITY <= 2
    assert config.EF_MIN_MINUTES >= 0
    assert config.EF_MAX_VARIABILITY_INDEX >= 1
    assert config.EF_ROLLING_DAYS >= 1
    assert config.EF_ROLLING_MIN_RIDES >= 1
    assert config.POWER_ROLLING_DAYS >= 1
    assert 0 <= config.MAX_STREAM_FAILURE_SHARE <= 1


def test_long_page_address_is_allowed(monkeypatch):
    url = "https://www.justgiving.com/page/jane-doe-rides-the-alps-2028"
    monkeypatch.setitem(config.PAGE, "fundraising_url", url)
    test_page()


def test_page_links_may_be_deleted(monkeypatch):
    monkeypatch.delitem(config.PAGE, "fundraising_url", raising=False)
    monkeypatch.delitem(config.PAGE, "repo_url", raising=False)
    test_page()


def test_fixed_config_covers_every_constant():
    live = {name for name in vars(config) if name.isupper() and not name.startswith("_")}
    fixed = {name for name in vars(fixed_config) if name.isupper() and not name.startswith("_")}
    assert live == fixed, (
        f"add new constants to tests/fixed_config.py (missing: {sorted(live - fixed)}); "
        f"remove ones no longer in config.py (extra: {sorted(fixed - live)})"
    )

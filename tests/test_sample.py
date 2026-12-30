import json

import fixed_config

from kotr_progress import config, privacy, sample


def test_sample_builds_and_validates(tmp_path):
    out = tmp_path / "progress.json"
    assert sample.main(["--out", str(out), "--today", "2026-12-30"]) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert privacy.validate(document) == []
    assert document["page"]["sample"] is True
    current, previous = document["seasons"]
    assert len(current["rows"]) == 30
    assert len(previous["rows"]) == 174
    for season in (current, previous):
        assert season["ef_rides"]
        assert season["cadence"]["median_rpm"]
        latest = season["power_bests"]["rolling"][-1]
        assert latest["best_5min_42d"] >= latest["best_20min_42d"] >= latest["best_60min_42d"]
    assert document == sample.document()  # seeded, so repeatable


def test_sample_page_settings():
    page = sample.document()["page"]
    assert page["ef_rolling_days"] == fixed_config.EF_ROLLING_DAYS
    assert page["power_rolling_days"] == fixed_config.POWER_ROLLING_DAYS
    assert page["cadence_rolling_days"] == 28
    assert page["notes"] == list(fixed_config.PAGE_NOTES)


def test_sample_ignores_a_third_season(monkeypatch, capsys):
    expected = sample.document()
    third = config.Season("A", fixed_config.SEASONS[1].event_date.replace(year=2025),
                          fixed_config.SEASONS[1].first_date.replace(year=2024))
    monkeypatch.setattr(config, "SEASONS", (*fixed_config.SEASONS, third))
    assert sample.document() == expected
    assert capsys.readouterr().err == "ignoring seasons beyond the first two: A\n"

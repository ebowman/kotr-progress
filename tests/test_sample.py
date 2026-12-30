import json

from kotr_progress import privacy, sample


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

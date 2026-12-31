import json
import re
from datetime import date
from pathlib import Path

import fixed_config
import pytest

from kotr_progress import build, config
from kotr_progress.client import AuthError, IntervalsError

TODAY = date(2026, 12, 30)
ARGS = ["--today", "2026-12-30"]
README = Path(__file__).parent.parent / "README.md"


def ride(ident, day, **extra):
    fields = {
        "id": ident,
        "name": "Synthetic ride",
        "type": "Ride",
        "start_date_local": f"{day}T09:15:00",
        "start_date": f"{day}T08:15:00Z",
        "start_latlng": [1.5, 2.5],
        "icu_weight": 77.7,
        "icu_athlete_id": "i00000",
        "moving_time": 3600,
        "elapsed_time": 3700,
        "distance": 30_123,
        "total_elevation_gain": 201.6,
        "icu_joules": 600_400,
        "average_heartrate": 130.4,
        "icu_average_watts": 170.2,
        "icu_weighted_avg_watts": 180,
        "icu_efficiency_factor": 1.38462,
        "icu_variability_index": 1.02,
        "icu_intensity": 68.5,
    }
    return {**fields, **extra}


def fetchers(rides=None, streams=None, skipped=0, watts=None):
    """Fake fetchers; ``streams`` maps an id to cadence samples or an exception.

    ``watts`` maps an id to power samples.
    """
    if rides is None:
        rides = [ride("act1", "2025-12-10"), ride("act2", "2026-12-02")]
    streams = streams or {}
    watts = watts or {}

    def activities(oldest, newest):
        inside = [
            r for r in rides
            if oldest.isoformat() <= r["start_date_local"][:10] <= newest.isoformat()
        ]
        return {"activities": inside, "skipped_strava": skipped}

    def wellness(oldest, newest):
        return [
            {"id": oldest.isoformat(), "ctl": 40.7, "weight": 77.7}
        ]

    def fetch(activity_id):
        result = streams.get(activity_id, [88] * 2000)
        if isinstance(result, Exception):
            raise result
        return {"cadence": result, "watts": watts.get(activity_id, [210] * 2000)}

    return {"fetch_activities": activities, "fetch_wellness": wellness, "fetch_streams": fetch}


def run(tmp_path, fakes, cache="cache"):
    out = tmp_path / "data" / "progress.json"
    code = build.main(
        ["--out", str(out), "--cache-dir", str(tmp_path / cache), *ARGS], **fakes
    )
    return code, out


def key_paths(value, path=""):
    """Every key in the document as a dotted path, list members marked ``[]``."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield f"{path}{key}"
            yield from key_paths(item, f"{path}{key}.")
    elif isinstance(value, list):
        for item in value:
            yield from key_paths(item, f"{path.rstrip('.')}[].")


def readme_paths():
    section = README.read_text(encoding="utf-8").split("## JSON schema")[1].split("\n## ")[0]
    return set(re.findall(r"^\| `([^`]+)` \|", section, re.MULTILINE))


def test_document_matches_readme_schema(tmp_path, capsys):
    code, out = run(tmp_path, fetchers(skipped=1))
    assert code == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert set(key_paths(document)) == readme_paths()
    assert document["schema_version"] == 1
    assert document["generated_date"] == "2026-12-30"
    assert document["page"] == {
        **config.PAGE,
        "ef_rolling_days": 28,
        "power_rolling_days": 42,
        "cadence_rolling_days": 28,
        "notes": list(config.PAGE_NOTES),
    }
    assert document["credits"] == []
    current, previous = document["seasons"]
    assert [current["label"], previous["label"]] == ["KOTR27", "KOTR 2026"]
    assert len(current["rows"]) == 30
    assert len(previous["rows"]) == 174
    assert current["skipped_strava"] == 1
    assert current["rows"][1]["km"] == 30.1
    assert current["rows"][1]["ef"] == 1.38
    assert current["rows"][0]["fitness"] == 41
    assert "eftp" not in current["rows"][-1]
    assert current["power_bests"]["rides"] == [
        {"date": "2026-12-02", "best_5min": 210, "best_20min": 210, "best_60min": None}
    ]
    assert len(current["power_bests"]["rolling"]) == len(current["rows"])
    assert current["power_bests"]["rolling"][-1]["best_20min_42d"] == 210
    assert previous["power_bests"]["rolling"][0]["best_20min_42d"] is None
    assert current["cadence"]["median_rpm"] == 87.5
    assert current["cadence"]["total_seconds"] == 2000
    printed = capsys.readouterr().out
    assert "KOTR27: rides kept 1, duplicates dropped 0" in printed
    assert "Synthetic" not in printed
    assert [p.name for p in out.parent.iterdir()] == ["progress.json"]


def test_forbidden_content_is_absent(tmp_path):
    _, out = run(tmp_path, fetchers())
    text = out.read_text(encoding="utf-8")
    assert not re.search(r"\d{2}:\d{2}", text)
    assert not re.search(r"\dT\d", text)
    for forbidden in ("lat", "lng", "weight\"", "icu_", "athlete", "email", "api_key",
                      "act1", "act2", "i00000", "77.7", "\"id\""):
        assert forbidden not in text.lower(), forbidden


def test_duplicates_counted_and_garmin_credit():
    rides = [
        ride("a", "2026-12-02"),
        ride("b", "2026-12-02"),
        ride("c", "2025-12-10", device_name="Garmin Edge"),
    ]
    document = build.build(TODAY, **fetchers(rides))
    assert document["seasons"][0]["duplicates_dropped"] == 1
    assert document["credits"] == ["Data from Garmin"]


def test_cadence_same_point_cut_off():
    # 30 Dec 2026 is 142 days before the event; 142 days before 29 May 2026 is 7 Jan.
    rides = [
        ride("act1", "2026-01-07"),
        ride("act2", "2026-01-08"),
        ride("act3", "2026-12-02"),
    ]
    streams = {"act2": [100] * 3000}
    current, previous = build.build(TODAY, **fetchers(rides, streams))["seasons"]
    assert current["cadence_same_point"] is None
    assert previous["cadence"]["total_seconds"] == 5000
    assert previous["cadence_same_point"]["total_seconds"] == 2000
    assert previous["cadence_same_point"]["median_rpm"] == 87.5


@pytest.mark.parametrize(
    "today, day",
    [(TODAY, "2026-01-08"), (date(2026, 11, 30), "2025-12-10")],
    ids=["no previous rides by then", "current season not started"],
)
def test_cadence_same_point_absent(today, day):
    previous = build.build(today, **fetchers([ride("act1", day)]))["seasons"][1]
    assert previous["cadence"]["total_seconds"] == 2000
    assert previous["cadence_same_point"] is None


def test_cadence_missing_failing_and_cache(tmp_path):
    rides = [ride(f"act{n}", f"2026-12-{n:02d}") for n in range(1, 7)]
    streams = {"act1": [], "act2": IntervalsError("boom")}
    fakes = fetchers(rides, streams, watts={"act1": []})
    calls = []
    inner = fakes["fetch_streams"]
    fakes["fetch_streams"] = lambda ident: calls.append(ident) or inner(ident)

    first = build.build(TODAY, cache_dir=tmp_path, **fakes)["seasons"][0]["cadence"]
    assert first["rides_without_cadence"] == 1
    assert first["rides_failed"] == 1
    assert first["total_seconds"] == 8000
    assert first["monthly"] == [{"month": "2026-12", "median_rpm": 87.5, "seconds": 8000}]
    assert first["rolling"][0] == {"date": "2026-12-03", "median_rpm": 87.5}
    assert (tmp_path / "act3.json").exists()

    calls.clear()
    assert build.build(TODAY, cache_dir=tmp_path, **fakes)["seasons"][0]["cadence"] == first
    assert calls == ["act1", "act2"]  # rides without any stream and failed rides are retried


def test_power_without_cadence_and_cadence_without_power(tmp_path):
    rides = [ride("act1", "2026-12-01"), ride("act2", "2026-12-02")]
    fakes = fetchers(rides, {"act1": []}, watts={"act2": []})
    current = build.build(TODAY, cache_dir=tmp_path, **fakes)["seasons"][0]
    assert [r["date"] for r in current["power_bests"]["rides"]] == ["2026-12-01"]
    assert current["cadence"]["rides_without_cadence"] == 1
    assert current["cadence"]["total_seconds"] == 2000
    assert (tmp_path / "act1.json").exists() and (tmp_path / "act2.json").exists()


def test_old_cache_entry_is_refetched(tmp_path):
    (tmp_path / "act2.json").write_text('{"bins": {"40": 5}, "dropped_high": 0}', "utf-8")
    fakes = fetchers([ride("act2", "2026-12-02")])
    calls = []
    inner = fakes["fetch_streams"]
    fakes["fetch_streams"] = lambda ident: calls.append(ident) or inner(ident)

    first = build.build(TODAY, cache_dir=tmp_path, **fakes)
    assert calls == ["act2"]
    entry = json.loads((tmp_path / "act2.json").read_text("utf-8"))
    assert set(entry) == {"cadence", "power", "v"} and entry["v"] == 2
    assert entry["power"] == {
        "best_5min": 210, "best_20min": 210, "best_60min": None, "has_power": True,
    }
    assert build.build(TODAY, cache_dir=tmp_path, **fakes) == first
    assert calls == ["act2"]


@pytest.mark.parametrize("failing, code", [(1, 0), (2, 1)])
def test_cadence_failure_share(tmp_path, capsys, failing, code):
    rides = [ride(f"act{n}", f"2026-12-{n:02d}") for n in range(1, 6)]
    streams = {f"act{n}": IntervalsError("boom") for n in range(1, failing + 1)}
    assert run(tmp_path, fetchers(rides, streams))[0] == code
    if code:
        assert "2 of 5 rides in KOTR27" in capsys.readouterr().err


@pytest.mark.parametrize(
    "error, shown",
    [
        (AuthError("Intervals.icu rejected the credentials"), "rejected the credentials"),
        (RuntimeError("SECRET-VALUE"), "unexpected RuntimeError"),
    ],
)
def test_failure_leaves_old_file(tmp_path, capsys, error, shown):
    out = tmp_path / "data" / "progress.json"
    out.parent.mkdir()
    out.write_text("old", encoding="utf-8")
    code, _ = run(tmp_path, fetchers(streams={"act2": error}))
    assert code == 1
    assert out.read_text(encoding="utf-8") == "old"
    message = capsys.readouterr().err
    assert shown in message
    assert "SECRET" not in message


def test_failed_rename_keeps_old_file_and_removes_temporary(tmp_path, monkeypatch):
    out = tmp_path / "progress.json"
    out.write_text("old", encoding="utf-8")

    def fail(*_):
        raise OSError("disk")

    monkeypatch.setattr(build.os, "replace", fail)
    with pytest.raises(OSError):
        build.write_json({"a": 1}, out)
    assert out.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]


@pytest.mark.parametrize("skipped", [0, 3])
def test_summary_shows_skipped_strava(skipped):
    lines = build.summary(build.build(TODAY, **fetchers(skipped=skipped))).splitlines()
    assert len(lines) == 2
    assert all(f", skipped Strava {skipped}, " in line for line in lines)


THREE_SEASONS = (
    *fixed_config.SEASONS,
    config.Season("A", date(2025, 5, 30), date(2024, 12, 10)),
)


def recording(fakes):
    """``fakes`` with the oldest day of every dated fetch recorded."""
    calls = []
    for name in ("fetch_activities", "fetch_wellness"):
        inner = fakes[name]
        fakes[name] = lambda old, new, inner=inner: calls.append(old) or inner(old, new)
    return calls


@pytest.mark.parametrize("extra, labels", [(("A",), "A"), (("A", "B"), "A, B")])
def test_seasons_beyond_the_second_are_ignored(monkeypatch, capsys, extra, labels):
    third = THREE_SEASONS[2]
    seasons = (*fixed_config.SEASONS, *(third._replace(label=label) for label in extra))
    monkeypatch.setattr(config, "SEASONS", seasons)
    fakes = fetchers([ride("old", "2025-01-10"), ride("act2", "2026-12-02")])
    calls = recording(fakes)
    streamed = []
    inner = fakes["fetch_streams"]
    fakes["fetch_streams"] = lambda ident: streamed.append(ident) or inner(ident)
    document = build.build(TODAY, **fakes)
    assert [s["label"] for s in document["seasons"]] == ["KOTR27", "KOTR 2026"]
    assert sorted(set(calls)) == [date(2025, 12, 9), date(2026, 12, 1)]
    assert len(calls) == 4
    assert streamed == ["act2"]
    assert capsys.readouterr().err == f"ignoring seasons beyond the first two: {labels}\n"


@pytest.mark.parametrize("count", [1, 2])
def test_one_or_two_seasons_are_built_without_warning(monkeypatch, capsys, count):
    monkeypatch.setattr(config, "SEASONS", fixed_config.SEASONS[:count])
    fakes = fetchers()
    calls = recording(fakes)
    assert len(build.build(TODAY, **fakes)["seasons"]) == count
    assert len(calls) == 2 * count
    assert capsys.readouterr().err == ""


def test_deleted_page_links_are_published_empty(monkeypatch):
    monkeypatch.delitem(config.PAGE, "fundraising_url")
    monkeypatch.delitem(config.PAGE, "repo_url")
    page = build.build(TODAY, **fetchers())["page"]
    assert page["fundraising_url"] == page["repo_url"] == ""


def test_page_follows_the_settings(monkeypatch):
    monkeypatch.setattr(config, "EF_ROLLING_DAYS", 21)
    monkeypatch.setattr(config, "POWER_ROLLING_DAYS", 30)
    note = {"panel": "fitness", "text": "An edited note."}
    monkeypatch.setattr(config, "PAGE_NOTES", (note,))
    page = build.build(TODAY, **fetchers())["page"]
    assert page["ef_rolling_days"] == 21
    assert page["power_rolling_days"] == 30
    assert page["notes"] == [note]
    monkeypatch.setattr(config, "PAGE_NOTES", ())
    assert build.build(TODAY, **fetchers())["page"]["notes"] == []


def test_privacy_check_covers_note_text(monkeypatch, tmp_path, capsys):
    note = {"panel": "power", "text": "Ask rider@example.org"}
    monkeypatch.setattr(config, "PAGE_NOTES", (note,))
    code, out = run(tmp_path, fetchers())
    assert code == 1
    assert not out.exists()
    assert "$.page.notes[0].text: email address" in capsys.readouterr().err

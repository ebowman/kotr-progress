from datetime import date, timedelta

import fixed_config
import pytest

from kotr_progress import config, season

CURRENT, PREVIOUS = fixed_config.SEASONS
TODAY = date(2026, 12, 30)


def ride(day, ident="r1", hour=9, **extra):
    fields = {
        "id": ident,
        "name": "Synthetic ride",
        "type": "Ride",
        "start_date_local": f"{day}T{hour:02d}:00:00",
        "moving_time": 3600,
        "elapsed_time": 3600,
        "distance": 30_000,
        "total_elevation_gain": 200,
        "icu_joules": 600_000,
        "average_heartrate": 130,
        "icu_average_watts": 170,
        "icu_weighted_avg_watts": 180,
        "icu_efficiency_factor": 1.4,
        "icu_variability_index": 1.02,
        "icu_intensity": 65.0,
    }
    return {**fields, **extra}


def build(spec=CURRENT, today=TODAY, rides=(), wellness=()):
    return season.build_season(
        spec,
        today,
        rides=list(rides),
        wellness=list(wellness),
        cadence={},
        duplicates_dropped=0,
        skipped_strava=0,
    )


def by_date(result):
    return {row["date"]: row for row in result["rows"]}


@pytest.mark.parametrize("spec", fixed_config.SEASONS, ids=lambda s: s.label)
def test_alignment(spec):
    rows = build(spec, today=date(2027, 6, 30))["rows"]
    aligned = {row["days_to_event"]: row["date"] for row in rows}
    assert len(rows) == 174
    assert aligned[-171] == spec.first_date.isoformat()
    assert aligned[0] == spec.event_date.isoformat()
    assert aligned[2] == (spec.event_date + timedelta(days=2)).isoformat()


def test_future_days_are_omitted():
    rows = build()["rows"]
    assert rows[-1]["date"] == "2026-12-30"
    assert len(rows) == 30


def test_season_not_started():
    result = build(today=date(2026, 11, 30))
    assert result["rows"] == []
    assert result["longest_ride"] is None
    assert result["biggest_climb_day"] is None


def test_cumulative_sums_maxima_and_rounding():
    rides = [
        ride("2026-12-02", "a", distance=30_040, total_elevation_gain=200.4, name="First"),
        ride("2026-12-04", "b", distance=20_040, total_elevation_gain=100.4),
        ride("2026-12-04", "c", hour=15, distance=20_040, total_elevation_gain=150.4),
    ]
    result = build(rides=rides)
    rows = by_date(result)
    assert rows["2026-12-03"]["km"] == 0
    assert rows["2026-12-03"]["cum_km"] == 30.0
    last = rows["2026-12-30"]
    assert last["cum_km"] == 70.1
    assert last["cum_minutes"] == 180
    assert last["cum_kj"] == 1800
    assert last["cum_climb_m"] == 451
    assert last["longest_ride_km_so_far"] == 30.0
    assert rows["2026-12-03"]["biggest_climb_day_m_so_far"] == 200
    assert last["biggest_climb_day_m_so_far"] == 251
    assert result["totals"] == {
        "km": 70.1,
        "minutes": 180,
        "kj": 1800,
        "climb_m": 451,
        "sessions": 3,
    }
    assert result["longest_ride"] == {"km": 30.0, "date": "2026-12-02", "name": "First"}
    assert result["biggest_climb_day"] == {"climb_m": 251, "date": "2026-12-04"}
    for name in ("minutes", "kj", "climb_m", "cum_minutes", "cum_kj", "cum_climb_m"):
        assert type(last[name]) is int


def test_rejected_ride_is_left_out_everywhere():
    result = build(rides=[ride("2026-12-02", distance=900_000)])
    assert result["rejected"] == 1
    assert result["longest_ride"] is None
    assert result["ef_qualifying_count"] == 0


@pytest.mark.parametrize(
    "extra, expected",
    [
        ({}, True),
        ({"icu_intensity": 75.0}, True),
        ({"icu_intensity": 0.75}, True),
        ({"icu_intensity": 75.1}, False),
        ({"icu_intensity": 0.751}, False),
        ({"icu_intensity": 76.0}, False),
        ({"icu_intensity": 0.76}, False),
        ({"icu_intensity": 60.0}, True),
        ({"icu_intensity": 0.60}, True),
        ({"icu_intensity": 55.0}, True),
        ({"icu_intensity": 0.55}, True),
        ({"icu_intensity": 54.9}, False),
        ({"icu_intensity": 0.549}, False),
        ({"icu_intensity": 48.0}, False),
        ({"icu_intensity": 0.48}, False),
        ({"icu_intensity": None}, False),
        ({"icu_variability_index": 1.05}, True),
        ({"icu_variability_index": 1.06}, False),
        ({"icu_variability_index": None}, False),
        ({"moving_time": 2400}, True),
        ({"moving_time": 2399}, False),
        ({"average_heartrate": None}, False),
        ({"icu_average_watts": None, "icu_weighted_avg_watts": None}, False),
        ({"icu_efficiency_factor": None}, False),
        ({"type": "Run"}, False),
    ],
)
def test_ef_qualification(extra, expected):
    assert season.qualifies_for_ef(ride("2026-12-02", **extra)) is expected


def test_same_day_ef_is_time_weighted():
    rides = [
        ride("2026-12-02", "a", icu_efficiency_factor=1.2, moving_time=3600),
        ride("2026-12-02", "b", hour=15, icu_efficiency_factor=1.5, moving_time=7200),
    ]
    result = build(rides=rides)
    assert by_date(result)["2026-12-02"]["ef"] == 1.4
    assert by_date(result)["2026-12-03"]["ef"] is None
    assert result["ef_qualifying_count"] == 2
    assert result["ef_rides"][0] == {
        "date": "2026-12-02",
        "ef": 1.2,
        "minutes": 60,
        "avg_power": 170,
        "avg_hr": 130,
        "name": "Synthetic ride",
    }


def test_rolling_ef_needs_three_rides_in_28_days():
    rides = [
        ride("2026-12-01", "a", icu_efficiency_factor=1.2),
        ride("2026-12-02", "b", icu_efficiency_factor=1.3),
        ride("2026-12-03", "c", icu_efficiency_factor=1.55),
    ]
    rows = by_date(build(rides=rides))
    assert rows["2026-12-02"]["ef_rolling_28d"] is None
    assert rows["2026-12-03"]["ef_rolling_28d"] == 1.35
    assert rows["2026-12-28"]["ef_rolling_28d"] == 1.35  # window starts 1 Dec
    assert rows["2026-12-29"]["ef_rolling_28d"] is None


def test_rolling_ef_key_and_window_follow_config(monkeypatch):
    monkeypatch.setattr(config, "EF_ROLLING_DAYS", 21)
    rides = [
        ride("2026-12-01", "a", icu_efficiency_factor=1.2),
        ride("2026-12-02", "b", icu_efficiency_factor=1.3),
        ride("2026-12-03", "c", icu_efficiency_factor=1.55),
    ]
    rows = by_date(build(rides=rides))
    assert all("ef_rolling_21d" in row for row in rows.values())
    assert not any("ef_rolling_28d" in row for row in rows.values())
    assert rows["2026-12-21"]["ef_rolling_21d"] == 1.35  # window starts 1 Dec
    assert rows["2026-12-22"]["ef_rolling_21d"] is None


def test_fitness_is_taken_per_day():
    wellness = [
        {"id": "2026-12-01", "ctl": 40.6},
        {"id": "2026-12-03", "ctl": 41.2},
        {"id": "2026-12-05", "ctl": None},
    ]
    rows = by_date(build(wellness=wellness))
    assert rows["2026-12-01"]["fitness"] == 41
    assert rows["2026-12-02"]["fitness"] is None
    assert rows["2026-12-03"]["fitness"] == 41
    assert rows["2026-12-05"]["fitness"] is None


def bests(five=None, twenty=None, sixty=None):
    return {"best_5min": five, "best_20min": twenty, "best_60min": sixty, "has_power": True}


def test_power_bests_roll_over_42_days():
    per_ride = [
        ("2026-12-03", bests(300, 250)),
        ("2026-12-02", bests(320, 240, 200)),
        ("2026-12-04", bests()),  # too short for any best
    ]
    result = season.build_season(
        CURRENT, date(2027, 1, 20), rides=[], wellness=[], cadence={}, power=per_ride,
        duplicates_dropped=0, skipped_strava=0,
    )["power_bests"]
    assert [r["date"] for r in result["rides"]] == ["2026-12-02", "2026-12-03"]
    rolling = {r["date"]: r for r in result["rolling"]}
    assert rolling["2026-12-01"]["best_20min_42d"] is None
    assert rolling["2026-12-03"] == {
        "days_to_event": -169, "date": "2026-12-03",
        "best_5min_42d": 320, "best_20min_42d": 250, "best_60min_42d": 200,
    }
    # 12 Jan is the 42nd day counting 2 Dec itself; a day later it has dropped out.
    assert rolling["2027-01-12"]["best_5min_42d"] == 320
    assert rolling["2027-01-13"]["best_5min_42d"] == 300
    assert rolling["2027-01-13"]["best_60min_42d"] is None
    assert rolling["2027-01-14"]["best_20min_42d"] is None


def test_non_cycling_exact_copy_does_not_displace_a_ride():
    cycling = ride("2026-12-02", "b", average_heartrate=None)
    other = ride("2026-12-02", "a", type="Workout")
    kept, dropped = season.select_rides([other, cycling])
    assert kept == [cycling]
    assert dropped == 0


def test_garmin_detection():
    assert season.uses_garmin([{"source": "GARMIN_CONNECT"}])
    assert season.uses_garmin([{"device_name": "GARMIN Edge"}])
    assert not season.uses_garmin([{"source": "UPLOAD", "device_name": None}])


def test_cadence_same_point_includes_the_cutoff_day_only_up_to_it():
    per_ride = [
        ("2025-12-10", {80: 100}),
        ("2025-12-29", {90: 300}),
        ("2025-12-30", {100: 5000}),
    ]
    result = season.cadence_same_point(per_ride, date(2025, 12, 29))
    assert result["total_seconds"] == 400
    assert result["median_rpm"] == 91.7
    assert {b["rpm"]: b["seconds"] for b in result["bins"] if b["seconds"]} == {80: 100, 90: 300}
    assert set(result) == {"bins", "median_rpm", "total_seconds"}


@pytest.mark.parametrize("per_ride", [[], [("2026-01-01", {80: 100})]])
def test_cadence_same_point_without_rides_by_the_cutoff(per_ride):
    assert season.cadence_same_point(per_ride, date(2025, 12, 29)) is None

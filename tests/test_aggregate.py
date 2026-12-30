from datetime import date

import pytest

from kotr_progress.aggregate import daily


def ride(local="2030-03-01T09:00:00", type="Ride", **extra):
    return {
        "id": "synthetic",
        "start_date_local": local,
        "type": type,
        "moving_time": 3600,
        "elapsed_time": 4000,
        "distance": 30_000.0,
        "total_elevation_gain": 250.0,
        "icu_joules": 600_000,
        **extra,
    }


def zero(day):
    return {
        "date": day,
        "km": 0,
        "minutes": 0,
        "kj": 0,
        "climb_m": 0,
        "sessions": 0,
        "longest_ride_km": 0,
        "longest_ride_minutes": 0,
    }


def test_sums_units_and_longest():
    rows, rejected = daily(
        [ride(), ride("2030-03-01T15:00:00", "VirtualRide", distance=45_500.0, moving_time=5400)],
        "2030-03-01",
        "2030-03-01",
    )
    assert rejected == 0
    assert rows == [
        {
            "date": "2030-03-01",
            "km": 75.5,
            "minutes": 150,
            "kj": 1200,
            "climb_m": 500,
            "sessions": 2,
            "longest_ride_km": 45.5,
            "longest_ride_minutes": 90,
        }
    ]


def test_zero_days_and_inclusive_range():
    rows, rejected = daily([ride("2030-03-02T09:00:00")], date(2030, 2, 28), date(2030, 3, 3))
    assert [r["date"] for r in rows] == ["2030-02-28", "2030-03-01", "2030-03-02", "2030-03-03"]
    assert [rows[0], rows[1], rows[3]] == [zero("2030-02-28"), zero("2030-03-01"), zero("2030-03-03")]
    assert rows[2]["sessions"] == 1
    assert rejected == 0


def test_empty_input():
    assert daily([], "2030-03-01", "2030-03-01") == ([zero("2030-03-01")], 0)


def test_non_cycling_is_ignored():
    activities = [
        ride(type="Other", moving_time=6 * 3600),
        ride(type="Rowing"),
        ride(type=None, distance=-1),
    ]
    assert daily(activities, "2030-03-01", "2030-03-01") == ([zero("2030-03-01")], 0)


def test_none_fields_count_as_zero():
    activity = ride(
        moving_time=None,
        elapsed_time=None,
        distance=None,
        total_elevation_gain=None,
        icu_joules=None,
    )
    rows, rejected = daily([activity], "2030-03-01", "2030-03-01")
    assert rows == [{**zero("2030-03-01"), "sessions": 1}]
    assert rejected == 0


def test_minutes_fall_back_to_elapsed_time():
    rows, _ = daily([ride(moving_time=None, elapsed_time=600)], "2030-03-01", "2030-03-01")
    assert rows[0]["minutes"] == 10


def test_midnight_spanning_ride_counts_on_start_date():
    activity = ride("2030-03-01T23:30:00", start_date="2030-03-02T00:30:00Z", moving_time=7200)
    rows, _ = daily([activity], "2030-03-01", "2030-03-02")
    assert rows[0]["minutes"] == 120
    assert rows[1] == zero("2030-03-02")


def test_out_of_range_and_undated_are_ignored():
    activities = [
        ride("2030-02-28T23:59:59"),
        ride("2030-03-02T00:00:00", distance=-1),
        ride(None),
    ]
    assert daily(activities, "2030-03-01", "2030-03-01") == ([zero("2030-03-01")], 0)


@pytest.mark.parametrize(
    "bad",
    [
        {"distance": -1},
        {"moving_time": -1},
        {"icu_joules": -1},
        {"total_elevation_gain": -1},
        {"distance": 500_001},
        {"moving_time": 1440 * 60 + 1},
    ],
)
def test_bad_values_are_rejected_and_counted(bad):
    rows, rejected = daily([ride(**bad), ride()], "2030-03-01", "2030-03-01")
    assert rejected == 1
    assert rows[0]["sessions"] == 1
    assert rows[0]["km"] == 30


def test_limits_are_accepted():
    activity = ride(distance=500_000, moving_time=1440 * 60)
    assert daily([activity], "2030-03-01", "2030-03-01")[1] == 0


def test_reversed_range_raises():
    with pytest.raises(ValueError):
        daily([], "2030-03-02", "2030-03-01")

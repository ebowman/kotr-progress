"""Cadence tests. All data is synthetic."""

import json

import pytest

from kotr_progress import cadence

LOWERS = list(range(40, 130, 5))


def filled(result):
    return {lower: n for lower, n in result["bins"].items() if n}


def ride(day, seconds, lower=85):
    return day, {lower: seconds}


@pytest.mark.parametrize("samples", [[], [None] * 5, [0] * 5, [-3, -90.0, 39.9, float("nan")]])
def test_nothing_to_bin(samples):
    result = cadence.bin_cadence(samples)
    assert result == {"bins": dict.fromkeys(LOWERS, 0), "dropped_high": 0}


def test_boundaries():
    result = cadence.bin_cadence([39.9, 40, 44.9, 45, 129.9, 130, 200])
    assert filled(result) == {40: 2, 45: 1, 125: 1}
    assert result["dropped_high"] == 2


def test_interval_and_floats():
    result = cadence.bin_cadence([87.3, 89.99, 130.0, None], interval_s=2)
    assert filled(result) == {85: 4}
    assert result["dropped_high"] == 2


def test_long_stream():
    result = cadence.bin_cadence([90] * (13 * 3600))
    assert filled(result) == {90: 46800}


def test_bad_interval():
    with pytest.raises(ValueError):
        cadence.bin_cadence([90], interval_s=0)


def test_season_sums_and_zero_fills():
    result = cadence.season_cadence(
        [ride("2030-01-01", 10, 80), ride("2030-01-02", 30, 90), ride("2030-01-03", 5, 80)]
    )
    assert [b["rpm"] for b in result["bins"]] == LOWERS
    assert {b["rpm"]: b["seconds"] for b in result["bins"] if b["seconds"]} == {80: 15, 90: 30}
    assert result["total_seconds"] == 45
    assert result["median_rpm"] == 91.2


def test_season_empty():
    result = cadence.season_cadence([])
    assert result["median_rpm"] is None
    assert result["total_seconds"] == 0
    assert len(result["bins"]) == len(LOWERS)


def test_median_single_bin_and_even_split():
    assert cadence.season_cadence([ride("2030-01-01", 1)])["median_rpm"] == 87.5
    split = [ride("2030-01-01", 10, 60), ride("2030-01-01", 10, 100)]
    assert cadence.season_cadence(split)["median_rpm"] == 65.0


@pytest.mark.parametrize(
    "seconds, expected",
    [
        # Half of 500 s is 250 s: 150 s into the 300 s of the 85 bin.
        ({80: 100, 85: 300, 90: 100}, 87.5),
        # 250 s into the 300 s of the 80 bin: 80 + 5 * 250 / 300.
        ({80: 300, 85: 100, 90: 100}, 84.2),
        # 50 s into the 300 s of the 90 bin: 90 + 5 * 50 / 300.
        ({80: 100, 85: 100, 90: 300}, 90.8),
    ],
)
def test_median_is_interpolated_within_its_bin(seconds, expected):
    assert cadence.season_cadence([("2030-01-01", seconds)])["median_rpm"] == expected


def test_mismatched_bins_are_rejected():
    with pytest.raises(ValueError):
        cadence.season_cadence([ride("2030-01-01", 1, 87)])


def test_monthly_median_threshold_and_order():
    per_ride = [
        ride("2030-03-01", 1800, 90),
        ride("2030-01-05", 900),
        ride("2030-01-20", 900),
        ride("2030-02-01", 1799),
    ]
    assert cadence.monthly_median(per_ride) == [
        {"month": "2030-01", "median_rpm": 87.5, "seconds": 1800},
        {"month": "2030-03", "median_rpm": 92.5, "seconds": 1800},
    ]


def test_rolling_median_window():
    per_ride = [
        ride("2030-01-29", 1000, 100),
        ride("2030-01-01", 1800, 60),
        ride("2030-01-28", 100, 100),
        ride("2030-01-28", 100, 100),
        ride("2030-03-15", 1799),
    ]
    # 01-28 still sees 01-01 (28th day); 01-29 does not and has only 1200 s.
    assert cadence.rolling_median(per_ride) == [
        {"date": "2030-01-01", "median_rpm": 62.5},
        # 1000 s into the 1800 s of the 60 bin.
        {"date": "2030-01-28", "median_rpm": 62.8},
    ]
    assert cadence.rolling_median(per_ride, min_seconds=1200)[2] == {
        "date": "2030-01-29",
        "median_rpm": 102.5,
    }


def test_rolling_and_monthly_empty():
    assert cadence.rolling_median([]) == []
    assert cadence.monthly_median([]) == []


POWER = {"best_5min": 250, "best_20min": None, "best_60min": None, "has_power": True}
ENTRY = {
    "cadence": {"bins": {"40": 5}, "dropped_high": 0},
    "power": POWER,
    "v": 2,
}


def test_cache_round_trip_creates_directory(tmp_path):
    directory = tmp_path / "raw" / "cadence"
    cache = cadence.CadenceCache(directory)
    assert cache.load("i1") is None
    binned = cadence.bin_cadence([90, 131])
    cache.save("i1", {**binned, "samples": [90, 131]}, {**POWER, "samples": [250]})
    assert cache.load("i1") == {"cadence": binned, "power": POWER}
    stored = json.loads((directory / "i1.json").read_text())
    assert set(stored) == {"cadence", "power", "v"}
    assert "samples" not in (directory / "i1.json").read_text()


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"\xff", b"[]"]
    + [
        json.dumps(entry).encode()
        for entry in (
            {"bins": {"40": 5}, "dropped_high": 0},  # before power was cached
            {key: value for key, value in ENTRY.items() if key != "v"},
            {**ENTRY, "v": 1},
            {key: value for key, value in ENTRY.items() if key != "power"},
            {**ENTRY, "cadence": {"bins": {"40": "1"}, "dropped_high": 0}},
            {**ENTRY, "cadence": {"bins": [], "dropped_high": 0}},
            {**ENTRY, "power": {**POWER, "best_5min": "250"}},
            {**ENTRY, "power": {**POWER, "has_power": 1}},
        )
    ],
)
def test_unusable_cache_file_is_a_miss(tmp_path, content):
    (tmp_path / "i1.json").write_bytes(content)
    assert cadence.CadenceCache(tmp_path).load("i1") is None


def test_cache_is_off_without_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cache = cadence.CadenceCache()
    cache.save("i1", cadence.bin_cadence([90]), POWER)
    assert cache.load("i1") is None
    assert list(tmp_path.iterdir()) == []


def test_cache_rejects_path_like_id(tmp_path):
    with pytest.raises(ValueError):
        cadence.CadenceCache(tmp_path).save("../i1", cadence.bin_cadence([]), POWER)

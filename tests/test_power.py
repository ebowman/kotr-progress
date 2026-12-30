import pytest

from kotr_progress import power


def test_constant_power():
    assert power.best_mean_power([200] * 600, 300) == 200


def test_step_finds_the_best_window():
    samples = [100] * 500 + [300] * 300 + [100] * 500
    assert power.best_mean_power(samples, 300) == 300
    assert power.best_mean_power(samples, 600) == 200


def test_spikes_are_zeroed_and_counted():
    samples = [2500, 2501, 9999, 100]
    assert power.clean_power(samples) == ([2500, 0, 0, 100], 2)
    assert power.best_mean_power([200] * 299 + [30_000], 300) == 199


def test_none_negative_and_nan_count_as_zero():
    samples = [None, -50, float("nan"), 400]
    assert power.clean_power(samples) == ([0, 0, 0, 400], 0)
    assert power.best_mean_power(samples, 4) == 100


def test_ride_shorter_than_the_window():
    assert power.best_mean_power([200] * 299, 300) is None
    assert power.best_mean_power([], 300) is None


def test_two_second_samples():
    samples = [100] * 150 + [300] * 150
    assert power.best_mean_power(samples, 300, interval_s=2) == 300
    assert power.best_mean_power(samples, 600, interval_s=2) == 200
    assert power.best_mean_power(samples, 602, interval_s=2) is None


@pytest.mark.parametrize("window_s, interval_s", [(0, 1), (300, 0)])
def test_invalid_arguments(window_s, interval_s):
    with pytest.raises(ValueError):
        power.best_mean_power([1], window_s, interval_s)


def test_ride_bests():
    assert power.ride_bests([200] * 1200) == {
        "best_5min": 200, "best_20min": 200, "best_60min": None, "has_power": True,
    }


@pytest.mark.parametrize("samples", [[], [None] * 4000, [0] * 4000])
def test_ride_bests_without_power(samples):
    assert power.ride_bests(samples) == {
        "best_5min": None, "best_20min": None, "best_60min": None, "has_power": False,
    }

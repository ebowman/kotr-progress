"""Best mean power from per-sample power streams (pure functions)."""

import math
from collections.abc import Iterable
from itertools import accumulate

SPIKE_WATTS = 2500
WINDOWS = {"best_5min": 300, "best_20min": 1200, "best_60min": 3600}


def clean_power(samples: Iterable[float | None]) -> tuple[list[float], int]:
    """Return ``(watts, spikes)`` with one value per sample.

    None (coasting or dropouts), NaN and negative values become 0 W, so gaps can
    never raise a mean. Values above ``SPIKE_WATTS`` become 0 W too and are
    counted in ``spikes``.
    """
    watts, spikes = [], 0
    for value in samples:
        # "not >" also drops NaN.
        if value is None or not value > 0:
            watts.append(0)
        elif value > SPIKE_WATTS:
            spikes += 1
            watts.append(0)
        else:
            watts.append(value)
    return watts, spikes


def best_mean_power(
    samples: Iterable[float | None], window_s: float, interval_s: float = 1
) -> int | None:
    """Highest mean power in watts over any ``window_s`` seconds of the ride.

    Samples are ``interval_s`` seconds apart and cleaned by ``clean_power``.
    None if the ride holds under ``window_s`` seconds of samples.
    """
    if window_s <= 0 or interval_s <= 0:
        raise ValueError("window_s and interval_s must be positive")
    watts, _ = clean_power(samples)
    size = math.ceil(window_s / interval_s)
    if len(watts) < size:
        return None
    sums = list(accumulate(watts, initial=0))
    return round(max(sums[i + size] - sums[i] for i in range(len(watts) - size + 1)) / size)


def ride_bests(samples: Iterable[float | None], interval_s: float = 1) -> dict:
    """The ride's best efforts plus ``has_power``.

    A stream without a single usable reading has no power: every best is None,
    rather than 0 W.
    """
    watts, _ = clean_power(samples)
    has_power = any(watts)
    bests = {
        name: best_mean_power(watts, window_s, interval_s) if has_power else None
        for name, window_s in WINDOWS.items()
    }
    return {**bests, "has_power": has_power}

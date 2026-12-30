"""Cadence histograms built from per-sample cadence streams, and the ride cache.

The functions are pure; only ``CadenceCache`` touches the disk. The caller is
responsible for passing only cycling activities that survived de-duplication.

A ``bins`` mapping is ``{lower_rpm: seconds}``, as in the ``"bins"`` entry of
``bin_cadence``'s result. Each bin covers ``[lower, lower + width)``, cut off at
``hi``. Aggregating functions must be given the same ``lo``, ``hi`` and
``width`` that were used for binning.
"""

import json
import re
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from pathlib import Path

from kotr_progress.power import WINDOWS

LO_RPM = 40
HI_RPM = 130
WIDTH_RPM = 5
MIN_SECONDS = 1800
WINDOW_DAYS = 28

PerRide = Iterable[tuple[str, Mapping[int, float]]]


def bin_cadence(
    samples: Iterable[float | None],
    interval_s: float = 1,
    lo: int = LO_RPM,
    hi: int = HI_RPM,
    width: int = WIDTH_RPM,
) -> dict:
    """Bin cadence samples into seconds per rpm range.

    Returns ``{"bins": {lower_rpm: seconds}, "dropped_high": seconds}`` with every
    bin present. None and values below ``lo`` (including coasting) are dropped;
    values of ``hi`` or more are only counted in ``dropped_high``.
    """
    if interval_s <= 0:
        raise ValueError("interval_s must be positive")
    counts = dict.fromkeys(range(lo, hi, width), 0)
    high = 0
    for value in samples:
        # "not >=" also drops NaN.
        if value is None or not value >= lo:
            continue
        if value >= hi:
            high += 1
        else:
            counts[lo + int((value - lo) // width) * width] += 1
    return {
        "bins": {lower: round(n * interval_s) for lower, n in counts.items()},
        "dropped_high": round(high * interval_s),
    }


def season_cadence(
    per_ride: PerRide, lo: int = LO_RPM, hi: int = HI_RPM, width: int = WIDTH_RPM
) -> dict:
    """Sum rides into one histogram with every bin from ``lo`` to ``hi`` in order."""
    totals = _sum_bins((bins for _, bins in per_ride), lo, hi, width)
    return {
        "bins": [{"rpm": lower, "seconds": n} for lower, n in totals.items()],
        "median_rpm": _median(totals, hi, width),
        "total_seconds": sum(totals.values()),
    }


def monthly_median(
    per_ride: PerRide, lo: int = LO_RPM, hi: int = HI_RPM, width: int = WIDTH_RPM
) -> list[dict]:
    """Median cadence per month, omitting months with under ``MIN_SECONDS``."""
    months: dict[str, list] = {}
    for day, bins in per_ride:
        months.setdefault(date.fromisoformat(day).isoformat()[:7], []).append(bins)
    result = []
    for month in sorted(months):
        totals = _sum_bins(months[month], lo, hi, width)
        seconds = sum(totals.values())
        if seconds >= MIN_SECONDS:
            result.append(
                {"month": month, "median_rpm": _median(totals, hi, width), "seconds": seconds}
            )
    return result


def rolling_median(
    per_ride: PerRide,
    window_days: int = WINDOW_DAYS,
    min_seconds: float = MIN_SECONDS,
    lo: int = LO_RPM,
    hi: int = HI_RPM,
    width: int = WIDTH_RPM,
) -> list[dict]:
    """Trailing-window median for each date that has a ride.

    The window is the ``window_days`` calendar days ending on that date,
    inclusive. Dates whose window holds under ``min_seconds`` are omitted.
    """
    rides = [(date.fromisoformat(day), bins) for day, bins in per_ride]
    result = []
    for end in sorted({day for day, _ in rides}):
        start = end - timedelta(days=window_days - 1)
        totals = _sum_bins((bins for day, bins in rides if start <= day <= end), lo, hi, width)
        median = _median(totals, hi, width)
        if median is not None and sum(totals.values()) >= min_seconds:
            result.append({"date": end.isoformat(), "median_rpm": median})
    return result


def _sum_bins(
    rides: Iterable[Mapping[int, float]], lo: int, hi: int, width: int
) -> dict[int, int]:
    totals = dict.fromkeys(range(lo, hi, width), 0)
    for bins in rides:
        for lower, seconds in bins.items():
            if lower not in totals:
                raise ValueError("bins do not match lo, hi and width")
            totals[lower] += seconds
    return {lower: round(seconds) for lower, seconds in totals.items()}


def _median(totals: Mapping[int, int], hi: int, width: int) -> float | None:
    """Median rpm to one decimal place, or None without data.

    Interpolates linearly within the bin holding the 50th-percentile second,
    taking that bin's seconds as spread uniformly across its rpm range.
    """
    total = sum(totals.values())
    running = 0
    for lower, seconds in totals.items():
        running += seconds
        if total and running * 2 >= total:
            share = (total / 2 - (running - seconds)) / seconds
            return round(lower + share * (min(lower + width, hi) - lower), 1)
    return None


class CadenceCache:
    """On-disk cache of what is derived from one ride's streams, a JSON file each.

    An entry holds the ``bin_cadence`` result and the ``power.ride_bests`` result,
    never raw samples. Entries of another ``VERSION`` are misses. Disabled when
    ``directory`` is None. Entries do not record the binning parameters, so use a
    separate directory if they change.
    """

    VERSION = 2

    def __init__(self, directory: Path | str | None = None) -> None:
        self.directory = None if directory is None else Path(directory)

    def load(self, activity_id: str) -> dict | None:
        """Return ``{"cadence": ..., "power": ...}``, or None if absent or unusable."""
        if self.directory is None:
            return None
        path = self._path(activity_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["v"] != self.VERSION:
                return None
            bins = {int(lower): seconds for lower, seconds in data["cadence"]["bins"].items()}
            high = data["cadence"]["dropped_high"]
            bests = {name: data["power"][name] for name in WINDOWS}
            has_power = data["power"]["has_power"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
        if not all(type(n) is int and n >= 0 for n in (*bins.values(), high)):
            return None
        if not all(n is None or (type(n) is int and n >= 0) for n in bests.values()):
            return None
        if type(has_power) is not bool:
            return None
        return {
            "cadence": {"bins": bins, "dropped_high": high},
            "power": {**bests, "has_power": has_power},
        }

    def save(self, activity_id: str, cadence: Mapping, power: Mapping) -> None:
        """Store a ``bin_cadence`` result and a ``ride_bests`` result."""
        if self.directory is None:
            return
        path = self._path(activity_id)
        entry = {
            "cadence": {
                "bins": dict(cadence["bins"]),
                "dropped_high": cadence["dropped_high"],
            },
            "power": {name: power[name] for name in (*WINDOWS, "has_power")},
            "v": self.VERSION,
        }
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(entry), encoding="utf-8")
        temporary.replace(path)

    def _path(self, activity_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", activity_id):
            raise ValueError("activity_id is not usable as a file name")
        return self.directory / f"{activity_id}.json"

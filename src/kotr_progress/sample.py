"""Synthetic preview data: ``python -m kotr_progress.sample --out site/data/progress.json``.

Every number is invented by a seeded random generator and then passed through the
real build, so the page can be developed without any real training data.
"""

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from kotr_progress import build, config, privacy

DEFAULT_TODAY = date(2026, 12, 30)  # 30 days into the current season
SEED = 27

_NAMES = {
    "steady": ("Sample endurance spin", "Sample steady hour", "Sample base ride"),
    "hard": ("Sample intervals", "Sample climbing repeats", "Sample group effort"),
    "long": ("Sample long ride", "Sample weekend loop"),
}


def _season_of(day: date) -> tuple[int, config.Season] | None:
    for index, season in enumerate(config.SEASONS[: build.DRAWN_SEASONS]):
        if season.first_date <= day <= season.event_date + timedelta(config.EVENT_EXTRA_DAYS):
            return index, season
    return None


def _ride(day: date) -> dict | None:
    """The invented ride of a day, or None for a rest day. Same day, same ride."""
    found = _season_of(day)
    if found is None:
        return None
    index, season = found
    rng = random.Random(f"{SEED}-{day.isoformat()}")
    progress = min(1.0, (day - season.first_date).days / (season.event_date - season.first_date).days)
    current = index == 0
    weekend = day.weekday() >= 5
    if day.weekday() in (0, 4) or rng.random() < (0.14 if current else 0.2):
        return None

    indoor = day.month in (12, 1, 2) and rng.random() < 0.9 or day.month == 3 and rng.random() < 0.5
    kind = "long" if weekend else "hard" if day.weekday() == 2 else "steady"
    hours = rng.uniform(1.6, 2.6) if weekend else rng.uniform(0.75, 1.4)
    hours *= (0.8 + 0.8 * progress * (1.4 if weekend else 0.5)) * (1.08 if current else 1.0)
    if indoor:
        hours *= 0.8
    seconds = round(hours * 3600)
    watts = rng.uniform(165, 185) + 18 * progress + (6 if current else 0)
    if kind == "hard":
        watts += 20
    heartrate = rng.uniform(128, 136) + (14 if kind == "hard" else 0)
    speed = rng.uniform(28, 31) if indoor else rng.uniform(24, 28)
    climb_per_km = rng.uniform(2, 7) if indoor else rng.uniform(7, 16) + 6 * progress
    distance = speed * hours * 1000
    return {
        "id": f"sample{day:%Y%m%d}",
        "name": rng.choice(_NAMES[kind]),
        "type": "VirtualRide" if indoor else "Ride",
        "source": "GARMIN_CONNECT",
        "start_date_local": f"{day.isoformat()}T09:00:00",
        "moving_time": seconds,
        "elapsed_time": seconds + 120,
        "distance": round(distance),
        "total_elevation_gain": round(distance / 1000 * climb_per_km),
        "icu_joules": round(watts * seconds),
        "average_heartrate": round(heartrate, 1),
        "icu_average_watts": round(watts),
        "icu_weighted_avg_watts": round(watts * (1.08 if kind == "hard" else 1.02)),
        "icu_efficiency_factor": watts * 1.02 / heartrate,
        "icu_variability_index": 1.12 if kind == "hard" else round(rng.uniform(1.0, 1.05), 2),
        "icu_intensity": rng.uniform(80, 90) if kind == "hard" else rng.uniform(60, 74),
    }


def _days(first: date, last: date):
    for offset in range((last - first).days + 1):
        yield first + timedelta(offset)


def fetch_activities(oldest: date, newest: date) -> dict:
    rides = [ride for day in _days(oldest, newest) if (ride := _ride(day))]
    return {"activities": rides, "skipped_strava": 0}


def fetch_wellness(oldest: date, newest: date) -> list[dict]:
    """Fitness as a 42-day average of an invented load."""
    current = oldest >= config.SEASONS[0].first_date
    fitness = 38.0 if current else 33.0
    records = []
    for day in _days(oldest, newest):
        ride = _ride(day)
        load = 0.0
        if ride:
            load = ride["moving_time"] / 3600 * (ride["icu_intensity"] / 100) ** 2 * 100
        fitness += (load - fitness) / 42
        records.append({"id": day.isoformat(), "ctl": fitness})
    return records


def fetch_streams(activity_id: str) -> dict[str, list[float]]:
    """One sample a second, held for ten seconds at a time."""
    day = date.fromisoformat(activity_id.removeprefix("sample"))
    ride = _ride(day)
    rng = random.Random(f"{SEED}-cadence-{activity_id}")
    index, _ = _season_of(day)
    centre = (88 if index == 0 else 83) + rng.uniform(-3, 3)
    samples: list[float] = []
    for _ in range(ride["moving_time"] // 10):
        samples.extend([round(rng.gauss(centre, 8))] * 10)
    return {"cadence": samples, "watts": _watts(activity_id, ride)}


def _watts(activity_id: str, ride: dict) -> list[float]:
    """Noise around the ride's average, with one sustained and one short effort."""
    rng = random.Random(f"{SEED}-watts-{activity_id}")
    average = ride["icu_average_watts"]
    count = ride["moving_time"] // 10
    samples = [max(0.0, rng.gauss(average, 30)) for _ in range(count)]
    hard = ride["icu_intensity"] >= 80
    for blocks, boost in ((120, 35 if hard else 8), (30, 90 if hard else 25)):
        start = rng.randrange(max(1, count - blocks))
        for index in range(start, min(count, start + blocks)):
            samples[index] = average + boost * rng.uniform(0.8, 1.2)
    return [round(value) for value in samples for _ in range(10)]


def document(today: date = DEFAULT_TODAY) -> dict:
    """The synthetic document, marked with ``page.sample``."""
    result = build.build(
        today,
        fetch_activities=fetch_activities,
        fetch_wellness=fetch_wellness,
        fetch_streams=fetch_streams,
        cache_dir=None,
    )
    result["page"]["sample"] = True
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m kotr_progress.sample")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--today", type=date.fromisoformat, default=DEFAULT_TODAY)
    args = parser.parse_args(argv)

    result = document(args.today)
    problems = privacy.validate(result)
    if problems:
        print("Sample failed: privacy check", *problems, sep="\n", file=sys.stderr)
        return 1
    build.write_json(result, args.out)
    print(build.summary(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())

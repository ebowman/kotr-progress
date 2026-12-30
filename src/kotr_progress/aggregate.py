"""Daily cycling totals from an activity list (pure functions).

Only cycling activities count, for every metric. Rows carry calendar dates only:
no times of day and no activity ids. De-duplicate with ``dedupe`` first.
"""

from datetime import date, timedelta

from kotr_progress.dedupe import CYCLING_TYPES

MAX_DISTANCE_METRES = 500_000
MAX_MINUTES = 1440


def daily(
    activities: list[dict], first_date: date | str, last_date: date | str
) -> tuple[list[dict], int]:
    """Return ``(rows, rejected)`` for every day from first to last, inclusive.

    Rows are in date order, zero-filled and unrounded. ``rejected`` counts cycling
    activities in the range left out of the sums for having a negative value, a
    distance over 500 km or more than 1440 minutes. Activities outside the range,
    or without a readable ``start_date_local``, are ignored.
    """
    first, last = _as_date(first_date), _as_date(last_date)
    if first > last:
        raise ValueError("first_date must not be after last_date")

    rows = {}
    for offset in range((last - first).days + 1):
        day = (first + timedelta(days=offset)).isoformat()
        rows[day] = {
            "date": day,
            "km": 0.0,
            "minutes": 0.0,
            "kj": 0.0,
            "climb_m": 0.0,
            "sessions": 0,
            "longest_ride_km": 0.0,
            "longest_ride_minutes": 0.0,
        }

    rejected = 0
    for activity in activities:
        if activity.get("type") not in CYCLING_TYPES:
            continue
        row = rows.get(str(activity.get("start_date_local") or "")[:10])
        if row is None:
            continue

        metres = activity.get("distance")
        seconds = activity.get("moving_time")
        if seconds is None:
            seconds = activity.get("elapsed_time")
        joules = activity.get("icu_joules")
        climb = activity.get("total_elevation_gain")
        metres, seconds, joules, climb = (
            0 if value is None else value for value in (metres, seconds, joules, climb)
        )
        if (
            min(metres, seconds, joules, climb) < 0
            or metres > MAX_DISTANCE_METRES
            or seconds / 60 > MAX_MINUTES
        ):
            rejected += 1
            continue

        km, minutes = metres / 1000, seconds / 60
        row["km"] += km
        row["minutes"] += minutes
        row["kj"] += joules / 1000
        row["climb_m"] += climb
        row["sessions"] += 1
        row["longest_ride_km"] = max(row["longest_ride_km"], km)
        row["longest_ride_minutes"] = max(row["longest_ride_minutes"], minutes)

    return list(rows.values()), rejected


def _as_date(value: date | str) -> date:
    return date.fromisoformat(value) if isinstance(value, str) else value

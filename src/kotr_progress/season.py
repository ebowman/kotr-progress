"""Align one season on days to event and derive its metrics (pure functions).

Only the fields picked here reach the output: no times of day, coordinates,
body weight or activity ids.
"""

from datetime import date, timedelta

from kotr_progress import config
from kotr_progress.aggregate import CYCLING_TYPES, daily
from kotr_progress.cadence import monthly_median, rolling_median, season_cadence
from kotr_progress.config import Season
from kotr_progress.dedupe import dedupe
from kotr_progress.power import WINDOWS

_TOTALS = ("km", "minutes", "kj", "climb_m")


def window(season: Season, today: date) -> tuple[date, date] | None:
    """First and last day with data, or None if the season has not started."""
    last = min(season.event_date + timedelta(days=config.EVENT_EXTRA_DAYS), today)
    return (season.first_date, last) if season.first_date <= last else None


def select_rides(activities: list[dict]) -> tuple[list[dict], int]:
    """Return ``(kept, duplicates_dropped)`` for the cycling activities only.

    Filtering comes first so that a non-cycling copy can never displace a ride.
    """
    kept, dropped = dedupe([a for a in activities if a.get("type") in CYCLING_TYPES])
    return kept, len(dropped)


def counted_rides(rides: list[dict], first: date, last: date) -> list[dict]:
    """The rides in the window that ``daily`` includes in its sums, in date order."""
    counted = []
    for ride in rides:
        day = _day(ride)
        if not first.isoformat() <= day <= last.isoformat():
            continue
        if daily([ride], first, last)[1] == 0:
            counted.append(ride)
    return sorted(counted, key=_day)


def uses_garmin(rides: list[dict]) -> bool:
    return any(
        ride.get("source") == "GARMIN_CONNECT"
        or "garmin" in str(ride.get("device_name") or "").lower()
        for ride in rides
    )


def qualifies_for_ef(ride: dict) -> bool:
    """Whether a ride is steady endurance riding with power, HR and an EF.

    Intensity must lie within the floor and ceiling (both inclusive); anything
    easier than the floor is recovery riding.
    """
    intensity = ride.get("icu_intensity")
    variability = ride.get("icu_variability_index")
    if intensity is None or variability is None:
        return False
    # Intervals.icu may give intensity as a percentage (68.5) or a fraction
    # (0.685). No real ride is at 2x threshold, so values over 2 are percentages.
    if intensity > 2:
        intensity /= 100
    power = ride.get("icu_weighted_avg_watts") or ride.get("icu_average_watts")
    return bool(
        ride.get("type") in CYCLING_TYPES
        and _seconds(ride) >= config.EF_MIN_MINUTES * 60
        and power
        and ride.get("average_heartrate")
        and ride.get("icu_efficiency_factor")
        and variability <= config.EF_MAX_VARIABILITY_INDEX
        and intensity <= config.EF_MAX_INTENSITY
        and intensity >= config.EF_MIN_INTENSITY
    )


def cadence_summary(
    per_ride: list[tuple[str, dict]], rides_without_cadence: int, rides_failed: int
) -> dict:
    """The season's ``cadence`` object from ``(date, bins)`` pairs."""
    return {
        **season_cadence(per_ride),
        "rides_without_cadence": rides_without_cadence,
        "rides_failed": rides_failed,
        "monthly": monthly_median(per_ride),
        "rolling": rolling_median(per_ride),
    }


def cadence_same_point(per_ride: list[tuple[str, dict]], cutoff: date) -> dict | None:
    """Cadence distribution of the rides dated on or before ``cutoff``.

    None if those rides hold no cadence data.
    """
    result = season_cadence([(day, bins) for day, bins in per_ride if day <= cutoff.isoformat()])
    return result if result["total_seconds"] else None


def build_season(
    season: Season,
    today: date,
    *,
    rides: list[dict],
    wellness: list[dict],
    cadence: dict,
    duplicates_dropped: int,
    skipped_strava: int,
    same_point: dict | None = None,
    power: list[tuple[str, dict]] | None = None,
) -> dict:
    """Return the published object for one season.

    ``rides`` are the de-duplicated cycling activities from ``select_rides``.
    Days after ``today`` get no row. ``power`` holds ``(date, bests)`` pairs of
    this season's rides only, so its trailing windows never reach further back.
    """
    bounds = window(season, today)
    days, rejected, counted = [], 0, []
    if bounds:
        days, rejected = daily(rides, *bounds)
        counted = counted_rides(rides, *bounds)

    ef_rides = [ride for ride in counted if qualifies_for_ef(ride)]
    wellness_by_date = {str(record.get("id")): record for record in wellness}

    rows = []
    ef_key = f"ef_rolling_{config.EF_ROLLING_DAYS}d"
    totals = dict.fromkeys(_TOTALS, 0.0)
    sessions = 0
    longest_km = biggest_climb = 0.0
    biggest_climb_date = None
    for day in days:
        current = date.fromisoformat(day["date"])
        for name in _TOTALS:
            totals[name] += day[name]
        sessions += day["sessions"]
        longest_km = max(longest_km, day["longest_ride_km"])
        if day["climb_m"] > biggest_climb:
            biggest_climb, biggest_climb_date = day["climb_m"], day["date"]
        record = wellness_by_date.get(day["date"], {})
        rows.append(
            {
                "days_to_event": (current - season.event_date).days,
                "date": day["date"],
                "km": round(day["km"], 1),
                "minutes": round(day["minutes"]),
                "kj": round(day["kj"]),
                "climb_m": round(day["climb_m"]),
                "sessions": day["sessions"],
                "cum_km": round(totals["km"], 1),
                "cum_minutes": round(totals["minutes"]),
                "cum_kj": round(totals["kj"]),
                "cum_climb_m": round(totals["climb_m"]),
                "longest_ride_km_so_far": round(longest_km, 1),
                "biggest_climb_day_m_so_far": round(biggest_climb),
                "ef": _day_ef(ef_rides, day["date"]),
                ef_key: _rolling_ef(ef_rides, current),
                "fitness": _rounded(record.get("ctl")),
            }
        )

    return {
        "label": season.label,
        "event_date": season.event_date.isoformat(),
        "first_date": season.first_date.isoformat(),
        "totals": {
            "km": round(totals["km"], 1),
            "minutes": round(totals["minutes"]),
            "kj": round(totals["kj"]),
            "climb_m": round(totals["climb_m"]),
            "sessions": sessions,
        },
        "longest_ride": _longest_ride(counted),
        "biggest_climb_day": None
        if biggest_climb_date is None
        else {"climb_m": round(biggest_climb), "date": biggest_climb_date},
        "duplicates_dropped": duplicates_dropped,
        "skipped_strava": skipped_strava,
        "rejected": rejected,
        "ef_qualifying_count": len(ef_rides),
        "ef_rides": [
            {
                "date": _day(ride),
                "ef": round(ride["icu_efficiency_factor"], 2),
                "minutes": round(_seconds(ride) / 60),
                "avg_power": _rounded(ride.get("icu_average_watts")),
                "avg_hr": round(ride["average_heartrate"]),
                "name": _name(ride),
            }
            for ride in ef_rides
        ],
        "cadence": cadence,
        "cadence_same_point": same_point,
        "power_bests": _power_bests(power or [], rows),
        "rows": rows,
    }


def _day(ride: dict) -> str:
    return str(ride.get("start_date_local") or "")[:10]


def _seconds(ride: dict) -> float:
    seconds = ride.get("moving_time")
    if seconds is None:
        seconds = ride.get("elapsed_time")
    return seconds or 0


def _name(ride: dict) -> str | None:
    name = ride.get("name")
    return name if isinstance(name, str) else None


def _rounded(value: float | None) -> int | None:
    return None if value is None else round(value)


def _longest_ride(rides: list[dict]) -> dict | None:
    longest = max(rides, key=lambda ride: ride.get("distance") or 0, default=None)
    if longest is None or not longest.get("distance"):
        return None
    return {
        "km": round(longest["distance"] / 1000, 1),
        "date": _day(longest),
        "name": _name(longest),
    }


def _day_ef(rides: list[dict], day: str) -> float | None:
    """Time-weighted mean EF of the day's qualifying rides."""
    todays = [ride for ride in rides if _day(ride) == day]
    if not todays:
        return None
    weighted = sum(ride["icu_efficiency_factor"] * _seconds(ride) for ride in todays)
    return round(weighted / sum(_seconds(ride) for ride in todays), 2)


def _rolling_ef(rides: list[dict], end: date) -> float | None:
    """Unweighted mean EF of the qualifying rides in the trailing window."""
    start = (end - timedelta(days=config.EF_ROLLING_DAYS - 1)).isoformat()
    values = [
        ride["icu_efficiency_factor"] for ride in rides if start <= _day(ride) <= end.isoformat()
    ]
    if len(values) < config.EF_ROLLING_MIN_RIDES:
        return None
    return round(sum(values) / len(values), 2)


def _power_bests(per_ride: list[tuple[str, dict]], rows: list[dict]) -> dict:
    """Each ride's best efforts, and per row the best of the trailing window."""
    rides = sorted(
        (
            {"date": day, **{name: bests[name] for name in WINDOWS}}
            for day, bests in per_ride
            if any(bests[name] is not None for name in WINDOWS)
        ),
        key=lambda ride: ride["date"],
    )
    rolling = []
    for row in rows:
        end = date.fromisoformat(row["date"])
        start = (end - timedelta(days=config.POWER_ROLLING_DAYS - 1)).isoformat()
        inside = [ride for ride in rides if start <= ride["date"] <= row["date"]]
        entry = {"days_to_event": row["days_to_event"], "date": row["date"]}
        for name in WINDOWS:
            entry[f"{name}_{config.POWER_ROLLING_DAYS}d"] = max(
                (ride[name] for ride in inside if ride[name] is not None), default=None
            )
        rolling.append(entry)
    return {"rides": rides, "rolling": rolling}

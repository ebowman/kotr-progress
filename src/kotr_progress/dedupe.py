"""Remove duplicate copies of the same session from an activity list (pure functions).

Start times are compared on UTC ``start_date`` when both activities have it, and on
``start_date_local`` otherwise. Three rules identify a copy:

* ``exact``: same start to the second and same elapsed time.
* ``overlap``: same sport family and the time ranges overlap by at least 80% of the
  shorter one.
* ``hour_shift``: local-time comparison only. Same sport family, starts one hour apart
  (to within 120 seconds) and elapsed times differing by at most 2% of the longer one.

Known limitation of ``hour_shift``: without UTC times on both copies, two genuine
sessions of equal length starting about an hour apart are merged.
"""

from datetime import UTC, datetime, timedelta
from typing import NamedTuple

CYCLING_TYPES = frozenset(
    {
        "Ride",
        "VirtualRide",
        "GravelRide",
        "MountainBikeRide",
        "EBikeRide",
        "EMountainBikeRide",
        "TrackRide",
        "Velomobile",
        "Handcycle",
    }
)

MIN_OVERLAP = 0.8
HOUR_SHIFT = timedelta(hours=1)
HOUR_SHIFT_TOLERANCE_SECONDS = 120
MAX_SHIFTED_ELAPSED_DIFFERENCE = 0.02


class _Session(NamedTuple):
    utc: datetime | None
    local: datetime | None
    elapsed: float | None
    family: str | None


def dedupe(activities: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split activities into ``(kept, dropped)`` without modifying the input.

    ``kept`` holds the original dicts in input order. Each ``dropped`` entry is
    ``{"id": ..., "duplicate_of": ..., "rule": ...}``, also in input order.

    Activities are considered best copy first and each is compared only with those
    already kept, so a chain of partial overlaps cannot merge distinct sessions.
    """
    sessions = [_session(activity) for activity in activities]
    kept: list[int] = []
    dropped: dict[int, dict] = {}
    for index in sorted(range(len(activities)), key=lambda i: _preference(activities[i])):
        match = _find_match(sessions[index], kept, sessions)
        if match is None:
            kept.append(index)
        else:
            original, rule = match
            dropped[index] = {
                "id": activities[index].get("id"),
                "duplicate_of": activities[original].get("id"),
                "rule": rule,
            }
    return (
        [activities[i] for i in sorted(kept)],
        [dropped[i] for i in sorted(dropped)],
    )


def _preference(activity: dict) -> tuple[int, bool, str]:
    """Sort key, best copy first: most core fields, then power, then lowest id."""
    has_power = (
        activity.get("icu_weighted_avg_watts") is not None
        or activity.get("icu_average_watts") is not None
    )
    core = has_power + sum(
        activity.get(name) is not None
        for name in ("average_heartrate", "distance", "total_elevation_gain")
    )
    return (-core, not has_power, str(activity.get("id") or ""))


def _session(activity: dict) -> _Session:
    utc = _parse(activity.get("start_date"))
    if utc is not None and utc.tzinfo is not None:
        utc = utc.astimezone(UTC).replace(tzinfo=None)
    local = _parse(activity.get("start_date_local"))
    if local is not None:
        local = local.replace(tzinfo=None)
    elapsed = activity.get("elapsed_time")
    if elapsed is None:
        elapsed = activity.get("moving_time")
    kind = activity.get("type")
    family = "cycling" if kind in CYCLING_TYPES else kind
    return _Session(utc, local, elapsed, family)


def _parse(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _find_match(
    session: _Session, kept: list[int], sessions: list[_Session]
) -> tuple[int, str] | None:
    """Return the kept index this session copies and the rule, strongest rule first."""
    for rule, matches in (("exact", _exact), ("overlap", _overlap), ("hour_shift", _hour_shift)):
        for index in kept:
            if matches(session, sessions[index]):
                return index, rule
    return None


def _starts(a: _Session, b: _Session) -> tuple[datetime, datetime] | None:
    if a.utc is not None and b.utc is not None:
        return a.utc, b.utc
    if a.local is not None and b.local is not None:
        return a.local, b.local
    return None


def _same_start(start_a: datetime, start_b: datetime) -> bool:
    return start_a.replace(microsecond=0) == start_b.replace(microsecond=0)


def _overlaps(start_a: datetime, a: _Session, start_b: datetime, b: _Session) -> bool:
    if a.family is None or a.family != b.family:
        return False
    if a.elapsed is None or b.elapsed is None or a.elapsed <= 0 or b.elapsed <= 0:
        return False
    end_a = start_a + timedelta(seconds=a.elapsed)
    end_b = start_b + timedelta(seconds=b.elapsed)
    shared = (min(end_a, end_b) - max(start_a, start_b)).total_seconds()
    return shared >= MIN_OVERLAP * min(a.elapsed, b.elapsed)


def _exact(a: _Session, b: _Session) -> bool:
    starts = _starts(a, b)
    return starts is not None and a.elapsed is not None and a.elapsed == b.elapsed and (
        _same_start(*starts)
    )


def _overlap(a: _Session, b: _Session) -> bool:
    starts = _starts(a, b)
    return starts is not None and _overlaps(starts[0], a, starts[1], b)


def _hour_shift(a: _Session, b: _Session) -> bool:
    if a.utc is not None and b.utc is not None:
        return False
    starts = _starts(a, b)
    if starts is None or a.family is None or a.family != b.family:
        return False
    if a.elapsed is None or b.elapsed is None:
        return False
    if abs(a.elapsed - b.elapsed) > MAX_SHIFTED_ELAPSED_DIFFERENCE * max(a.elapsed, b.elapsed):
        return False
    gap = abs(starts[0] - starts[1])
    return abs((gap - HOUR_SHIFT).total_seconds()) <= HOUR_SHIFT_TOLERANCE_SECONDS

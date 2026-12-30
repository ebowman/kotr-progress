"""Build the published JSON: ``python -m kotr_progress.build --out data/progress.json``.

Credentials come from the environment (see ``client``). The output file is only
replaced once the whole build has succeeded.
"""

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from kotr_progress import client, config, privacy, season
from kotr_progress.cadence import WINDOW_DAYS as CADENCE_WINDOW_DAYS
from kotr_progress.cadence import CadenceCache, bin_cadence
from kotr_progress.client import AuthError, ClientConfigError, IntervalsError
from kotr_progress.power import ride_bests

DEFAULT_CACHE_DIR = "raw/cadence"
OPTIONAL_LINKS = ("fundraising_url", "repo_url")
SCHEMA_VERSION = 1
DRAWN_SEASONS = 2  # the page draws the first two entries of config.SEASONS

FetchActivities = Callable[[date, date], dict]
FetchWellness = Callable[[date, date], list[dict]]
FetchStreams = Callable[[str], dict[str, list[float | None]]]


class BuildError(Exception):
    """The build cannot produce a trustworthy file."""


def build(
    today: date,
    *,
    fetch_activities: FetchActivities = client.fetch_activities,
    fetch_wellness: FetchWellness = client.fetch_wellness,
    fetch_streams: FetchStreams = client.fetch_streams,
    cache_dir: Path | str | None = None,
) -> dict:
    """Fetch each drawn season and return the document to publish."""
    ignored = config.SEASONS[DRAWN_SEASONS:]
    if ignored:
        labels = ", ".join(spec.label for spec in ignored)
        print(f"ignoring seasons beyond the first two: {labels}", file=sys.stderr)
    cache = CadenceCache(cache_dir)
    seasons = []
    garmin = False
    current = config.SEASONS[0]
    current_bounds = season.window(current, today)
    # days_to_event of the current season's latest row; None before it starts.
    latest = (current_bounds[1] - current.event_date).days if current_bounds else None
    for spec in config.SEASONS[:DRAWN_SEASONS]:
        rides, wellness, duplicates, skipped, counted = [], [], 0, 0, []
        bounds = season.window(spec, today)
        if bounds:
            response = fetch_activities(*bounds)
            skipped = response["skipped_strava"]
            rides, duplicates = season.select_rides(response["activities"])
            counted = season.counted_rides(rides, *bounds)
            wellness = fetch_wellness(*bounds)
        garmin = garmin or season.uses_garmin(rides)
        cadence, per_ride, bests = _streams(spec.label, counted, fetch_streams, cache)
        same_point = None
        if spec != current and latest is not None:
            same_point = season.cadence_same_point(
                per_ride, spec.event_date + timedelta(days=latest)
            )
        seasons.append(
            season.build_season(
                spec,
                today,
                rides=rides,
                wellness=wellness,
                cadence=cadence,
                same_point=same_point,
                power=bests,
                duplicates_dropped=duplicates,
                skipped_strava=skipped,
            )
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_date": today.isoformat(),
        "page": page_meta(),
        "seasons": seasons,
        "credits": ["Data from Garmin"] if garmin else [],
    }


def page_meta() -> dict:
    """The ``page`` object: the page's text and the settings its wording needs."""
    return {
        **config.PAGE,
        # A deleted link is published as an empty one, which the page leaves out.
        **{k: config.PAGE.get(k, "") for k in OPTIONAL_LINKS},
        "ef_rolling_days": config.EF_ROLLING_DAYS,
        "power_rolling_days": config.POWER_ROLLING_DAYS,
        "cadence_rolling_days": CADENCE_WINDOW_DAYS,
        "notes": [{"panel": n["panel"], "text": n["text"]} for n in config.PAGE_NOTES],
    }


def _streams(
    label: str, rides: list[dict], fetch: FetchStreams, cache: CadenceCache
) -> tuple[dict, list[tuple[str, dict]], list[tuple[str, dict]]]:
    """Fetch each ride's streams once and reduce them, tolerating a few failed rides.

    Returns the season's ``cadence`` object, the ``(date, bins)`` pairs behind it
    and the ``(date, bests)`` pairs of the rides with power.
    """
    per_ride = []
    bests = []
    without = failed = 0
    for ride in rides:
        try:
            activity_id = str(ride.get("id") or "")
            if not activity_id:
                raise ValueError("ride has no id")
            entry = cache.load(activity_id)
            if entry is None:
                streams = fetch(activity_id)
                entry = {
                    "cadence": bin_cadence(streams["cadence"]),
                    "power": ride_bests(streams["watts"]),
                }
                # A ride without any stream is not cached, so it is asked for again.
                if streams["cadence"] or streams["watts"]:
                    cache.save(activity_id, entry["cadence"], entry["power"])
        except (AuthError, ClientConfigError):
            raise
        except (IntervalsError, ValueError):
            failed += 1
            continue
        day = str(ride["start_date_local"])[:10]
        if entry["power"]["has_power"]:
            bests.append((day, entry["power"]))
        if any(entry["cadence"]["bins"].values()):
            per_ride.append((day, entry["cadence"]["bins"]))
        else:
            without += 1
    if rides and failed / len(rides) > config.MAX_STREAM_FAILURE_SHARE:
        raise BuildError(f"streams failed for {failed} of {len(rides)} rides in {label}")
    return season.cadence_summary(per_ride, without, failed), per_ride, bests


def write_json(document: dict, path: Path) -> None:
    """Write atomically: a temporary file in the same directory, then a rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(document, stream, ensure_ascii=False, allow_nan=False, indent=1)
            stream.write("\n")
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def summary(document: dict) -> str:
    """Counts only, one line per season."""
    return "\n".join(
        f"{s['label']}: rides kept {s['totals']['sessions']}, "
        f"duplicates dropped {s['duplicates_dropped']}, "
        f"skipped Strava {s['skipped_strava']}, "
        f"EF-qualifying rides {s['ef_qualifying_count']}, "
        f"rides without cadence {s['cadence']['rides_without_cadence']}, "
        f"stream failures {s['cadence']['rides_failed']}"
        for s in document["seasons"]
    )


def main(argv: list[str] | None = None, **fetchers: Callable) -> int:
    parser = argparse.ArgumentParser(prog="python -m kotr_progress.build")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)

    try:
        document = build(args.today or date.today(), cache_dir=args.cache_dir, **fetchers)
        problems = privacy.validate(document)
        if problems:
            print("Build failed: privacy check", *problems, sep="\n", file=sys.stderr)
            return 1
        write_json(document, args.out)
    except (IntervalsError, BuildError) as error:
        # These messages are written here and in the client, without secrets.
        print(f"Build failed: {error}", file=sys.stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - last-resort, prints the type only
        # Other messages could quote response data, so only the type is shown.
        print(f"Build failed: unexpected {type(error).__name__}", file=sys.stderr)
        return 1
    print(summary(document))
    return 0


if __name__ == "__main__":
    sys.exit(main())

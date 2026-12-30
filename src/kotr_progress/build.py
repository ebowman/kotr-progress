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
from datetime import date
from pathlib import Path

from kotr_progress import client, config, privacy, season
from kotr_progress.cadence import CadenceCache, bin_cadence
from kotr_progress.client import AuthError, ClientConfigError, IntervalsError

DEFAULT_CACHE_DIR = "raw/cadence"
SCHEMA_VERSION = 1

FetchActivities = Callable[[date, date], dict]
FetchWellness = Callable[[date, date], list[dict]]
FetchCadence = Callable[[str], list[float | None]]


class BuildError(Exception):
    """The build cannot produce a trustworthy file."""


def build(
    today: date,
    *,
    fetch_activities: FetchActivities = client.fetch_activities,
    fetch_wellness: FetchWellness = client.fetch_wellness,
    fetch_cadence: FetchCadence = client.fetch_cadence_stream,
    cache_dir: Path | str | None = None,
) -> dict:
    """Fetch every season and return the document to publish."""
    cache = CadenceCache(cache_dir)
    seasons = []
    garmin = False
    for spec in config.SEASONS:
        rides, wellness, duplicates, skipped, counted = [], [], 0, 0, []
        bounds = season.window(spec, today)
        if bounds:
            response = fetch_activities(*bounds)
            skipped = response["skipped_strava"]
            rides, duplicates = season.select_rides(response["activities"])
            counted = season.counted_rides(rides, *bounds)
            wellness = fetch_wellness(*bounds)
        garmin = garmin or season.uses_garmin(rides)
        seasons.append(
            season.build_season(
                spec,
                today,
                rides=rides,
                wellness=wellness,
                cadence=_cadence(spec.label, counted, fetch_cadence, cache),
                duplicates_dropped=duplicates,
                skipped_strava=skipped,
            )
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_date": today.isoformat(),
        "page": dict(config.PAGE),
        "seasons": seasons,
        "credits": ["Data from Garmin"] if garmin else [],
    }


def _cadence(label: str, rides: list[dict], fetch: FetchCadence, cache: CadenceCache) -> dict:
    """Fetch and bin each ride's cadence, tolerating a few failed rides."""
    per_ride = []
    without = failed = 0
    for ride in rides:
        try:
            activity_id = str(ride.get("id") or "")
            if not activity_id:
                raise ValueError("ride has no id")
            binned = cache.load(activity_id)
            if binned is None:
                samples = fetch(activity_id)
                binned = bin_cadence(samples)
                # A missing stream is not cached, so it is asked for again.
                if samples:
                    cache.save(activity_id, binned)
        except (AuthError, ClientConfigError):
            raise
        except (IntervalsError, ValueError):
            failed += 1
            continue
        if any(binned["bins"].values()):
            per_ride.append((str(ride["start_date_local"])[:10], binned["bins"]))
        else:
            without += 1
    if rides and failed / len(rides) > config.MAX_CADENCE_FAILURE_SHARE:
        raise BuildError(f"cadence failed for {failed} of {len(rides)} rides in {label}")
    return season.cadence_summary(per_ride, without, failed)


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
        f"EF-qualifying rides {s['ef_qualifying_count']}, "
        f"rides without cadence {s['cadence']['rides_without_cadence']}, "
        f"cadence failures {s['cadence']['rides_failed']}"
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

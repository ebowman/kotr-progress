# Eric Bowman, King of the Road 2027, Raising Funds for MCF/Doctors Without Borders

Support the fundraiser: <https://donate.justgiving.com/page/eric-bowman-kotr27>

## Purpose

A public, day-by-day view of training progress toward King of the Road 2027
(21-23 May 2027), compared with the ramp-up to KOTR 2026 (29-31 May 2026).
The two seasons are aligned by days to event: day 0 is the first ride day of
each event. Cycling only.

## Privacy rules

Only daily aggregates are published or committed. Never:

- GPS or routes
- start times
- raw activity files
- weight
- athlete id
- email address

## Data source

Data comes from the [Intervals.icu](https://intervals.icu) API (the rider's
own data). Strava is never used.

Data from Garmin

## How the daily job works

This describes the planned design.

1. A GitHub Action runs once a day.
2. It reads the Intervals.icu API using an API key held in a repository secret.
3. It writes daily aggregates to `data/progress.json`.
4. A static page under `site/` draws charts from that file.

## JSON schema

To be filled in by a later task.

## Development

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

## Licence

MIT. See [LICENSE](LICENSE).

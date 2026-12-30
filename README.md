# Eric Bowman, King of the Road 2027, Raising Funds for MCF/Doctors Without Borders

Support the fundraiser: <https://donate.justgiving.com/page/eric-bowman-kotr27>

## Purpose

A public, day-by-day view of training progress toward King of the Road 2027
(21-23 May 2027), compared with the ramp-up to KOTR 2026 (29-31 May 2026).
The two seasons are aligned by days to event: day 0 is the first ride day of
each event. Cycling only.

## Privacy rules

The published JSON holds daily figures, plus ride names and dates, per-ride
efficiency figures, cadence distributions and best-effort power figures. These are never published or
committed:

- GPS or routes
- start times
- raw activity files
- weight

Nor are the API key, athlete id, email address or activity ids.

Before writing, the build runs a denylist check for location and weight fields,
timestamps, coordinate pairs, emails, secrets and the athlete id, and writes
nothing if it finds one. New fields, dates and ride names are allowed. Check a
file with `python -m kotr_progress.privacy data/progress.json`.

## Data source

Data comes from the [Intervals.icu](https://intervals.icu) API (the rider's
own data). Strava is never used.

Data from Garmin

## How the daily update works

The GitHub Actions workflow `.github/workflows/update.yml` runs once a day. It
runs the tests, reads the Intervals.icu API with the key held in the repository
secrets, builds `data/progress.json`, runs the privacy check and deploys `site/`
plus that file to GitHub Pages. If the tests, build or privacy check fail,
nothing is deployed or committed and the previous page stays live.

After a successful deploy, `data/progress.json` is committed to the default
branch if it changed, which is normally every day. GitHub disables scheduled
workflows in public repositories after 60 days without repository activity, so
these commits keep the daily update running; they also give a history of the
published figures. Nothing else is committed. If the push is rejected, the run
fails but the page has already been updated.

The published page is <https://ebowman.github.io/kotr-progress/>.

Figures derived from each ride's streams are kept in the Actions cache, so that
a ride is normally fetched only once.

## Setup

Only the repository owner can do these steps:

1. In Intervals.icu, create an API key under Settings > Developer.
2. In the GitHub repository, under Settings > Secrets and variables > Actions,
   add the repository secrets `INTERVALS_API_KEY` (the key) and
   `INTERVALS_ATHLETE_ID` (your Intervals.icu athlete id).
3. Under Settings > Pages, set the source to "GitHub Actions".

The workflow then runs daily at 00:30 UTC; GitHub may start scheduled runs
late. To run it by hand, open the Actions tab, choose "Daily update" and press
"Run workflow", or use `gh workflow run update.yml`. A manual run from a branch other than
`main` builds and tests but neither publishes nor commits.

## JSON schema

`data/progress.json`, `schema_version` 1. Cycling only. Dates are local
calendar dates (`YYYY-MM-DD`); there are no times. `km` and `ef` values are
rounded to 1 and 2 decimals, `median_rpm` values to 1 decimal, other
measurements to integers. Both seasons have
rows from `days_to_event` -171 to 2; days after `generated_date` are omitted.

A steady endurance ride lasts at least 40 minutes, has power, heart rate and an
efficiency factor, a variability index of at most 1.05 and an intensity from
55% to 75% of threshold (both inclusive).

| Field | Type | Meaning / unit |
| --- | --- | --- |
| `schema_version` | integer | 1 |
| `generated_date` | date | day the file was built |
| `page` | object | page text |
| `page.title` | string |  |
| `page.subtitle` | string |  |
| `page.fundraising_url` | string | URL |
| `page.repo_url` | string | URL of the source code |
| `credits` | string[] | `Data from Garmin` if any kept ride came from Garmin, else empty |
| `seasons` | object[] | current season first |
| `seasons[].label` | string |  |
| `seasons[].event_date` | date | first event day (`days_to_event` 0) |
| `seasons[].first_date` | date | first day of the window (`days_to_event` -171) |
| `seasons[].totals` | object | whole window up to today |
| `seasons[].totals.km` | number | km |
| `seasons[].totals.minutes` | integer | minutes moving |
| `seasons[].totals.kj` | integer | kJ |
| `seasons[].totals.climb_m` | integer | metres climbed |
| `seasons[].totals.sessions` | integer | rides |
| `seasons[].longest_ride` | object or null | null if no ride has a distance |
| `seasons[].longest_ride.km` | number | km |
| `seasons[].longest_ride.date` | date |  |
| `seasons[].longest_ride.name` | string or null | ride name |
| `seasons[].biggest_climb_day` | object or null | null if nothing climbed |
| `seasons[].biggest_climb_day.climb_m` | integer | metres, all rides that day |
| `seasons[].biggest_climb_day.date` | date |  |
| `seasons[].duplicates_dropped` | integer | duplicate cycling activities removed |
| `seasons[].skipped_strava` | integer | Strava-sourced activities ignored (any sport) |
| `seasons[].rejected` | integer | rides left out for impossible values |
| `seasons[].ef_qualifying_count` | integer | rides in `ef_rides` |
| `seasons[].ef_rides` | object[] | steady endurance rides, oldest first |
| `seasons[].ef_rides[].date` | date |  |
| `seasons[].ef_rides[].ef` | number | normalised watts per heartbeat per minute |
| `seasons[].ef_rides[].minutes` | integer | minutes moving |
| `seasons[].ef_rides[].avg_power` | integer or null | watts |
| `seasons[].ef_rides[].avg_hr` | integer | beats per minute |
| `seasons[].ef_rides[].name` | string or null | ride name |
| `seasons[].cadence` | object | pedalling time by cadence |
| `seasons[].cadence.bins` | object[] | 5 rpm bins from 40 up to 130 |
| `seasons[].cadence.bins[].rpm` | integer | lower edge of the bin, rpm |
| `seasons[].cadence.bins[].seconds` | integer | seconds |
| `seasons[].cadence.median_rpm` | number or null | rpm, interpolated linearly within the 5 rpm bin holding the median second |
| `seasons[].cadence.total_seconds` | integer | seconds in all bins |
| `seasons[].cadence.rides_without_cadence` | integer | rides with no usable cadence |
| `seasons[].cadence.rides_failed` | integer | rides whose streams (cadence and power) could not be fetched |
| `seasons[].cadence.monthly` | object[] | months with at least 1800 s of data |
| `seasons[].cadence.monthly[].month` | string | `YYYY-MM` |
| `seasons[].cadence.monthly[].median_rpm` | number | rpm |
| `seasons[].cadence.monthly[].seconds` | integer | seconds |
| `seasons[].cadence.rolling` | object[] | ride dates whose trailing 28 days hold at least 1800 s |
| `seasons[].cadence.rolling[].date` | date |  |
| `seasons[].cadence.rolling[].median_rpm` | number | rpm |
| `seasons[].cadence_same_point` | object or null | previous season only: rides up to the current season's latest `days_to_event`; null on the current season, before it starts, or without cadence data by then |
| `seasons[].cadence_same_point.bins` | object[] | as `cadence.bins` |
| `seasons[].cadence_same_point.bins[].rpm` | integer | lower edge of the bin, rpm |
| `seasons[].cadence_same_point.bins[].seconds` | integer | seconds |
| `seasons[].cadence_same_point.median_rpm` | number | rpm |
| `seasons[].cadence_same_point.total_seconds` | integer | seconds in all bins |
| `seasons[].power_bests` | object | best mean power; empty `rides` without power data |
| `seasons[].power_bests.rides` | object[] | rides with at least one best, oldest first |
| `seasons[].power_bests.rides[].date` | date |  |
| `seasons[].power_bests.rides[].best_5min` | integer or null | watts; null if the ride is shorter |
| `seasons[].power_bests.rides[].best_20min` | integer or null | watts; null if the ride is shorter |
| `seasons[].power_bests.rides[].best_60min` | integer or null | watts; null if the ride is shorter |
| `seasons[].power_bests.rolling` | object[] | one per row, oldest first |
| `seasons[].power_bests.rolling[].days_to_event` | integer | days |
| `seasons[].power_bests.rolling[].date` | date |  |
| `seasons[].power_bests.rolling[].best_5min_42d` | integer or null | watts, best in the trailing 42 days |
| `seasons[].power_bests.rolling[].best_20min_42d` | integer or null | watts, best in the trailing 42 days |
| `seasons[].power_bests.rolling[].best_60min_42d` | integer or null | watts, best in the trailing 42 days |
| `seasons[].rows` | object[] | one per day, oldest first |
| `seasons[].rows[].days_to_event` | integer | days, -171 to 2 |
| `seasons[].rows[].date` | date |  |
| `seasons[].rows[].km` | number | km that day |
| `seasons[].rows[].minutes` | integer | minutes moving that day |
| `seasons[].rows[].kj` | integer | kJ that day |
| `seasons[].rows[].climb_m` | integer | metres that day |
| `seasons[].rows[].sessions` | integer | rides that day |
| `seasons[].rows[].cum_km` | number | km so far |
| `seasons[].rows[].cum_minutes` | integer | minutes so far |
| `seasons[].rows[].cum_kj` | integer | kJ so far |
| `seasons[].rows[].cum_climb_m` | integer | metres so far |
| `seasons[].rows[].longest_ride_km_so_far` | number | km, single ride |
| `seasons[].rows[].biggest_climb_day_m_so_far` | integer | metres, single day |
| `seasons[].rows[].ef` | number or null | time-weighted mean of the day's steady rides |
| `seasons[].rows[].ef_rolling_28d` | number or null | mean of steady rides in the last 28 days; null below 3 rides |
| `seasons[].rows[].fitness` | integer or null | Intervals.icu fitness (CTL) |

Best power is the highest mean over 5, 20 or 60 minutes of a ride, assuming one
sample a second. Missing and negative samples count as 0 W, as do spikes above
2500 W. The rolling figures take rides of the trailing 42 calendar days
including the day itself, and only rides inside that season's own window: the
previous season's first weeks therefore build up from nothing. Null means no
effort of that length in the window.

## Development

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

Build the data file (needs `INTERVALS_API_KEY` and `INTERVALS_ATHLETE_ID`):

```bash
.venv/bin/python -m kotr_progress.build --out data/progress.json
```

`--cache-dir` (default `raw/cadence`) holds binned cadence and best
power figures per activity (never raw samples);
`--today YYYY-MM-DD` overrides the current date. On failure the command exits
non-zero and leaves an existing file as it was.

## Preview locally

Synthetic data only, marked on the page as sample data (`page.sample`, a flag
the real build never sets):

```bash
.venv/bin/python -m kotr_progress.sample --out site/data/progress.json
python3 -m http.server 8765 --directory site
```

Then open port 8765 on localhost.

## Licence

MIT. See [LICENSE](LICENSE).

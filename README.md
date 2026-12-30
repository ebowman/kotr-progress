# Eric Bowman, King of the Road 2027, Raising Funds for MCF/Doctors Without Borders

A day-by-day view of training toward King of the Road 2027 (21-23 May 2027),
compared with the ramp-up to KOTR 2026 (29-31 May 2026), aligned by days to
event: day 0 is the first ride day of each event. Cycling only.

Live page: <https://ebowman.github.io/kotr-progress/>

Support the fundraiser: <https://donate.justgiving.com/page/eric-bowman-kotr27>

## What you get

A single page, with this season compared against last season:

- a countdown to the event and a fundraising button;
- totals to date for distance, hours, energy, climbing and rides, each with how
  far ahead of or behind last year they are at the same point;
- cumulative charts of distance, hours, energy and climbing;
- efficiency factor (power per heartbeat) on steady endurance rides;
- the Intervals.icu fitness curve;
- best 5, 20 and 60 minute power over the trailing 6 weeks;
- cadence distribution and 28-day median cadence;
- longest ride and biggest climbing day so far;
- a calendar heat map of this season's riding.

A daily script reads the Intervals.icu API and writes one JSON file, which a
static page draws; there is no server and the page makes no third-party
requests.

## Use it with your own data

The commands are for macOS or Linux, run from the repository root.

### 1. What you need

- Python 3.11 or later (check with `python3 --version`; the workflow uses 3.12);
- git;
- an [Intervals.icu](https://intervals.icu) account with cycling activities.

### 2. Clone and install

If you want your own published page, [fork the repository](#publish-it-with-github-pages)
first and clone your fork instead.

```bash
git clone https://github.com/ebowman/kotr-progress.git
cd kotr-progress
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

### 3. See it working with synthetic data

No account or key is needed. The data is invented and the page is marked
"Sample data".

```bash
.venv/bin/python -m kotr_progress.sample --out site/data/progress.json
python3 -m http.server 8765 --directory site
```

Open <http://localhost:8765/>. Stop the server with Ctrl-C. Opening
`site/index.html` directly from disk does not work. `site/data/` is git-ignored.

The sample pretends today is 30 December 2026. Pass `--today YYYY-MM-DD` to
change that, for instance once you have set your own dates.

### 4. Get your API key and athlete id

Both are in Intervals.icu under Settings, in the developer/API section. Create an
API key there. The athlete id is the id shown in the same place; it looks like
`i12345`. Treat the key like a password.

### 5. Create `.env`

Create a file called `.env` in the repository root with your own values in place
of these fake ones:

```bash
INTERVALS_API_KEY=replace-with-your-api-key
INTERVALS_ATHLETE_ID=i12345
```

```bash
chmod 600 .env
```

`.env` is git-ignored; do not commit it. The Python code does not read the file
itself, so you load it into your shell (step 7).

### 6. Set your seasons and rules

Edit `src/kotr_progress/config.py`.

**Must change:**

- `SEASONS`: one `Season(label, event_date, first_date)` per season, the current
  one first. `label` is the name shown on the page, `event_date` is the first day
  of the event (day 0), and `first_date` is the first day counted.
- `PAGE`: `title`, `subtitle`, `fundraising_url` (`""` removes the button) and
  `repo_url` (the "Code on GitHub" link).
- `PAGE_NOTES`: notes printed under a panel, each
  `{"panel": ..., "text": ...}`. The panel ids are `distance`, `hours`,
  `energy`, `climbing`, `efficiency`, `fitness`, `power`, `cadence` and
  `calendar`. **Delete or rewrite the default note**: it is about the original
  owner's power meter. `()` means no notes.

The charts' days-to-event range follows the data, from the earliest `first_date`
to the last day with a row, so give both seasons the same length.
`EVENT_EXTRA_DAYS` (2, for a three-day event) is the number of event days after
day 0. With one season, the range ends at the latest day so far (at least the
event day).

One season works: delete the second entry, and the page shows it on its own,
with "no figure from last year for this point" under the totals. More than two
entries build, and each extra season is fetched, but the page shows only the
first two.

**The tests assume the original settings.** Changing `SEASONS`,
`PAGE["repo_url"]` or a rule constant below can make some of them fail, and the
workflow runs the tests before it builds, so your page would not be published.
In your copy, either update the tests or delete the "Test" step from
`.github/workflows/update.yml`.

**May tune** (in `config.py`):

| Constant | Default | Meaning |
| --- | --- | --- |
| `EF_MIN_MINUTES` | 40 | shortest ride counted for efficiency factor |
| `EF_MAX_VARIABILITY_INDEX` | 1.05 | highest variability index counted |
| `EF_MIN_INTENSITY` | 0.55 | lowest intensity counted, as a fraction of threshold |
| `EF_MAX_INTENSITY` | 0.75 | highest intensity counted |
| `EF_ROLLING_DAYS` | 28 | trailing window of the efficiency line |
| `EF_ROLLING_MIN_RIDES` | 3 | rides needed in that window to draw a point |
| `POWER_ROLLING_DAYS` | 42 | trailing window of the best-power lines |
| `MAX_STREAM_FAILURE_SHARE` | 0.2 | share of failed ride downloads that fails the build |

The page's wording follows `EF_ROLLING_DAYS` and `POWER_ROLLING_DAYS`, and the
rolling efficiency and best-power field names end in the number of days (`_28d`
and `_42d` by default).

Settings that live in other files:

- cadence bins: `LO_RPM` (40), `HI_RPM` (130), `WIDTH_RPM` (5), `MIN_SECONDS`
  and `WINDOW_DAYS` in `src/kotr_progress/cadence.py`. The page takes the
  cadence axis and the median's wording from the built file. Delete `raw/cadence`
  after changing the bins, and raise `CadenceCache.VERSION` so that the
  workflow's cache is not reused.
- power-best windows: `WINDOWS` in `src/kotr_progress/power.py`. The names
  `best_5min`, `best_20min` and `best_60min` are also used by `site/app.js` and
  the schema, so changing the durations needs code changes.
- cycling types: `CYCLING_TYPES` in `src/kotr_progress/dedupe.py`.

### 7. Build with your data and preview

```bash
set -a; . ./.env; set +a
.venv/bin/python -m kotr_progress.build --out site/data/progress.json
.venv/bin/python -m kotr_progress.privacy site/data/progress.json
python3 -m http.server 8765 --directory site
```

The build prints one line of counts per season. The privacy check prints nothing
when the file is fine. Then open <http://localhost:8765/>. Writing to
`site/data/` keeps your local preview out of git.

Build options:

- `--out PATH` (required): the file to write.
- `--cache-dir DIR` (default `raw/cadence`): binned cadence and best power
  figures per activity, never raw samples.
- `--today YYYY-MM-DD`: overrides the current date.

On failure the command exits non-zero and leaves an existing file as it was.

### 8. Make the page yours

- Title, subtitle, fundraising link and code link: `PAGE` in `config.py`
  (step 6). Rebuild to see them.
- Notes under the panels: `PAGE_NOTES` in `config.py` (step 6).
- Panel headings and built-in explanations: the strings in `site/app.js`.
- Footer and credits: the end of `render` in `site/app.js` ("Source:
  Intervals.icu", the credits and "Code on GitHub").
- Loading and error messages: `site/index.html` and `main` in `site/app.js`.
- Colours and layout: `site/style.css`.
- This README: its title, links and dates.

The code is MIT licensed. Please replace the owner's name and fundraising link
with your own. The licence requires that the copyright notice in
[LICENSE](LICENSE) stays in copies; you can add your own line.

## Publish it with GitHub Pages

A fork or clone includes the original owner's `data/progress.json`. Your first
successful run replaces it.

### Setup

1. Fork the repository on GitHub, or push a clone to a new repository of your
   own. Keep the default branch named `main`: only `main` is published.
2. Make your changes from [step 6](#6-set-your-seasons-and-rules) and
   [step 8](#8-make-the-page-yours), then commit and push them.
3. Add two repository secrets, `INTERVALS_API_KEY` and `INTERVALS_ATHLETE_ID`.
   In the web interface: Settings > Secrets and variables > Actions. Or with the
   GitHub CLI, which asks for each value:

   ```bash
   gh secret set INTERVALS_API_KEY --repo YOUR-NAME/kotr-progress
   gh secret set INTERVALS_ATHLETE_ID --repo YOUR-NAME/kotr-progress
   ```

4. Under Settings > Pages, set the source to "GitHub Actions".
5. Run the workflow the first time: open the Actions tab (enable workflows there
   if GitHub asks, as it may on a fork), choose "Daily update" and press
   "Run workflow", or:

   ```bash
   gh workflow run update.yml --repo YOUR-NAME/kotr-progress
   ```

Your page is then at `https://YOUR-NAME.github.io/kotr-progress/` (adjust for
your repository name).

### The daily update

`.github/workflows/update.yml` runs daily at 00:30 UTC; GitHub may start
scheduled runs late. To change the time, edit the `cron: "30 0 * * *"` line
(minute, hour, day, month, weekday; always UTC). It has three jobs:

- `build`: checks that both secrets are set, installs, runs the tests, restores
  the per-ride cache, builds `data/progress.json`, runs the privacy check and
  packages `site/` plus that file.
- `deploy` (only from `main`): publishes the package to GitHub Pages.
- `record` (only from `main`, after a deploy): commits `data/progress.json` to
  the default branch if it changed, which is normally every day. Nothing else is
  committed. If the push is rejected, the run fails but the page has already
  been updated.

If the tests, build or privacy check fail, nothing is deployed or committed and
the previous page stays live. A manual run from a branch other than `main`
builds and tests but neither publishes nor commits.

GitHub disables scheduled workflows in public repositories after 60 days without
repository activity, so the daily data commits keep the update running; they
also give a history of the published figures.

Figures derived from each ride's streams are kept in the Actions cache, so that
a ride is normally fetched only once.

Because the workflow commits daily, run `git pull` before pushing your own
changes.

## Privacy

The published JSON holds daily figures, plus ride names and dates, per-ride
efficiency figures, cadence distributions and best-effort power figures. These
are never published or committed:

- GPS or routes
- start times
- raw activity files
- weight

Nor are the API key, athlete id, email address or activity ids.

Decide whether you are happy for the following to be public, on the page and in
the git history of `data/progress.json`:

- ride names (which may mention places or people) and ride dates;
- for steady endurance rides: duration, average power, average heart rate and
  efficiency factor;
- for rides with power: best 5, 20 and 60 minute power;
- your longest ride and biggest climbing day;
- daily distance, time, energy, climbing, ride count and Intervals.icu fitness;
- cadence distributions and counts of skipped or dropped activities.

Before writing, the build runs a denylist check for location and weight fields,
timestamps, coordinate pairs, emails, secrets and the athlete id, and writes
nothing if it finds one: the build fails. New fields, dates and ride names are
allowed. In ride names only emails, your athlete id and your API key are
refused. Check a file with
`python -m kotr_progress.privacy data/progress.json`; it can compare against your
key and athlete id only when they are in the environment. It is a safety net,
not proof that a file holds nothing personal.

## Data source

Data comes from the [Intervals.icu](https://intervals.icu) API (the rider's
own data). Strava is never used.

Data from Garmin

## Limits and gotchas

- **Cycling only.** The types counted are `Ride`, `VirtualRide`, `GravelRide`,
  `MountainBikeRide`, `EBikeRide`, `EMountainBikeRide`, `TrackRide`,
  `Velomobile` and `Handcycle`. Running, rowing, strength and so on count
  nowhere. Adding another sport to `CYCLING_TYPES` would mix it into every
  total; the page is worded and scaled for cycling.
- **Units** are metric, with British English formatting.
- **One or two seasons** are shown; see [step 6](#6-set-your-seasons-and-rules).
- **Strava.** Activities that Intervals.icu marks as coming from Strava are
  skipped (Intervals.icu does not pass their data to other apps through its
  API). They are counted, for all sports, in `seasons[].skipped_strava`. Connect
  the device or service directly to Intervals.icu instead.
- **Duplicates** among cycling activities are dropped defensively: same start
  and elapsed time; time ranges overlapping by at least 80% of the shorter one;
  or, without UTC times, similar length and starts one hour apart. The last rule
  could merge two real rides.
- **Impossible values** (negative, over 500 km or over 24 hours) leave a ride
  out; it is counted in `rejected`.
- **Efficiency factor** needs power and heart rate, plus the variability index,
  intensity and efficiency factor from Intervals.icu, and a ride that passes the
  steady-endurance rule.
- **Cadence.** Rides without usable cadence are counted in
  `cadence.rides_without_cadence` and do not affect the cadence charts.
- **Garmin.** If any kept ride has the source `GARMIN_CONNECT`, or a device name
  containing "garmin", the build puts "Data from Garmin" in `credits` and the
  page shows it in the footer. Keep that credit.
- **Rate limits.** On HTTP 429 the client waits as long as `Retry-After` says
  (60 seconds if absent); on network and server errors it backs off briefly.
  Each request is tried 3 times. The first build fetches every ride, one request
  each, so it takes the longest.
- **Cache.** `raw/cadence` is git-ignored and safe to delete; the next build
  fetches every ride again. A ride already cached is not re-read, so delete the
  cache if you correct a ride's power or cadence.

## Troubleshooting

Errors from a local build are printed as below, with exit status 1. In GitHub,
look at the log of the failed step.

| Message | What to do |
| --- | --- |
| `Build failed: Environment variable INTERVALS_API_KEY is not set` (or `INTERVALS_ATHLETE_ID`) | load `.env` (step 7) |
| `Add the repository secrets INTERVALS_API_KEY and INTERVALS_ATHLETE_ID ... Nothing was built or deployed.` | add both secrets |
| `Build failed: Intervals.icu rejected the credentials (HTTP 401); check INTERVALS_API_KEY and INTERVALS_ATHLETE_ID` (or 403) | check both values |
| `Build failed: Failed to fetch activities (HTTP 404)` | check the athlete id |
| `Build failed: Rate limited fetching ... (HTTP 429) after 3 tries` | wait, then run again |
| `Build failed: Failed to fetch ... (network error) after 3 tries` (or an HTTP 5xx) | check the connection, run again later |
| `Build failed: streams failed for N of M rides in LABEL` | over 20% of ride downloads failed; run again |
| `Build failed: privacy check` followed by lines such as `$.page.fundraising_url: looks like an API key or secret` | fix the value at that path |
| `Build failed: unexpected ...` | only the error type is shown, to avoid leaking data |
| `$....: email address` from the privacy command | usually a ride name; rename the ride |
| `... cannot read JSON (FileNotFoundError)` | build the file first, or fix the path |
| `Could not push data/progress.json` | the branch moved during the run; the next run commits again |

"Looks like an API key or secret" also catches any unbroken run of 24 or more
letters, digits, `-` or `_` that contains both a letter and a digit, anywhere
except ride names. A long fundraising page address ending in a year can trigger
it; use a shorter address.

An **empty season** is not an error. The build succeeds, the counts read
`rides kept 0`, the totals are 0, the cumulative charts are flat and the other
panels say there is no data. Check the dates
in `SEASONS`, the activity types and `skipped_strava`. A season that has not
started is not fetched at all.

"Sorry, the training data could not be loaded." on the page means
`data/progress.json` is missing or not in the expected form: build it, and serve
the page over HTTP rather than opening the file.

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
| `page` | object | page text and settings |
| `page.title` | string |  |
| `page.subtitle` | string |  |
| `page.fundraising_url` | string | URL |
| `page.repo_url` | string | URL of the source code |
| `page.ef_rolling_days` | integer | `EF_ROLLING_DAYS`, days; suffix of the rolling efficiency field |
| `page.power_rolling_days` | integer | `POWER_ROLLING_DAYS`, days; suffix of the best-power rolling fields |
| `page.cadence_rolling_days` | integer | trailing window of `cadence.rolling`, days |
| `page.notes` | object[] | from `PAGE_NOTES`; may be empty |
| `page.notes[].panel` | string | id of the panel the note goes under |
| `page.notes[].text` | string | the note |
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
| `seasons[].rows[].ef_rolling_28d` | number or null | named `ef_rolling_<N>d`, `N` being `page.ef_rolling_days` (28 by default): mean of steady rides in the last `N` days; null below 3 rides |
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

The tests use no network and no credentials. Some of them check that the JSON
schema table above matches the build, and that the original settings are in
place.

Modules in `src/kotr_progress/`:

| Module | Purpose |
| --- | --- |
| `config.py` | seasons, page text and rule constants |
| `client.py` | Intervals.icu API client |
| `dedupe.py` | cycling types and duplicate removal |
| `aggregate.py` | daily cycling totals |
| `season.py` | one season's figures, aligned by days to event |
| `cadence.py` | cadence histograms, medians and the ride cache |
| `power.py` | best mean power |
| `build.py` | builds the JSON (`python -m kotr_progress.build`) |
| `privacy.py` | denylist check (`python -m kotr_progress.privacy FILE`) |
| `sample.py` | synthetic preview data (`python -m kotr_progress.sample`) |

The page is in `site/` (`index.html`, `app.js`, `style.css`). Preview it with
synthetic data as in [step 3](#3-see-it-working-with-synthetic-data); the real
build never sets the `page.sample` flag.

## Licence

MIT. See [LICENSE](LICENSE).

"""Fixed parameters of the published comparison."""

from datetime import date
from typing import NamedTuple


class Season(NamedTuple):
    label: str
    event_date: date  # first of the three event days; days_to_event 0
    first_date: date  # first day of the comparison window


# Both windows start 171 days before the event.
SEASONS = (
    Season("KOTR27", date(2027, 5, 21), date(2026, 12, 1)),
    Season("KOTR 2026", date(2026, 5, 29), date(2025, 12, 9)),
)
EVENT_EXTRA_DAYS = 2  # days_to_event +1 and +2

PAGE = {
    "title": "Eric Bowman · King of the Road 2027",
    "subtitle": "Raising funds for MCF / Doctors Without Borders",
    "fundraising_url": "https://donate.justgiving.com/page/eric-bowman-kotr27",
    "repo_url": "https://github.com/ebowman/kotr-progress",
}

# Extra notes printed under a panel, as {"panel": id, "text": text}. The ids are
# distance, hours, energy, climbing, efficiency, fitness, power, cadence and
# calendar; a note with any other id is not shown. () means no notes.
PAGE_NOTES = (
    {
        "panel": "power",
        "text": "Power meter changed in December 2025; "
        "earlier figures read high and are outside this window.",
    },
)

# A ride counts for the efficiency factor only if it is steady endurance riding.
EF_MIN_MINUTES = 40
EF_MAX_VARIABILITY_INDEX = 1.05
EF_MAX_INTENSITY = 0.75  # fraction of threshold
EF_MIN_INTENSITY = 0.55  # fraction of threshold; below this is recovery riding
EF_ROLLING_DAYS = 28
EF_ROLLING_MIN_RIDES = 3

# Trailing window of the best-power lines, in calendar days including the day.
POWER_ROLLING_DAYS = 42

# The build fails if more than this share of a season's stream fetches fail.
MAX_STREAM_FAILURE_SHARE = 0.2

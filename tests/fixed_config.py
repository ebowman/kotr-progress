"""The configuration the tests run against.

``conftest.py`` puts these values into ``kotr_progress.config`` for every test, so
the tests do not depend on what a user has written there. Expected numbers in the
tests follow from these values. Read them from here, not from ``config``, in
anything evaluated at import or collection time.
"""

from datetime import date

from kotr_progress.config import Season

SEASONS = (
    Season("KOTR27", date(2027, 5, 21), date(2026, 12, 1)),
    Season("KOTR 2026", date(2026, 5, 29), date(2025, 12, 9)),
)
EVENT_EXTRA_DAYS = 2

PAGE = {
    "title": "Eric Bowman · King of the Road 2027",
    "subtitle": "Raising funds for MCF / Doctors Without Borders",
    "fundraising_url": "https://donate.justgiving.com/page/eric-bowman-kotr27",
    "repo_url": "https://github.com/ebowman/kotr-progress",
}

PAGE_NOTES = (
    {
        "panel": "power",
        "text": "Power meter changed in December 2025; "
        "earlier figures read high and are outside this window.",
    },
)

EF_MIN_MINUTES = 40
EF_MAX_VARIABILITY_INDEX = 1.05
EF_MAX_INTENSITY = 0.75
EF_MIN_INTENSITY = 0.55
EF_ROLLING_DAYS = 28
EF_ROLLING_MIN_RIDES = 3

POWER_ROLLING_DAYS = 42

MAX_STREAM_FAILURE_SHARE = 0.2

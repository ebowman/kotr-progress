"""Minimal Intervals.icu API client (standard library only).

Endpoints used, checked against the OpenAPI document at
https://intervals.icu/api/v1/docs (UI: https://intervals.icu/api-docs.html):

* ``GET /api/v1/athlete/{id}/activities?oldest=&newest=``
* ``GET /api/v1/athlete/{id}/wellness?oldest=&newest=``
* ``GET /api/v1/activity/{id}/streams?types=`` (see ``fetch_streams``)

The forum guide "API access to Intervals.icu"
(https://forum.intervals.icu/t/api-access-to-intervals-icu/609) documents Basic
auth with user ``API_KEY``, 429 with ``Retry-After``, and warns that Cloudflare
may block the default ``Python-urllib`` user agent.

Credentials are read from ``INTERVALS_API_KEY`` and ``INTERVALS_ATHLETE_ID``.
Nothing is logged or written to disk, and error messages never contain the key,
the athlete id, a URL or a response body.
"""

import base64
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import date, timedelta

BASE_URL = "https://intervals.icu/api/v1"
USER_AGENT = "Mozilla/5.0 (compatible; kotr-progress)"
TIMEOUT_SECONDS = 60
WINDOW_DAYS = 180
MAX_TRIES = 3
BACKOFF_SECONDS = 1.0
DEFAULT_RETRY_AFTER_SECONDS = 60.0
STREAM_TYPES = ("cadence", "watts")

Transport = Callable[[str, str, dict[str, str]], tuple[int, Mapping[str, str], bytes]]
Sleep = Callable[[float], None]
_MISSING = object()


class IntervalsError(Exception):
    """Base class for client errors."""


class ClientConfigError(IntervalsError):
    """A required environment variable is missing."""


class AuthError(IntervalsError):
    """The API rejected the credentials (HTTP 401 or 403)."""


def urllib_transport(
    method: str, url: str, headers: dict[str, str]
) -> tuple[int, Mapping[str, str], bytes]:
    """Perform one HTTP request, returning error statuses instead of raising."""
    request = urllib.request.Request(url, method=method)
    for name, value in headers.items():
        # Unredirected, so credentials are never forwarded to a redirect target.
        request.add_unredirected_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, dict(error.headers), b""


def fetch_activities(
    oldest: date | str,
    newest: date | str,
    *,
    transport: Transport | None = None,
    sleep: Sleep = time.sleep,
) -> dict:
    """Fetch activities between two local dates, both inclusive.

    Returns ``{"activities": [...], "skipped_strava": n}``. Activity dicts are as
    returned by the API, oldest first. Strava-sourced activities are only counted.
    """
    records = _fetch_windows(
        "activities",
        oldest,
        newest,
        # A bare date as "newest" could mean midnight and drop that day's rides.
        newest_suffix="T23:59:59",
        transport=transport,
        sleep=sleep,
    )
    kept = [r for r in records if r.get("source") != "STRAVA"]
    kept.sort(key=lambda r: str(r.get("start_date_local") or ""))
    return {"activities": kept, "skipped_strava": len(records) - len(kept)}


def fetch_wellness(
    oldest: date | str,
    newest: date | str,
    *,
    transport: Transport | None = None,
    sleep: Sleep = time.sleep,
) -> list[dict]:
    """Fetch daily wellness records between two local dates, both inclusive.

    Each dict is as returned by the API: ``id`` is the date, ``ctl`` and ``atl``
    are fitness and fatigue.
    """
    records = _fetch_windows(
        "wellness",
        oldest,
        newest,
        newest_suffix="",
        transport=transport,
        sleep=sleep,
    )
    return sorted(records, key=lambda r: str(r.get("id") or ""))


def fetch_streams(
    activity_id: str,
    *,
    transport: Transport | None = None,
    sleep: Sleep = time.sleep,
) -> dict[str, list[float | None]]:
    """Fetch one activity's cadence (rpm) and power (W) samples in one request.

    Returns ``{"cadence": [...], "watts": [...]}``; entries may be None or 0.

    Verified in the OpenAPI document: ``GET /api/v1/activity/{id}/streams{ext}``
    (``getActivityStreams``; JSON unless ``ext`` is ``.csv``) takes a ``types``
    array and returns a list of ``ActivityStream`` objects with ``type`` and
    ``data``. The power stream is named ``watts`` (the operation's description).

    UNVERIFIED: the stream type name ``cadence``; that ``data`` is a flat array
    (the document declares it an object); that 404 means there is no stream; and
    the sample spacing. The document gives no sample interval, so callers should
    assume one sample per second.

    A missing stream is an empty list, and so are both on 404.
    """
    key = _require_env("INTERVALS_API_KEY")
    if not activity_id:
        raise ValueError("activity_id must not be empty")
    query = urllib.parse.urlencode({"types": ",".join(STREAM_TYPES)})
    data = _get_json(
        f"{BASE_URL}/activity/{urllib.parse.quote(activity_id, safe='')}/streams?{query}",
        _headers(key),
        "streams",
        transport or urllib_transport,
        sleep,
        missing_ok=True,
    )
    result: dict[str, list[float | None]] = {name: [] for name in STREAM_TYPES}
    if data is _MISSING:
        return result
    if not isinstance(data, list):
        raise _shape_error("expected a list of streams", data)
    for stream in data:
        if not isinstance(stream, dict) or not isinstance(stream.get("type"), str):
            raise _shape_error("expected a stream object with a type", stream)
    for stream in data:
        name = stream["type"]
        if name not in result:
            continue
        samples = stream.get("data")
        if samples is None and stream.get("allNull"):
            continue
        if not isinstance(samples, list) or not all(
            sample is None or type(sample) in (int, float) for sample in samples
        ):
            raise _shape_error(f"expected {name} data to be a list of numbers", stream)
        result[name] = samples
    return result


def _shape_error(problem: str, value: object) -> IntervalsError:
    """Describe an unexpected streams response by its key names, never its values."""
    if isinstance(value, dict):
        seen = "keys seen: " + (", ".join(sorted(value)) or "none")
    else:
        seen = f"got {type(value).__name__}"
    return IntervalsError(f"Unexpected streams response: {problem}; {seen}")


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ClientConfigError(f"Environment variable {name} is not set")
    return value


def _as_date(value: date | str) -> date:
    return date.fromisoformat(value) if isinstance(value, str) else value


def _windows(oldest: date, newest: date):
    start = oldest
    while start <= newest:
        end = min(start + timedelta(days=WINDOW_DAYS - 1), newest)
        yield start, end
        start = end + timedelta(days=1)


def _fetch_windows(
    resource: str,
    oldest: date | str,
    newest: date | str,
    *,
    newest_suffix: str,
    transport: Transport | None,
    sleep: Sleep,
) -> list[dict]:
    """Fetch a resource window by window, dropping records with a repeated id."""
    key = _require_env("INTERVALS_API_KEY")
    athlete_id = _require_env("INTERVALS_ATHLETE_ID")
    first, last = _as_date(oldest), _as_date(newest)
    if first > last:
        raise ValueError("oldest must not be after newest")

    headers = _headers(key)
    base = f"{BASE_URL}/athlete/{urllib.parse.quote(athlete_id, safe='')}/{resource}"

    records: list[dict] = []
    seen: set = set()
    for start, end in _windows(first, last):
        query = urllib.parse.urlencode(
            {"oldest": start.isoformat(), "newest": end.isoformat() + newest_suffix}
        )
        page = _get_list(
            f"{base}?{query}",
            headers,
            resource,
            transport or urllib_transport,
            sleep,
        )
        for record in page:
            record_id = record.get("id")
            if record_id is not None:
                if record_id in seen:
                    continue
                seen.add(record_id)
            records.append(record)
    return records


def _headers(key: str) -> dict[str, str]:
    token = base64.b64encode(f"API_KEY:{key}".encode()).decode("ascii")
    return {
        "Authorization": f"Basic {token}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }


def _get_list(
    url: str,
    headers: dict[str, str],
    resource: str,
    transport: Transport,
    sleep: Sleep,
) -> list[dict]:
    """GET a JSON array of objects, retrying rate limits and transient failures."""
    data = _get_json(url, headers, resource, transport, sleep)
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise IntervalsError(f"Invalid JSON in {resource} response: expected a list of objects")
    return data


def _get_json(
    url: str,
    headers: dict[str, str],
    resource: str,
    transport: Transport,
    sleep: Sleep,
    *,
    missing_ok: bool = False,
) -> object:
    """GET a JSON document, retrying rate limits and transient failures.

    With ``missing_ok``, HTTP 404 returns ``_MISSING`` instead of raising.
    """
    rate_limited = 0
    failed = 0
    while True:
        try:
            status, response_headers, body = transport("GET", url, dict(headers))
        except (OSError, http.client.HTTPException):
            # URLError and timeouts are OSErrors. The exception is dropped
            # because its message may contain the URL.
            status, response_headers, body = None, {}, b""

        if status == 200:
            break
        if status == 404 and missing_ok:
            return _MISSING
        if status in (401, 403):
            raise AuthError(
                f"Intervals.icu rejected the credentials (HTTP {status}); "
                "check INTERVALS_API_KEY and INTERVALS_ATHLETE_ID"
            )
        if status == 429:
            rate_limited += 1
            if rate_limited >= MAX_TRIES:
                raise IntervalsError(
                    f"Rate limited fetching {resource} (HTTP 429) after {MAX_TRIES} tries"
                )
            sleep(_retry_after(response_headers))
        elif status is None or 500 <= status <= 599:
            failed += 1
            if failed >= MAX_TRIES:
                reason = "network error" if status is None else f"HTTP {status}"
                raise IntervalsError(
                    f"Failed to fetch {resource} ({reason}) after {MAX_TRIES} tries"
                )
            sleep(BACKOFF_SECONDS * 2 ** (failed - 1))
        else:
            raise IntervalsError(f"Failed to fetch {resource} (HTTP {status})")

    try:
        return json.loads(body)
    except ValueError:
        pass
    # Raised outside the except block so the body is not kept as exception context.
    raise IntervalsError(f"Invalid JSON in {resource} response")


def _retry_after(headers: Mapping[str, str]) -> float:
    for name, value in headers.items():
        if name.lower() == "retry-after":
            try:
                seconds = float(value)
            except ValueError:
                break
            if 0 <= seconds < float("inf"):
                return seconds
            break
    return DEFAULT_RETRY_AFTER_SECONDS

"""Client tests. All data is synthetic and no test touches the network."""

import base64
import itertools
import json
import traceback
import urllib.error
import urllib.parse
from datetime import date, timedelta

import pytest

from kotr_progress import client

KEY = "synthetic-key-zzz"
ATHLETE = "i999999"


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("INTERVALS_API_KEY", KEY)
    monkeypatch.setenv("INTERVALS_ATHLETE_ID", ATHLETE)

    def no_network(*args, **kwargs):
        raise AssertionError("test attempted real network access")

    monkeypatch.setattr(client.urllib.request, "urlopen", no_network)


class FakeTransport:
    """Replays queued responses; an exception instance is raised instead."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers):
        self.calls.append((method, url, headers))
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def ok(data):
    return 200, {}, json.dumps(data).encode()


def status(code, headers=None):
    return code, headers or {}, b"SECRET-BODY"


def query(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


def fetch(transport, sleeps=None, oldest="2030-01-01", newest="2030-01-31"):
    sleep = sleeps.append if sleeps is not None else lambda _: None
    return client.fetch_wellness(oldest, newest, transport=transport, sleep=sleep)


def assert_no_secrets(error):
    text = "".join(traceback.format_exception(error))
    for secret in (KEY, ATHLETE, "SECRET-BODY", "https://"):
        assert secret not in str(error)
    for secret in (KEY, ATHLETE, "SECRET-BODY"):
        assert secret not in text


def test_request_shape():
    transport = FakeTransport(ok([]))
    fetch(transport)
    method, url, headers = transport.calls[0]
    assert method == "GET"
    assert urllib.parse.urlsplit(url).path == f"/api/v1/athlete/{ATHLETE}/wellness"
    assert query(url) == {"oldest": "2030-01-01", "newest": "2030-01-31"}
    scheme, token = headers["Authorization"].split()
    assert scheme == "Basic"
    assert base64.b64decode(token).decode() == f"API_KEY:{KEY}"
    assert "Python-urllib" not in headers["User-Agent"]


def test_activities_newest_includes_whole_day():
    transport = FakeTransport(ok([]))
    client.fetch_activities(date(2030, 1, 1), date(2030, 1, 31), transport=transport)
    url = transport.calls[0][1]
    assert urllib.parse.urlsplit(url).path == f"/api/v1/athlete/{ATHLETE}/activities"
    assert query(url) == {"oldest": "2030-01-01", "newest": "2030-01-31T23:59:59"}


def test_long_range_is_split_into_consecutive_windows_and_merged():
    transport = FakeTransport(
        ok([{"id": "2030-01-01", "ctl": 1}, {"id": "2030-06-29", "ctl": 2}]),
        ok([{"id": "2030-06-29", "ctl": 2}, {"id": "2030-06-30", "ctl": 3}]),
        ok([{"id": "2030-12-31", "ctl": 4}]),
    )
    result = fetch(transport, oldest="2030-01-01", newest="2030-12-31")

    ranges = [query(url) for _, url, _ in transport.calls]
    assert ranges[0]["oldest"] == "2030-01-01"
    assert ranges[-1]["newest"] == "2030-12-31"
    for window in ranges:
        span = date.fromisoformat(window["newest"]) - date.fromisoformat(window["oldest"])
        assert span.days < client.WINDOW_DAYS
    for previous, following in itertools.pairwise(ranges):
        expected = date.fromisoformat(previous["newest"]) + timedelta(days=1)
        assert following["oldest"] == expected.isoformat()
    assert [r["id"] for r in result] == ["2030-01-01", "2030-06-29", "2030-06-30", "2030-12-31"]


def test_strava_activities_are_excluded_and_counted_once():
    garmin = {"id": "i2", "source": "GARMIN_CONNECT", "start_date_local": "2030-02-02T00:00:00"}
    upload = {"id": "i1", "source": "UPLOAD", "start_date_local": "2030-01-01T00:00:00"}
    strava = {"id": "i3", "source": "STRAVA"}
    transport = FakeTransport(ok([garmin, strava]), ok([strava, upload]))
    result = client.fetch_activities("2030-01-01", "2030-07-31", transport=transport)
    assert result == {"activities": [upload, garmin], "skipped_strava": 1}


@pytest.mark.parametrize("name", ["INTERVALS_API_KEY", "INTERVALS_ATHLETE_ID"])
@pytest.mark.parametrize("function", [client.fetch_activities, client.fetch_wellness])
def test_missing_environment_variable(monkeypatch, name, function):
    monkeypatch.delenv(name)
    transport = FakeTransport()
    with pytest.raises(client.ClientConfigError, match=name) as caught:
        function("2030-01-01", "2030-01-02", transport=transport)
    assert_no_secrets(caught.value)
    assert transport.calls == []


@pytest.mark.parametrize("code", [401, 403])
def test_auth_error_is_not_retried(code):
    transport = FakeTransport(status(code))
    with pytest.raises(client.AuthError) as caught:
        fetch(transport)
    assert_no_secrets(caught.value)
    assert len(transport.calls) == 1


def test_429_honours_retry_after():
    sleeps = []
    transport = FakeTransport(status(429, {"retry-after": "37"}), ok([{"id": "2030-01-01"}]))
    assert fetch(transport, sleeps) == [{"id": "2030-01-01"}]
    assert sleeps == [37.0]


def test_429_gives_up_after_three_tries():
    sleeps = []
    transport = FakeTransport(*[status(429, {"Retry-After": "5"})] * 3)
    with pytest.raises(client.IntervalsError, match="429") as caught:
        fetch(transport, sleeps)
    assert_no_secrets(caught.value)
    assert len(transport.calls) == 3
    assert sleeps == [5.0, 5.0]


@pytest.mark.parametrize(
    "failure",
    [status(503), urllib.error.URLError(f"cannot reach {ATHLETE}"), TimeoutError()],
)
def test_transient_failure_then_success(failure):
    sleeps = []
    transport = FakeTransport(failure, failure, ok([]))
    assert fetch(transport, sleeps) == []
    assert sleeps == [1.0, 2.0]


@pytest.mark.parametrize(
    "failure", [status(500), urllib.error.URLError(f"cannot reach {ATHLETE} {KEY}")]
)
def test_transient_retry_exhaustion(failure):
    transport = FakeTransport(failure, failure, failure)
    with pytest.raises(client.IntervalsError) as caught:
        fetch(transport)
    assert_no_secrets(caught.value)
    assert len(transport.calls) == 3


def test_other_status_is_not_retried():
    transport = FakeTransport(status(404))
    with pytest.raises(client.IntervalsError, match="404") as caught:
        fetch(transport)
    assert_no_secrets(caught.value)


@pytest.mark.parametrize("body", [b"SECRET-BODY", b'{"SECRET-BODY": 1}', b"\xff"])
def test_invalid_response_body_is_not_dumped(body):
    with pytest.raises(client.IntervalsError, match="Invalid JSON") as caught:
        fetch(FakeTransport((200, {}, body)))
    assert_no_secrets(caught.value)
    assert caught.value.__context__ is None


def test_reversed_range_is_rejected():
    with pytest.raises(ValueError):
        fetch(FakeTransport(), oldest="2030-02-01", newest="2030-01-01")


def streams(transport, sleeps=None, activity_id="i111"):
    sleep = sleeps.append if sleeps is not None else lambda _: None
    return client.fetch_streams(activity_id, transport=transport, sleep=sleep)


def test_streams_success_in_one_request(monkeypatch):
    monkeypatch.delenv("INTERVALS_ATHLETE_ID")
    samples = [None, 0, 85, 90.5]
    transport = FakeTransport(
        ok([{"type": "cadence", "data": samples}, {"type": "watts", "data": [200, None]}])
    )
    assert streams(transport) == {"cadence": samples, "watts": [200, None]}
    assert len(transport.calls) == 1
    method, url, headers = transport.calls[0]
    assert method == "GET"
    assert urllib.parse.urlsplit(url).path == "/api/v1/activity/i111/streams"
    assert query(url) == {"types": "cadence,watts"}
    assert headers["Authorization"].startswith("Basic ")


@pytest.mark.parametrize(
    "response",
    [
        status(404),
        ok([]),
        ok([{"type": "heartrate", "data": [1]}]),
        ok([{"type": "cadence", "data": []}, {"type": "watts", "data": []}]),
        ok([{"type": "cadence", "allNull": True}, {"type": "watts", "allNull": True}]),
    ],
)
def test_streams_absent_are_empty(response):
    transport = FakeTransport(response)
    assert streams(transport) == {"cadence": [], "watts": []}
    assert len(transport.calls) == 1


@pytest.mark.parametrize("present, absent", [("cadence", "watts"), ("watts", "cadence")])
def test_one_stream_without_the_other(present, absent):
    result = streams(FakeTransport(ok([{"type": present, "data": [80]}])))
    assert result == {present: [80], absent: []}


def test_streams_429_is_retried():
    sleeps = []
    transport = FakeTransport(
        status(429, {"Retry-After": "7"}), ok([{"type": "cadence", "data": [80]}])
    )
    assert streams(transport, sleeps)["cadence"] == [80]
    assert sleeps == [7.0]


def test_streams_5xx_exhaustion():
    transport = FakeTransport(status(503), status(503), status(503))
    with pytest.raises(client.IntervalsError, match="503") as caught:
        streams(transport)
    assert_no_secrets(caught.value)


@pytest.mark.parametrize("code", [401, 403])
def test_streams_auth_error(code):
    with pytest.raises(client.AuthError) as caught:
        streams(FakeTransport(status(code)))
    assert_no_secrets(caught.value)


@pytest.mark.parametrize(
    ("body", "named"),
    [
        ({"streams": "SECRET-BODY"}, "streams"),
        ([{"kind": "SECRET-BODY"}], "kind"),
        ([{"type": "cadence", "values": ["SECRET-BODY"]}], "type, values"),
        ([{"type": "cadence", "data": ["SECRET-BODY"]}], "data, type"),
        ([{"type": "cadence", "data": {"a": "SECRET-BODY"}}], "data, type"),
        ([{"type": "watts", "data": ["SECRET-BODY"]}], "watts data"),
        (["SECRET-BODY"], "got str"),
    ],
)
def test_streams_unknown_shape_names_keys_only(body, named):
    with pytest.raises(client.IntervalsError, match=named) as caught:
        streams(FakeTransport(ok(body)))
    assert_no_secrets(caught.value)


def test_streams_empty_activity_id():
    transport = FakeTransport()
    with pytest.raises(ValueError):
        streams(transport, activity_id="")
    assert transport.calls == []

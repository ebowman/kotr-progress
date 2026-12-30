import json

import pytest
from test_build import TODAY, fetchers, ride, run

from kotr_progress import build, config, privacy

API_KEY = "syntheticapikey"
ATHLETE_ID = "i00000"


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("INTERVALS_API_KEY", API_KEY)
    monkeypatch.setenv("INTERVALS_ATHLETE_ID", ATHLETE_ID)


def sample():
    names = ["Morning ride 07:30", "Co. Dublin / Dublin 13", "2026-12-02 09:15 spin"]
    rides = [ride(f"act{n}", f"2026-12-0{n}", name=name) for n, name in enumerate(names, 1)]
    document = build.build(TODAY, **fetchers(rides))
    document["new_field"] = {"plateau": 1, "relative": 2, "dates": ["2027-05-21"]}
    document["pair_of_ratios"] = [1.38, 1.4]
    return document


def test_realistic_sample_passes():
    document = sample()
    assert document["seasons"][0]["ef_rides"]
    assert privacy.validate(document) == []


@pytest.mark.parametrize(
    "key",
    ["lat", "LNG", "start_lat", "start_latlng", "Latitude", "longitude", "map_polyline",
     "coordinates", "start_time", "start_date", "start_date_local", "timestamp",
     "icu_weight", "athlete_id", "email", "intervals_api_key"],
)
def test_rejects_forbidden_key(key):
    assert privacy.validate({"a": [{key: None}]}) == [f"$.a[0].{key}: forbidden key"]


@pytest.mark.parametrize("key", ["plateau", "relative", "lateral", "slngth"])
def test_lat_and_lng_only_match_whole_tokens(key):
    assert privacy.validate({key: 1}) == []


def rejected(value, rule):
    problems = privacy.validate({"a": value})
    assert len(problems) == 1
    assert problems[0].startswith("$.a")
    assert rule in problems[0]
    return problems[0]


@pytest.mark.parametrize("value", ["2026-12-30T10:15:00", "at 2026-12-30 10:15"])
def test_rejects_timestamp_value(value):
    rejected(value, "timestamp")


def test_rejects_email_value():
    assert "example" not in rejected("someone@example.com", "email")


def test_rejects_secret_value():
    token = "abc123" * 5
    assert token not in rejected(f"key {token}", "secret")


def test_rejects_coordinate_pair():
    rejected([53.34981, -6.26031], "coordinate pair")


@pytest.mark.parametrize("value", [[91.12345, 6.12345], [53.3498, -6.26], [53, -6]])
def test_allows_other_pairs(value):
    assert privacy.validate({"a": value}) == []


def test_allows_the_page_urls():
    assert config.PAGE["repo_url"] == "https://github.com/ebowman/kotr-progress"
    assert privacy.validate({"page": config.PAGE}) == []


def test_rejects_athlete_id_value():
    assert ATHLETE_ID not in rejected(ATHLETE_ID, "athlete id or API key")


def test_rejects_api_key_value():
    assert API_KEY not in rejected(API_KEY, "athlete id or API key")


def test_name_may_look_like_a_token():
    assert privacy.validate({"name": "Zwift_Workout_Sweet-Spot_3x15_Extended"}) == []


def test_name_still_rejects_email():
    assert len(privacy.validate({"name": "someone@example.com"})) == 1


@pytest.mark.parametrize("secret", [API_KEY, ATHLETE_ID])
def test_name_containing_a_secret_is_rejected(secret):
    problems = privacy.validate({"name": f"ride {secret} home"})
    assert problems == ["$.name: contains the athlete id or API key"]
    assert secret not in problems[0]


def test_build_writes_nothing_on_a_forbidden_key(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(config.PAGE, "start_latlng", None)
    code, out = run(tmp_path, fetchers())
    assert code == 1
    assert not out.parent.exists()
    captured = capsys.readouterr()
    assert "$.page.start_latlng: forbidden key" in captured.err
    assert captured.out == ""


def test_build_keeps_old_file_on_a_bad_ride_name(tmp_path, capsys):
    out = tmp_path / "data" / "progress.json"
    out.parent.mkdir()
    out.write_text("old", encoding="utf-8")
    code, _ = run(tmp_path, fetchers([ride("a", "2026-12-02", name="someone@example.com")]))
    assert code == 1
    assert out.read_text(encoding="utf-8") == "old"
    error = capsys.readouterr().err
    assert "email address" in error
    assert "someone" not in error


@pytest.mark.parametrize(
    "text, code", [(json.dumps({"km": 1}), 0), (json.dumps({"lat": 1}), 1), ("{", 1)]
)
def test_command_line(tmp_path, capsys, text, code):
    path = tmp_path / "progress.json"
    path.write_text(text, encoding="utf-8")
    assert privacy.main([str(path)]) == code
    assert bool(capsys.readouterr().err) == bool(code)


LONG_SLUG = "jane-doe-rides-the-alps-2028"
LONG_URL = f"https://www.justgiving.com/page/{LONG_SLUG}"
KEY = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6"
SECRET_RULE = "looks like an API key or secret"


@pytest.mark.parametrize("name", ["fundraising_url", "repo_url", "another_url"])
def test_allows_a_long_configured_url_anywhere(monkeypatch, name):
    monkeypatch.setitem(config.PAGE, name, LONG_URL)
    assert privacy.validate({"page": config.PAGE, "elsewhere": [LONG_URL]}) == []


@pytest.mark.parametrize(
    "value",
    [LONG_SLUG, f"see {LONG_URL}", f"{LONG_URL}/", LONG_URL.replace("https", "http"), KEY],
)
def test_only_the_exact_configured_url_is_excused(monkeypatch, value):
    monkeypatch.setitem(config.PAGE, "fundraising_url", LONG_URL)
    assert privacy.validate({"unexpected": value}) == [f"$.unexpected: {SECRET_RULE}"]


@pytest.mark.parametrize("value", [KEY, f"page/{KEY}", f"ftp://example.org/{KEY}"])
def test_rejects_a_key_in_page_that_is_not_a_web_url(monkeypatch, value):
    monkeypatch.setitem(config.PAGE, "fundraising_url", value)
    assert privacy.validate({"page": config.PAGE}) == [f"$.page.fundraising_url: {SECRET_RULE}"]


@pytest.mark.parametrize(
    "url",
    [
        f"https://example.org/p?token={KEY}",
        f"https://example.org/p#{KEY}",
        f"https://{KEY}.example.org/p",
        f"https://example.org/{LONG_SLUG}?token={KEY}",
    ],
)
def test_a_configured_url_with_a_key_outside_its_path_is_rejected(monkeypatch, url):
    monkeypatch.setitem(config.PAGE, "fundraising_url", url)
    assert privacy.validate({"page": config.PAGE}) == [f"$.page.fundraising_url: {SECRET_RULE}"]


def test_a_configured_url_holding_the_api_key_is_rejected(monkeypatch):
    monkeypatch.setenv("INTERVALS_API_KEY", KEY)
    monkeypatch.setitem(config.PAGE, "fundraising_url", f"https://example.org/{KEY}")
    assert privacy.validate({"page": config.PAGE}) == [f"$.page.fundraising_url: {SECRET_RULE}"]


@pytest.mark.parametrize(
    "url, rule",
    [
        ("https://example.org/someone@example.com", "email address"),
        ("https://example.org/2026-12-30T10:15", "timestamp with a time of day"),
    ],
)
def test_other_rules_still_apply_to_a_configured_url(monkeypatch, url, rule):
    monkeypatch.setitem(config.PAGE, "fundraising_url", url)
    assert privacy.validate({"a": url}) == [f"$.a: {rule}"]

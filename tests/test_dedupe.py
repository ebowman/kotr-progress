import copy

import pytest

from kotr_progress.dedupe import CYCLING_TYPES, dedupe


def act(id, local="2030-03-01T09:00:00", elapsed=3600, type="Ride", **extra):
    return {
        "id": id,
        "start_date_local": local,
        "elapsed_time": elapsed,
        "type": type,
        **extra,
    }


def ids(activities):
    return [a["id"] for a in activities]


def test_exact_copy_keeps_lowest_id():
    kept, dropped = dedupe([act("b"), act("a")])
    assert ids(kept) == ["a"]
    assert dropped == [{"id": "b", "duplicate_of": "a", "rule": "exact"}]


def test_exact_applies_across_types():
    kept, dropped = dedupe([act("a"), act("b", type="Other")])
    assert ids(kept) == ["a"]
    assert dropped[0]["rule"] == "exact"


def test_overlap_within_cycling_family():
    kept, dropped = dedupe([act("a"), act("b", "2030-03-01T09:05:00", 3500, "VirtualRide")])
    assert ids(kept) == ["a"]
    assert dropped == [{"id": "b", "duplicate_of": "a", "rule": "overlap"}]


@pytest.mark.parametrize(("start", "count"), [("09:12:00", 1), ("09:12:01", 2)])
def test_overlap_threshold(start, count):
    # Different lengths, so the hour-shift rule cannot apply.
    kept, _ = dedupe([act("a", elapsed=7200), act("b", f"2030-03-01T{start}", 3600)])
    assert len(kept) == 1  # contained in the longer ride
    kept, _ = dedupe([act("a"), act("b", f"2030-03-01T{start}")])
    assert len(kept) == count


def test_more_core_fields_wins_over_lower_id():
    kept, dropped = dedupe([act("a", distance=1.0), act("b", distance=1.0, average_heartrate=1)])
    assert ids(kept) == ["b"]
    assert dropped[0]["duplicate_of"] == "b"


def test_power_breaks_a_field_count_tie():
    kept, _ = dedupe([act("a", average_heartrate=1), act("b", icu_average_watts=1)])
    assert ids(kept) == ["b"]


def test_ids_compare_as_strings():
    kept, _ = dedupe([act(9), act(10)])
    assert ids(kept) == [10]


def test_triple_keeps_one():
    kept, dropped = dedupe(
        [act("c"), act("a"), act("b", "2030-03-01T09:02:00", 3550, "GravelRide")]
    )
    assert ids(kept) == ["a"]
    assert [(d["id"], d["duplicate_of"], d["rule"]) for d in dropped] == [
        ("c", "a", "exact"),
        ("b", "a", "overlap"),
    ]


def test_back_to_back_rides_do_not_merge():
    rides = [
        act("a", "2030-03-01T09:22:00", 78 * 60),
        act("b", "2030-03-01T11:20:00", 92 * 60),
    ]
    assert dedupe(rides) == (rides, [])


@pytest.mark.parametrize("kind", ["Other", "Rowing", None])
def test_long_non_cycling_session_spanning_a_ride_keeps_both(kind):
    activities = [
        act("a", "2030-03-01T08:00:00", 6 * 3600, kind),
        act("b", "2030-03-01T09:00:00"),
    ]
    assert dedupe(activities) == (activities, [])


def test_non_cycling_types_are_their_own_family():
    kept, _ = dedupe(
        [act("a", type="Run"), act("b", "2030-03-01T09:01:00", type="Walk")]
    )
    assert len(kept) == 2
    kept, _ = dedupe([act("a", type="Run"), act("b", "2030-03-01T09:01:00", type="Run")])
    assert len(kept) == 1


def test_utc_is_used_when_both_have_it():
    same_instant = [
        act("a", "2030-04-01T09:00:00", start_date="2030-04-01T08:00:00Z"),
        act("b", "2030-04-01T08:00:00", start_date="2030-04-01T08:00:00Z"),
    ]
    _, dropped = dedupe(same_instant)
    assert dropped[0]["rule"] == "exact"


def test_utc_path_does_not_apply_hour_shift_or_local_time():
    activities = [
        act("a", start_date="2030-03-01T09:00:00Z"),
        act("b", start_date="2030-03-01T10:00:00Z"),
    ]
    assert dedupe(activities) == (activities, [])


def test_local_fallback_when_only_one_has_utc():
    _, dropped = dedupe([act("a", start_date="2030-03-01T01:00:00Z"), act("b")])
    assert dropped == [{"id": "b", "duplicate_of": "a", "rule": "exact"}]


@pytest.mark.parametrize(
    ("local", "elapsed"),
    [("10:00:00", 3600), ("08:00:00", 3600), ("10:00:00", 3636), ("10:00:01", 3636)],
)
def test_hour_shifted_copy_merges_on_local_path(local, elapsed):
    _, dropped = dedupe([act("a"), act("b", f"2030-03-01T{local}", elapsed)])
    assert dropped == [{"id": "b", "duplicate_of": "a", "rule": "hour_shift"}]


def test_hour_shifted_with_different_elapsed_does_not_merge():
    activities = [act("a", elapsed=3600), act("b", "2030-03-01T10:00:00", 2520)]
    assert dedupe(activities) == (activities, [])


@pytest.mark.parametrize(("local", "elapsed"), [("10:05:00", 45 * 60), ("10:12:00", 60 * 60)])
def test_separate_rides_about_an_hour_apart_do_not_merge(local, elapsed):
    activities = [act("a", elapsed=elapsed), act("b", f"2030-03-01T{local}", elapsed)]
    assert dedupe(activities) == (activities, [])


def test_utc_showing_a_real_hour_gap_does_not_merge():
    activities = [
        act("a", start_date="2030-03-01T08:00:00Z"),
        act("b", "2030-03-01T10:00:00", start_date="2030-03-01T09:00:00Z"),
    ]
    assert dedupe(activities) == (activities, [])


def test_input_order_does_not_change_the_result():
    activities = [
        act("a"),
        act("b", "2030-03-01T09:02:00", 3550),
        act("c", "2030-03-01T10:00:01"),
        act("d", "2030-03-01T15:00:00"),
        act("e", "2030-03-01T15:00:00", distance=1.0),
    ]
    shuffled = [activities[i] for i in (3, 2, 4, 0, 1)]
    results = [dedupe(order) for order in (activities, shuffled)]
    kept = [set(ids(result[0])) for result in results]
    dropped = [{d["id"] for d in result[1]} for result in results]
    assert kept == [{"a", "e"}] * 2
    assert dropped == [{"b", "c", "d"}] * 2


def test_hour_shift_needs_same_family():
    activities = [act("a"), act("b", "2030-03-01T10:00:00", type="Run")]
    assert dedupe(activities) == (activities, [])


def test_none_and_missing_fields_do_not_crash():
    activities = [
        {"id": None},
        {},
        act("a", None, None, None, distance=None),
        act("b", "not a date", start_date="also not"),
    ]
    assert dedupe(activities) == (activities, [])


def test_input_is_not_modified():
    activities = [act("b"), act("a")]
    before = copy.deepcopy(activities)
    dedupe(activities)
    assert activities == before


def test_cycling_types():
    assert "Handcycle" in CYCLING_TYPES
    assert "Rowing" not in CYCLING_TYPES

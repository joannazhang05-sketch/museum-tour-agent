"""Tests for search, routes and the tour checks. They run on the sample data, with no API calls."""

import pytest

from collection import SAMPLE_FILE, Collection
from tools import TourTools


@pytest.fixture
def collection():
    return Collection(SAMPLE_FILE)


def make_tools(collection, minutes=45, **request):
    base = {"mood": "quiet", "color": "", "period": "", "culture": "", "minutes": minutes}
    return TourTools(collection, {**base, **request})


def stops(*ids):
    return [{"work_id": i, "note": "A note."} for i in ids]


def problems(tools, reading, ids, relaxed=(), reason=""):
    return tools.check_tour(reading, list(relaxed), reason, stops(*ids))


# ----------------------------------------------------------------- search


def test_filters_combine(collection):
    found = collection.search(hue="Blue", year_from=1700, year_to=1799, culture="Japanese")
    assert [w["id"] for w in found["works"]] == [9007, 9008, 9018]


def test_text_ranks_within_filters(collection):
    found = collection.search(text="snow field", culture="French")
    assert found["works"][0]["id"] == 9003


def test_hue_needs_a_real_share_of_the_image(collection):
    # 9013 is only 10% red, which is exactly the threshold; 9016 is 15% red.
    red = {w["id"] for w in collection.search(hue="Red", limit=50)["works"]}
    assert {9004, 9013, 9016} <= red
    assert 9001 not in red


# ------------------------------------------------------------------ route


def test_route_goes_floor_by_floor(collection):
    ordered = collection.route([9007, 9015, 9001])
    assert [w["id"] for w in ordered] == [9015, 9001, 9007]


def test_minutes_counts_viewing_and_walking(collection):
    ordered = collection.route([9015, 9001, 9007])
    # 3 works x 4 min, one floor change (3), one gallery change (1)
    assert collection.minutes(ordered) == 16


# ----------------------------------------------------------------- checks


def test_good_tour_is_accepted_and_ordered(collection):
    tools = make_tools(collection, color="blue")
    result, is_error = tools.submit_tour("Blue hour", "Calm blues.", {"hue": "Blue"}, [], stops(9008, 9015, 9001))
    assert not is_error and result["status"] == "accepted"
    assert [s["work"]["id"] for s in tools.accepted["stops"]] == [9015, 9001, 9008]


def test_work_not_on_display_is_rejected(collection):
    found = problems(make_tools(collection), {}, [9001, 9002, 12345])
    assert any("12345 is not on display" in p for p in found)


def test_repeated_work_is_rejected(collection):
    found = problems(make_tools(collection), {}, [9001, 9001, 9002])
    assert any("more than once" in p for p in found)


def test_stop_that_breaks_a_filter_is_rejected(collection):
    tools = make_tools(collection, color="blue")
    found = problems(tools, {"hue": "Blue"}, [9001, 9002, 9004])  # 9004 has no blue
    assert any("9004" in p and "does not meet" in p for p in found)


def test_reading_cannot_leave_out_what_the_visitor_asked_for(collection):
    tools = make_tools(collection, color="blue")
    found = problems(tools, {}, [9001, 9002, 9003])
    assert any("asked for a color" in p for p in found)


def test_tour_over_the_time_limit_is_rejected(collection):
    tools = make_tools(collection, minutes=10)
    found = problems(tools, {}, [9001, 9002, 9003])  # 12 minutes in one gallery
    assert any("about 12 minutes" in p for p in found)


def test_short_visit_needs_fewer_stops(collection):
    tools = make_tools(collection, minutes=10)
    assert tools.min_stops == 2
    assert problems(tools, {}, [9001, 9002]) == []


def test_relaxing_is_refused_when_enough_works_match(collection):
    tools = make_tools(collection, color="blue", period="1700s", culture="Japanese")
    reading = {"hue": "Blue", "year_from": 1700, "year_to": 1799, "cultures": ["Japanese"]}
    found = problems(tools, reading, [9007, 9008, 9009], relaxed=["color"], reason="More choice.")
    assert any("enough for a tour" in p for p in found)


def test_relaxing_one_filter_is_accepted_when_needed(collection):
    # Nothing on display is blue, Japanese and from the 1600s.
    tools = make_tools(collection, color="blue", period="1600s", culture="Japanese")
    reading = {"hue": "Blue", "year_from": 1600, "year_to": 1699, "cultures": ["Japanese"]}
    assert problems(tools, reading, [9007, 9008, 9018], relaxed=["period"], reason="Color and culture matter more.") == []


def test_relaxing_two_filters_is_refused_when_one_would_do(collection):
    tools = make_tools(collection, color="blue", period="1600s", culture="Japanese")
    reading = {"hue": "Blue", "year_from": 1600, "year_to": 1699, "cultures": ["Japanese"]}
    found = problems(tools, reading, [9007, 9008, 9009], relaxed=["period", "color"], reason="Few matches.")
    assert any("Relaxing period already leaves 3" in p for p in found)


def test_relaxing_needs_a_reason(collection):
    tools = make_tools(collection, color="blue", period="1600s", culture="Japanese")
    reading = {"hue": "Blue", "year_from": 1600, "year_to": 1699, "cultures": ["Japanese"]}
    found = problems(tools, reading, [9007, 9008, 9018], relaxed=["period"], reason="")
    assert any("relaxed_reason" in p for p in found)


def test_bad_tool_arguments_come_back_as_errors(collection):
    tools = make_tools(collection)
    output, is_error = tools.dispatch("get_work", {"id": 9001})  # wrong argument name
    assert is_error and "Bad arguments" in output
    output, is_error = tools.dispatch("search_works", {"year_from": 1800})
    assert is_error and "both" in output

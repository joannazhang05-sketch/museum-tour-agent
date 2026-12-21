"""Tests for the agent loop, using a scripted stand-in for the Claude API.

These check the plumbing: that tool results go back to the model, that a
rejected tour is returned as an error the model can fix, and that the loop
stops when it should. They do not test how well a real model chooses works.
"""

from types import SimpleNamespace

import agent
from collection import SAMPLE_FILE, Collection

REQUEST = {"mood": "quiet", "color": "blue", "period": "", "culture": "", "minutes": 30}
GOOD_TOUR = {
    "title": "Blue hour",
    "intro": "Calm blues.",
    "reading": {"hue": "Blue"},
    "relaxed": [],
    "stops": [{"work_id": i, "note": "A note."} for i in (9001, 9008, 9015)],
}


def call(name, tool_input, call_id="t1"):
    block = SimpleNamespace(type="tool_use", name=name, input=tool_input, id=call_id)
    return SimpleNamespace(content=[block], stop_reason="tool_use")


def text(words):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=words)], stop_reason="end_turn")


class ScriptedClient:
    """Returns prepared responses in order and records what it was sent."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.sent = []
        self.messages = self

    def create(self, **kwargs):
        self.sent.append(list(kwargs["messages"]))
        return self.responses.pop(0)


def run(responses):
    client = ScriptedClient(responses)
    result = agent.run_agent(REQUEST, Collection(SAMPLE_FILE), client=client)
    return result, client


def test_search_then_submit():
    result, client = run([call("collection_overview", {}), call("search_works", {"hue": "Blue"}), call("submit_tour", GOOD_TOUR)])
    assert result.status == "ok"
    assert result.tool_calls == ["collection_overview", "search_works", "submit_tour"]
    assert [s["work"]["id"] for s in result.tour["stops"]] == [9015, 9001, 9008]
    # The second request carries the first tool result back to the model.
    tool_result = client.sent[1][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["tool_use_id"] == "t1"


def test_rejected_tour_goes_back_as_an_error_and_can_be_fixed():
    bad = {**GOOD_TOUR, "stops": GOOD_TOUR["stops"][:2] + [{"work_id": 555, "note": "A note."}]}
    result, client = run([call("submit_tour", bad), call("submit_tour", GOOD_TOUR)])
    assert result.status == "ok" and result.submit_attempts == 2
    feedback = client.sent[1][-1]["content"][0]
    assert feedback["is_error"] is True and "555 is not on display" in feedback["content"]


def test_plain_text_reply_gets_one_reminder():
    result, client = run([text("Here is your tour..."), call("submit_tour", GOOD_TOUR)])
    assert result.status == "ok"
    assert "submit_tour" in client.sent[1][-1]["content"]


def test_second_plain_text_reply_fails():
    result, _ = run([text("Here is your tour..."), text("As I said...")])
    assert result.status == "failed"


def test_gives_up_after_too_many_rejected_tours():
    bad = {**GOOD_TOUR, "stops": [{"work_id": 555, "note": "A note."}]}
    result, _ = run([call("submit_tour", bad)] * agent.MAX_SUBMITS)
    assert result.status == "failed" and result.submit_attempts == agent.MAX_SUBMITS


def test_request_text_marks_blanks():
    message = agent.describe_request(REQUEST)
    assert "Color: blue" in message and "Culture: (not specified)" in message and "30 minutes" in message

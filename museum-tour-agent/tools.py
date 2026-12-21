"""The four tools the agent can call, and the checks a tour must pass.

The agent's job is judgment: reading the request and choosing works that fit
the mood. Everything that can be checked is checked here in code when the
agent calls submit_tour. A tour that fails comes back with a list of problems.
"""

from __future__ import annotations

import json
from itertools import combinations

from collection import MINUTES_PER_WORK, Collection, matches

FILTERS = ["color", "period", "culture"]

TOOL_SCHEMAS = [
    {
        "name": "collection_overview",
        "description": (
            "Counts of what is on display right now: works per floor, galleries, cultures, "
            "hues and the range of years. Call this first to see what you have to work with "
            "and to get the exact culture and hue names that search_works accepts."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_works",
        "description": (
            "Search works on display. hue, years and culture are strict filters; text ranks "
            "the works that pass them by matching words in the title, label, medium and type. "
            "Mood words rarely appear in museum records, so search for subjects and materials "
            "that carry the mood (for 'quiet': evening, snow, reading, still life). "
            "Returns up to `limit` short rows plus total_matches."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Subject or material keywords. Optional."},
                "hue": {"type": "string", "description": "A hue name from collection_overview, e.g. 'Blue'."},
                "year_from": {"type": "integer", "description": "Start year. Use negative numbers for BCE."},
                "year_to": {"type": "integer", "description": "End year. Give both years or neither."},
                "culture": {"type": "string", "description": "A culture name from collection_overview, e.g. 'Japanese'."},
                "limit": {"type": "integer", "description": "Rows to return, default 12."},
            },
        },
    },
    {
        "name": "get_work",
        "description": "Full record for one work: label text, medium, dates, hues and gallery. Read this before writing a note about a work.",
        "input_schema": {
            "type": "object",
            "properties": {"work_id": {"type": "integer"}},
            "required": ["work_id"],
        },
    },
    {
        "name": "submit_tour",
        "description": (
            "Submit the finished tour. This is the only way to finish. Code checks that every "
            "work is on display, that nothing repeats, that every stop meets the filters you "
            "state in `reading`, and that the route fits the time limit. The code decides the "
            "walking order, so list stops in any order. If a check fails you get the problems "
            "back and can fix them and submit again."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "A short name for the tour."},
                "intro": {"type": "string", "description": "One or two sentences on the tour and how you read the mood."},
                "reading": {
                    "type": "object",
                    "description": "How you turned the visitor's color, period and culture into filters. Leave out any the visitor did not ask for.",
                    "properties": {
                        "hue": {"type": "string"},
                        "year_from": {"type": "integer"},
                        "year_to": {"type": "integer"},
                        "cultures": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "relaxed": {
                    "type": "array",
                    "items": {"type": "string", "enum": FILTERS},
                    "description": "Filters you dropped because too few works on display meet all of them. Usually empty.",
                },
                "relaxed_reason": {"type": "string", "description": "Why you dropped that filter and not another. Required if relaxed is not empty."},
                "stops": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "work_id": {"type": "integer"},
                            "note": {"type": "string", "description": "Two or three sentences for the visitor, using only facts from the work's record."},
                        },
                        "required": ["work_id", "note"],
                    },
                },
            },
            "required": ["title", "intro", "reading", "relaxed", "stops"],
        },
    },
]


class TourTools:
    """Runs tool calls for one tour request and keeps the accepted tour."""

    def __init__(self, collection: Collection, request: dict):
        # request: {"mood", "color", "period", "culture", "minutes"}; blank strings mean "not asked for"
        self.collection = collection
        self.request = request
        self.min_stops = max(1, min(3, request["minutes"] // MINUTES_PER_WORK))
        self.accepted: dict | None = None
        self.submit_attempts = 0

    # Each tool returns (result, is_error).

    def collection_overview(self):
        return self.collection.overview(), False

    def search_works(self, text="", hue=None, year_from=None, year_to=None, culture=None, limit=12):
        if (year_from is None) != (year_to is None):
            return "Give both year_from and year_to, or neither.", True
        return self.collection.search(text, hue, year_from, year_to, culture, limit), False

    def get_work(self, work_id: int):
        work = self.collection.works.get(work_id)
        if work is None:
            return f"No work with id {work_id} is on display.", True
        return work, False

    def submit_tour(self, title, intro, reading, relaxed, stops, relaxed_reason=""):
        self.submit_attempts += 1
        problems = self.check_tour(reading, relaxed, relaxed_reason, stops)
        if problems:
            return {"status": "rejected", "problems": problems}, True

        notes = {s["work_id"]: s["note"] for s in stops}
        ordered = self.collection.route(list(notes))
        self.accepted = {
            "title": title,
            "intro": intro,
            "reading": reading,
            "relaxed": relaxed,
            "relaxed_reason": relaxed_reason,
            "minutes": self.collection.minutes(ordered),
            "stops": [{"work": w, "note": notes[w["id"]]} for w in ordered],
        }
        return {"status": "accepted", "minutes": self.accepted["minutes"]}, False

    # ------------------------------------------------------------ checks

    def _filters(self, reading: dict, drop=()) -> dict:
        """Turn the agent's reading into arguments for matches(), leaving out dropped filters."""
        active = {}
        if "color" not in drop and reading.get("hue"):
            active["hue"] = reading["hue"]
        if "period" not in drop and reading.get("year_from") is not None and reading.get("year_to") is not None:
            active["year_from"], active["year_to"] = reading["year_from"], reading["year_to"]
        if "culture" not in drop and reading.get("cultures"):
            active["cultures"] = reading["cultures"]
        return active

    def _count(self, reading: dict, drop=()) -> int:
        active = self._filters(reading, drop)
        return sum(1 for w in self.collection.works.values() if matches(w, **active))

    def _smaller_relaxation(self, reading: dict, relaxed: list):
        """If dropping fewer filters than `relaxed` would leave enough works, return (those filters, count)."""
        for size in range(len(relaxed)):
            for smaller in combinations(relaxed, size):
                count = self._count(reading, drop=smaller)
                if count >= self.min_stops:
                    return smaller, count
        return None

    def check_tour(self, reading: dict, relaxed: list, relaxed_reason: str, stops: list) -> list[str]:
        """Return a list of problems. An empty list means the tour is accepted."""
        problems = []

        # 1. The reading must cover every filter the visitor asked for.
        stated = {
            "color": bool(reading.get("hue")),
            "period": reading.get("year_from") is not None and reading.get("year_to") is not None,
            "culture": bool(reading.get("cultures")),
        }
        for name in FILTERS:
            if self.request.get(name) and not stated[name]:
                problems.append(f"The visitor asked for a {name} ('{self.request[name]}') but your reading leaves it out.")
        for name in relaxed:
            if not stated.get(name):
                problems.append(f"You marked {name} as relaxed but your reading has no {name} filter.")

        # 2. A filter may only be dropped when it has to be.
        if relaxed and not problems:
            if not relaxed_reason.strip():
                problems.append("Give a relaxed_reason explaining why you dropped that filter.")
            enough = self._smaller_relaxation(reading, relaxed)
            if enough is not None:
                smaller, count = enough
                dropped = " and ".join(smaller) if smaller else "nothing"
                problems.append(
                    f"Relaxing {dropped} already leaves {count} matching works, which is enough "
                    "for a tour. Do not relax more than that."
                )

        # 3. Every stop must be a real work on display, used once, with a note.
        seen = set()
        valid_ids = []
        for stop in stops:
            work_id = stop.get("work_id")
            if work_id not in self.collection.works:
                problems.append(f"Work {work_id} is not on display. Use only ids returned by search_works.")
            elif work_id in seen:
                problems.append(f"Work {work_id} appears more than once.")
            else:
                valid_ids.append(work_id)
                if not stop.get("note", "").strip():
                    problems.append(f"Work {work_id} has no note.")
            seen.add(work_id)

        if len(stops) < self.min_stops:
            problems.append(f"A tour needs at least {self.min_stops} stops; this one has {len(stops)}.")

        # 4. Every stop must meet the filters that were not relaxed.
        active = self._filters(reading, drop=relaxed)
        for work_id in valid_ids:
            work = self.collection.works[work_id]
            if not matches(work, **active):
                problems.append(
                    f"Work {work_id} ('{work['title']}') does not meet your stated filters {active}. "
                    "Remove it, or relax a filter if too few works qualify."
                )

        # 5. The route must fit the time limit.
        ordered = self.collection.route(valid_ids)
        minutes = self.collection.minutes(ordered)
        limit = self.request["minutes"]
        if minutes > limit:
            over = -(-(minutes - limit) // MINUTES_PER_WORK)  # round up
            galleries = len({w["gallery_number"] for w in ordered})
            problems.append(
                f"The route takes about {minutes} minutes ({len(ordered)} stops in {galleries} galleries) "
                f"but the visitor has {limit}. Remove about {over} stop(s) or keep to fewer galleries."
            )
        return problems

    def dispatch(self, name: str, tool_input: dict) -> tuple[str, bool]:
        """Run the named tool. Returns (text for the tool_result block, is_error)."""
        handlers = {
            "collection_overview": self.collection_overview,
            "search_works": self.search_works,
            "get_work": self.get_work,
            "submit_tour": self.submit_tour,
        }
        if name not in handlers:
            return f"Unknown tool '{name}'.", True
        try:
            result, is_error = handlers[name](**tool_input)
        except TypeError as err:  # missing or unexpected arguments
            return f"Bad arguments for {name}: {err}", True
        return (result if isinstance(result, str) else json.dumps(result, indent=1)), is_error

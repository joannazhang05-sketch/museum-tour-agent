"""A museum tour agent: you describe a tour, it builds one from works on display.

Usage:
    python agent.py --mood quiet --color blue --period 1800s --culture French --minutes 45
    python agent.py --mood dramatic --minutes 30 --sample     # runs on the invented sample data
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field

from collection import LIVE_FILE, MAX_SNAPSHOT_AGE_DAYS, SAMPLE_FILE, Collection
from tools import TOOL_SCHEMAS, TourTools

DEFAULT_MODEL = os.environ.get("AGENT_MODEL", "claude-haiku-5-5")
MAX_TURNS = 20  # model calls per tour
MAX_SUBMITS = 4  # rejected tours before giving up

SYSTEM_PROMPT = """You plan short museum tours. A visitor gives you a mood, and sometimes a color, \
a time period, a culture and a time limit. You build the tour from works that are on display.

What is yours to decide: how to read the mood, which works carry it, and what to tell the visitor \
about each one. What code decides: the walking order, and whether the tour passes its checks.

How to work:
- Start with collection_overview so you know what is on display and which culture and hue names exist.
- Turn the visitor's words into filters. "1800s" becomes years 1800 to 1899; "Renaissance" becomes \
roughly 1400 to 1600. Use the exact hue and culture names from the overview.
- Search several ways. Mood words rarely appear in museum records, so search for subjects, settings \
and materials that carry the mood, then read the records and choose.
- Read a work with get_work before you write about it. Notes use only what the record says. \
Do not add facts about the artist or the work from general knowledge.
- Fill the visitor's time without going over it. Each work takes about 4 minutes, plus walking.
- If fewer works than a tour needs meet every filter, drop the one filter that matters least to \
the request, say which and why, and keep the others strict. Never drop a filter silently.
- Finish by calling submit_tour. If it comes back with problems, fix them and submit again."""


@dataclass
class TourResult:
    status: str  # "ok" or "failed"
    tour: dict | None = None
    message: str = ""
    tool_calls: list = field(default_factory=list)  # tool names in the order called
    submit_attempts: int = 0
    turns: int = 0


def describe_request(request: dict) -> str:
    """The user message: the visitor's request, with blanks marked as not specified."""
    lines = ["Plan a tour for this visitor."]
    for key, label in [("mood", "Mood"), ("color", "Color"), ("period", "Time period"), ("culture", "Culture")]:
        lines.append(f"{label}: {request.get(key) or '(not specified)'}")
    lines.append(f"Time available: {request['minutes']} minutes")
    return "\n".join(lines)


def run_agent(request: dict, collection: Collection, client=None, model: str = DEFAULT_MODEL, verbose: bool = False) -> TourResult:
    if client is None:
        import anthropic

        client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY

    tools = TourTools(collection, request)
    tool_calls: list[str] = []
    messages = [{"role": "user", "content": describe_request(request)}]
    reminded = False

    def failed(message: str, turns: int) -> TourResult:
        return TourResult("failed", None, message, tool_calls, tools.submit_attempts, turns)

    for turn in range(1, MAX_TURNS + 1):
        response = client.messages.create(
            model=model,
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            tools=TOOL_SCHEMAS,
            messages=messages,
        )
        # Send the assistant turn back exactly as it came, thinking blocks included.
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                tool_calls.append(block.name)
                output, is_error = tools.dispatch(block.name, block.input)
                if verbose:
                    print(f"  [{turn}] {block.name}({_short(block.input)}) -> {'ERROR ' if is_error else ''}{_short(output)}")
                tool_results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error}
                )
            messages.append({"role": "user", "content": tool_results})

            if tools.accepted is not None:
                return TourResult("ok", tools.accepted, "", tool_calls, tools.submit_attempts, turn)
            if tools.submit_attempts >= MAX_SUBMITS:
                return failed(f"No tour passed the checks after {MAX_SUBMITS} submissions.", turn)
            continue

        if response.stop_reason == "end_turn" and not reminded:
            # The model replied in plain text. Forcing a tool with tool_choice returns an
            # error on several current models, so remind it once instead.
            reminded = True
            messages.append({"role": "user", "content": "Please finish by calling submit_tour so the tour can be checked."})
            continue

        return failed(f"Stopped without a checked tour (stop_reason: {response.stop_reason}).", turn)

    return failed(f"No checked tour after {MAX_TURNS} turns.", MAX_TURNS)


def _short(value, limit: int = 100) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def format_tour(result: TourResult, collection: Collection) -> str:
    if result.status != "ok":
        return f"No tour: {result.message}"
    tour = result.tour
    lines = [f"\n{tour['title']}  (about {tour['minutes']} minutes, {len(tour['stops'])} stops)", "", tour["intro"]]
    if tour["relaxed"]:
        lines.append(f"\nNote: the {' and '.join(tour['relaxed'])} filter was dropped. {tour['relaxed_reason']}")

    here = None
    for number, stop in enumerate(tour["stops"], start=1):
        work = stop["work"]
        place = (work["floor"], work["gallery_number"])
        if place != here:
            lines.append(f"\nFloor {work['floor']}, Gallery {work['gallery_number']}: {work['gallery_name']}")
            here = place
        lines.append(f"  {number}. {work['title']}, {work['artist']}, {work['dated']}")
        lines.append(f"     {stop['note']}")
        lines.append(f"     {work['url']}")

    lines.append(f"\nCollection data: {collection.source}, as of {collection.fetched}.")
    lines.append(f"({result.turns} turns, {len(result.tool_calls)} tool calls, {result.submit_attempts} submission(s))")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build a museum tour from works on display.")
    parser.add_argument("--mood", required=True, help='e.g. "quiet", "dramatic", "playful"')
    parser.add_argument("--color", default="", help='e.g. "blue"')
    parser.add_argument("--period", default="", help='e.g. "1800s", "Renaissance"')
    parser.add_argument("--culture", default="", help='e.g. "French", "Japanese"')
    parser.add_argument("--minutes", type=int, default=45)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--sample", action="store_true", help="use the invented sample data")
    parser.add_argument("--quiet", action="store_true", help="hide the tool call trace")
    args = parser.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY first. The README explains how.")
    path = SAMPLE_FILE if args.sample else LIVE_FILE
    if not path.exists():
        raise SystemExit("No saved collection yet. Run fetch_collection.py first, or add --sample.")
    collection = Collection(path)
    if not collection.is_sample and collection.age_days() > MAX_SNAPSHOT_AGE_DAYS:
        raise SystemExit(f"The saved collection is {collection.age_days()} days old. Run fetch_collection.py to refresh it.")

    request = {"mood": args.mood, "color": args.color, "period": args.period, "culture": args.culture, "minutes": args.minutes}
    result = run_agent(request, collection, model=args.model, verbose=not args.quiet)
    print(format_tour(result, collection))

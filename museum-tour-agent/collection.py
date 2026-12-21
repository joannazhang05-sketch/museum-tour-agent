"""The saved copy of works on display: loading, filtering, search and routes.

Everything here is plain code with no model involved. The same filter
functions are used for searching and for checking a submitted tour, so a work
that search returns for "blue" always passes the "blue" check.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
LIVE_FILE = DATA_DIR / "on_view.json"  # written by fetch_collection.py, not committed
SAMPLE_FILE = DATA_DIR / "sample_on_view.json"  # invented records for tests and demos

HUE_MIN_SHARE = 0.10  # a work "is blue" if blue covers at least 10% of its image
MINUTES_PER_WORK = 4
MINUTES_PER_GALLERY_CHANGE = 1
MINUTES_PER_FLOOR_CHANGE = 3
MAX_SNAPSHOT_AGE_DAYS = 14  # the museum's terms allow storing data for two weeks

STOPWORDS = set("a an and at by for from in of on or the to with".split())


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOPWORDS]


# ------------------------------------------------------------------ filters


def has_hue(work: dict, hue: str) -> bool:
    return work["hues"].get(hue.strip().title(), 0) >= HUE_MIN_SHARE


def in_years(work: dict, year_from: int, year_to: int) -> bool:
    """True if the work's date range overlaps the requested range. BCE years are negative."""
    if work.get("year_from") is None or work.get("year_to") is None:
        return False
    return work["year_from"] <= year_to and work["year_to"] >= year_from


def has_culture(work: dict, cultures: list[str]) -> bool:
    return (work.get("culture") or "").lower() in [c.strip().lower() for c in cultures]


def matches(work: dict, hue=None, year_from=None, year_to=None, cultures=None) -> bool:
    """Apply whichever filters were given. A filter left as None is skipped."""
    if hue and not has_hue(work, hue):
        return False
    if year_from is not None and year_to is not None and not in_years(work, year_from, year_to):
        return False
    if cultures and not has_culture(work, cultures):
        return False
    return True


# --------------------------------------------------------------- collection


class Collection:
    def __init__(self, path: Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.source = data.get("source", "unknown")
        self.fetched = data["fetched"]  # ISO date the copy was made
        self.is_sample = bool(data.get("sample"))
        self.works = {w["id"]: w for w in data["works"]}

    def age_days(self, today: date | None = None) -> int:
        return ((today or date.today()) - date.fromisoformat(self.fetched)).days

    def overview(self) -> dict:
        """What is on display, in counts. Lets the agent see what it has to work with."""
        works = self.works.values()
        hues = Counter(h for w in works for h in w["hues"] if has_hue(w, h))
        years = [y for w in works for y in (w.get("year_from"), w.get("year_to")) if y is not None]
        return {
            "works_on_display": len(self.works),
            "as_of": self.fetched,
            "by_floor": dict(sorted(Counter(w["floor"] for w in works).items())),
            "galleries": sorted({f'{w["gallery_number"]} {w["gallery_name"]} (floor {w["floor"]})' for w in works}),
            "cultures": dict(Counter(w["culture"] for w in works if w.get("culture")).most_common(40)),
            "hues": dict(hues.most_common()),
            "earliest_year": min(years) if years else None,
            "latest_year": max(years) if years else None,
        }

    def search(self, text="", hue=None, year_from=None, year_to=None, culture=None, limit=12) -> dict:
        """Filter by hue, years and culture, then rank by how well the text matches."""
        cultures = [culture] if culture else None
        pool = [w for w in self.works.values() if matches(w, hue, year_from, year_to, cultures)]

        query = set(_tokens(text))
        if query:
            scored = []
            for w in pool:
                words = _tokens(" ".join([w["title"], w["label"], w["classification"], w["medium"], w["artist"]]))
                score = sum(words.count(q) for q in query)
                if score:
                    scored.append((score, w))
            scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
            pool = [w for _, w in scored]
        else:
            pool.sort(key=lambda w: w["id"])

        return {"total_matches": len(pool), "works": [self.summary(w) for w in pool[:limit]]}

    @staticmethod
    def summary(work: dict) -> dict:
        """A short row for search results. get_work returns the full record."""
        return {
            "id": work["id"],
            "title": work["title"],
            "artist": work["artist"],
            "dated": work["dated"],
            "culture": work["culture"],
            "classification": work["classification"],
            "hues": [h for h in work["hues"] if has_hue(work, h)],
            "gallery": work["gallery_number"],
            "floor": work["floor"],
        }

    # ------------------------------------------------------------- route

    def route(self, work_ids: list[int]) -> list[dict]:
        """Order works so the visitor walks floor by floor and gallery by gallery."""
        works = [self.works[i] for i in work_ids]
        return sorted(works, key=lambda w: (w["floor"], w["gallery_number"], w["id"]))

    @staticmethod
    def minutes(ordered_works: list[dict]) -> int:
        """Estimated length of a route: viewing time plus walking between galleries and floors."""
        total = MINUTES_PER_WORK * len(ordered_works)
        for previous, current in zip(ordered_works, ordered_works[1:]):
            if current["floor"] != previous["floor"]:
                total += MINUTES_PER_FLOOR_CHANGE
            elif current["gallery_number"] != previous["gallery_number"]:
                total += MINUTES_PER_GALLERY_CHANGE
        return total

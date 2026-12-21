"""Download the works currently on display at the Harvard Art Museums.

Usage:
    export HAM_API_KEY=...        # see the README for how to request one
    python fetch_collection.py

Writes data/on_view.json. That file is not committed to git: the museum's API
terms allow storing its data for two weeks at most, so refresh it by running
this again. The script stays under the museum's requested 2,500 calls a day.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import date

from collection import LIVE_FILE

API = "https://api.harvardartmuseums.org"
CALL_BUDGET = 2300
calls = 0


def get(path: str, **params) -> dict:
    global calls
    if calls >= CALL_BUDGET:
        raise SystemExit(f"Stopped after {calls} calls to stay under the museum's daily limit. Try again tomorrow.")
    calls += 1
    params["apikey"] = os.environ["HAM_API_KEY"]
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as response:
        data = json.load(response)
    time.sleep(0.25)  # be polite
    return data


def normalize(record: dict) -> dict | None:
    """Reduce a museum record to the fields the agent uses. Returns None if it has no gallery."""
    gallery = record.get("gallery") or {}
    number = str(gallery.get("gallerynumber") or "")
    if not number:
        return None
    try:
        floor = int(gallery.get("floor"))
    except (TypeError, ValueError):
        floor = int(number[0]) if number[0].isdigit() else 0

    people = record.get("people") or []
    artists = [p for p in people if p.get("role") == "Artist"] or people
    artist = (artists[0].get("displayname") or artists[0].get("name")) if artists else None

    # Colors come as a list of swatches, each with a hue name and a share of the image.
    colors = record.get("colors") or []
    total = sum(c.get("percent") or 0 for c in colors)
    hues: dict[str, float] = {}
    for c in colors:
        if c.get("hue") and total:
            hues[c["hue"]] = round(hues.get(c["hue"], 0) + (c.get("percent") or 0) / total, 3)

    year_from, year_to = record.get("datebegin"), record.get("dateend")
    if not year_from and not year_to:  # the museum uses 0 for "unknown"
        year_from = year_to = None
    else:
        year_from, year_to = year_from or year_to, year_to or year_from

    return {
        "id": record.get("id") or record.get("objectid"),
        "title": record.get("title") or "Untitled",
        "artist": artist or "Unidentified artist",
        "dated": record.get("dated") or "",
        "year_from": year_from,
        "year_to": year_to,
        "culture": record.get("culture") or "",
        "classification": record.get("classification") or "",
        "medium": record.get("medium") or "",
        "hues": hues,
        "gallery_number": number,
        "gallery_name": gallery.get("name") or "",
        "floor": floor,
        "label": (record.get("labeltext") or record.get("description") or "")[:1200],
        "url": record.get("url") or "",
    }


def main() -> None:
    if not os.environ.get("HAM_API_KEY"):
        raise SystemExit("Set HAM_API_KEY first. The README explains how to get a key.")

    # gallery=any returns only objects that are installed in a gallery.
    records, page, pages = [], 1, 1
    while page <= pages:
        data = get("object", gallery="any", size=100, page=page)
        pages = data["info"]["pages"]
        records.extend(data["records"])
        print(f"page {page}/{pages}: {len(records)} records", file=sys.stderr)
        page += 1

    # List results may leave out the gallery details. If so, ask for each record by id.
    missing = [r for r in records if not (r.get("gallery") or {}).get("gallerynumber")]
    if missing:
        print(f"{len(missing)} records need a second call each for gallery details...", file=sys.stderr)
        full = {}
        for n, record in enumerate(missing, start=1):
            object_id = record.get("id") or record.get("objectid")
            full[object_id] = get(f"object/{object_id}")
            if n % 100 == 0:
                print(f"  {n}/{len(missing)}", file=sys.stderr)
        records = [full.get(r.get("id") or r.get("objectid"), r) for r in records]

    works = [w for w in (normalize(r) for r in records) if w]
    LIVE_FILE.parent.mkdir(exist_ok=True)
    LIVE_FILE.write_text(
        json.dumps(
            {
                "source": "Harvard Art Museums (https://www.harvardartmuseums.org)",
                "fetched": date.today().isoformat(),
                "works": works,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"Saved {len(works)} works on display to {LIVE_FILE} using {calls} API calls.")


if __name__ == "__main__":
    main()

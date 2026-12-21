# Museum Tour Agent

Describe the tour you want and get a walking route through works on display at the Harvard Art Museums.

```
python agent.py --mood quiet --color blue --period 1800s --culture French --minutes 45
```

The agent is built on the Claude API with a hand-written tool loop. Claude chooses the works and writes the notes. Plain code checks every tour before it reaches you.

## Example

A real run on the sample data with claude-haiku-5-5:
  [1] collection_overview({}) -> { "works_on_display": 18, "as_of": "2026-12-21", "by_floor": { "1": 4, "2": 11, "3": 3 }, "galler...
  [1] search_works({'hue': 'Blue', 'text': 'evening snow reading still life quiet', 'limit': 20}) -> { "total_matches": 5, "works": [ { "id": 9001, "title": "Harbor at Dusk", "artist": "Sample Artis...
  [2] search_works({'hue': 'Blue', 'limit': 20}) -> { "total_matches": 11, "works": [ { "id": 9001, "title": "Harbor at Dusk", "artist": "Sample Arti...
  [3] get_work({'work_id': 9002}) -> { "id": 9002, "title": "Woman Reading by a Window", "artist": "Sample Artist B", "dated": "1880",...
  [3] get_work({'work_id': 9003}) -> { "id": 9003, "title": "Winter Field", "artist": "Sample Artist A", "dated": "1891", "year_from":...
  [3] get_work({'work_id': 9001}) -> { "id": 9001, "title": "Harbor at Dusk", "artist": "Sample Artist A", "dated": "1872", "year_from...
  [3] get_work({'work_id': 9008}) -> { "id": 9008, "title": "Moon over the River", "artist": "Sample Artist G", "dated": "1785", "year...
  [3] get_work({'work_id': 9018}) -> { "id": 9018, "title": "Evening Bell", "artist": "Sample Artist G", "dated": "c. 1790", "year_fro...
  [3] get_work({'work_id': 9017}) -> { "id": 9017, "title": "Study of Clouds", "artist": "Sample Artist E", "dated": "1822", "year_fro...
  [4] submit_tour({'title': 'A Quiet Tour in Blue', 'intro': 'I read "quiet" as stillness: evening light, snow, a p...) -> { "status": "accepted", "minutes": 28 }

A Quiet Tour in Blue  (about 28 minutes, 6 stops)

I read "quiet" as stillness: evening light, snow, a person reading alone, water at rest. I filtered to works where blue is a main color, which gives six pieces that fit about 30 minutes.

Floor 2, Gallery 2300: Impressionism
  1. Harbor at Dusk, Sample Artist A, 1872
     Harbor at Dusk (1872) shows a quiet harbor in the evening, with fishing boats at rest and the last light on the water. Blue is its dominant color.
     https://example.org/sample/9001
  2. Woman Reading by a Window, Sample Artist B, 1880
     Woman Reading by a Window (1880) shows a woman reading alone in soft daylight from an open window. Blue, white and grey share the canvas.
     https://example.org/sample/9002
  3. Winter Field, Sample Artist A, 1891
     Winter Field (1891) shows snow covering a bare field under a pale sky. White dominates, with blue in the sky and shadows.
     https://example.org/sample/9003

Floor 2, Gallery 2600: East Asian Art
  4. Moon over the River, Sample Artist G, 1785
     Moon over the River (1785) is a woodblock print of a full moon reflected in a still river beside a wooden bridge. Blue is its main color.
     https://example.org/sample/9008
  5. Evening Bell, Sample Artist G, c. 1790
     Evening Bell (c. 1790) is a woodblock print in which travelers pause on a mountain path as a temple bell sounds at dusk.
     https://example.org/sample/9018

Floor 3, Gallery 3600: Works on Paper
  6. Study of Clouds, Sample Artist E, 1822
     Study of Clouds (1822) is a quick watercolor of clouds, made outdoors. It is on the third floor, so it works well as a calm final stop.
     https://example.org/sample/9017

Collection data: Sample data (invented), as of 2026-12-21.
(4 turns, 10 tool calls, 1 submission(s))

## Why I built it this way

During an internship I tested an internal AI tool with its users. Its most common failure was a confident answer that the source material didn't support. This project applies what I took from that: let the model do the judgment, and check everything checkable in code.

| The model decides | Code decides |
|---|---|
| How to read the mood | Whether each work is on display |
| Which works carry it | Whether each stop meets the color, period and culture filters |
| What to say about each work | The walking order and the time estimate |
| Which filter to drop when too few works match | Whether dropping a filter was necessary |

## How it works

1. `fetch_collection.py` saves a copy of every work installed in a gallery.
2. `agent.py` sends the request to Claude with four tools:
   - `collection_overview`: what is on display, in counts
   - `search_works`: filter by hue, years and culture, rank by keywords
   - `get_work`: the full record for one work
   - `submit_tour`: the only way to finish
3. `submit_tour` runs the checks in `tools.py`. A tour that fails goes back to the model with a list of problems, and it gets up to four submissions.
4. Code sorts the accepted stops by floor and gallery and prints the route.

## Design choices

- **Saved copy, not live search.** Searches run on a local file, so they are fast and free and the tests give the same result every time. The cost is freshness: the agent refuses to run on a copy older than 14 days.
- **Code orders the route.** Sorting by floor and gallery is a solved problem, so the model isn't asked to do it.
- **Filters can't be dropped silently.** If the visitor asked for a color, the tour must state how that color was read. A filter can be dropped only when fewer works than a tour needs match everything, and only as many filters as necessary.
- **Finishing is a tool call.** Several current Claude models return an error when a request forces a specific tool, so the loop reminds the model once if it answers in plain text.

## Run it

```
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...

# Try it on the invented sample data (no museum key needed)
python agent.py --mood quiet --color blue --minutes 30 --sample

# Use the real collection
export HAM_API_KEY=...          # request one at https://hvrd.art/api
python fetch_collection.py
python agent.py --mood quiet --color blue --minutes 30
```

The default model is `claude-haiku-5-5`. Use `--model` or `AGENT_MODEL` to change it.

## Tests

```
pytest
```

The 23 tests cover search, route timing, every tour check and the loop itself, using a scripted stand-in for the API. They do not measure how well a real model picks works for a mood. That needs an evaluation, which is the next step below.

## Limits

In the first real run, every code check passed on the first submission. Reading the notes by hand, I found one detail that wasn't in the work's record, which is why note accuracy is the first thing the tester agent will grade.

## Next

A second agent that tests this one: it writes hard requests, runs the tour agent, grades the tours and reports failures by type.

## Data

Collection data comes from the [Harvard Art Museums API](https://hvrd.art/api) and belongs to the Harvard Art Museums. This project is non-commercial, links each work back to the museums' site and does not redistribute museum data: `data/on_view.json` is excluded from the repository. `data/sample_on_view.json` contains invented records only.

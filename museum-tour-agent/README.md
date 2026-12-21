# Museum Tour Agent

Describe the tour you want and get a walking route through works on display at the Harvard Art Museums.

```
python agent.py --mood quiet --color blue --period 1800s --culture French --minutes 45
```

The agent is built on the Claude API with a hand-written tool loop. Claude chooses the works and writes the notes. Plain code checks every tour before it reaches you.

## Example

> **TODO before posting:** paste the output of one real run here.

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

- Mood fit is the model's judgment and is not checked.
- Notes are instructed to use only the work's record, but that is not verified.
- Color comes from the museum's image analysis, so a work counts as "blue" when blue covers at least 10% of its photo.
- Walking times are rough constants: 4 minutes per work, 1 per gallery change, 3 per floor change.

## Next

A second agent that tests this one: it writes hard requests, runs the tour agent, grades the tours and reports failures by type.

## Data

Collection data comes from the [Harvard Art Museums API](https://hvrd.art/api) and belongs to the Harvard Art Museums. This project is non-commercial, links each work back to the museums' site and does not redistribute museum data: `data/on_view.json` is excluded from the repository. `data/sample_on_view.json` contains invented records only.

# StudyMapper
Study alongside an agent who relates: StudyMapper maps a course into a Relate graph of concepts and the prerequisites between them, so a wrong answer can be traced back to the earlier idea that is missing.

> Status: in progress for the Relate by Neo4j hackathon (December 2026). Today the store holds the example course, cut into 73 passages, and its concept map: 117 concepts, 373 prerequisite links, 241 other relations between concepts and 88 passing mentions, each with the words in the text that show it, and checks of the links (see [Checking the map](#checking-the-map)). The diagnosis of a wrong answer and the study loop are being built.

## Use case
A student who gets a question on Dijkstra's algorithm wrong may not have a Dijkstra problem. The gap can sit a step or two back: what a priority queue does, or what a heap keeps true. Course material says what comes before what only through the order of its chapters. StudyMapper reads the material and maps which earlier concepts each concept relies on, keeping for every link the words in the text that show it. It then keeps the student's answers on the same graph, so a wrong answer becomes a walk back along those links to the earliest concept the student has not yet shown they know.

The relationships that matter: a passage introduces a concept; a concept requires earlier concepts, each link with the quote that shows it; a question tests concepts; a student's attempt answers a question at a point in time. Concepts also relate in other ways: one is part of, a kind of or an example of another, or is set against it. The study loop can use those for worked examples and side-by-side questions, but the trace back follows only what a concept requires.

The example course is graphs and the data structures under them, from two openly licensed textbooks: *Open Data Structures* by Pat Morin and *Algorithms* by Jeff Erickson (see [ATTRIBUTION.md](ATTRIBUTION.md)).

## How it uses Relate
- Mode: directory. `store/example/` is a Relate directory store with the JSON snapshot codec, committed whole and opened read-only by the demo.
- Why this mode: the store is part of the repository, so a clone carries the whole graph, and opening it needs no server and no account. The JSON codec keeps the graph readable, so a changed fact shows up in a diff. The demo opens the store read-only, so running it changes no file; the tests and CI check that byte for byte.
- What the graph models: Course, Module and Passage; a Passage INTRODUCES a Concept; a Concept REQUIRES an earlier Concept. Each REQUIRES link carries the verbatim quote and the passage that shows it, how the link was made, and whether it is in use. Concepts are also linked by PART_OF, KIND_OF, EXAMPLE_OF, CONTRASTS_WITH, ANALYSED_WITH, LEADS_TO and RELATED_TO (which keeps the text's own linking words), each stored in one direction only, and a Passage MENTIONS a concept it names in passing. Constraints in the store refuse a node without an id, a link or relation without its quote or passage, and an attempt without a whole-number time.
- One query writes all the other relations, taking each relationship's type from a fixed table in the code through Relate's dynamic types (`CREATE (a)-[:$(r.type) {...}]->(b)`). The constraints on each type still apply. Relate accepts a relationship type that nothing declares, so a test checks that the store holds only the known types.

## Checking the map
Code keeps a concept, link or relation only when its quote is found word for word in the passage it names, and a test checks every quote in the store again. Whether a link is right is a separate question. Three independent reviews check it, each by a different Claude model (Opus 5.5, Sonnet 5.5 and Fable 5.2). Each reads both concepts and the full passages and applies the same written rule, and the majority decides.

- **First check.** A random sample of 40 of the 432 links the first prompt made (seed 20261206). Of the 40 links, 30 were judged right: 75%, with a 95% interval of 60% to 86%. 31 of the 40 verdicts were unanimous. Most of the 10 wrong links leaned on a concept that the text mentions only in passing (an example, a contrast, an aside) or that only the analysis of a concept needs.
- **The change.** The prompt that proposes links was made stricter: it now names those cases and leaves them out. Rerun on the whole course, it kept 1 of those 10 wrong links and 27 of the 30 right ones, and made 373 links in all.
- **Second check.** A fresh random sample of 80 of the 373 links (`python -m studymapper review-sample --size 80 --seed 20261207`). Of the 80 links, 74 were judged right: 92%, with a 95% interval of 85% to 96%. 76 of the 80 verdicts were unanimous.
- **What the change dropped.** Mixed blind into the second check were 40 of the 98 links that the first prompt made and the stricter one does not. Of the 40 dropped links, 13 were judged right: 32%, with a 95% interval of 20% to 48%. 31 of the 40 verdicts were unanimous. So the change removed about two wrong links for every right one it lost.
- **Recall check.** For 20 concepts drawn at random, the same three models each listed, without seeing the map, the earlier concepts that each one needs first. At least two of them agreed on 60 such needs. The map has a direct link for 48 of them and reaches 52 by following its links in use, as the trace back does; the first prompt's map reached 55.

These are models' checks, not a person's, and a Claude model also proposed the links, so the figures may flatter the map. Nor are the reviewers always consistent: in the second check all three rejected the link from the random-walk lemma to external nodes, yet two of them listed it as a need in the recall check. Of the 373 links in the store, 103 have been checked; the 7 whose latest verdict is wrong stay in the store, marked rejected, so the trace back does not follow them. The other 270 links are unchecked.

The other relations are unchecked too, and the trace back does not follow them. Each prerequisite link also records what the relations step calls the same pair (`typedAs`). That did not pick out wrong links: of the 20 sampled links it calls a passing mention, a contrast, an example, an analysis-only need or a reverse dependency, 2 were judged wrong, against 4 of the other 60.

`data/review/` holds every vote and reason, and the instructions the reviewers were given. `tools/review.py` draws the samples, writes the packets the reviewers read and counts their answers.

## Setup and run
You need git and [uv](https://docs.astral.sh/uv/), which fetches a suitable Python if none is installed. No key, account or server is needed.

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh    # or: brew install uv
git clone https://github.com/OwenC05/studymapper.git
cd studymapper
uv run --locked python -m studymapper demo
```

Without uv, with Python 3.9 or later:

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m studymapper demo
```

- Tests: `uv run --locked python -m unittest`
- Rebuild the store from `data/` (no key): `uv run --locked python -m studymapper build-example`
- Ask the model again (needs Python 3.10 or later and `ant auth login`, or a key in `.env`; see `.env.example`): `uv run --locked --group live python -m studymapper extract`. It reuses every recorded answer whose prompt has not changed.

## Where the data lives
- `store/example/`: the Relate store, in directory mode. `graph.json` holds the graph and `.relate/schema/schema.cypher` the rules Relate enforces on it; both are readable text.
- `data/sources/`: the course text, cut into modules and passages by `tools/fetch_sources.py` from the books' published pages (see [ATTRIBUTION.md](ATTRIBUTION.md)).
- `data/recordings/`: the 241 model answers the concept map was built from, each with a hash of the prompt it answers, the model that answered and the tokens used. `build-example` replays them and checks every quote again.
- `data/review/`: the checks. `links-1.json` and `links-2.json` hold the rule, the reviewers, each verdict with the three votes and reasons, and the result; `recall-1.json` holds each reviewer's lists and what the map reaches. `build-example` marks the checked links reviewed and the wrong ones rejected, the later check's verdict winning.

## AI use
StudyMapper's live path asks the Anthropic API, model `claude-opus-5-5`, for the concepts, the prerequisite links and the other relations (see `.env.example`). Its answers for the example are recorded in the repository, so nothing above needs a key. The checks of the map were done by three Claude models run with Claude Code (see [Checking the map](#checking-the-map)). The code was written with the help of Claude Code.

## Licence
MIT, see [LICENSE](LICENSE). The course text keeps its own licences, see [ATTRIBUTION.md](ATTRIBUTION.md).

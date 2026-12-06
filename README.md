# StudyMapper
Study alongside an agent who relates: StudyMapper maps a course into a Relate graph of concepts and the prerequisites between them, so a wrong answer can be traced back to the earlier idea that is missing.

> Status: in progress for the Relate by Neo4j hackathon (December 2026). Today the store holds the example course, cut into 73 passages, and its concept map: 117 concepts and 432 prerequisite links, each with the words in the text that show it. A hand check of the links, the diagnosis of a wrong answer and the study loop are being built.

## Use case
A student who gets a question on Dijkstra's algorithm wrong may not have a Dijkstra problem. The gap can sit a step or two back: what a priority queue does, or what a heap keeps true. Course material says what comes before what only through the order of its chapters. StudyMapper reads the material and maps which earlier concepts each concept relies on, keeping for every link the words in the text that show it. It then keeps the student's answers on the same graph, so a wrong answer becomes a walk back along those links to the earliest concept the student has not yet shown they know.

The relationships that matter: a passage introduces a concept; a concept requires earlier concepts, each link with the quote that shows it; a question tests concepts; a student's attempt answers a question at a point in time.

The example course is graphs and the data structures under them, from two openly licensed textbooks: *Open Data Structures* by Pat Morin and *Algorithms* by Jeff Erickson (see [ATTRIBUTION.md](ATTRIBUTION.md)).

## How it uses Relate
- Mode: directory. `store/example/` is a Relate directory store with the JSON snapshot codec, committed whole and opened read-only by the demo.
- Why this mode: the store is part of the repository, so a clone carries the whole graph, and opening it needs no server and no account. The JSON codec keeps the graph readable, so a changed fact shows up in a diff. The demo opens the store read-only, so running it changes no file; the tests and CI check that byte for byte.
- What the graph models: Course, Module and Passage; a Passage INTRODUCES a Concept; a Concept REQUIRES an earlier Concept. Each REQUIRES link carries the verbatim quote and the passage that shows it, how the link was made, and whether it is in use. Constraints in the store refuse a node without an id, a link without its quote or passage, and an attempt without a whole-number time.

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
- `data/recordings/`: the 125 model answers the concept map was built from, each with a hash of the prompt it answers, the model that answered and the tokens used. `build-example` replays them and checks every quote again.

## AI use
StudyMapper's live path asks the Anthropic API, model `claude-opus-5-5`, for the concepts and prerequisite links (see `.env.example`). Its answers for the example are recorded in the repository, so nothing above needs a key. The code was written with the help of Claude Code.

## Licence
MIT, see [LICENSE](LICENSE). The course text keeps its own licences, see [ATTRIBUTION.md](ATTRIBUTION.md).

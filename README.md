# StudyMapper
Maps what a student has shown they understand, then relates each wrong answer to the earlier idea they're missing.

**Try it in your browser: https://owenc05.github.io/studymapper/** (Relate runs in the tab, compiled to WebAssembly; nothing to install).

![The page's first screen: a scripted student's wrong answer on Dijkstra's running time, traced two links back through BinaryHeap to the heap property, which one Cypher query names the likely gap after weighing 31 concepts.](docs/trace-view.png)

[Relate](https://relatedb.ai/), Neo4j's embedded graph database, holds a course, its questions and a student's answers as one graph, and one Cypher query walks it backwards from a wrong answer to the likely gap, with the textbook's words on every link.

## Setup and run
You need git and [uv](https://docs.astral.sh/uv/), which fetches Python if none is installed; no key, account or server.

```sh
git clone https://github.com/OwenC05/studymapper.git
cd studymapper
uv run --locked python -m studymapper demo
```

`demo` prints that trace for Sam. Sam is an invented student: a script wrote every answer. A model drew the map and wrote the questions, and models, not a person, checked a sample of its links ([limits](#limitations)).

```sh
uv run --locked python -m studymapper serve
uv run --locked python -m studymapper find-gap
uv run --locked python -m unittest
```

`serve` opens the page at http://127.0.0.1:8765, read-only, until Ctrl+C. `find-gap` asks the page's "Find your own gap" questions in the terminal. The tests take two to four minutes. [Getting uv, running without it, and every other command](docs/commands.md).

## On the page
The first screen plays the trace of Sam's last wrong answer, from the real store. **Find your own gap** asks you a few questions on a topic you pick; a Cypher query chooses each one to halve what is left, the way `git bisect` does. Then come the map of 117 concepts and the trace's one query, run by Relate in the tab. **Look closer** opens six more, one click each: the full trace (cut a link and it runs again), the study loop as Sam ([a round](docs/study-loop.md), [screenshot](docs/study-loop.png)), how the map was made, how it was checked, a Cypher console and common questions.

## Use case
A student who gets a Dijkstra question wrong may not have a Dijkstra problem: the gap can sit a step or two back, in what a priority queue does or what a heap keeps true. A textbook says what comes before what only through the order of its chapters. StudyMapper maps which earlier concepts each concept relies on, and keeps with every link a quote from the passage it was drawn from. With the student's answers on the same graph, a wrong answer becomes a walk back along those links, up to four, to the concept the answers count most against.

The relationships that matter: a concept requires earlier concepts, a question tests one, each wrong option shows a misunderstanding about one, and an attempt chooses an option at a time. The course is graphs and their data structures, from *Open Data Structures* by Pat Morin and *Algorithms* by Jeff Erickson ([ATTRIBUTION.md](ATTRIBUTION.md)).

## How it uses Relate
- Mode: directory. `store/example/` is a Relate store with the JSON snapshot codec, committed whole.
- Why this mode: a clone carries the whole graph, with no server or account, and a changed fact shows up in a diff. The demo opens it read-only; the tests and CI check that no byte changes. Relate is embedded, so the same trace query runs in Python, in the browser tab, from Relate's command line and [over MCP](#ask-it-from-a-coding-agent-mcp).
- What the graph models: a course, its questions and a student's answers. The main patterns:

```text
(Course)-[:HAS_MODULE]->(Module)-[:HAS_PASSAGE]->(Passage)-[:INTRODUCES]->(Concept)
(Concept)-[:REQUIRES {quote, passageId, kind, origin, status}]->(Concept)
(Question)-[:TESTS]->(Concept)
(Question)-[:HAS_OPTION]->(Option)-[:SHOWS]->(Misconception)-[:ABOUT]->(Concept)
(Student)-[:HAD]->(Session)-[:INCLUDES]->(Attempt)-[:ANSWERS]->(Question)
(Attempt)-[:CHOSE]->(Option)
```

Seven further relation types between concepts are written by one query through Relate's dynamic types (`CREATE (a)-[:$(r.type) {...}]->(b)`). Constraints refuse a node of the map or the record without an id, a link, relation or key point without its quote or passage, and an attempt without a whole-number time. A full-text index covers the passages. [The model on one page](docs/graph-model.md): a diagram, the counts, the rules and eight queries to paste.

The trace is one read query, [`trace.cypher`](studymapper/queries/trace.cypher). Its walk is one pattern:

```cypher
MATCH path = ALL SHORTEST (start)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)
      WHERE NOT (a.id + '>' + b.id) IN $excluded){0,4}(candidate:Concept)
```

- `ALL SHORTEST`, then the first chain in id order, so the answer never depends on the order the store was written in. For Sam's last wrong answer it reaches 31 concepts and names the heap property, two links back.
- A second quantified path looks ahead to the concepts that need each one reached, a `COLLECT {}` subquery reads the student's answers once, and a `CASE` gives the verdict: a suspect has at least three more answers against it than for it. The query's header has the whole rule.
- In the browser: the page runs `@relate/relate-wasm` 1.5.0 in a Web Worker of the tab, with no server behind it, and CI checks in WebKit that its queries give the Python client's exact rows.
- Why a graph: the answer is a chain from the question just missed to an earlier concept, with a quote at each step, and one path pattern finds it. A count cannot give the chain. At finding the gap alone, the benchmark does not show that real students need the walk ([below](#how-well-it-finds-a-gap)).
- Version: 1.5.0, pinned in `pyproject.toml`, `uv.lock` and `requirements.txt`. Run by hand on 10 December with `relate-db` 1.6.0, the demo printed the same trace, the unit tests passed and the store was unchanged.

## Where the data lives
- `store/example/`: the Relate store, in directory mode. `graph.json` holds the graph and its rules; `.relate/schema/schema.cypher` is Relate's readable copy of the rules.
- `data/`: the course text, the 358 recorded model answers that `build-example` replays, the link checks, the benchmark's figures and Sam's settings.
- `studymapper/queries/`: the named queries, one Cypher file each (shorter statements are written where they run). `studymapper/web/static/`: the page.

## How well it finds a gap
`benchmark` makes 53 invented students, each with one gap planted two or three links before the question they last got wrong. The trace finds the planted gap for 40 of 53 students (75%, 62% to 85%). Its threshold and its ranking were chosen after the first run of this benchmark, which found 35.

| Method | Found | First or second | No gap, accused | Cut off, accused |
|---|---|---|---|---|
| The trace | 40 of 53 | 47 of 53 | 7 of 53 | 5 of 53 |
| Count of misunderstandings | 35 of 53 | not measured | 21 of 53 | 9 of 53 |
| Most wrong answers | 21 of 53 | not measured | 5 of 53 | 0 of 53 |
| Text search, then the record | 4 of 53 | not measured | 1 of 53 | 0 of 53 |

"No gap" counts students who have none but are named one; "cut off", students named one although their record stops before the first answer for or against their gap. The trace finds 5 more gaps than the count of misunderstandings and accuses fewer students who have none; the other two methods accuse fewer still, and find far fewer gaps.

Read that lead with care. It comes entirely from the trace's ranking, which looks at the answers on the concepts built on a suspect, and the script that makes the students makes the concepts after a gap go wrong more often, which is exactly what that ranking looks for ([how the rule was chosen](docs/benchmark.md#how-the-rule-was-chosen)). The walk gains most when a student has two gaps and only one is behind the question ([the cases added later](docs/benchmark.md#cases-added-after-the-first-result)).

On 100 students from a second model, written by a different AI coding tool from a brief that held only the course data and the task, the trace found fewer gaps than the count of misunderstandings (31 against 47; 44 against 52 on a held-back seed): it named nothing at least three times as often ([details](docs/benchmark.md#a-second-student-model-written-separately)).

A script made the students from the map the trace reads, so none of this is an estimate for real ones ([method, intervals, controls and every candidate](docs/benchmark.md)).

## Checking the map
Code keeps a concept, link or relation only when its quote is in the passage it names, word for word. Whether a link is right was put to three Claude models on random samples, the majority deciding. These are models' checks, not a person's, and a Claude model also proposed the links.

In the latest sample 74 of the 80 links were judged right (92%), though for 24 of those 74 at least one reviewer was not sure. Of the 373 links in the store, 103 have been checked; the 7 whose latest verdict is wrong stay in the store, marked rejected, so the trace back does not follow them. The other 270 links are unchecked, the two on Sam's chain among them, and no person or second model has checked the questions. [Samples, recall check and the rest](docs/checking-the-map.md).

## Limitations
- One course in the page, on graphs and data structures; a course you write by hand runs from the command line only.
- One invented student. No real student has used it.
- Nothing keeps your own answers but your browser: the published page keeps them there, where the browser allows it, `serve` writes none, and `find-gap` writes to a temporary copy that it removes.
- Links are checked by models only, and 270 of the 373 not at all.
- The walk's lead over a count of misunderstandings (40 against 35 on the benchmark's main case) comes from a ranking chosen after the first run, on invented students whose script feeds it. Without that ranking the two are level.
- With no gap planted, the trace still names one for 7 of 53 students.
- No comparison with a model given the textbook has been run.
- The diagnosis rests on the whole record, not on the answer it starts from: the trace from `sam-a224`, a right answer to the same question, also names the heap property.
- The same misunderstanding is not merged across questions: each of the 1,053 wrong options has its own.
- The rules stop at properties: Relate would accept a link from a Passage to a Student, or one with `status: 'maybe'`, and no rule covers the `Explanation` nodes the page writes.
- The trace takes about 90 ms for Sam on the laptop it was timed on, and the same with 160 students in one store. Nothing larger was timed ([more](docs/benchmark.md#how-long-the-trace-takes)).
- "Explain it back" is marked by you against the key points, and no query of the page counts it.
- The study loop's second question comes minutes after reading, so a concept can be ruled out on fresh memory. Two right answers can be luck, and there is no delayed re-check.
- Each concept has three questions and a round of the study loop asks two, so from the second round it asks questions the student has already worked through.
- "Find your own gap" trusts one answer for each concept: a right answer can be a lucky guess, and it rules out everything below that concept.

## More commands
- `uv run --locked python -m studymapper context` prints a cited pack about one wrong answer, for a tutor, human or model, and never sends it to a model ([docs/context-pack.md](docs/context-pack.md)).
- `check-course`, `build-course` and `trace` run a course you write by hand ([docs/your-own-course.md](docs/your-own-course.md)).
- `?engine=page` on the page's address runs Relate on the page's own thread, not in a Web Worker.

## Ask it from a coding agent (MCP)
Relate's command line serves the committed store over MCP, read-only, with none of this repository's code between. An MCP host starts it with this command:

```sh
work/relate-cli/relate serve --mcp stdio --database store/example --read-only
```

[docs/ask-the-store.md](docs/ask-the-store.md) has the checked install steps for `relate` 1.5.0, the line for Claude Code, and three questions with their answers, also as plain `relate query` commands. `python3 -I tools/check_mcp.py` asks them as a host would, tries writes and checks that the store is unchanged; CI runs it on Ubuntu and macOS.

## AI use
`extract` asks the Anthropic API (`claude-opus-5-5`) for the concepts, links and other relations; `.env.example` says where your key goes. The same model wrote the questions and key points through `studymapper/questions.py`, in one run on 7 December 2026; no command here runs that step. Its answers are recorded in the repository, so only `extract` needs a key. No model runs in the page or the demo, and Sam's answers come from a seeded script. Three Claude models run with Claude Code checked the links, and Claude Code helped write the code, the page and these documents. Parts of the last round were written with a second AI coding tool, OpenAI's Codex: the second student model, the independent test of the trace, the `context` command, and the hand-written course commands with their example course.

## Licence
MIT, see [LICENSE](LICENSE). The course text keeps its own licences, see [ATTRIBUTION.md](ATTRIBUTION.md). The page's fonts, Onest and JetBrains Mono, are under the SIL Open Font Licence; Cytoscape.js and the tasteskill design kit (by Leonxlnx) are under the MIT licence. Their licence texts are next to them in `studymapper/web/static/` (`fonts/`, `vendor/` and `assets/`).

# StudyMapper
Stuck on a topic? Your own assistant asks a few questions that the course's graph chooses, finds the earlier idea you are likely missing, teaches it from the textbook and checks you have it. The next chat starts from what was kept.

If you keep getting Dijkstra's running time wrong, you may not have a Dijkstra problem. The gap can sit a step or two back, in what a binary heap keeps true, and rereading Dijkstra does not reach it.

1. Tell your assistant what you keep getting wrong.
2. Answer a few questions. The graph names the earlier idea behind your mistakes, with the book's words for each step back.
3. Learn it from the book, explain it back, then answer your way back up to the topic you came with.
4. Next time, ask what to study today: the chat starts from your answers so far.

## Try it in Claude Desktop
1. From a clone ([Setup and run](#setup-and-run)), run `uv run --locked python -m studymapper desktop`. It prints the entry to add to Claude Desktop's settings file, and where that file is; Settings > Desktop app > Extensions > Edit config opens it.
2. Under Settings > Your Claude > Instructions, add this line (it applies to all your chats): "When I'm stuck on something I'm studying or keep getting it wrong, use StudyMapper first to find the earlier idea I'm missing, then teach me from the book."
3. Restart Claude Desktop. In a plain chat, not a project, say what you keep getting wrong.

No Claude Desktop or Claude account? From a clone ([Setup and run](#setup-and-run)), `uv run --locked python -m studymapper rehearse` plays the same chat as a script, both sides: real Relate queries choose every question and record every answer in a temporary copy of the store, with no model and no account. In Claude Code, one command adds StudyMapper ([docs/assistant.md](docs/assistant.md)).

StudyMapper calls no model and needs no key: the assistant is your own. Why the line, what each step runs and the limits: [docs/assistant.md](docs/assistant.md).

## Behind it
[Relate](https://relatedb.ai/), Neo4j's embedded graph database, holds a course, its questions and a student's answers as one graph. Cypher queries choose each question and walk back from a wrong answer through the ideas it rests on, ranking them by the student's other answers, with the textbook's words on every link.

**See it on a page: https://owenc05.github.io/studymapper/** (Relate runs in the tab, compiled to WebAssembly; nothing to install). Its first screen traces the last wrong answer of Sam, a scripted student, back to the heap property.

![The page's first screen: a scripted student's wrong answer on Dijkstra's running time, traced two links back through BinaryHeap to the heap property, which one Cypher query names the likely gap after weighing 31 concepts.](docs/trace-view.png)

## Setup and run
You need git and [uv](https://docs.astral.sh/uv/), which fetches Python if none is installed; no key, account or server.

```sh
git clone https://github.com/OwenC05/studymapper.git
cd studymapper
uv run --locked python -m studymapper demo
```

`demo` prints that trace for Sam, an invented student whose answers come from a seeded script. A model drew the map and wrote the questions. [How the links were checked](#checking-the-map).

```sh
uv run --locked python -m studymapper serve
uv run --locked python -m studymapper find-gap
uv run --locked python -m unittest
```

`serve` opens the page at http://127.0.0.1:8765, read-only, until Ctrl+C. No answer can be written there, so "Find your own gap" asks nothing under `serve`: `find-gap` asks its questions in the terminal, and the published page asks them in the browser. The tests take two to four minutes. [Getting uv, running without it, and every other command](docs/commands.md).

## On the page
The first screen plays the trace of Sam's last wrong answer, from the real store. **Find your own gap** asks you a few questions on a topic you pick; a Cypher query chooses each one to halve what is left, the way `git bisect` does. It names your likely gap and gives you the passage that introduces it. "Check this idea" then asks a fresh question on it: a right answer rules it out, and the search goes on. Then come the map of 117 concepts and the trace's one query, run by Relate in the tab. **Look closer** opens six more, one click each: the full trace (cut a link and it runs again), the study loop as Sam ([a round](docs/study-loop.md), [screenshot](docs/study-loop.png)), how the map was made, how it was checked, a Cypher console and common questions.

## Use case
A student who gets a Dijkstra question wrong may not have a Dijkstra problem: the gap can sit a step or two back, in what a priority queue does or what a heap keeps true. A textbook says what comes before what in the order of its chapters and in passing remarks, never as a map. StudyMapper maps which earlier concepts each concept relies on, and keeps with every link a quote from the passage it was drawn from. With the student's answers on the same graph, a wrong answer becomes a walk back along those links, up to four, to the concept the answers count most against. In a chat, the walk back happens with the student's own assistant, over StudyMapper's MCP server ([docs/assistant.md](docs/assistant.md)).

The relationships that matter: a concept requires earlier concepts, a question tests one, each wrong option shows a misunderstanding about one, and an attempt chooses an option at a time. The course is graphs and their data structures, from *Open Data Structures* by Pat Morin and *Algorithms* by Jeff Erickson ([ATTRIBUTION.md](ATTRIBUTION.md)).

## How it uses Relate
- Mode: directory. `store/example/` is a Relate store with the JSON snapshot codec, committed whole.
- Why this mode: a clone carries the whole graph, with no server or account, and a changed fact shows up in a diff. The demo opens it read-only; the tests and CI check that no byte changes. A student's answers go into their own copy of it, never into `store/example`. Relate is embedded, so the same trace query runs in Python, in the browser tab, from Relate's command line and [over MCP](#ask-it-from-a-coding-agent-mcp).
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
- One path pattern returns the chain from the question just missed to an earlier concept, with a quote at each step. A count cannot give the chain.
- Version: 1.5.0, pinned in `pyproject.toml`, `uv.lock` and `requirements.txt`. Run by hand on 10 December with `relate-db` 1.6.0, the demo printed the same trace, the unit tests passed and the store was unchanged.

## Where the data lives
- `store/example/`: the Relate store, in directory mode. `graph.json` holds the graph and its rules; `.relate/schema/schema.cypher` is Relate's readable copy of the rules.
- `data/`: the course text, the 358 recorded model answers that `build-example` replays, the link checks, the benchmark's figures and Sam's settings.
- `work/my-store`: your own copy of the store, made by `mcp` at its first start; git ignores `work/`.
- `studymapper/queries/`: the named queries, one Cypher file each (shorter statements are written where they run). `studymapper/web/static/`: the page.

## How well it finds a gap
`benchmark` checks whether the first concept a method names is a planted gap. Both scripts made their students from the map the trace reads. The count uses the misunderstandings behind each wrong answer.

| Simulation | The trace | Count of misunderstandings |
|---|---|---|
| First student model | 40 of 53 | 35 of 53 |
| Independent student model | 31 of 100 | 47 of 100 |

The trace's threshold and ranking were chosen after the first run. The first script makes students miss more questions on concepts that depend on their gap, the pattern the ranking uses. A different AI coding tool wrote the second simulation, where the count found more gaps than the trace. No real student has tried StudyMapper, so neither result estimates how often it finds a learner's gap. [Method, intervals and full results](docs/benchmark.md).

## Checking the map
Code keeps a concept, link or relation only when its quote is in the passage it names, word for word. Whether a link is right was put to three Claude models on random samples, the majority deciding. These are models' checks, not a person's, and a Claude model also proposed the links.

In the latest sample 74 of the 80 links were judged right (92%), though for 24 of those 74 at least one reviewer was not sure. Of the 373 links in the store, 103 have been checked; the 7 whose latest verdict is wrong stay in the store, marked rejected, so the trace back does not follow them. The other 270 links are unchecked, including both on Sam's chain. No person has reviewed the questions; on 10 December 2026 models read all 351 against the book's text, and eleven were reworded. [Samples, recall check and the rest](docs/checking-the-map.md).

## Limitations
- One course in the page, on graphs and data structures; a course you write by hand runs from the command line only.
- Your answers are kept where you put them: the published page keeps them in your browser, where the browser allows it; `mcp` writes them to your own store (`work/my-store` in a clone, or the folder you chose for the bundle); `serve` writes none; `find-gap` writes to a temporary copy that it removes.
- Test chats in Claude Desktop, with the student role-played; no real student's session yet.
- A link records what these two textbooks rely on. “Tree terminology needs Binary tree” comes from a passage in *Open Data Structures* that defines depth using a binary tree. Nodes have depth in any rooted tree.
- With no gap planted, the trace still names one for 7 of 53 students.
- No comparison with a model given the textbook has been run.
- The diagnosis rests on the whole record, not on the answer it starts from: the trace from `sam-a224`, a right answer to the same question, also names the heap property.
- The same misunderstanding is not merged across questions: each of the 1,053 wrong options has its own.
- The rules stop at properties: Relate would accept a link from a Passage to a Student, or one with `status: 'maybe'`, and no rule covers the `Explanation` nodes the page writes.
- The trace takes about 90 ms for Sam on the laptop it was timed on, and the same with 160 students in one store. Nothing larger was timed ([more](docs/benchmark.md#how-long-the-trace-takes)).
- "Explain it back" is marked by you against the key points, and no query of the page counts it. In a chat, the student's assistant marks it.
- The study loop's second question comes minutes after reading, so a concept can be ruled out on fresh memory. Two right answers can be luck, and there is no delayed re-check.
- Each concept has three questions and a round of the study loop asks two, so from the second round it asks questions the student has already worked through.
- "Find your own gap" trusts one answer for each concept: a right answer can be a lucky guess, and it rules out everything below that concept.

## More commands
- `uv run --locked python -m studymapper context` prints a cited pack about one wrong answer, for a tutor, human or model, and never sends it to a model ([docs/context-pack.md](docs/context-pack.md)).
- `check-course`, `build-course` and `trace` run a course you write by hand ([docs/your-own-course.md](docs/your-own-course.md)).
- `uv run --locked python -m studymapper mcp` serves the graph to your own assistant over MCP and keeps your answers in `work/my-store` ([docs/assistant.md](docs/assistant.md)).
- `uv run --locked python -m studymapper rehearse` plays a scripted chat through that server, with no model; [`tests/rehearsal.txt`](tests/rehearsal.txt) is its output.
- `uv run --locked python -m studymapper desktop` shows how to connect this clone to Claude Desktop.
- `uv run --locked python -m studymapper bundle` builds `dist/StudyMapper.mcpb`, a one-file Claude Desktop extension; its install never finished in our Windows tests ([docs/assistant.md](docs/assistant.md)).
- `?engine=page` on the page's address runs Relate on the page's own thread, not in a Web Worker.

## Ask it from a coding agent (MCP)
StudyMapper's own MCP server, which records your answers, is in [docs/assistant.md](docs/assistant.md); this section is Relate's command line, serving the committed store read-only.

Relate's command line serves the committed store over MCP, read-only, with none of this repository's code between. An MCP host starts it with this command:

```sh
work/relate-cli/relate serve --mcp stdio --database store/example --read-only
```

[docs/ask-the-store.md](docs/ask-the-store.md) has the checked install steps for `relate` 1.5.0, the line for Claude Code, and three questions with their answers, also as plain `relate query` commands. `python3 -I tools/check_mcp.py` asks them as a host would, tries writes and checks that the store is unchanged; CI runs it on Ubuntu and macOS.

## AI use
In a chat, the student's own assistant (Claude, in Claude Desktop or Claude Code) does the talking: it puts each question to the student, teaches from the passages the tools return, and marks which key points an explanation covered. StudyMapper's server calls no model and needs no key. Cypher queries in Relate choose each question, name the gap and record the answers; of the store, the assistant's model sees only what the tools return.

`extract` asks the Anthropic API (`claude-opus-5-5`) for the concepts, links and other relations; `.env.example` says where your key goes. The same model wrote the questions and key points through `studymapper/questions.py` in one run on 7 December 2026. Its answers are recorded in the repository, with eleven questions' wording corrected on 10 December 2026: two after a model reviewing the page found that the marked answer did not fit the question, and nine after models read all 351 against the book ([what was read and what changed](docs/checking-the-map.md)). Each recording keeps the original wording. No command here runs the question-writing step. Only `extract` needs a key. No model runs in the page or the demo. The link reviewers ran in Claude Code, which also helped write the code, the page and these documents. Parts of the last round were written with a second AI coding tool, OpenAI's Codex: the second student model, the independent test of the trace, the `context` command, and the hand-written course commands with their example course.

## Prior work
The project was started on 5 December 2026, inside the contest period, and reuses no earlier code. It builds on open-source work: Relate 1.5.0 (`relate-db`, and `@relate/relate-wasm` in the page), Cytoscape.js, the tasteskill design kit and two fonts ([Licence](#licence)), and the text of two open textbooks ([ATTRIBUTION.md](ATTRIBUTION.md)). Optional steps also use the `anthropic` and `pdfminer.six` packages, and the page's tests use Playwright.

## Licence
MIT, see [LICENSE](LICENSE). The course text keeps its own licences, see [ATTRIBUTION.md](ATTRIBUTION.md). The page's fonts, Onest and JetBrains Mono, are under the SIL Open Font Licence; Cytoscape.js and the tasteskill design kit (by Leonxlnx) are under the MIT licence. Their licence texts are next to them in `studymapper/web/static/` (`fonts/`, `vendor/` and `assets/`).

# StudyMapper
Maps what a student has shown they understand, then relates each wrong answer to the earlier idea they're missing.

**Try it in your browser: https://owenc05.github.io/studymapper/** (Relate runs in the tab, compiled to WebAssembly; nothing to install).

![The trace on the page: a student's wrong answer to a question on Dijkstra's running time, the diagnosis (the heap property, two links back), and a tree of the concepts reached with the chain through BinaryHeap lit.](docs/trace-view.png)

## See it
Sam is an invented student. From the top of the page:

- Sam's last wrong answer **traced back** to the heap property, with the quotes, the evidence and the query. Cut a link and it runs again.
- **Answer as Sam, then trace again.** The study loop ([screenshot](docs/study-loop.png)). Answer a question on the concept the trace suspects, read the passage that introduces it, explain it back, answer a second question, and run the trace again; it then goes on to what the trace suspects now. Once a concept is ruled out, you can answer the question Sam missed again. A wrong first answer is not given the right one until you have answered again, or ask. Each answer is written into the tab's copy of the store with the same graph pattern as `write_student.cypher` and `write_attempts.cypher`, and your explanation as an `Explanation` node that no query of the page counts. The study section and the map count the new answers; the trace at the top stays on Sam's 257 scripted answers. A reload starts again. Under `serve` the store is read-only, and the page says that nothing is written.
- The **map** of 117 concepts, how it was made and checked, and a **Cypher console** on the same store.

## Setup and run
You need git and [uv](https://docs.astral.sh/uv/), which fetches Python if none is installed; no key, account or server. To get uv, run `brew install uv`, or `curl -LsSf https://astral.sh/uv/install.sh | sh` and then open a new terminal (or run `source $HOME/.local/bin/env`).

```sh
git clone https://github.com/OwenC05/studymapper.git
cd studymapper
uv run --locked python -m studymapper demo
uv run --locked python -m unittest
uv run --locked python -m studymapper benchmark
uv run --locked python -m studymapper serve
```

`demo` prints the trace. The tests take about two minutes, and `benchmark`, which checks that it gets exactly the committed figures, about a minute and a half. `serve` opens the page at http://127.0.0.1:8765, read-only, until Ctrl+C (`--no-open` leaves the browser closed).

Without uv (Python 3.9 or later):

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m studymapper demo
python -m studymapper serve
```

Also: rebuild the store from `data/` with `uv run --locked python -m studymapper build-example`, or ask the model again for the map (Python 3.10 or later, and `ant auth login` or a key in `.env`; see `.env.example`) with `uv run --locked --group live python -m studymapper extract`. The static page that GitHub Pages publishes, and CI checks in WebKit (Safari's engine), is built like this (needs npm):

```sh
npm install --prefix work/browser-deps @relate/relate-wasm@1.5.0
uv run --locked python -m studymapper build-site --wasm work/browser-deps/node_modules/@relate/relate-wasm
python3 -m http.server -d work/site
```

## Ask the store yourself
Install Relate's command line with [the checked steps below](#ask-it-from-a-coding-agent-mcp), then run these from the root of the clone. (`export DO_NOT_TRACK=1` turns off its usage event.)

**Where does Sam's last wrong answer trace back to?** The trace is one read query, [`trace.cypher`](studymapper/queries/trace.cypher). Its walk is one pattern:

```cypher
MATCH path = ALL SHORTEST (start)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)
      WHERE NOT a.id + '>' + b.id IN $excluded){0,4}(candidate:Concept)
```

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl \
  --param student=sam --param attempt=sam-a257 --param asOf=1796417421000 \
  --param 'excluded=[]' --param need=3 --param clear=2 \
  < studymapper/queries/trace.cypher | head -n 1
```

It returns the 31 concepts it reaches, suspects first. The first row is the diagnosis:

```json
{"id":"heap-property","name":"Heap property","hops":2,"chain":["dijkstra-running-time","binary-heap","heap-property"],"links":[{"from":"dijkstra-running-time","kind":"uses","origin":"extracted","passageId":"erickson-8.6-2","quote":"if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time.","to":"binary-heap"},{"from":"binary-heap","kind":"uses","origin":"extracted","passageId":"ods-10.1","quote":"At this point, all that remains is to ensure that we maintain the heap property.","to":"heap-property"}],"passes":1,"fails":2,"hits":7,"since":0,"score":8,"downstream":3,"verdict":"suspect"}
```

Sam has 9 answers against the heap property and 1 for it, so its score is 8, and no right answer since the last one against it (`since`). A score of `need` or more makes a suspect, unless `clear` right answers have come since. `downstream` is the wrong answers, less the right ones, on the concepts that need it; suspects are ranked by the score plus half of that.

**What links the question's concept to that one, in the book's words?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH p = ALL SHORTEST (:Concept {id: 'dijkstra-running-time'})
  -[:REQUIRES {status: 'active'}]->{1,4}(:Concept {id: 'heap-property'})
RETURN [n IN nodes(p) | n.name] AS chain, [r IN relationships(p) | r.quote] AS words
CYPHER
```

```json
{"chain":["Dijkstra running time with a binary heap","BinaryHeap","Heap property"],"words":["if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time.","At this point, all that remains is to ensure that we maintain the heap property."]}
```

**And if no link is walked?** Count the misunderstandings behind Sam's wrong answers:

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH (:Student {id: 'sam'})-[:HAD]->()-[:INCLUDES]->(:Attempt {correct: false})
      -[:CHOSE]->()-[:SHOWS]->()-[:ABOUT]->(c:Concept)
RETURN c.name AS concept, count(*) AS wrongAnswers
ORDER BY wrongAnswers DESC, concept LIMIT 3
CYPHER
```

```json
{"concept":"Heap property","wrongAnswers":9}
{"concept":"BinaryHeap","wrongAnswers":3}
{"concept":"MeldableHeap operations via merge","wrongAnswers":2}
```

The count names the same concept, but not how it bears on the question just missed.

## Use case
A student who gets a Dijkstra question wrong may not have a Dijkstra problem: the gap can sit a step or two back, in what a priority queue does or what a heap keeps true. A textbook says what comes before what only through the order of its chapters. StudyMapper maps which earlier concepts each concept relies on, keeping with every link a quote from the passage the link was drawn from, checked to be there word for word. With the student's answers on the same graph, a wrong answer becomes a walk back along those links, up to four, to the concept that the student's answers count most against, on it and on the concepts built on it.

The relationships that matter: a concept requires concepts, a question tests one, each wrong option shows a misunderstanding about one, and an attempt chooses an option at a time. Concepts also relate in other ways (part of, kind of, example of, contrast); the page lists these, and neither the trace nor the study loop uses them. The course is graphs and their data structures, from *Open Data Structures* by Pat Morin and *Algorithms* by Jeff Erickson ([ATTRIBUTION.md](ATTRIBUTION.md)).

## How it uses Relate
- Mode: directory. `store/example/` is a Relate store with the JSON snapshot codec, committed whole.
- Why this mode: a clone carries the whole graph, with no server or account, and a changed fact shows up in a diff. The demo opens it read-only; the tests and CI check that no byte changes.
- What the graph models: Course, Module and Passage. A Passage INTRODUCES a Concept and MENTIONS others. A Concept REQUIRES an earlier one (with quote, passage, origin and status), HAS_POINT its key points, and has seven further relation types, written by one query through Relate's dynamic types (`CREATE (a)-[:$(r.type) {...}]->(b)`). A Question TESTS a Concept and HAS_OPTION four Options; a wrong Option SHOWS a Misconception that is ABOUT a Concept. A Student HAD Sessions that INCLUDE Attempts; an Attempt ANSWERS a Question and CHOSE an Option. Constraints refuse a node without an id, a link, relation or key point without its quote or passage, and an attempt without a whole-number time. A full-text index covers the passages.
- The trace: one read query. An `ALL SHORTEST` quantified path walks back, a second quantified path looks one or two links on to the concepts that need each concept reached, and a `COLLECT {}` subquery reads the student's answers once. A `CASE` gives each concept a verdict: untested with no answers, cleared after two right answers since the last one against it, suspect with at least three more against it than for it, unclear otherwise. Suspects are ranked by that margin plus half of the wrong answers, less the right ones, on the concepts that need them.
- In the browser: `@relate/relate-wasm` 1.5.0, no server. `build-site` exports the store as 69 write statements, with the store's own counts; the page replays them into a store in memory, in about a second, and counts what it got. If the counts differ it rebuilds once, and if they still differ it shows an error instead of answers. Every query then runs in the tab, the study loop's writes included, and CI checks in WebKit that the page's queries give the Python client's exact rows.
- Version: 1.5.0 throughout. Run by hand on 9 December with `relate-db` 1.6.0 (released the day before), the demo printed the same trace, the unit tests passed and the store was unchanged.

## Why a graph, and why embedded
The answer is a chain from the question just missed to an earlier concept, with a quote at each step, and one path pattern finds it on the graph that holds the student's answers. At finding the gap alone, the benchmark does not show that real students need the walk. On invented ones the trace finds 40 of 53 planted gaps and counting the misunderstandings behind wrong answers finds 35, but that lead comes from a ranking chosen after the first run, on students whose script feeds it ([below](#how-well-it-finds-a-gap)). What a count cannot give is the chain. A text search with the missed question's words, even reading the record afterwards, finds 4 of 53. No comparison with a model given the textbook has been run.

Embedded, because Relate runs inside the program or the browser tab: no server and no account, the course and the record are a folder you can diff, and the same trace query runs in Python, in the page, from Relate's command line and over MCP.

## How well it finds a gap
`benchmark` makes 53 invented students, each with one gap planted two or three links before the question they last got wrong. The trace finds the planted gap for 40 of 53 students (75%, 62% to 85%). Its threshold and its ranking were chosen after the first run of this benchmark, which found 35.

| Method | Found | First or second | No gap, accused | Cut off, accused |
|---|---|---|---|---|
| The trace | 40 of 53 | 47 of 53 | 7 of 53 | 5 of 53 |
| Count of misunderstandings | 35 of 53 | not measured | 21 of 53 | 9 of 53 |
| Most wrong answers | 21 of 53 | not measured | 5 of 53 | 0 of 53 |
| Text search, then the record | 4 of 53 | not measured | 1 of 53 | 0 of 53 |

"No gap" counts students who have none but have one named anyway; "cut off", students named one although their record stops before the first answer that counts for or against their gap. The trace finds 5 more gaps than the count of misunderstandings and accuses fewer students who have none. Most wrong answers and the text search accuse fewer still, and find far fewer gaps.

Read that lead with care:

- It comes entirely from the trace's ranking, which looks at the answers on the concepts built on a suspect. On 318 students from six seeds held back while the rule was chosen, the trace found 205 gaps and the count 189 (only the trace found 35, only the count 19). Ranked without that look, the trace found 190.
- The script that makes the students makes the concepts after a gap go wrong more often, which is exactly what that ranking looks for.
- On 12 other seeds the trace found between 2 fewer and 8 more gaps than the count.
- The margin of 3 and the ranking's weight of a half were chosen after the first benchmark run, from the candidates listed in [docs/benchmark.md](docs/benchmark.md#how-the-rule-was-chosen).

A script made the students from the map the trace reads, so none of this is an estimate for real ones ([method, intervals, controls and every candidate](docs/benchmark.md)).

On that first run the walk found no more than the count (35 each), so I added three cases to test what the links are for, with students still made from the same map the trace reads. The walk gains most when a student has two gaps and only one is behind the question: it names that one for 36 students, against 21 for the count and at most 27 for any method that reads no link. With no labels on the wrong options it finds 24 against 21, and with wrong options drawn at random 29 against 23. These cases played no part in choosing the rule, but the script feeds its ranking in them too.

| Case (gaps found, of 53) | Trace | Count of misunderstandings | Most wrong answers | Text search, then the record | Trace's counts, course order instead of links |
|---|---|---|---|---|---|
| One gap (the case above) | 40 | 35 | 21 | 4 | 32 |
| Two gaps: name the one behind the question | 36 | 21 | 11 | 5 | 27 |
| One gap, no labels on the wrong options | 24 | cannot run | 21 | 4 | 21 |
| One gap, wrong options drawn at random | 29 | 15 | 20 | 2 | 23 |

## Checking the map
Code keeps a concept, link or relation only when its quote is in the passage it names, word for word. Whether a link is right was put to three Claude models (Opus 5.5, Sonnet 5.5 and Fable 5.2) on random samples, the majority deciding. These are models' checks, not a person's, and a Claude model also proposed the links.

In the latest sample 74 of the 80 links were judged right (92%), though for 24 of those 74 at least one reviewer was not sure. Of the 373 links in the store, 103 have been checked; the 7 whose latest verdict is wrong stay in the store, marked rejected, so the trace back does not follow them. The other 270 links are unchecked, the two on Sam's chain among them, and no person or second model has checked the questions. [Samples, recall check and the rest](docs/checking-the-map.md).

## Limitations
- One course, on graphs and data structures. No command adds your own.
- One invented student. No real student has used it.
- No command records your own answers: the published page keeps them in the tab until a reload, and `serve` writes none.
- Links are checked by models only, and 270 of the 373 not at all.
- The walk's lead over a count of misunderstandings (40 against 35 on the benchmark's main case) comes from a ranking chosen after the first run, on invented students whose script feeds it. Without that ranking the two are level.
- With no gap planted, the trace still names one for 7 of 53 students.
- The diagnosis rests on the whole record, not on the answer it starts from: the trace from `sam-a224`, a right answer to the same question, also names the heap property.
- The same misunderstanding is not merged across questions: each of the 1,053 wrong options has its own.
- The trace takes about 90 ms for Sam on the laptop it was timed on, where its first version took about 25. It no longer slows as a store fills: with 107 or 160 students in one store it took the same, where the first version took about 290 and 440 ms. Nothing larger was timed.
- "Explain it back" is marked by you against the key points, and no query of the page counts it.
- The study loop's second question comes minutes after reading, so a concept can be ruled out on fresh memory. Two right answers can be luck, and there is no delayed re-check.
- Each concept has three questions and a round of the study loop asks two, so from the second round it asks questions the student has already worked through.

## Ask it from a coding agent (MCP)
Relate's command line serves the store over MCP (the Model Context Protocol), with none of this repository's code between. With `--read-only` it offers `read_cypher` and `get_schema`, and refuses writes.

Install `relate` 1.5.0, the version that wrote the store, from the root of the clone (macOS, Linux or Git Bash). The steps check the release's signature against Relate's signing key (`SHA256:BfnIA0YD0h+ldihdq8V1k/xFY91lm8mRCuVS21+3kzA`), its version and the binary's SHA-256, and keep everything in `work/relate-cli/`.

```sh
(
  set -e
  BIN=relate
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64)  ASSET=relate-linux-amd64 ;;
    Linux-aarch64) ASSET=relate-linux-arm64 ;;
    Darwin-arm64)  ASSET=relate-darwin-arm64 ;;
    Darwin-x86_64) ASSET=relate-darwin-amd64 ;;
    MINGW*|MSYS*)  ASSET=relate-windows-amd64.exe; BIN=relate.exe ;;
    *) echo "no relate build for this system"; exit 1 ;;
  esac
  BASE=https://github.com/relatedb/relate/releases/download/v1.5.0
  mkdir -p work/relate-cli/download && cd work/relate-cli/download
  curl -sSfLO "$BASE/$ASSET" -O "$BASE/SHA256SUMS" -O "$BASE/SHA256SUMS.sig"
  echo 'relate-release ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHgv/GHY5mtv/HopH/J/T7KrTT7eOVFEG2ueT4iRKwbK relate-release' > allowed_signers
  ssh-keygen -Y verify -f allowed_signers -I relate-release -n relate-release -s SHA256SUMS.sig < SHA256SUMS
  [ "$(head -n 1 SHA256SUMS)" = "# relate-release-version: v1.5.0" ] || { echo "SHA256SUMS is not for v1.5.0"; exit 1; }
  SUM=sha256sum; command -v sha256sum > /dev/null || SUM="shasum -a 256"
  grep "  $ASSET\$" SHA256SUMS | eval "$SUM -c -"
  chmod +x "$ASSET" && mv "$ASSET" "../$BIN"
)
work/relate-cli/relate --version
```

The last line prints `Relate v1.5.0`. If a check fails, the block stops before the binary can run.

An MCP host starts the server itself, with this command:

```sh
work/relate-cli/relate serve --mcp stdio --database store/example --read-only
```

For Claude Code, from the root of the clone:

```sh
claude mcp add relate -- "$PWD/work/relate-cli/relate" serve --mcp stdio --database "$PWD/store/example" --read-only
```

[Other clients](https://relatedb.ai/docs/guides/agents/connect-over-mcp/) take the same command, with absolute paths (on Windows, `C:/...` and `relate.exe`).

`python3 -I tools/check_mcp.py` starts the server as a host would, asks the three questions below, compares the answers with `store/example/graph.json`, tries writes and checks that the store is unchanged.

1. *How big is the map?* 117 concepts, 366 prerequisite links in use and 7 rejected, 351 questions and Sam's 257 answers.
2. *What does Dijkstra's running time with a binary heap rest on, two links back, in the book's words?* Twelve two-link paths, through BinaryHeap, Dijkstra's correctness with non-negative edges, and Dijkstra's algorithm.
3. *Where does Sam's last wrong answer trace back to?* Run `studymapper/queries/trace.cypher` with `student` `sam`, `attempt` `sam-a257`, `asOf` `1796417421000` (the time of that answer), `excluded` `[]`, `need` `3` and `clear` `2`. The first row is the heap property.

Checked by hand on Windows 11 (Git Bash) and Ubuntu 26.04 (WSL 2), not on a Mac; CI runs the install steps and this check on Ubuntu and macOS.

## Where the data lives
- `store/example/`: the Relate store, in directory mode. `graph.json` holds the graph and `.relate/schema/schema.cypher` its rules.
- `data/sources/`: the course text, cut into passages.
- `data/recordings/`: the 358 model answers the store was built from, 241 for the map and 117 for the questions. `build-example` replays them.
- `data/review/`, `data/benchmark/results.json`, `data/student/sam.json`: the link checks, the benchmark's figures and Sam's settings.
- `studymapper/queries/`: the named queries, one Cypher file each, the trace and the `write_` ones that build the store among them. The demo's course listing (`cli.py`), some console examples (`console.js`) and the study loop's writes (`study.js`) are written where they run.
- `studymapper/web/static/`: the page, in HTML, CSS and JavaScript with no build step.

## AI use
`extract` asks the Anthropic API (`claude-opus-5-5`) for the concepts, links and other relations; `.env.example` says where your key goes. The same model wrote the questions and key points through `studymapper/questions.py`, in one run on 7 December 2026; no command here runs that step. Its answers are recorded in the repository, so only `extract` needs a key. No model runs in the page or the demo, and Sam's answers come from a seeded script. Three Claude models run with Claude Code checked the links, and Claude Code helped write the code, page included.

## Licence
MIT, see [LICENSE](LICENSE). The course text keeps its own licences, see [ATTRIBUTION.md](ATTRIBUTION.md). The page's fonts, Onest and JetBrains Mono, are under the SIL Open Font Licence; Cytoscape.js and the tasteskill design kit (by Leonxlnx) are under the MIT licence. Their licence texts are next to them in `studymapper/web/static/` (`fonts/`, `vendor/` and `assets/`).

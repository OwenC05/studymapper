# StudyMapper
Study alongside an agent who relates: StudyMapper maps a course into a Relate graph of concepts and the prerequisites between them, so a wrong answer can be traced back to the earlier idea that is missing.

**Try it in your browser: https://owenc05.github.io/studymapper/** (Relate runs in the tab, compiled to WebAssembly; nothing to install).

> Status: built for the Relate by Neo4j hackathon (December 2026). The store holds the example course, cut into 73 passages; its concept map, with checks of the links (see [Checking the map](#checking-the-map)); 351 questions; and the 257 answers of an invented student. The trace back from a wrong answer works, in the page and in the demo, and on the page you can go on answering as that student and trace again.

## See it
![The trace on the page. On the left, Sam's last wrong answer, to a question on Dijkstra's running time with a binary heap, with the option Sam chose and the misunderstanding of BinaryHeap it shows; below it the diagnosis, the heap property, two links back, with one right answer for it and nine wrong ones against it. On the right, the concepts the trace reached, drawn as a tree from the question's concept, the chain through BinaryHeap to the heap property lit, and a slider that counts Sam's answers up to an earlier session.](docs/trace-view.png)

The page is at https://owenc05.github.io/studymapper/. There, Relate runs in your browser, compiled to WebAssembly, on a copy of the committed store, so there is nothing to install. `uv run --locked python -m studymapper serve` opens the same page on your computer, run by the Python client on the store itself, read-only (setup below). It is one page, read from the top:

- **Sam's wrong answer, traced back.** Sam's last wrong answer, to a question on Dijkstra's running time with a binary heap, traced back along the prerequisite links to the concept Sam's own answers point to: the heap property, two links back. Below it are the book's words for each link on the way, every answer of Sam's that counts, and the query, ready to run again. Cut a link, or count only the answers up to an earlier session, and the trace runs again.
- **Answer as Sam, then trace again.** The study loop. Answer a question on the concept the trace suspects, read the passage that introduces it, explain it back, answer a second question, and run the trace again. Each answer is written into the tab's copy of the store with the statements the store was built with (`write_student.cypher` and `write_attempts.cypher`, for one answer at a time), and every query on the page counts it from then on. The copy lives in the tab, so a reload starts again from Sam's 257 answers. Under `serve` the store is read-only, and the page says that your answers are not written.
- **117 concepts in nine modules.** The map, a column for each module. Pick a concept to light up everything it rests on, or colour the map by Sam's answers.
- **From textbook to store.** Each step from textbook to store, with figures counted from the store as the page loads, and one passage with every quote the map takes from it marked.
- **How the links and the trace were checked.** The model reviews of the links and the benchmark of the trace, read from `data/review/` and `data/benchmark/results.json` (see [Checking the map](#checking-the-map) and [How well the trace finds a gap](#how-well-the-trace-finds-a-gap)).
- **Ask the store in Cypher.** A console on the same store, with twelve examples, from the trace and everything that rests on the heap property to a full-text search of the passages and a write that the store's rules refuse.

![The study loop on the page. Down the left, five steps: check the suspicion, read the passage, explain it back, answer again, trace again. On the right, the first step: a question on the heap property, what a binary heap's array looks like after add(1), with four options, and below it what has been written to the tab's store so far: nothing yet.](docs/study-loop.png)

No model runs in any of it. Every panel is a query on the store, kept in `studymapper/queries/`.

`python -m studymapper demo` prints the same trace in the terminal.

## Use case
A student who gets a question on Dijkstra's algorithm wrong may not have a Dijkstra problem. The gap can sit a step or two back: what a priority queue does, or what a heap keeps true. Course material says what comes before what only through the order of its chapters. StudyMapper reads the material and maps which earlier concepts each concept relies on, keeping for every link the words in the text that show it. It then keeps the student's answers on the same graph, so a wrong answer becomes a walk back along those links to the earliest concept the student has not yet shown they know.

The relationships that matter: a passage introduces a concept; a concept requires earlier concepts, each link with the quote that shows it; a question tests a concept, and each of its wrong options shows a misunderstanding about a concept; a student's attempt answers a question at a point in time. Concepts also relate in other ways: one is part of, a kind of or an example of another, or is set against it. The study loop can use those for worked examples and side-by-side questions, but the trace back follows only what a concept requires.

The example course is graphs and the data structures under them, from two openly licensed textbooks: *Open Data Structures* by Pat Morin and *Algorithms* by Jeff Erickson (see [ATTRIBUTION.md](ATTRIBUTION.md)).

## How it uses Relate
- Mode: directory. `store/example/` is a Relate directory store with the JSON snapshot codec, committed whole and opened read-only by the demo and the page.
- Why this mode: the store is part of the repository, so a clone carries the whole graph, and opening it needs no server and no account. The JSON codec keeps the graph readable, so a changed fact shows up in a diff. The demo opens the store read-only, so running it changes no file; the tests and CI check that byte for byte.
- Version: Relate 1.5.0 throughout. `relate-db` 1.5.0 (in `uv.lock`) wrote the store, the page runs `@relate/relate-wasm` 1.5.0, and the MCP steps below pin the 1.5.0 command line. Relate 1.6.0 came out on 8 December 2026, during the hackathon. Run by hand with `relate-db` 1.6.0 in place of 1.5.0 (9 December), the demo prints the same trace, the unit tests pass and the store is left byte for byte unchanged; CI, the page and the MCP steps stay on 1.5.0.
- In the browser: the page also runs on Relate's WebAssembly build (`@relate/relate-wasm` 1.5.0), with no server behind it; that is how it runs on GitHub Pages. `build-site` exports the store as 74 write statements; the page replays them into a store in memory, in about a second, and then runs every query in the tab, the study loop's writes included. Locally, `serve` runs the same queries with the Python client on the committed store. CI checks in WebKit (Safari's engine) that all 14 of the page's queries give the Python client's exact rows.
- What the graph models: Course, Module and Passage; a Passage INTRODUCES a Concept; a Concept REQUIRES an earlier Concept. Each REQUIRES link carries the verbatim quote and the passage that shows it, how the link was made, and whether it is in use. Concepts are also linked by PART_OF, KIND_OF, EXAMPLE_OF, CONTRASTS_WITH, ANALYSED_WITH, LEADS_TO and RELATED_TO (which keeps the text's own linking words), each stored in one direction only, and a Passage MENTIONS a concept it names in passing. A Question TESTS a Concept and HAS_OPTION four Options; each wrong Option SHOWS a Misconception that is ABOUT a Concept; a Concept HAS_POINT the key points an explanation of it should contain. A Student HAD Sessions that INCLUDE Attempts; an Attempt ANSWERS a Question and CHOSE an Option. Constraints in the store refuse a node without an id, a link, relation or key point without its quote or passage, and an attempt without a whole-number time. A full-text index covers the passages.
- The trace back is one read query, `studymapper/queries/trace.cypher`. An `ALL SHORTEST` quantified path pattern walks back from the question's concept along the prerequisite links in use, up to four links, skipping any link the reader has cut. `COUNT {}` subqueries then count the student's answers about each concept reached, up to a given time: right and wrong answers to its own questions, and wrong options on other questions whose misunderstanding is about it. A `CASE` calls each concept suspect, cleared, unclear or untested, and the first suspect is the diagnosis.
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

## The questions and the student
For each concept, Claude (`claude-opus-5-5`) wrote three multiple-choice questions from the concept's passages: 351 in all, each with its reason and a quote from the passage it rests on. Each wrong option is the answer of a student with one particular misunderstanding, stored with the concept that misunderstanding is about: for 572 of the 1,053 wrong options it is the concept tested, and for 481 an earlier concept that one builds on. That is what lets a wrong answer to one question count against another concept. The model also listed 437 key points that a student's own explanation of a concept should contain, for the study loop. Code kept a question or key point only when its quote is found word for word in the passage it names.

No person or second model has checked the questions. One flaw shows in a count: of the 284 questions that have a single longest option, that option is the right answer in 125 (44%), where length alone would pick it in 25%.

Sam is invented. `studymapper/student.py` answers the questions as a student who never understood one concept, the heap property, would: right 88% of the time on most concepts, 25% on the heap property itself, and 40%, 50% and 60% on the concepts one, two and three links after it. When wrong on those, three times in four it chooses, where there is one, an option whose misunderstanding is about the heap property or a concept between it and the one tested. With the seed in `data/student/sam.json` that gives 257 answers over 10 sessions, the last of them a scripted wrong answer to a question on Dijkstra's running time: the one the page and the demo trace. The trace is never told which concept was planted, and it names the heap property. That shows the query finds a gap when the answers carry its signature. It says nothing yet about real students, whose gaps are rarely a single concept and whose answers are noisier.

## How well the trace finds a gap
Sam shows the trace finding one planted gap. `python -m studymapper benchmark` asks how often it does, against two methods that never walk the prerequisite links. It makes 53 invented students, one for each concept that has a question two or three links after it. Each is made by Sam's script, with a seed of its own, Sam's chances of a right answer, a gap planted on a different concept, and a last answer that is a scripted wrong one to a question two or three links after the gap. The trace runs on each as the demo runs it (`$need` 2, `$clear` 2, nothing excluded, every answer up to the last counted) and is not told the gap. A student counts as found when the first suspect is the planted gap. Each figure is a count with its 95% Wilson interval, written (percent, low to high). The run is offline, gives the same figures every time and writes nothing into `store/example`. `data/benchmark/results.json` holds the figures, the settings and a row for each student, and the command checks that a run gives exactly those figures.

- **The trace finds the gap for 35 of 53 students (66%, 53% to 77%).** It never declined: 0 of 53 (0%, 0% to 7%). Of the 18 it missed, 14 got a concept nearer the question than the gap, 14 of 53 (26%, 16% to 40%), and 4 a farther one, 4 of 53 (8%, 3% to 18%). A concept between the gap and the question collects the gap's wrong answers too, and when it collects more the trace blames it. For a gap planted on the priority queue it named Dijkstra's algorithm, one link back, with 3 wrong answers to its own questions and 2 wrong options that show a misunderstanding of it, against the priority queue's 1 right answer, 2 wrong answers and 3 such options. In 2 of the 18 misses the gap was not even a suspect, because lucky guesses on its own questions gave it two right answers. The gap was first or second of the concepts the trace ranked for 44 of 53 (83%, 71% to 91%). With the gap two links before the question it was found for 25 of 39 (64%, 48% to 77%), and with the gap three links before it for 10 of 14 (71%, 45% to 88%).
- **(a) The concept with the most wrong answers.** The record up to the last answer, each wrong answer counted against the concept its question tests. A concept needs two wrong answers, as the trace does, and a tie goes to the earlier concept in the course. It names the gap for 23 of 53 students (43%, 31% to 57%). The gap shared the most wrong answers with another concept for 20 of 53 (38%, 26% to 51%), and the tie rule gave it to the gap for 19 of those, so most of its finds are the tie rule's. Counting each wrong answer instead against the concept its chosen option's misunderstanding is about finds 35 of 53 (66%, 53% to 77%), as many as the trace. That form walks no link, but the question writer chose each option's label from the tested concept and the concepts the map links it to, so the map is already in the answers it reads. On these students the walk finds no more than that count does; it adds the chain with the book's words, and some restraint (below).
- **(b) A text search.** Search the full-text index on the passages with the stem of the last wrong question and blame the concept the best passage introduces (the earliest in the course, if it introduces several). It names the gap for 1 of 53 (2%, 0% to 10%), and 2 of 53 (4%, 1% to 13%) if the passage is credited with every concept it introduces. The best passage introduces the concept the question tests for 32 of 53 (60%, 47% to 72%), and the gap lies two or three links before that concept, so the question's words are rarely about it. A fairer form takes the 10 best passages, collects the concepts they introduce together with the concept the question tests, and blames the one with the most wrong answers in the record, with the same need of two and the same tie rule as (a). It names the gap for 5 of 53 (9%, 4% to 20%). The gap is among the concepts it chooses from for 12 of 53 (23%, 14% to 36%), and so the search is what limits it: with 20 passages it finds 10 of 53 (19%, 11% to 31%), with 40 passages 20 of 53 (38%, 26% to 51%), and the more passages it reads the closer it gets to (a).
- **When the right result is to name no gap.** The trace says there are not enough answers to tell when no concept has two pieces of evidence against it and more against than for. Of 53 students made with the same last session but no gap (88% right everywhere), it declined for 10 of 53 (19%, 11% to 31%) and accused a concept for 43 of 53 (81%, 69% to 89%): slips alone give some concept within four links two pieces of evidence against it, and more against than for, which is all the trace asks. Of the 53 gap students cut off with `$asOf` one millisecond before the first answer that counts for or against their gap (after 0 to 214 answers), it declined for 26 of 53 (49%, 36% to 62%) and accused a concept that is not the gap for 27 of 53 (51%, 38% to 64%). The baselines decline only when no concept has two wrong answers. For the students with no gap they accused 52 of 53 (98%, 90% to 100%) for (a), 52 of 53 (98%, 90% to 100%) for (a) by misunderstanding, 52 of 53 (98%, 90% to 100%) for the top passage, and 36 of 53 (68%, 55% to 79%) for the fairer text search; for the cut-off students 31 of 53 (58%, 45% to 71%), 35 of 53 (66%, 53% to 77%), 52 of 53 (98%, 90% to 100%) and 5 of 53 (9%, 4% to 20%). The fairer text search is the most restrained because it so rarely finds the gap.
- **Cutting a link.** For each of the 35 students the trace found, one link on the chain from the question's concept to the gap, drawn at random, was passed in `$excluded` and the trace run again. The diagnosis changed for 22 of 35 (63%, 46% to 77%): for all 22 of 22 (100%, 85% to 100%) where no other route of four links or fewer reached the gap (19 named another concept and 3 declined), and for none of the 13 where one did, which kept the gap, 13 of 13 (100%, 77% to 100%).
- **A different map.** The students are made from the map the trace reads, which flatters it. With 10% of the links in use (37 of 366), drawn at random, taken out of what the trace reads, in five draws, it found 29, 27, 29, 28 and 30 of 53; the first draw 29 of 53 (55%, 42% to 67%), against 35. With the 7 links the review rejected put back in use it found 35 of 53 (66%, 53% to 77%), as before. For students made from a map with 37 links set aside (50 students, one for each concept that has a question two or three links after it in that map), the trace on the full map found 33 of 50 (66%, 52% to 78%), the same 33 of 50 (66%, 52% to 78%) as on the thinner map they came from.

What this does not show. The students are invented by a script from the map the trace reads, and when one goes wrong on the gap or a concept one to three links after it, the script picks, three times in four where there is one, a wrong option labelled with the gap or a concept between it and the question: the labels the trace counts. That is the signature the trace is built to find, so 66% is what it does when the answers carry that signature, not an estimate for real students, whose gaps are rarely a single concept and whose answers are noisier. There is one student, one seed and one last question for each gap, so the intervals count the 53 students, not repeated draws. The baselines' rules (the tie rule, the need of two wrong answers, the 10 passages) are mine, set to give them every fair chance, and a different rule would move their figures. The trace is too quick to name a suspect, and the benchmark does not change that: `$need` and `$clear` are the demo's. No model ran in it, and no person has checked the questions it uses.

## Setup and run
You need git and [uv](https://docs.astral.sh/uv/), which fetches a suitable Python if none is installed. No key, account or server is needed.

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh    # or: brew install uv
git clone https://github.com/OwenC05/studymapper.git
cd studymapper
uv run --locked python -m studymapper demo
uv run --locked python -m studymapper serve
```

Without uv, with Python 3.9 or later:

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m studymapper demo
python -m studymapper serve
```

`serve` opens the page at http://127.0.0.1:8765, with the store read-only; `--no-open` leaves the browser closed.

- Tests: `uv run --locked python -m unittest`
- Build the page as static files, run by Relate's browser build as on GitHub Pages (needs npm):
  ```sh
  npm install --prefix work/browser-deps @relate/relate-wasm@1.5.0
  uv run --locked python -m studymapper build-site --wasm work/browser-deps/node_modules/@relate/relate-wasm
  python3 -m http.server -d work/site
  ```
  CI checks that page in WebKit (Safari's engine) with `tests/browser/check_site.cjs`; `.github/workflows/ci.yml` has the steps. Given the URL instead of a folder, the same check runs on the published page. `.github/workflows/pages.yml` builds and publishes it on every push to main.
- Rebuild the store from `data/` (no key): `uv run --locked python -m studymapper build-example`
- Ask the model again for the concepts, the prerequisite links and the other relations (needs Python 3.10 or later and `ant auth login`, or a key in `.env`; see `.env.example`): `uv run --locked --group live python -m studymapper extract`. It reuses every recorded answer whose prompt has not changed.

## Ask it from a coding agent (MCP)
Relate's own command line can serve the committed store over MCP (the Model Context Protocol), so a coding agent can ask the graph questions in Cypher with none of this repository's code in between. Opened with `--read-only`, the server lists two tools, `read_cypher` and `get_schema`; it has no write tool, and a write sent to `read_cypher` is refused.

Install `relate` 1.5.0, the version of `relate-db` in `uv.lock` that wrote the store. Relate's own `install.sh` fetches the latest release, so these steps pin 1.5.0 and make the same three checks before anything runs: the signature on the release's `SHA256SUMS` against Relate's release signing key (fingerprint `SHA256:BfnIA0YD0h+ldihdq8V1k/xFY91lm8mRCuVS21+3kzA`), the release named inside that signed list, and the binary's SHA-256. Run them from the root of the clone. The download goes into `work/relate-cli/download/` and the command into `work/relate-cli/`, which git ignores; nothing is installed system-wide and `PATH` is left alone.

```sh
(
  set -e
  BIN=relate
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64)  ASSET=relate-linux-amd64 ;;
    Linux-aarch64) ASSET=relate-linux-arm64 ;;
    Darwin-arm64)  ASSET=relate-darwin-arm64 ;;
    Darwin-x86_64) ASSET=relate-darwin-amd64 ;;
    MINGW*|MSYS*)  ASSET=relate-windows-amd64.exe; BIN=relate.exe ;;  # Git Bash on Windows
    *) echo "no relate build for this system"; exit 1 ;;
  esac
  BASE=https://github.com/relatedb/relate/releases/download/v1.5.0
  mkdir -p work/relate-cli/download && cd work/relate-cli/download
  curl -sSfLO "$BASE/$ASSET" -O "$BASE/SHA256SUMS" -O "$BASE/SHA256SUMS.sig"
  echo 'relate-release ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHgv/GHY5mtv/HopH/J/T7KrTT7eOVFEG2ueT4iRKwbK relate-release' > allowed_signers
  ssh-keygen -Y verify -f allowed_signers -I relate-release -n relate-release -s SHA256SUMS.sig < SHA256SUMS
  [ "$(head -n 1 SHA256SUMS)" = "# relate-release-version: v1.5.0" ] || { echo "SHA256SUMS is not for v1.5.0"; exit 1; }
  SUM=sha256sum; command -v sha256sum > /dev/null || SUM="shasum -a 256"
  grep "  $ASSET\$" SHA256SUMS | $SUM -c -
  chmod +x "$ASSET" && mv "$ASSET" "../$BIN"
)
work/relate-cli/relate --version
```

The last line prints `Relate v1.5.0`. If a check fails, the block stops before the binary is made runnable; delete `work/relate-cli/download/` and install nothing.

Serve the store, read-only:

```sh
work/relate-cli/relate serve --mcp stdio --database store/example --read-only
```

An MCP host starts that itself and talks to it on standard input and output; run by hand, it waits for input until you close stdin. `python -I tools/check_mcp.py` does what a host does, with the standard library only: it starts the server, shakes hands (`initialize`, then `tools/list`), asks the three questions below through `read_cypher` and compares each answer with `store/example/graph.json` counted without the server, tries writes and expects each refused (`write_cypher` is `unknown tool 'write_cypher'`; a `CREATE`, `SET`, `DELETE` or `CREATE INDEX` sent to `read_cypher` is `Only MATCH queries are allowed for read-query`), and then checks that every file of the store is byte for byte what it was and that `git status --porcelain store/` is empty. Relate's command line sends one anonymous usage event when a run ends; `DO_NOT_TRACK=1` turns it off, and the check sets it.

**Claude Code.** From the root of the clone:

```sh
claude mcp add relate -- "$PWD/work/relate-cli/relate" serve --mcp stdio --database "$PWD/store/example" --read-only
```

The `--` separates Claude Code's own options from the server's command, as [Claude Code's MCP page](https://code.claude.com/docs/en/mcp) shows. The server is added in local scope, private to you in this project; `--scope project` writes a `.mcp.json` instead, which Claude Code asks you to approve. `claude mcp list` shows it, and `/mcp` in a session shows its tools. The paths are absolute because a host may start the server in another folder. On Windows, write them as `C:/...` paths and end the first with `relate.exe`.

**Other MCP clients.** Claude Desktop, Cursor and others that read an `mcpServers` entry take the same command (Relate's [Connect over MCP](https://relatedb.ai/docs/guides/agents/connect-over-mcp/) lists each host's file):

```json
{
  "mcpServers": {
    "relate": {
      "command": "/absolute/path/to/studymapper/work/relate-cli/relate",
      "args": ["serve", "--mcp", "stdio", "--database", "/absolute/path/to/studymapper/store/example", "--read-only"]
    }
  }
}
```

Three questions to ask the agent, and what the example store answers (`tools/check_mcp.py` runs all three):

1. *How big is the map?* The agent reads the schema with `get_schema`, then counts. The store holds 117 concepts, 366 prerequisite links in use and 7 rejected, 241 other relations, 88 passing mentions, 73 passages, 351 questions and the 257 answers of Sam. These are the figures `python -m studymapper demo` prints, and they equal what `graph.json` holds.
2. *What does Dijkstra's running time with a binary heap rest on, two links back, and what are the book's words?* Twelve two-link paths, through three concepts it needs directly. Through BinaryHeap: Resizing the backing array, Big-Oh notation, Eytzinger's method, Heap property and Priority Queue. Through Dijkstra's correctness with non-negative edges: Dijkstra's algorithm, Priority Queue and Tense edges and relaxation. Through Dijkstra's algorithm: Best-first search, Paths, cycles, and reachability, Priority Queue and Whatever-first search correctness and parent tree. Each link carries its quote: for the heap property, "if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time." (Erickson, 8.6) from the question's concept to the binary heap, and "At this point, all that remains is to ensure that we maintain the heap property." (Morin, 10.1) from the binary heap to the heap property. Whether those links are right is a separate question: see [Checking the map](#checking-the-map), which is a model's check, not a person's.
3. *Where does Sam's last wrong answer trace back to?* The agent can run `studymapper/queries/trace.cypher` as it stands, with the student `sam`, the attempt `sam-a257` and the time of that answer, no links cut, and 2 for both `need` and `clear`. The first row is the heap property, two links back through the binary heap, with 2 wrong and 1 right answer to its own questions and 7 wrong options elsewhere that show a misunderstanding of it: a suspect. It is the gap the script made Sam with; the query is not told.

Checked by hand with Relate 1.5.0, where the steps above and `tools/check_mcp.py` pass: on Windows 11 (x64, in Git Bash, with Python 3.9 and 3.11) and on Ubuntu 26.04 under WSL 2 (x86-64, Python 3.14, from a fresh clone). Not run by hand on a Mac: `.github/workflows/ci.yml` follows the steps above and runs the same check on Ubuntu and macOS (Apple silicon) on every push.

## Where the data lives
- `store/example/`: the Relate store, in directory mode. `graph.json` holds the graph and `.relate/schema/schema.cypher` the rules Relate enforces on it; both are readable text.
- `data/sources/`: the course text, cut into modules and passages by `tools/fetch_sources.py` from the books' published pages (see [ATTRIBUTION.md](ATTRIBUTION.md)).
- `data/recordings/`: the 358 model answers the store was built from, 241 for the concept map and 117 for the questions, each with a hash of the prompt it answers, the model that answered and the tokens used. `build-example` replays them and checks every quote again.
- `data/review/`: the checks. `links-1.json` and `links-2.json` hold the rule, the reviewers, each verdict with the three votes and reasons, and the result; `recall-1.json` holds each reviewer's lists and what the map reaches. `build-example` marks the checked links reviewed and the wrong ones rejected, the later check's verdict winning.
- `data/student/sam.json`: the settings Sam is made from: the seed, the planted gap and the chances above. A test makes Sam again from them and compares every answer with the store's.
- `studymapper/queries/`: every query, one Cypher file each: those the page and the demo run, and the `write_` ones that build the store.
- `studymapper/web/static/`: the page, in HTML, CSS and plain JavaScript modules with no build step. Cytoscape.js draws the graphs. The sections, grid, type and motion come from the tasteskill design kit, copied unchanged into `assets/`; `page.css` holds what is StudyMapper's own.

## AI use
StudyMapper's live path asks the Anthropic API, model `claude-opus-5-5`, for the concepts, the prerequisite links and the other relations (`extract`), and for the questions and key points (`studymapper/questions.py`); see `.env.example`. Its answers for the example are recorded in the repository, so nothing above needs a key; the question step cost about $9. No model runs in the page or the demo: the trace back is a Cypher query. Sam's answers come from a seeded script, not a model. The checks of the map were done by three Claude models run with Claude Code (see [Checking the map](#checking-the-map)). The code, the page included, was written with the help of Claude Code.

## Licence
MIT, see [LICENSE](LICENSE). The course text keeps its own licences, see [ATTRIBUTION.md](ATTRIBUTION.md). The page's fonts, Onest and JetBrains Mono, are under the SIL Open Font Licence; Cytoscape.js and the tasteskill design kit (by Leonxlnx) are under the MIT licence. Their licence texts are next to them in `studymapper/web/static/` (`fonts/`, `vendor/` and `assets/`).

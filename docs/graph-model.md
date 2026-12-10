# The graph's model

StudyMapper keeps a course, its questions and a student's answers in one Relate graph, so a wrong answer can be walked back to the earlier concept behind it. Every figure and row below comes from `store/example`, and [a test](../tests/test_graph_model_doc.py) checks each.

## The model

```mermaid
flowchart TB
  Student["Student"]
  Session["Session"]
  Attempt["Attempt<br/>{atMs, correct}"]
  Question["Question"]
  Option["Option"]
  Misconception["Misconception"]
  Course["Course"]
  Module["Module"]
  Passage["Passage"]
  Concept["Concept"]
  Point["Point"]
  Explanation["Explanation"]

  Course -->|"HAS_MODULE"| Module
  Module -->|"HAS_PASSAGE"| Passage
  Passage -->|"INTRODUCES, MENTIONS"| Concept
  Concept -->|"REQUIRES<br/>{quote, passageId,<br/>origin, status, kind}<br/>also PART_OF, KIND_OF,<br/>EXAMPLE_OF, LEADS_TO,<br/>CONTRASTS_WITH,<br/>ANALYSED_WITH,<br/>RELATED_TO"| Concept
  Concept -->|"HAS_POINT"| Point
  Question -->|"TESTS"| Concept
  Question -->|"HAS_OPTION"| Option
  Option -->|"SHOWS"| Misconception
  Misconception -->|"ABOUT"| Concept
  Student -->|"HAD"| Session
  Session -->|"INCLUDES"| Attempt
  Attempt -->|"ANSWERS"| Question
  Attempt -->|"CHOSE"| Option
  Session -.->|"WROTE"| Explanation
  Explanation -.->|"EXPLAINS"| Concept
  Explanation -.->|"COVERS"| Point

  classDef page stroke-dasharray: 6 4
  classDef both stroke-width: 3px
  class Explanation page
  class Session,Attempt both
```

Solid: in `store/example`. Dashed: written only by the page. Thick outline: in the store, and the page adds its own.

- **Course text.** A Course has Modules and a Module has Passages. A Passage INTRODUCES concepts and MENTIONS earlier ones in passing.
- **The map.** `(later)-[:REQUIRES]->(earlier)`: the later concept needs the earlier one. The link carries its evidence: `quote`, a quote from the book, and `passageId`, the passage it is in. `kind` is `uses` or `assumes`. A Claude model proposed every link, and code kept it only when its quote was in that passage, word for word. `origin` says whether it has been checked since: `extracted` is unchecked, and `reviewed` with `status: 'active'` is judged right in a check by Claude models, not by a person. A link judged wrong stays, with `status: 'rejected'`, and the trace does not follow it. Seven more types between concepts carry a quote too, and the trace reads none. A Concept HAS_POINT its key points.
- **Questions.** A Question TESTS one Concept and HAS_OPTION four Options. Each wrong Option SHOWS a Misconception that is ABOUT one Concept: the one tested, or one it requires. So a wrong answer to one question can count against an earlier concept.
- **Answers.** A Student HAD Sessions, a Session INCLUDES Attempts, and an Attempt ANSWERS a Question and CHOSE an Option, with `correct` and its time, `atMs`. Answers are only added, so the record as it stood at any time is a filter on `atMs`.
- **Written by the page.** The study loop writes into the tab's copy, never into `store/example`: a Session and Attempts of its own, and an Explanation, the student's own words, which EXPLAINS a Concept and COVERS the key Points they ticked.
## What it holds

`store/example` holds 3,713 nodes and 5,980 relationships.

| Label | Nodes |
|---|---|
| Option | 1,404 |
| Misconception | 1,053 |
| Point | 437 |
| Question | 351 |
| Attempt | 257 |
| Concept | 117 |
| Passage | 73 |
| Session | 10 |
| Module | 9 |
| Course | 1 |
| Student | 1 |

| Pattern | Relationships |
|---|---|
| `(:Question)-[:HAS_OPTION]->(:Option)` | 1,404 |
| `(:Misconception)-[:ABOUT]->(:Concept)` | 1,053 |
| `(:Option)-[:SHOWS]->(:Misconception)` | 1,053 |
| `(:Concept)-[:HAS_POINT]->(:Point)` | 437 |
| `(:Concept)-[:REQUIRES]->(:Concept)` | 373 |
| `(:Question)-[:TESTS]->(:Concept)` | 351 |
| `(:Attempt)-[:ANSWERS]->(:Question)` | 257 |
| `(:Attempt)-[:CHOSE]->(:Option)` | 257 |
| `(:Session)-[:INCLUDES]->(:Attempt)` | 257 |
| `(:Passage)-[:INTRODUCES]->(:Concept)` | 117 |
| `(:Passage)-[:MENTIONS]->(:Concept)` | 88 |
| `(:Module)-[:HAS_PASSAGE]->(:Passage)` | 73 |
| `(:Concept)-[:ANALYSED_WITH]->(:Concept)` | 72 |
| `(:Concept)-[:CONTRASTS_WITH]->(:Concept)` | 47 |
| `(:Concept)-[:RELATED_TO]->(:Concept)` | 43 |
| `(:Concept)-[:KIND_OF]->(:Concept)` | 35 |
| `(:Concept)-[:PART_OF]->(:Concept)` | 18 |
| `(:Concept)-[:EXAMPLE_OF]->(:Concept)` | 15 |
| `(:Concept)-[:LEADS_TO]->(:Concept)` | 11 |
| `(:Student)-[:HAD]->(:Session)` | 10 |
| `(:Course)-[:HAS_MODULE]->(:Module)` | 9 |

Of the 373 REQUIRES links, 366 are active and 7 rejected; 103 have been checked and 270 have not.

## The rules

Relate keeps 35 constraints and 2 indexes on the store, and refuses a write that breaks a constraint. [`schema.cypher`](../studymapper/schema.cypher) declares them. Where a comment below says "each", the file repeats the statement for the others.

```cypher
// Every node has an id, always there and never shared: one of these for each of the eleven labels.
CREATE CONSTRAINT concept_id IF NOT EXISTS FOR (n:Concept) REQUIRE n.id IS NODE KEY;

// An answer always has its time, in whole milliseconds.
CREATE CONSTRAINT attempt_at_present IF NOT EXISTS FOR (n:Attempt) REQUIRE n.atMs IS NOT NULL;
CREATE CONSTRAINT attempt_at_integer IF NOT EXISTS FOR (n:Attempt) REQUIRE n.atMs IS :: INTEGER;

// A prerequisite link always has its quote, its passage, its kind and its status.
CREATE CONSTRAINT requires_quote IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT requires_passage IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.passageId IS NOT NULL;
CREATE CONSTRAINT requires_kind IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.kind IS NOT NULL;
CREATE CONSTRAINT requires_status IF NOT EXISTS FOR ()-[r:REQUIRES]-() REQUIRE r.status IS NOT NULL;

// A key point always has its quote and its passage.
CREATE CONSTRAINT has_point_quote IF NOT EXISTS FOR ()-[r:HAS_POINT]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT has_point_passage IF NOT EXISTS FOR ()-[r:HAS_POINT]-() REQUIRE r.passageId IS NOT NULL;

// So does every other relation between concepts: this pair for each of the seven types.
CREATE CONSTRAINT part_of_quote IF NOT EXISTS FOR ()-[r:PART_OF]-() REQUIRE r.quote IS NOT NULL;
CREATE CONSTRAINT part_of_passage IF NOT EXISTS FOR ()-[r:PART_OF]-() REQUIRE r.passageId IS NOT NULL;

// RELATED_TO also keeps the book's own linking words.
CREATE CONSTRAINT related_to_phrase IF NOT EXISTS FOR ()-[r:RELATED_TO]-() REQUIRE r.phrase IS NOT NULL;

// A passing mention always has its quote.
CREATE CONSTRAINT mentions_quote IF NOT EXISTS FOR ()-[r:MENTIONS]-() REQUIRE r.quote IS NOT NULL;

// The indexes: full-text search of each passage's heading and text, and answers by time.
CREATE FULLTEXT INDEX passage_text IF NOT EXISTS FOR (n:Passage) ON EACH [n.heading, n.text];
CREATE INDEX attempt_at IF NOT EXISTS FOR (n:Attempt) ON (n.atMs);
```

The tab's copy carries the same rules, so the page's own Sessions and Attempts meet them. No rule covers an Explanation.

A link with no quote is refused, with this message (and the same as JSON):

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH (a:Concept {id: 'dijkstra-running-time'}), (b:Concept {id: 'heap-property'})
CREATE (a)-[:REQUIRES {kind: 'uses', status: 'active', passageId: 'ods-10.1'}]->(b)
CYPHER
```

```text
semantic error: ConstraintValidationFailed: `requires_quote` requires properties
```

The store is open read-only here, and the rule still answers first. Given a quote, the same write is refused with `WriteOnReadOnlyAccessDatabase`, so neither changes a file.

## How the pieces fit

```mermaid
flowchart LR
  sources["data/sources<br/>two textbooks,<br/>cut into passages"]
  recordings["data/recordings<br/>a Claude model's<br/>answers, kept"]
  store[("store/example<br/>a Relate store,<br/>directory mode")]
  site["the published page<br/>Relate in the tab,<br/>WebAssembly"]
  local["the page on 127.0.0.1<br/>Relate's Python client,<br/>read-only"]
  mcp["an MCP host<br/>Relate's own server,<br/>read-only"]
  bench["the benchmark<br/>copies of the store,<br/>invented students"]

  sources -->|"extract"| recordings
  sources -->|"build-example"| store
  recordings -->|"build-example"| store
  store -->|"build-site"| site
  store -->|"serve"| local
  store -->|"relate serve --mcp stdio"| mcp
  store -->|"benchmark"| bench
```

Relate is embedded in each reader: a Python process, the browser tab, its own command line. No server stands between a query and the store.

- Only `extract` calls a model. `build-example` replays its 358 recorded answers offline, through the `write_*.cypher` queries.
- The published page cannot open a folder: `build-site` exports the store as 69 write statements, and the tab replays them into a store in memory, then checks its counts against the store's.
- The MCP server is Relate's own command line, with none of this repository's code between. `benchmark` writes its invented students into copies, never into `store/example`.

## Eight questions to ask the graph

Each block runs as pasted from the clone's root, once Relate's command line is installed with [these checked steps](ask-the-store.md#install-relates-command-line). Under each are the rows it prints, the first five where there are more. The Cypher alone gives the same rows in the page's console (parameters for the sixth: `{"asOf": 1796417421000}`).

**1. Which chain leads from Sam's last wrong answer back to the heap property?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH (:Attempt {id: 'sam-a257'})-[:ANSWERS]->(:Question)-[:TESTS]->(start:Concept)
MATCH p = ALL SHORTEST (start)-[:REQUIRES {status: 'active'}]->{1,4}(:Concept {id: 'heap-property'})
RETURN [n IN nodes(p) | n.name] AS chain, [r IN relationships(p) | r.passageId] AS passages
CYPHER
```

```json
{"chain":["Dijkstra running time with a binary heap","BinaryHeap","Heap property"],"passages":["erickson-8.6-2","ods-10.1"]}
```

[`trace.cypher`](../studymapper/queries/trace.cypher) works out which concept to walk to: it walks to all 31 concepts within four links and scores each against Sam's answers.

**2. What does the heap property unlock, up to two links on?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH p = ANY SHORTEST (later:Concept)-[:REQUIRES {status: 'active'}]->{1,2}(:Concept {id: 'heap-property'})
RETURN later.name AS unlocks, length(p) AS links
ORDER BY links DESC, unlocks
CYPHER
```

```json
{"unlocks":"Dijkstra running time with a binary heap","links":2}
{"unlocks":"Expected O(log n) merge analysis","links":2}
{"unlocks":"Height of a complete binary tree","links":2}
{"unlocks":"Meld / absorb operation","links":2}
{"unlocks":"BinaryHeap","links":1}
```

Ten concepts in all. The trace's `downstream` counts Sam's answers on these ten.

**3. Which concepts do the most others rest on, through any number of links?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH ANY SHORTEST (later:Concept)-[:REQUIRES {status: 'active'}]->+(c:Concept)
RETURN c.name AS concept, count(later) AS restOnIt
ORDER BY restOnIt DESC, concept LIMIT 5
CYPHER
```

```json
{"concept":"Interface vs. implementation","restOnIt":83}
{"concept":"FIFO Queue","restOnIt":77}
{"concept":"Big-Oh notation","restOnIt":70}
{"concept":"Stack (LIFO Queue)","restOnIt":70}
{"concept":"Deque","restOnIt":66}
```

No concept has more than 25 links straight into it. Followed all the way, 83 of the other 116 concepts rest on the first.

**4. Which quote backs a link, and where in the book is it?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH (:Concept {id: 'binary-heap'})-[r:REQUIRES]->(:Concept {id: 'heap-property'})
MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage {id: r.passageId})
RETURN r.quote AS quote, p.heading AS passage, m.book AS book, r.kind AS kind, r.origin AS origin, r.status AS status
CYPHER
```

```json
{"quote":"At this point, all that remains is to ensure that we maintain the heap property.","passage":"10.1 BinaryHeap: An Implicit Binary Tree","book":"ods","kind":"uses","origin":"extracted","status":"active"}
```

The link holds its passage's id, because a relationship cannot point at a node.

**5. Which questions on other concepts have a wrong option that points at the heap property?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH (c:Concept {id: 'heap-property'})<-[:ABOUT]-(:Misconception)<-[:SHOWS]-(o:Option)
      <-[:HAS_OPTION]-(:Question)-[:TESTS]->(other:Concept)
WHERE other <> c
RETURN other.name AS questionOn, count(o) AS wrongOptions
ORDER BY wrongOptions DESC, questionOn
CYPHER
```

```json
{"questionOn":"BinaryHeap","wrongOptions":3}
{"questionOn":"BinaryHeap remove (trickle down)","wrongOptions":3}
{"questionOn":"BinaryHeap add (bubble up)","wrongOptions":2}
{"questionOn":"Randomized merge(h1,h2)","wrongOptions":2}
{"questionOn":"MeldableHeap","wrongOptions":1}
```

Twelve wrong options, on questions about six other concepts. Choosing one counts against the heap property.

**6. What had Sam shown about the heap property by a given time?** Here `asOf` is the time of Sam's last wrong answer.

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl --param asOf=1796417421000 <<'CYPHER'
MATCH (:Student {id: 'sam'})-[:HAD]->()-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->()-[:TESTS]->(t:Concept)
WHERE a.atMs <= $asOf
OPTIONAL MATCH (a)-[:CHOSE]->()-[:SHOWS]->()-[:ABOUT]->(m:Concept)
WITH a, t, m WHERE 'heap-property' IN [t.id, m.id]
RETURN a.id AS answer, a.correct AS correct, t.name AS questionOn
ORDER BY a.atMs
CYPHER
```

```json
{"answer":"sam-a087","correct":false,"questionOn":"Heap property"}
{"answer":"sam-a088","correct":false,"questionOn":"Heap property"}
{"answer":"sam-a090","correct":false,"questionOn":"BinaryHeap"}
{"answer":"sam-a093","correct":false,"questionOn":"BinaryHeap remove (trickle down)"}
{"answer":"sam-a094","correct":false,"questionOn":"BinaryHeap remove (trickle down)"}
```

Ten answers: nine against it and one for, seven of the ten to questions on other concepts. A smaller `asOf` gives the record as it stood then.

**7. Which passages match "priority queue", and how far behind Sam's missed question is what they introduce?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
CALL db.index.fulltext.queryNodes('passage_text', 'priority queue') YIELD node, score
MATCH (node)-[:INTRODUCES]->(c:Concept)
MATCH p = ANY SHORTEST (:Concept {id: 'dijkstra-running-time'})-[:REQUIRES {status: 'active'}]->{0,4}(c)
RETURN node.heading AS passage, c.name AS introduces, length(p) AS linksBack
ORDER BY score DESC, introduces LIMIT 5
CYPHER
```

```json
{"passage":"1.2.1 The Queue, Stack, and Deque Interfaces","introduces":"FIFO Queue","linksBack":4}
{"passage":"1.2.1 The Queue, Stack, and Deque Interfaces","introduces":"Priority Queue","linksBack":1}
{"passage":"8.6 Best-First: Dijkstra’s Algorithm","introduces":"Dijkstra's correctness with non-negative edges","linksBack":1}
{"passage":"5.6 Important Variants","introduces":"Best-first search","linksBack":2}
{"passage":"5.6 Important Variants","introduces":"Dijkstra's algorithm (shortest paths via best-first search)","linksBack":1}
```

The index finds 24 passages by their words; the path keeps what lies within four links behind the question.

**8. Which links on Sam's chain has nobody checked?**

```sh
work/relate-cli/relate query -d store/example --read-only --mode jsonl <<'CYPHER'
MATCH p = ALL SHORTEST (:Concept {id: 'dijkstra-running-time'})
  -[:REQUIRES {status: 'active'}]->{1,4}(:Concept {id: 'heap-property'})
UNWIND relationships(p) AS r
WITH r WHERE r.origin = 'extracted'
RETURN startNode(r).name AS later, endNode(r).name AS earlier, r.passageId AS passage
CYPHER
```

```json
{"later":"Dijkstra running time with a binary heap","earlier":"BinaryHeap","passage":"erickson-8.6-2"}
{"later":"BinaryHeap","earlier":"Heap property","passage":"ods-10.1"}
```

Both: no check, by a model or a person, has looked at either link.

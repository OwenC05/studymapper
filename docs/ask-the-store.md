# Ask the store yourself

Relate's own command line reads `store/example` with none of this repository's code between: one query at a time, or as an MCP server for a coding agent. Everything on this page opens the store read-only.

## Install Relate's command line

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

The last line prints `Relate v1.5.0`. If a check fails, the steps stop before the new binary is made runnable or moved into place, so the last line fails, or prints the version of a `relate` that an earlier run left in `work/relate-cli/`. `export DO_NOT_TRACK=1` turns off the command line's usage event.

## Three questions from the command line

Run these from the root of the clone.

**Where does Sam's last wrong answer trace back to?** The trace is one read query, [`trace.cypher`](../studymapper/queries/trace.cypher). Its walk is one pattern:

```cypher
MATCH path = ALL SHORTEST (start)((a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept)
      WHERE NOT (a.id + '>' + b.id) IN $excluded){0,4}(candidate:Concept)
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

Sam has 9 answers against the heap property and 1 for it, so its score is 8, and no right answer since the last one against it (`since`). The rule that turns these into a verdict is in the header of `trace.cypher`: untested with no answers, cleared after two right answers since the last one against it, suspect with at least three more against it than for it (its `score`), unclear otherwise. Suspects are ranked by `score` plus half of `downstream`: the wrong answers, less the right ones, on the concepts that need them, which a second quantified path finds one or two links on.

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

[Eight more questions](graph-model.md#eight-questions-to-ask-the-graph) are on the page about the model.

## From a coding agent (MCP)

Relate's command line serves the store over MCP (the Model Context Protocol), with none of this repository's code between. With `--read-only` it offers `read_cypher` and `get_schema`, and refuses writes.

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

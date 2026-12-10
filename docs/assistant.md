# Study with your own assistant

Tell your own Claude what you keep getting wrong: StudyMapper's course graph chooses a few questions, names the earlier idea you're likely missing and gives you the book's words to learn it from. Your answers are kept on your computer, so the next chat starts from what this one found.

StudyMapper calls no model. Your assistant does the talking; Cypher queries in Relate choose the questions, name the gap and keep your answers.

## Add it to Claude Desktop

**The bundle.** Open [StudyMapper.mcpb](https://github.com/OwenC05/studymapper/raw/main/dist/StudyMapper.mcpb) once downloaded. Claude Desktop installs it and asks where to keep your answers. In a new chat, pick "I'm stuck on a topic" from the + menu.
<!-- check: dist/StudyMapper.mcpb is on main at this address, opens in Claude Desktop, installs with nothing else to install, asks for the folder ("Where StudyMapper keeps your answers"); the two prompts show in the + menu. -->

**From a clone** ([Setup and run](../README.md#setup-and-run)):

```sh
uv run --locked python -m studymapper desktop
```

It prints the entry for Claude Desktop's settings file, which Settings > Developer > Edit Config opens. Paste it in, then quit Claude Desktop fully (on Windows, from the tray icon) and open it again.
<!-- check: `desktop` is merged and prints the entry, the settings file's place and these steps. -->

**Claude Code**, from the root of the clone:

```sh
claude mcp add studymapper -- uv run --locked --directory "$PWD" python -m studymapper mcp
```
<!-- check: tests/test_mcp_docs.py, test_every_studymapper_command_runs_through_uv, fails on this line: "--directory" stands between "uv run --locked" and "python". Its regex could allow it: r"uv run --locked (--group live |--directory \"\$PWD\" )?$" (tried by hand: it matches this line). -->

## A chat, played by a script

<!-- check: the picture of the user's real chat goes here once docs/assistant-chat.png is in the repository (the link test fails on a missing file). Its alt text: "A student's chat in Claude Desktop with StudyMapper: questions chosen by the course graph, the gap it named, and the chain back to it in the book's words." -->

Lines from [`tests/rehearsal.txt`](../tests/rehearsal.txt), others left out. A script played both sides through the same server, and no model was called; `uv run --locked python -m studymapper rehearse` plays it again.

The graph picks the first question:

```text
Student: I keep getting questions on dijkstra running time wrong, and I do not know why. What am I missing?
Assistant calls next_question {"target": "dijkstra-running-time"}
    Relate ran find_gap_next.cypher and question.cypher in N ms: 31 concepts in reach could still hold the gap, and a right answer here rules out 14 of them.
    Question id: binary-heap-q1
    On: BinaryHeap (binary-heap)
```

Six answers later it names the gap, with the book's words for each step:

```text
    Likely gap: Heap property (heap-property)
    Questions asked: 6. Concepts in reach: 31.
    Dijkstra running time with a binary heap needs BinaryHeap (uses it). Not yet checked.
      "if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time." (Algorithms, 8.6 Best-First: Dijkstra’s Algorithm (part 2))
    BinaryHeap needs Heap property (uses it). Not yet checked.
      "At this point, all that remains is to ensure that we maintain the heap property." (Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree)
    Read next: ods-10.1 (Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree)
```

The assistant teaches it from that passage; the student explains it back (`1 of 4 key points covered`). Right answers on the heap property and BinaryHeap send the search back up the chain to `Likely gap: none left`, and a fresh question on Dijkstra's running time is answered right. A second chat, later:

```text
Student: What should I study today?
    Search: Dijkstra running time with a binary heap (dijkstra-running-time), DAY to DAY: no gap left; latest answer on it right.
    Wrong before, right since: BinaryHeap (binary-heap); Heap property (heap-property)
```

In Claude Desktop, questions show as cards with buttons, and the chain is drawn.
<!-- check: the study view renders in Claude Desktop, and a click sends the letter. -->

## Behind each step

Every result's first line names each file Relate ran. The main ones, in `studymapper/queries/`:

| Step | Tool | Query | Written to your store |
|---|---|---|---|
| Your topic | `find_concept` | `mcp/find_concept.cypher` | nothing |
| Each question | `next_question`, `answer` | `find_gap_next.cypher`, `mcp/write_search_answer.cypher` | an `Attempt` in this chat's `Session`, with `target`, the topic searched |
| The gap | `answer`, `gap` | `find_gap_result.cypher` | nothing |
| The lesson | `concept`, `passage` | `concept.cypher`, `passage.cypher` | nothing |
| Explaining back | `record_explanation` | `mcp/write_explanation.cypher`, `mcp/write_covers.cypher` | an `Explanation` of your words that `COVERS` the key points your assistant marked |
| The check | `question_on`, `answer` | `mcp/question_on.cypher`, `write_attempts.cypher` | an `Attempt` with no target |
| Another day | `progress` | `mcp/searches.cypher`, `mastery.cypher` | nothing |

`find_gap_next.cypher` asks the question that splits what is left most evenly, the way `git bisect` does; the latest answer on a concept counts. A tenth tool, `cypher`, reads anything else.

## Where your answers live

- From the bundle: in the folder you chose when you installed it.
  <!-- check: the bundle passes the chosen folder to the server as its store. -->
- From a clone: `work/my-store`, which git ignores, copied from `store/example` at the first start. Sam's scripted answers come with it; yours are under the id `you`.
- One chat at a time can record.

StudyMapper's server makes no network request. Your assistant sends what the tools return, your answers and explanation among it, to its own model, like everything else in the chat. Nothing else leaves your computer.

## Limits

- Your assistant chooses its own words. The graph chooses the questions and names the gap; the server tells the assistant not to name one itself, but cannot force it.
- Your assistant, not a person or a query, marks which key points you covered.
- A right answer rules out everything that concept needs, so a lucky guess can hide a gap.
- 270 of the 373 links are "Not yet checked", both on the chain above among them. Claude models, not a person, judged the others. A model wrote the questions.
- One course from two books; a search reaches four links back.
- A script played the chat above. One real student's session will be reported here as it went, a miss included.
<!-- check: after the user's session, replace the last line with what happened. -->

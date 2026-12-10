# Study with your own assistant

Tell your own Claude what you keep getting wrong. StudyMapper's course graph chooses a few questions, names the earlier idea you're likely missing and gives you the book's words for it; your answers are kept on your computer for the next chat.

StudyMapper calls no model. Your assistant does the talking. Relate runs the Cypher queries and keeps your answers.

## Set it up in Claude Desktop

1. **Add StudyMapper.** From a clone ([Setup and run](../README.md#setup-and-run)), run `uv run --locked python -m studymapper desktop`: it prints the entry for Claude Desktop's settings file and where that file is (Settings > Desktop app > Extensions > Edit config opens it; in older versions, Settings > Developer > Edit Config). On Windows it is `%APPDATA%\Claude\claude_desktop_config.json`, except in the Microsoft Store build: `%LOCALAPPDATA%\Claude-Data\claude_pzs8sxrjxfjjc\claude_desktop_config.json`.

   There is also a one-file extension, [StudyMapper.mcpb](https://github.com/OwenC05/studymapper/raw/main/dist/StudyMapper.mcpb), installed from Settings > Desktop app > Extensions > Advanced settings > Install extension. We can't vouch for it: on Windows, in Claude Desktop 19.9903.0 from the Microsoft Store, its install never finished in our tests, and opening the file does not reach that build.
2. **Add one line** under Settings > Your Claude > Instructions. It applies to all your chats.

   > When I'm stuck on something I'm studying or keep getting it wrong, use StudyMapper first to find the earlier idea I'm missing, then teach me from the book.

3. **Restart Claude Desktop** so it reads the change: quit it fully (on Windows, from the tray icon), then open it.

<!-- check: on 10 December 2026, Claude Desktop 19.9903.0 (Microsoft Store, Windows 11) showed the bundle's preview with its ten tools and "All requirements met", then Install spun with no log line, four times with three variants of the file (as built, python server type, deflated with folder entries). The settings entry from `desktop` is the route the video's session used. -->

**Claude Code**, from the clone's root:

```sh
claude mcp add studymapper -- uv run --locked --directory "$PWD" python -m studymapper mcp
```

## Start a chat

Use a plain chat: in our tests, a Claude Desktop project ran the work in a background thread, with no cards. Say what you keep getting wrong, for example "I keep getting Dijkstra's running time wrong. Can you help me find out why?"

- **You see** each question as a card. After a few, a card names the likely gap and draws the chain back from your topic, with the book's words on each link.
- **To answer,** click an option: Claude Desktop puts its letter in your message box, under its own banner ("Use caution before running this prompt..."); press Enter. Or type the letter.
- **Then** your assistant teaches the gap from the book, has you explain it back, says which key points you covered, and checks you back up the chain.
- **Another day,** ask "What should I study today?". It starts from what was kept.

<!-- check: the picture of the user's own chat goes here once docs/assistant-chat.png is in the repository (the link test fails on a missing file). Its alt text: "A student's chat in Claude Desktop with StudyMapper: questions chosen by the course graph, the gap it named, and the chain back to it in the book's words." -->

## What our test chats showed

Claude Desktop 6.28899 on Windows (Microsoft Store build), Sonnet 5.5 with extended thinking, 10 December. The student was role-played, not real: each answer was one a student without the heap property would choose.

- The Dijkstra sentence above, without the instructions line: Claude's own explanation, no call to StudyMapper, 2 chats of 2. With the line: StudyMapper at once, 1 of 1.
- "Can you use StudyMapper for this?" got it at once, 1 of 1; so did "What should I study today?" without the line, 1 of 1.
- The role-played run: six questions found the heap property, two links back. Claude taught it from Open Data Structures 10.1, then asked for an explanation, recorded as covering 3 of 4 key points; Claude named the missed one. Questions on BinaryHeap and Dijkstra followed. A new chat, "What should I study today?", opened with "Go back to the heap property."

These are a handful of chats, not a rate.

<!-- check: after the user's own session, add what it showed here, a miss included. -->

## Behind each step

Each result's first line names the queries Relate ran, in `studymapper/queries/`:

| Step | Tool | Query | Written to your store |
|---|---|---|---|
| Your topic | `find_concept` | `mcp/find_concept.cypher` | nothing |
| Each question | `next_question`, `answer` | `find_gap_next.cypher`, `mcp/write_search_answer.cypher` | an `Attempt`, with `target`, the topic searched |
| The gap | `answer`, `gap` | `find_gap_result.cypher` | nothing |
| The lesson | `concept`, `passage` | `concept.cypher`, `passage.cypher` | nothing |
| Explaining back | `record_explanation` | `mcp/write_explanation.cypher`, `mcp/write_covers.cypher` | an `Explanation` that `COVERS` the key points your assistant marked |
| The check | `question_on`, `answer` | `mcp/question_on.cypher`, `write_attempts.cypher` | an `Attempt` with no target |
| Another day | `progress` | `mcp/searches.cypher`, `mastery.cypher` | nothing |

`find_gap_next.cypher` picks the question that splits the remaining concepts most evenly. `cypher` reads the graph directly.

`uv run --locked python -m studymapper rehearse` scripts both sides without a model. [Full rehearsal](../tests/rehearsal.txt).

```text
    Likely gap: Heap property (heap-property)
    Questions asked: 6. Concepts in reach: 31.
    Wrong answers behind it: 2. 1 on Heap property; 1 on BinaryHeap.
```

## Where your answers live

- From the bundle: in `my-store`, inside the folder you chose (by default `StudyMapper` in your home folder).
- From a clone: `work/my-store` (git ignores it), copied from `store/example` at the first start, Sam's scripted answers included; yours are under the id `you`.
- Open chats share the store and take turns writing.

StudyMapper's server makes no network requests. Your assistant sends tool results, including your answers, to its own model.

## Limits

- Without the instructions line, your assistant may never call StudyMapper (2 chats of 2 in our tests).
- Your assistant chooses its own words, and it, not a person or a query, marks which key points you covered. The server tells it not to name a gap itself, but cannot force it.
- A lucky right answer rules out everything that concept needs, and can hide a gap.
- 270 of the 373 links are unchecked, both on Dijkstra's chain among them; Claude models, not a person, judged the others. A model wrote the questions.
- One course from two books; a search reaches four links back.
- The test chats were role-played. No real student's session is reported yet.
<!-- check: after the user's session, replace the last line with what happened. -->

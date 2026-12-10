# Write your own course

Start with a copy of [the fractions example](../examples/fractions/). Write the passages in Markdown, list the ideas they teach, and connect each prerequisite to the words that explain it. Add questions and, if you want a trace, an invented student's choices. Checking, building and tracing run locally with the dependencies from the [setup instructions](../README.md#setup-and-run). They need no model or API key.

## Run the fractions example

Run these commands from the root of the clone. The first command checks the source files. If it finds problems, it lists them together with their file and record and exits with status 1.

```sh
uv run --locked python -m studymapper check-course examples/fractions
```

```text
Fractions on a strip: 10 passages, 10 concepts, 10 links, 20 questions, 1 student, 8 answers.
```

The second command checks the folder again and builds a directory store. Choose a new or empty output folder. An existing build can be kept alongside the next one by choosing a different name. The shipped store at `store/example` is protected.

```sh
uv run --locked python -m studymapper build-course examples/fractions --out work/fractions
```

```text
Built work/fractions.
Fractions on a strip: 10 passages, 10 concepts, 10 links, 20 questions, 1 student, 8 answers.
```

Mina's most recent answer was right. The trace picks her last **wrong** answer and counts only evidence through the time of that answer.

```sh
uv run --locked python -m studymapper trace --store work/fractions --student mina
```

```text
Mina is an invented student.
Mina's answer mina-a7 on Adding unlike fractions was wrong.
  A walker covers 1/3 mile, then 1/4 mile. How far is that in twelfths of a mile?
  Chose: 2/12 mile

Following the prerequisite links back from Adding unlike fractions, Mina's own answers point to:
Equivalent fractions
  Two links back. Against it: two wrong answers to its own questions, and two wrong answers to other
  questions that show a misunderstanding of it. For it: no right answers.

The chain, with the passage's words for each link:
  Adding unlike fractions needs Common denominators (uses it)
    "Adding unlike fractions starts by finding a common denominator for the two amounts."
    Passage: unlike-sums
  Common denominators needs Equivalent fractions (uses it)
    "Write equivalent fractions with that denominator to keep both amounts unchanged."
    Passage: common-denominators
```

Add `--attempt mina-a3` to the trace command to look at an earlier answer. At that point Mina had made only one mistake about equivalent fractions, so the trace reports that the evidence is insufficient. An explicit attempt must belong to the named student. Where two wrong answers have the same time, the larger attempt ID in text order breaks the tie.

## Files and fields

Use UTF-8. The course file is one JSON object. Each of the other JSON files holds an array of objects, even when it has only one entry. IDs must be non-empty strings and unique among records of the same kind across the folder. References use those strings exactly. The position of an item in a list supplies its order.

| File or record | Fields |
| --- | --- |
| `course.json` | `id` identifies the course. `title` is its display name. Optional `attribution` credits the source. `modules` lists the modules in teaching order. |
| Each module | `id` identifies the module. `title` names it. `passages` lists its Markdown file paths in teaching order, relative to the course folder. |
| Each `.md` passage | Start with a `# Heading` on its own line. The rest of the file is the text available to quote. The filename without the final `.md` is the passage ID, so use distinct filenames even in different subfolders. The path is stored as its locator. |
| `concepts.json` | `id`, `name` and `summary` give the concept's identifier, display name and short explanation. `passageId` names the passage that introduces it. `quote` gives the words that teach it. List concepts in teaching order. |
| `links.json` | `from` is the concept being taught. `to` is the concept it needs. `kind` is `uses` if the first idea uses the second, or `assumes` if the text expects the reader to know it already. `passageId` and `quote` give the evidence for that link. Each pair appears once. A chain must never lead back to its start. |
| `questions.json` | `id` identifies the question. `concept` names the one concept it tests. `stem` is the question and `reason` explains the answer. `quote` gives the supporting words. Optional `passageId` defaults to the passage that introduces the tested concept. `options` lists at least two choices in display order. |
| Each option | `id` identifies the choice across all questions. `text` is what the student sees. Set `correct` to the JSON value `true` on exactly one option. For a wrong choice, leave it out or use `false`. Every wrong choice needs `misconception` (the belief it suggests) and `about` (the ID of the concept the belief concerns). |
| Optional `students.json` | Each student has an `id`, a display `name`, optional `about` text and a `sessions` list. The shared student loader marks these histories as invented. Omit this file to build just the course and questions. |
| Each session | `id` identifies the session across all students. `startMs` is its start time. `answers` lists its attempts and may be empty. |
| Each answer | `id` identifies the attempt across all sessions. `question` names the question and `option` names the choice made on that question. `atMs` records when the choice was made. StudyMapper reads correctness from the chosen option. |

Times are whole milliseconds since midnight UTC on 1 January 1970. Use non-negative values that fit a signed 64-bit integer. An answer must fall at or after the start of its session.

For example, this entry in `links.json` lets the trace walk from common denominators back to equivalent fractions.

```json
{
  "from": "common-denominators",
  "to": "equivalent-fractions",
  "kind": "uses",
  "passageId": "common-denominators",
  "quote": "Write equivalent fractions with that denominator to keep both amounts unchanged."
}
```

StudyMapper checks each quote against the body of its named passage. It allows differences in spacing, quotation marks and dash width, then stores the passage's original words. A matching quote establishes where the words came from. The teacher judges whether they support the link or answer.

## What you can use with a second course

The commands build the same graph schema and run the same trace query as the shipped course. The trace opens the chosen store read-only. Hand-written links have origin `authored` and status `active`. This format covers prerequisites, multiple-choice questions and answers. The shipped course also has key points, passing mentions and other kinds of relation.

The web page is written for Sam and the shipped graphs course. It has no course picker, upload form or study view for a second course. Use the three commands above to work with your own material.

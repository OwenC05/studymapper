"""A cited tutor pack for one wrong answer. StudyMapper never sends it to a model."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from studymapper.graph import Graph


class ContextError(ValueError):
    """The requested answer has no tutor context."""


def _date(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def _evidence(graph: Graph, student: str, chain: list, as_of: int) -> list:
    # One attempt can test a concept on the chain and point to a different one on it.
    by_attempt = {}
    for concept in chain:
        rows = graph.run_named("evidence", {"student": student, "concept": concept["id"], "asOf": as_of})
        by_attempt.update((row["attempt"], row) for row in rows)

    about = graph.run(
        "MATCH (a:Attempt)-[:CHOSE]->(:Option)-[:SHOWS]->(:Misconception)-[:ABOUT]->(c:Concept) "
        "WHERE a.id IN $attempts RETURN a.id AS attempt, c.name AS name",
        {"attempts": [key for key, row in by_attempt.items() if not row["correct"]]},
    )
    subjects = {row["attempt"]: row["name"] for row in about}
    return [
        {"attempt": row["attempt"], "date": _date(row["atMs"]), "tested": row["testsName"],
         "correct": row["correct"], "about": subjects.get(row["attempt"]), "misconception": row["misconception"]}
        for row in sorted(by_attempt.values(), key=lambda row: (row["atMs"], row["attempt"]))
    ]


def _citation(passage: dict) -> dict:
    from studymapper.cli import BOOKS

    return {"passageId": passage["id"], "book": BOOKS.get(passage["book"], passage["book"]),
            "heading": passage["heading"], "locator": passage["locator"]}


def build(graph: Graph, student: str, attempt: Optional[str] = None) -> dict:
    """Read a wrong answer and its trace at the time it was given, newest wrong answer by default."""
    params = {"student": student}
    condition = ""
    if attempt is not None:
        condition = "AND a.id = $attempt "
        params["attempt"] = attempt
    selected = graph.run(
        "MATCH (s:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question) "
        "MATCH (a)-[:CHOSE]->(o:Option) WHERE NOT a.correct " + condition +
        "RETURN s.name AS name, s.invented AS invented, a.id AS id, a.atMs AS atMs, q.id AS question, "
        "o.id AS chosen ORDER BY atMs DESC, id DESC LIMIT 1", params,
    )
    if not selected:
        if attempt is None:
            raise ContextError(f"No wrong answer for student '{student}'.")
        raise ContextError(f"No wrong answer for student '{student}' with attempt ID '{attempt}'.")
    answer = selected[0]
    rows = graph.run_named("trace", {"student": student, "attempt": answer["id"], "asOf": answer["atMs"],
                                     "excluded": [], "need": 3, "clear": 2})
    if not rows:
        raise ContextError(f"The trace found no concept for attempt '{answer['id']}'.")
    first = rows[0]
    question = graph.run_named("question", {"question": answer["question"]})[0]
    chosen = next(o for o in question["options"] if o["id"] == answer["chosen"])
    right = next(o for o in question["options"] if o["correct"])

    homes = graph.run(
        "MATCH (course:Course)-[:HAS_MODULE]->(:Module)-[:HAS_PASSAGE]->(p:Passage)-[:INTRODUCES]->(c:Concept) "
        "WHERE c.id IN $ids RETURN c.id AS id, c.name AS name, p.id AS passageId, course.id AS course",
        {"ids": first["chain"]},
    )
    home = {row["id"]: row for row in homes}
    chain = [{key: home[c][key] for key in ("id", "name", "passageId")} for c in first["chain"]]
    reread_id = home[first["id"]]["passageId"]
    passage_ids = dict.fromkeys([reread_id] + [link["passageId"] for link in first["links"]])
    passages = {pid: graph.run_named("passage", {"passage": pid})[0] for pid in passage_ids}
    links = [
        {"from": link["from"], "to": link["to"], "kind": link["kind"], "quote": link["quote"],
         **_citation(passages[link["passageId"]])} for link in first["links"]
    ]
    passage = passages[reread_id]
    # Slice the original so the excerpt keeps every space and line break in the source.
    text = passage["text"]
    words = list(re.finditer(r"\S+", text))
    excerpt = text[:words[119].end()] if len(words) > 120 else text
    fields = ("id", "name", "verdict", "hops", "passes", "fails", "hits", "since", "score", "downstream")
    return {
        "student": {"id": student, "name": answer["name"], "invented": answer["invented"]},
        "use": "StudyMapper never sends this pack to a model.",
        "course": home[first["chain"][0]]["course"],
        "attempt": {"id": answer["id"], "atMs": answer["atMs"], "date": _date(answer["atMs"])},
        "question": {"id": question["id"], "stem": question["stem"], "chosen": chosen["text"], "right": right["text"]},
        "concepts": [{key: row[key] for key in fields} for row in rows[:2]],
        "chain": chain, "links": links,
        "answers": _evidence(graph, student, chain, answer["atMs"]),
        "reread": {**_citation(passage), "text": excerpt},
    }


def _source(citation: dict) -> str:
    return f"[{citation['book']}, {citation['heading']}]({citation['locator']}) (`{citation['passageId']}`)"


def _quote(text: str) -> str:
    return "\n".join("> " + line if line else ">" for line in text.splitlines())


def render_markdown(pack: dict) -> str:
    student, question, attempt = pack["student"], pack["question"], pack["attempt"]
    name = student["name"]
    who = f"{name} is an invented student. " if student["invented"] else ""
    lines = [
        f"# Tutor context for {name}", "", who + pack["use"], "",
        f"## Wrong answer on {attempt['date']} UTC (`{attempt['id']}`)", "", question["stem"], "",
        f"- **Chosen option** {question['chosen']}", f"- **Right option** {question['right']}", "",
        "## Concepts in trace order", "",
        "| Concept | Verdict | Right | Wrong | Wrong choices elsewhere | Right since last evidence against | "
        "Score | Net wrong on later concepts |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in pack["concepts"]:
        lines.append(f"| {row['name']} | {row['verdict']} | {row['passes']} | {row['fails']} "
                     f"| {row['hits']} | {row['since']} | {row['score']} | {row['downstream']} |")
    names = {node["id"]: node["name"] for node in pack["chain"]}
    lines.extend(["", "## Chain to the first concept", "", " -> ".join(node["name"] for node in pack["chain"])])
    if not pack["links"]:
        lines.extend(["", "The question tests this concept directly."])
    for link in pack["links"]:
        lines.extend(["", f"**{names[link['from']]}** {link['kind']} **{names[link['to']]}**",
                      "", _quote(link["quote"]), "", _source(link)])
    lines.extend(["", "## Answers that bear on this chain", ""])
    for answer in pack["answers"]:
        result = "Right" if answer["correct"] else "Wrong"
        line = f"- {answer['date']} | {result} | {answer['tested']} (`{answer['attempt']}`)"
        if answer["about"]:
            line += f" | Wrong choice about {answer['about']}. {answer['misconception']}"
        lines.append(line)
    reread = pack["reread"]
    lines.extend(["", "## Passage to reread", "", _source(reread), "", _quote(reread["text"])])
    return "\n".join(lines)


def render_json(pack: dict) -> str:
    return json.dumps(pack, ensure_ascii=False, indent=2)


def sizes(graph: Graph, pack: dict, rendered: Optional[str] = None) -> tuple:
    """Count whitespace-separated words. The pack defaults to its Markdown rendering."""
    passages = graph.run(
        "MATCH (:Course {id: $course})-[:HAS_MODULE]->(m:Module)-[:HAS_PASSAGE]->(p:Passage) "
        "RETURN m.id AS module, p.id AS id, p.text AS text", {"course": pack["course"]},
    )
    cited = {node["passageId"] for node in pack["chain"]} | {link["passageId"] for link in pack["links"]}
    modules = {row["module"] for row in passages if row["id"] in cited}
    course_words = chapter_words = 0
    for row in passages:
        count = len(row["text"].split())
        course_words += count
        if row["module"] in modules:
            chapter_words += count
    if rendered is None:
        rendered = render_markdown(pack)
    return len(rendered.split()), chapter_words, course_words


def _command(args) -> int:
    from studymapper.cli import _store
    from studymapper.graph import Graph
    from studymapper.student import settings

    student = settings()["id"] if args.student is None else args.student
    with Graph(_store(args.store), read_only=True) as graph:
        try:
            pack = build(graph, student, args.attempt)
        except ContextError as error:
            print(error, file=sys.stderr)
            return 1
        rendered = render_json(pack) if args.format == "json" else render_markdown(pack)
        words, chapters, course = sizes(graph, pack, rendered)
    # A blank line closes the final Markdown block quote before the word count.
    print(rendered, end="\n\n")
    print(f"This pack: {words} words. The chapters it draws on: {chapters} words. The whole course: {course} words.")
    return 0


def register(commands) -> None:
    from studymapper.cli import EXAMPLE_STORE

    parser = commands.add_parser("context", help="print a cited tutor pack for a wrong answer, without sending it to a model")
    parser.add_argument("--student", help="student ID (default: the example student, Sam)")
    parser.add_argument("--attempt", help="wrong answer's attempt ID (default: the student's latest wrong answer)")
    parser.add_argument("--format", choices=("md", "json"), default="md", help="pack format (default: md)")
    parser.add_argument("--store", default=str(EXAMPLE_STORE), help="a Relate store folder (default: store/example)")
    parser.set_defaults(func=_command)

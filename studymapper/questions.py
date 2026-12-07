"""Step 4: quiz questions and key points for each concept. The model proposes, code decides what is kept.

For each concept the model writes three multiple-choice questions from the passages that teach it.
Each wrong option is the answer a student with one particular misunderstanding would choose, and the
model says what that misunderstanding is about: this concept, or one of the earlier concepts the map
links it to (a closed list). A wrong choice is then evidence the graph can use on its own: the option
SHOWS a Misconception that is ABOUT a concept, so the trace back can count it with no model at run time.

The model also lists the key points a student's own explanation of the concept should contain, for
the study loop to mark an explanation against.

Code keeps a question only with a right answer and at least two distinct wrong options, each with its
misunderstanding; it keeps a point only when its quote is found word for word in the passage it names.
The options are put in an order fixed by the question's id, so the right answer is not always first.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from studymapper import model
from studymapper.extract import ConceptMap, Concept, _concept_line, _passage_block, span
from studymapper.ingest import Course, Passage, find_quote

QUESTIONS_PER_CONCEPT = 3

QUESTIONS_SYSTEM = (
    "You write quiz questions for a course, from its textbook passages. Each question tests whether a "
    "student understands one concept as the passages teach it, and each wrong option is the answer a "
    "student with one particular misunderstanding would choose. Work only from the passages you are "
    "given, and copy quotes exactly."
)

QUESTIONS_TASK = """Write 3 multiple-choice questions that test whether a student understands this concept as these passages teach it. Each should need understanding, not memory of the wording: ask what an operation does to a given input, why a step is needed, what a property guarantees, what something costs, or which choice fits a situation. Someone who has read only these passages must be able to answer it, and the three should test different things.

Give each question its right answer and 3 wrong options. Write each wrong option as the answer a student would choose because of one specific misunderstanding, and state the misunderstanding in a short sentence about what that student believes (for example: "believes a heap keeps all its elements in sorted order"). Say what the misunderstanding is about: this concept, or one of the earlier concepts it builds on, listed above. When a wrong answer comes from not understanding an earlier concept, name that one. Keep the four options alike in length and form, so the right one does not stand out, and do not use "all of the above" or "none of the above".

For each question give the reason the right answer is right, in one or two sentences; the id of the passage that supports it; and a quote, one sentence or less, copied exactly, character for character, from that passage, that supports it.

Then give 2 to 4 key points that a student's own explanation of this concept should contain: each one sentence in plain words, with the id of the passage that states it and a quote, one sentence or less, copied exactly, character for character, from that passage."""


@dataclass
class Option:
    id: str
    text: str
    correct: bool
    position: int  # 1 to 4, the order the student sees
    misconception: Optional[str] = None  # for a wrong option, what a student who chooses it believes
    about: Optional[str] = None  # ...and the concept that belief is about


@dataclass
class Question:
    id: str
    concept: str  # the concept it tests
    position: int  # 1 to 3 within the concept
    stem: str
    options: List[Option]
    reason: str  # why the right answer is right
    passage_id: str
    quote: Optional[str]  # the passage's own words, or None if the proposed quote was not found


@dataclass
class Point:
    id: str
    concept: str
    position: int
    text: str
    passage_id: str
    quote: str  # the passage's own words


@dataclass
class QuestionSet:
    questions: List[Question] = field(default_factory=list)
    points: List[Point] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)  # what code refused, and why


def builds_on(cmap: ConceptMap, concept: Concept) -> List[Concept]:
    """The earlier concepts the map links this one to, in course order.

    Every link step 2 made counts, a rejected one included: a check changes a link's status, not
    what was extracted, so a later check does not make this step's recordings stale.
    """
    targets = {l.target for l in cmap.links if l.source == concept.id}
    return [c for c in cmap.concepts if c.id in targets]


def teaching_passages(course: Course, cmap: ConceptMap) -> Dict[str, List[Passage]]:
    """The passages that teach each concept, as steps 2 and 3 were shown them."""
    introducing: Dict[str, int] = {}
    for concept in cmap.concepts:
        introducing[concept.passage_id] = introducing.get(concept.passage_id, 0) + 1
    modules = {m.id: m for m in course.modules}
    return {c.id: span(modules[c.module_id], c, introducing) for c in cmap.concepts}


def questions_request(course: Course, concept: Concept, passages: List[Passage],
                      earlier: List[Concept]) -> model.Request:
    lines = [f"Course: {course.title}", "", f"Concept: {concept.name} ({concept.id}). {concept.summary}",
             "", "The passages that teach it:", ""]
    for passage in passages:
        lines += _passage_block(passage)
    if earlier:
        lines.append("The earlier concepts it builds on, as the course's concept map has them:")
        lines += [_concept_line(c) for c in earlier]
    else:
        lines.append("It builds on no earlier concept in the course's concept map.")
    lines += ["", QUESTIONS_TASK]
    about = [concept.id] + [c.id for c in earlier]
    where = [p.id for p in passages]
    schema = {
        "type": "object",
        "properties": {
            "questions": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "stem": {"type": "string"},
                    "answer": {"type": "string"},
                    "distractors": {"type": "array", "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "misconception": {"type": "string"},
                            "about": {"type": "string", "enum": about},
                        },
                        "required": ["text", "misconception", "about"],
                        "additionalProperties": False,
                    }},
                    "reason": {"type": "string"},
                    "passageId": {"type": "string", "enum": where},
                    "quote": {"type": "string"},
                },
                "required": ["stem", "answer", "distractors", "reason", "passageId", "quote"],
                "additionalProperties": False,
            }},
            "points": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "passageId": {"type": "string", "enum": where},
                    "quote": {"type": "string"},
                },
                "required": ["text", "passageId", "quote"],
                "additionalProperties": False,
            }},
        },
        "required": ["questions", "points"],
        "additionalProperties": False,
    }
    return model.Request("questions", concept.id, QUESTIONS_SYSTEM, "\n".join(lines), schema)


def _order(question_id: str, count: int) -> List[int]:
    """A fixed shuffle of range(count) for one question (the same on every machine and every run)."""
    seed = int(hashlib.sha256(question_id.encode("utf-8")).hexdigest()[:16], 16)
    order = list(range(count))
    random.Random(seed).shuffle(order)
    return order


def _same(a: str, b: str) -> bool:
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


def check(concept: Concept, passages: List[Passage], allowed: List[str], output: Dict[str, Any],
          result: QuestionSet) -> None:
    """Keep what checks out of one concept's answer, and note what is refused."""
    shown = {p.id: p for p in passages}
    kept = 0
    for proposal in output.get("questions", []):
        if kept == QUESTIONS_PER_CONCEPT:
            break
        stem, answer = proposal["stem"].strip(), proposal["answer"].strip()
        label = f"question {concept.id} #{kept + 1}"
        if not stem or not answer:
            result.notes.append(f"{label}: refused, no question or no answer")
            continue
        wrong: List[Dict[str, str]] = []
        for d in proposal["distractors"]:
            text, belief = d["text"].strip(), d["misconception"].strip()
            if not text or not belief or d["about"] not in allowed:
                continue
            if _same(text, answer) or any(_same(text, w["text"]) for w in wrong):
                continue
            wrong.append({"text": text, "misconception": belief, "about": d["about"]})
        if len(wrong) < 2:
            result.notes.append(f"{label}: refused, fewer than two distinct wrong options with a misunderstanding")
            continue
        wrong = wrong[:3]
        kept += 1
        qid = f"{concept.id}-q{kept}"
        where = proposal["passageId"]
        quote = find_quote(shown[where].text, proposal["quote"]) if where in shown else None
        if quote is None:
            result.notes.append(f"{label}: its reason's quote is not in {where}, kept without a quote")
        choices = [{"text": answer, "correct": True}] + [dict(w, correct=False) for w in wrong]
        options = []
        for position, index in enumerate(_order(qid, len(choices)), start=1):
            choice = choices[index]
            options.append(Option(f"{qid}-{'abcd'[position - 1]}", choice["text"], choice["correct"], position,
                                  choice.get("misconception"), choice.get("about")))
        result.questions.append(Question(qid, concept.id, kept, stem, options, proposal["reason"].strip(),
                                         where, quote))
    if kept < QUESTIONS_PER_CONCEPT:
        result.notes.append(f"concept {concept.id}: {kept} questions kept")

    number = 0
    for proposal in output.get("points", []):
        where = proposal["passageId"]
        quote = find_quote(shown[where].text, proposal["quote"]) if where in shown else None
        if quote is None:
            result.notes.append(f"point {concept.id}: refused, its quote is not in {where}")
            continue
        number += 1
        result.points.append(Point(f"{concept.id}-p{number}", concept.id, number, proposal["text"].strip(),
                                   where, quote))


def build_questions(course: Course, cmap: ConceptMap, client: Optional[Any] = None,
                    root: Path = model.RECORDINGS_DIR, workers: int = 4, log=print,
                    only: Optional[List[str]] = None) -> QuestionSet:
    """Run (with a client) or replay (without one) step 4 for every concept, or for those in ``only``."""
    taught = teaching_passages(course, cmap)
    concepts = [c for c in cmap.concepts if only is None or c.id in only]
    earlier = {c.id: builds_on(cmap, c) for c in concepts}
    requests = [questions_request(course, c, taught[c.id], earlier[c.id]) for c in concepts]
    asked: List[str] = []

    def ask(request: model.Request) -> Dict[str, Any]:
        if client is not None and not model.is_recorded(request, root):
            asked.append(request.key)
        return model.answer(request, client, root)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        outputs = list(pool.map(ask, requests))
    log(f"  question answers: {len(requests)}, of which {len(asked)} new and {len(requests) - len(asked)} "
        f"replayed from {root}")

    result = QuestionSet()
    for concept, output in zip(concepts, outputs):
        allowed = [concept.id] + [c.id for c in earlier[concept.id]]
        check(concept, taught[concept.id], allowed, output, result)
    log(f"  questions kept: {len(result.questions)}; key points kept: {len(result.points)}; "
        f"refused or changed by code: {len(result.notes)}")
    return result


def as_rows(result: QuestionSet) -> Dict[str, List[Dict[str, Any]]]:
    """Parameters for queries/write_questions, write_options, write_misconceptions and write_points."""
    return {
        "questions": [{"id": q.id, "concept": q.concept, "position": q.position, "stem": q.stem,
                       "reason": q.reason, "passageId": q.passage_id, "quote": q.quote} for q in result.questions],
        "options": [{"id": o.id, "question": q.id, "text": o.text, "correct": o.correct, "position": o.position}
                    for q in result.questions for o in q.options],
        "misconceptions": [{"id": f"{o.id}-m", "option": o.id, "text": o.misconception, "about": o.about}
                           for q in result.questions for o in q.options if not o.correct],
        "points": [{"id": p.id, "concept": p.concept, "position": p.position, "text": p.text,
                    "passageId": p.passage_id, "quote": p.quote} for p in result.points],
    }

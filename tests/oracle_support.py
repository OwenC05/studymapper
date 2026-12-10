"""Small invented courses used by the trace oracle and its failure reducer."""

import tempfile
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from studymapper.build import WORK_DIR, load_map, load_questions, load_student
from studymapper.extract import Concept, ConceptMap, Link
from studymapper.graph import SCHEMA_FILE, Graph
from studymapper.ingest import Course, Module, Passage, load_course
from studymapper.questions import Option, Question, QuestionSet


@dataclass
class Answer:
    id: str
    student: str
    session: str
    question: Question
    option: Option
    time: int


@dataclass
class Fixture:
    names: dict
    links: list
    questions: list
    answers: list


def question(concept, number, wrong_targets, right_position):
    """Four choices, with the right one at the given position (0 to 3)."""
    qid = f"{concept}-q{number}"
    targets = list(wrong_targets)
    targets.insert(right_position, None)
    options = [
        Option(f"{qid}-o{i}", f"Choice {i}", about is None, i,
               misconception=f"Mistake about {about}" if about is not None else None, about=about)
        for i, about in enumerate(targets, 1)
    ]
    return Question(qid, concept, number, f"Question {number} on {concept}", options,
                    "From the lesson.", f"p-{concept}", None)


def random_course(rng):
    ids = [f"c{i}" for i in range(rng.randint(6, 14))]
    rng.shuffle(ids)  # introduction order is independent of lexical order
    names = {cid: f"Concept {cid}" for cid in ids}
    links = []
    questions = []
    for i, cid in enumerate(ids):
        earlier = []
        for j, target in enumerate(ids[:i]):
            if rng.random() < (0.77 if j == i - 1 else 0.22):
                earlier.append(target)
                links.append(Link(cid, target, rng.choice(["uses", "assumes"]), f"p-{cid}",
                                  f"{cid} needs {target}.", rng.choice(["extracted", "reviewed"]),
                                  "rejected" if rng.random() < 0.17 else "active"))
        for number in (1, 2):
            wrong_targets = [cid, rng.choice(earlier or [cid]), rng.choice([cid] + earlier)]
            questions.append(question(cid, number, wrong_targets, rng.randrange(4)))
    rng.shuffle(links)

    answers = []
    for student_index in range(5):
        student = f"s{student_index}"
        length = rng.randint(5, 40)
        sessions = rng.randint(2, 4)
        time = 1000
        for i in range(length):
            # Both ends have distinct times, so an interior cutoff always omits a later answer.
            time += rng.randint(1, 3) if i in (1, length - 1) else rng.choice([0, 0, 1, 2, 3])
            q = rng.choice(questions)
            right = i > 0 and rng.random() < 0.48
            option = rng.choice([o for o in q.options if o.correct == right])
            session = f"{student}-session{i * sessions // length}"
            answers.append(Answer(f"{student}-a{i}", student, session, q, option, time))
    return Fixture(names, links, questions, answers)


def trace_parameters(rng, course):
    by_student = defaultdict(list)
    for answer in course.answers:
        by_student[answer.student].append(answer)
    edge_ids = [f"{link.source}>{link.target}" for link in course.links]
    for student, answers in by_student.items():
        seen = set()
        while len(seen) < 5:
            index = rng.randint(max(1, len(answers) // 4), min(len(answers) - 2, 3 * len(answers) // 4))
            cutoff = answers[index].time
            anchor = rng.choice([a for a in answers if a.time <= cutoff and not a.option.correct])
            cuts = rng.sample(edge_ids, rng.randint(0, min(3, len(edge_ids))))
            need, clear = rng.randint(1, 4), rng.randint(1, 3)
            key = (anchor.id, cutoff, frozenset(cuts), need, clear)
            if key in seen:
                continue
            seen.add(key)
            yield {"student": student, "attempt": anchor.id, "asOf": cutoff, "excluded": cuts,
                   "need": need, "clear": clear}


def write_course(graph, fixture):
    """Use the production schema and loaders. The oracle reads only the fixture."""
    graph.run_script(SCHEMA_FILE.read_text(encoding="utf-8"))
    passages = []
    concepts = []
    for position, (cid, name) in enumerate(fixture.names.items(), 1):
        pid = f"p-{cid}"
        words = [name] + [link.quote for link in fixture.links if link.source == cid]
        passages.append(Passage(pid, name, " ".join(words), position, pid))
        concepts.append(Concept(cid, name, name, "module", pid, name, position))
    module = Module("module", "Lessons", 1, passages=passages)
    load_course(graph, Course("course", "Invented course", "", [module]))
    load_map(graph, ConceptMap(concepts=concepts, links=fixture.links))
    load_questions(graph, QuestionSet(questions=fixture.questions))

    by_student = defaultdict(list)
    for answer in fixture.answers:
        by_student[answer.student].append(answer)
    for student, answers in by_student.items():
        starts = {}
        attempts = []
        for a in answers:
            starts[a.session] = min(a.time, starts.get(a.session, a.time))
            attempts.append({"id": a.id, "session": a.session, "question": a.question.id,
                             "option": a.option.id, "correct": a.option.correct, "atMs": a.time})
        load_student(graph, {"student": {"id": student, "name": student, "about": "Invented."},
                             "sessions": [{"id": sid, "startMs": t} for sid, t in starts.items()],
                             "attempts": attempts})


@contextmanager
def stored_course(fixture):
    WORK_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="trace-oracle-", dir=WORK_DIR) as temp:
        with Graph(Path(temp) / "course", read_only=False) as graph:
            write_course(graph, fixture)
            yield graph

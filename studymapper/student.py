"""Sam, an invented student, made by a seeded script so that the example has answers to trace.

The settings are in data/student/sam.json. Sam works through the course in order, one session per
module, answering the first two questions on each concept the module introduces, then sits a review.
The script plants one gap: a concept Sam never understood. Sam guesses on its questions and does
worse on the concepts that build on it, the closer the worse; everywhere else Sam is right most of the
time, with careless slips. When the gap is behind a wrong answer, Sam usually picks an option whose
misunderstanding is about the gap or a concept between it and the question.

The store holds Sam's answers and nothing else from this file: the trace back is never told the gap.
"""

from __future__ import annotations

import datetime
import json
import random
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional

from studymapper.extract import ConceptMap
from studymapper.questions import Option, Question, QuestionSet

REPO_DIR = Path(__file__).resolve().parent.parent
SETTINGS = REPO_DIR / "data" / "student" / "sam.json"


def settings(path: Path = SETTINGS) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def steps_to(cmap: ConceptMap, gap: str) -> Dict[str, int]:
    """For each concept that builds on ``gap``, how many prerequisite links in use lead from it to the gap."""
    needed_by: Dict[str, List[str]] = {}
    for link in cmap.links:
        if link.status == "active":
            needed_by.setdefault(link.target, []).append(link.source)
    steps = {gap: 0}
    queue = deque([gap])
    while queue:
        here = queue.popleft()
        for later in needed_by.get(here, []):
            if later not in steps:
                steps[later] = steps[here] + 1
                queue.append(later)
    return steps


def _ms(moment: datetime.datetime) -> int:
    return int(moment.timestamp() * 1000)


def invent(cmap: ConceptMap, qset: QuestionSet, spec: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Sam's sessions and answers: the same on every run for the same settings, map and questions."""
    spec = spec or settings()
    rng = random.Random(spec["seed"])
    steps = steps_to(cmap, spec["gap"])
    chance = spec["chanceRight"]
    after_gap: List[float] = chance["afterGap"]
    by_concept: Dict[str, List[Question]] = {}
    for question in qset.questions:
        by_concept.setdefault(question.concept, []).append(question)
    questions = {q.id: q for q in qset.questions}

    def behind(question: Question) -> Optional[int]:
        """How many links lead from the question's concept to the gap, when the gap is behind it."""
        d = steps.get(question.concept)
        return d if d is not None and d <= len(after_gap) else None

    def wrong_option(question: Question) -> Option:
        wrong = [o for o in question.options if not o.correct]
        d = behind(question)
        if d is not None:
            # An option whose misunderstanding is about the gap, or about a concept between it and this one.
            nearer = [o for o in wrong if o.about in steps and steps[o.about] <= max(d - 1, 0)]
            if nearer and rng.random() < spec["chanceGapOption"]:
                return rng.choice(nearer)
        return rng.choice(wrong)

    def answer(question: Question) -> Option:
        d = behind(question)
        right = chance["known"] if d is None else (chance["gap"] if d == 0 else after_gap[d - 1])
        if rng.random() < right:
            return next(o for o in question.options if o.correct)
        return wrong_option(question)

    start = datetime.datetime.fromisoformat(spec["firstSession"].replace("Z", "+00:00"))
    sessions: List[Dict[str, Any]] = []
    attempts: List[Dict[str, Any]] = []

    def sit(asked: List[Question], last_wrong: Optional[Question] = None) -> None:
        number = len(sessions) + 1
        begins = start + datetime.timedelta(days=spec["daysBetweenSessions"] * (number - 1),
                                            hours=rng.randint(0, 3))
        session = {"id": f"{spec['id']}-s{number:02d}", "startMs": _ms(begins)}
        sessions.append(session)
        moment = begins
        for question in asked + ([last_wrong] if last_wrong else []):
            moment += datetime.timedelta(minutes=rng.randint(1, 3), seconds=rng.randint(0, 59))
            option = wrong_option(question) if question is last_wrong else answer(question)
            attempts.append({"id": f"{spec['id']}-a{len(attempts) + 1:03d}", "session": session["id"],
                             "question": question.id, "option": option.id, "correct": option.correct,
                             "atMs": _ms(moment)})

    concepts = sorted(cmap.concepts, key=lambda c: c.position)
    modules: List[str] = []
    for concept in concepts:
        if concept.module_id not in modules:
            modules.append(concept.module_id)
    per_concept = spec["questionsPerConcept"]
    for module in modules:
        sit([q for c in concepts if c.module_id == module for q in by_concept.get(c.id, [])[:per_concept]])

    # The review: the next question on the gap and on each concept near after it, and on as many others.
    review = spec["review"]
    near = [c.id for c in concepts if steps.get(c.id, len(concepts)) <= review["stepsAfterGap"]]
    others = [c.id for c in concepts if c.id not in near]
    drawn = near + rng.sample(others, min(len(near), len(others)))
    asked = [by_concept[c][per_concept] for c in drawn if len(by_concept.get(c, [])) > per_concept]
    rng.shuffle(asked)
    # Then the scripted last answer, the one the demo opens on: wrong, picked as any wrong answer is.
    sit(asked, last_wrong=questions[review["lastQuestion"]])
    return {"student": {"id": spec["id"], "name": spec["name"], "about": spec["about"]},
            "sessions": sessions, "attempts": attempts}

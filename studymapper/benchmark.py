"""How often the trace names a planted gap, against two methods that never walk the prerequisite links.

``python -m studymapper benchmark`` runs it. There is no model, no key and no network, and every run
gives the same figures: each choice below is drawn from a seeded generator.

The students. For each concept of the map with a question two or three links after it, one invented
student is made with ``student.invent`` (the script that made Sam): the gap is planted on that concept,
the answers keep the chances in data/student/sam.json, and the last answer is a scripted wrong one to
a question two or three links after the gap. All the students are written into one copy of
store/example under work/benchmark/, and the trace runs on each exactly as ``python -m studymapper
demo`` runs it: the same ``$need`` and ``$clear``, nothing excluded, and the time of the last answer as
``$asOf``. A student counts as found when the first suspect is the planted gap.

The baselines never read a REQUIRES link: the concept with the most wrong answers, and a search of the
passages with the words of the last wrong question. See ``blame_most_mistakes`` and ``blame_by_search``.

The other runs: students with no gap, and students cut off before any answer about their gap exists
(the right result is to decline); one link cut on the chain to the gap; and the trace reading a map
that is not the one the students were made from.

Three further cases were added after the main one's first run came out level with counting each wrong
option's misunderstanding: two gaps, wrong options with no label, and wrong options drawn at random. They
use the same map, which the students are made from. See ``run_cases``. The trace's rule was changed after
that run too: its threshold, how right answers clear a concept, and its ranking.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import random
import re
import shutil
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from studymapper import extract, questions, second_students, student
from studymapper.build import EXAMPLE_STORE, SOURCES_DIR, WORK_DIR, load_student
from studymapper.graph import Graph
from studymapper.ingest import read_course

REPO_DIR = Path(__file__).resolve().parent.parent
RESULTS_FILE = REPO_DIR / "data" / "benchmark" / "results.json"
BENCHMARK_DIR = WORK_DIR / "benchmark"

SEED = 20261211  # every draw below is made from this and a name, so a change to one draw leaves the others alone
DISTANCES = (2, 3)  # the last question is this many links after the gap
NEED, CLEAR = 3, 2  # the trace's $need and $clear, the demo's values; the counts below need NEED wrong answers too
SEARCH_PASSAGES = 10  # how many of the best-matching passages the text search with the record looks at
REMOVED = 0.10  # the share of links left out of the map in the runs on another map
REMOVAL_DRAWS = 5  # how many such random draws
TRACE_REACH = 4  # the trace follows at most this many links back (trace.cypher)
SEARCH_SENSITIVITY = (5, 10, 20, 40)  # the same baseline with other numbers of passages, to show the choice of 10 is not what limits it
SHARD_SIZE = 20  # students to a copy of the store

Rows = List[Dict[str, Any]]


def wilson(k: int, n: int) -> List[float]:
    """The Wilson interval of tools/review.py (95%, rounded to three places), the one the link checks use."""
    module = sys.modules.get("studymapper_review_tool")
    if module is None:
        spec = importlib.util.spec_from_file_location("studymapper_review_tool", REPO_DIR / "tools" / "review.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["studymapper_review_tool"] = module
        spec.loader.exec_module(module)
    return module.wilson(k, n)


def figure(k: int, n: int) -> Dict[str, Any]:
    """A count out of ``n`` with its 95% Wilson interval."""
    return {"count": k, "of": n, "wilson95": [low + 0.0 for low in wilson(k, n)] if n else None}  # + 0.0: no -0.0


def percent(k: int, n: int) -> str:
    """'62%' as the README gives it: Python's round, which takes a tie to the even number."""
    return f"{round(100 * k / n)}%"


def rng_for(*name: Any) -> random.Random:
    """A generator for one named draw; a string seed gives the same stream on every machine."""
    return random.Random(":".join(str(part) for part in (SEED, *name)))


# --- The students ---------------------------------------------------------------------------------


def plan_students(cmap: extract.ConceptMap, qset: questions.QuestionSet) -> Rows:
    """For each concept that has a question two or three links after it, the student to make for it.

    The last question is drawn from the questions on those concepts, the concept first and then one of
    its questions, so each concept after the gap is as likely as any other. Gaps run in course order.
    """
    by_concept: Dict[str, List[str]] = defaultdict(list)
    for question in qset.questions:
        by_concept[question.concept].append(question.id)
    out: Rows = []
    for concept in sorted(cmap.concepts, key=lambda c: c.position):
        steps = student.steps_to(cmap, concept.id)
        after = sorted(c for c, d in steps.items() if d in DISTANCES and by_concept.get(c))
        if not after:
            continue
        draw = rng_for("student", concept.id)
        asked = draw.choice(after)
        out.append({"gap": concept.id, "distance": steps[asked], "concept": asked,
                    "question": draw.choice(sorted(by_concept[asked])), "seed": draw.randrange(2 ** 31)})
    return out


def student_spec(entry: Dict[str, Any], prefix: str, with_gap: bool = True) -> Dict[str, Any]:
    """Sam's settings with this student's id, seed, gap and last question.

    A student with no gap keeps the gap concept only to shape the last session (the questions on it and
    on the concepts after it are asked, as for the others); every chance of a right answer is the 'known'
    one, and no wrong answer is drawn towards the gap.
    """
    spec = copy.deepcopy(student.settings())
    spec.update({"id": f"{prefix}-{entry['gap']}", "name": f"{prefix} {entry['gap']}", "seed": entry["seed"],
                 "gap": entry["gap"],
                 "about": "Invented for the benchmark (studymapper/benchmark.py): a script wrote every answer."})
    spec["review"]["lastQuestion"] = entry["question"]
    if not with_gap:
        known = spec["chanceRight"]["known"]
        spec["chanceRight"] = {"known": known, "gap": known, "afterGap": [known] * len(spec["chanceRight"]["afterGap"])}
        spec["chanceGapOption"] = 0.0
    return spec


def thinner(cmap: extract.ConceptMap, share: float, draw: str) -> Tuple[extract.ConceptMap, List[str]]:
    """The map with a random share of its links in use set aside, and those links as 'from>to' (the
    form the trace's ``$excluded`` takes)."""
    active = sorted((l.source, l.target) for l in cmap.links if l.status == "active")
    gone = rng_for(draw).sample(active, round(share * len(active)))
    pairs = set(gone)
    thin = copy.deepcopy(cmap)
    for link in thin.links:
        if (link.source, link.target) in pairs:
            link.status = "rejected"
    return thin, sorted(f"{a}>{b}" for a, b in gone)


# --- The trace and the baselines ------------------------------------------------------------------


def diagnose(graph: Graph, who: str, attempt: Dict[str, Any], as_of: int, excluded: Sequence[str] = ()) -> Rows:
    """queries/trace.cypher, with the parameters cmd_demo gives it."""
    return graph.run_named("trace", {"student": who, "attempt": attempt["id"], "asOf": as_of,
                                     "excluded": list(excluded), "need": NEED, "clear": CLEAR})


def first_suspect(rows: Rows) -> Optional[Dict[str, Any]]:
    """The diagnosis: the first suspect, or None when no concept has enough answers against it."""
    return rows[0] if rows and rows[0]["verdict"] == "suspect" else None


class Course:
    """What the baselines may use: the concepts in course order, each question's concept, and what each
    wrong option says it is about. Not a single REQUIRES link."""

    def __init__(self, cmap: extract.ConceptMap, qset: questions.QuestionSet) -> None:
        self.position = {c.id: c.position for c in cmap.concepts}
        self.concept = {q.id: q.concept for q in qset.questions}
        self.stem = {q.id: q.stem for q in qset.questions}
        self.about = {o.id: o.about for q in qset.questions for o in q.options if not o.correct}


def count_mistakes(course: Course, attempts: Rows, as_of: int, by_misunderstanding: bool) -> Dict[str, int]:
    """The wrong answers in the record up to ``as_of``, counted against a concept each.

    Plain: a wrong answer counts against the concept its question tests. By misunderstanding: it counts
    against the concept its chosen option's misunderstanding is about (that label can name a concept
    earlier than the one tested, and the question writer was limited to the concepts the map links the
    tested one to when it chose it, so this form leans on the map, though it never walks a link).
    """
    wrong: Dict[str, int] = defaultdict(int)
    for a in attempts:
        if a["atMs"] <= as_of and not a["correct"]:
            wrong[course.about[a["option"]] if by_misunderstanding else course.concept[a["question"]]] += 1
    return wrong


def blame_most_mistakes(course: Course, attempts: Rows, as_of: int, by_misunderstanding: bool) -> Optional[str]:
    """Baseline (a): the concept with the most wrong answers in the record up to ``as_of``.

    A concept needs at least NEED wrong answers, the trace's ``$need``; a tie goes to the earlier concept in
    the course, then to the smaller id. With no such concept the baseline names nothing.
    """
    wrong = count_mistakes(course, attempts, as_of, by_misunderstanding)
    ranked = sorted(wrong, key=lambda c: (-wrong[c], course.position[c], c))
    return ranked[0] if ranked and wrong[ranked[0]] >= NEED else None


def tied_for_most(course: Course, attempts: Rows, as_of: int, concept: str) -> bool:
    """Whether ``concept`` shares the highest count of plain wrong answers with another concept, so that
    baseline (a)'s tie rule, not the counts, decides between them."""
    wrong = count_mistakes(course, attempts, as_of, False)
    top = max(wrong.values(), default=0)
    return wrong.get(concept, 0) == top and sum(v == top for v in wrong.values()) > 1


SEARCH = ("CALL db.index.fulltext.queryNodes('passage_text', $words) YIELD node, score "
          "RETURN node.id AS id, score ORDER BY score DESC, id LIMIT $k")
INTRODUCES = "MATCH (p:Passage)-[:INTRODUCES]->(c:Concept) RETURN p.id AS passage, c.id AS concept"
SEARCH_DEPTH = max(SEARCH_SENSITIVITY) + 5  # passages fetched for a stem; the baselines read the first ``k``


def search_words(stem: str) -> str:
    """The stem as the index takes it: lower-case words and numbers (it refuses brackets and quotes)."""
    return " ".join(re.findall(r"[a-z0-9]+", stem.lower()))


class Searcher:
    """Relate's full-text index on the passages (``passage_text``), searched with the words of a question's stem.

    The ids of the best-matching passages, best first. Scores are rounded to six places before ties go
    to the smaller id, so no machine's last digit reorders two passages. Each stem is searched once.
    """

    def __init__(self, graph: Graph) -> None:
        self.graph = graph
        self.cache: Dict[str, List[str]] = {}
        self.introduces: Dict[str, List[str]] = defaultdict(list)  # a passage to the concepts it introduces
        for r in graph.run(INTRODUCES):
            self.introduces[r["passage"]].append(r["concept"])

    def best(self, stem: str, k: int) -> List[str]:
        if stem not in self.cache:
            rows = self.graph.run(SEARCH, {"words": search_words(stem), "k": SEARCH_DEPTH})
            self.cache[stem] = [r["id"] for r in sorted(rows, key=lambda r: (-round(r["score"], 6), r["id"]))]
        return self.cache[stem][:k]


def blame_by_search(searcher: Searcher, course: Course, attempt: Dict[str, Any], attempts: Rows, as_of: int,
                    k: int = SEARCH_PASSAGES) -> Dict[str, Any]:
    """Baseline (b), the text search, in two forms. Both search the passages with the words of the stem
    of the last wrong question, and neither reads a REQUIRES link.

    ``top``: the concept the best-matching passage introduces; a passage that introduces several gives
    the earliest in the course. ``topAny`` lists all of them, for the run that credits the passage with
    every concept it introduces.

    ``withRecord``, the fairer form: the concepts the ``k`` best-matching passages introduce, and the
    concept the question tests, are the candidates, and the one with the most wrong answers to its own
    questions in the record up to ``as_of`` is blamed, if it has at least NEED (the trace's ``$need``).
    A tie goes to the earlier concept in the course, as in baseline (a). So it has what the trace has,
    the question's words, the concept asked and the record, except the links. ``candidates`` are the
    concepts it chose from.
    """
    asked = course.concept[attempt["question"]]
    found = searcher.best(course.stem[attempt["question"]], k)
    top = sorted(searcher.introduces.get(found[0], []), key=lambda c: course.position[c]) if found else []
    candidates = {asked} | {c for passage in found for c in searcher.introduces.get(passage, [])}
    wrong: Dict[str, int] = defaultdict(int)
    for a in attempts:
        if a["atMs"] <= as_of and not a["correct"]:
            wrong[course.concept[a["question"]]] += 1
    ranked = sorted(candidates, key=lambda c: (-wrong[c], course.position[c], c))
    return {"top": top[0] if top else None, "topAny": top, "candidates": candidates,
            "withRecord": ranked[0] if wrong[ranked[0]] >= NEED else None}


# --- One student ----------------------------------------------------------------------------------


def evidence_start(course: Course, attempts: Rows, concept: str) -> Optional[int]:
    """When the first answer that counts for or against ``concept`` was given, as the trace counts them:
    an answer to one of its own questions, or a wrong option on another question that shows a
    misunderstanding about it."""
    times = [a["atMs"] for a in attempts
             if course.concept[a["question"]] == concept
             or (not a["correct"] and course.about[a["option"]] == concept)]
    return min(times) if times else None


def reachable(links: Dict[str, List[str]], start: str, goal: str, out: Set[str]) -> bool:
    """Whether ``goal`` is within TRACE_REACH links of ``start`` along ``links`` (a concept to the ones it
    requires), leaving out the links in ``out`` as 'from>to'."""
    seen, queue = {start}, deque([(start, 0)])
    while queue:
        here, depth = queue.popleft()
        if here == goal:
            return True
        if depth == TRACE_REACH:
            continue
        for there in links.get(here, []):
            if there not in seen and f"{here}>{there}" not in out:
                seen.add(there)
                queue.append((there, depth + 1))
    return False


def last_wrong(attempts: Rows) -> Dict[str, Any]:
    """The last answer that was wrong, which the demo and the benchmark trace from."""
    return next(a for a in reversed(attempts) if not a["correct"])


def outcome(rows: Rows, gap: Optional[str]) -> Dict[str, Any]:
    """What the trace said: the concept named (or None), how many links back it is, and, for the gap, its place."""
    top = first_suspect(rows)
    row = {"named": top["id"] if top else None, "hops": top["hops"] if top else None,
           "namedEvidence": [top["passes"], top["fails"], top["hits"]] if top else None}
    if gap is not None:
        mine = next((n for n, r in enumerate(rows) if r["id"] == gap), None)
        row["gapRank"] = None if mine is None else mine + 1
        row["gapVerdict"] = None if mine is None else rows[mine]["verdict"]
        row["gapEvidence"] = None if mine is None else [rows[mine]["passes"], rows[mine]["fails"], rows[mine]["hits"]]
    return row


# --- The cases where the walk should matter --------------------------------------------------------
#
# Added after the main case's first run came out level: with the rule the trace had then, counting what
# each wrong option's misunderstanding is about found as many planted gaps as the trace. Each case takes
# away something that count relies on. The map, the questions, the trace and $need are the main case's, and
# so are the gap and last question of each student.


def plan_two_gaps(cmap: extract.ConceptMap, plan: Rows) -> Rows:
    """The main case's students again, each with a second gap that is not behind the last question.

    The second gap is drawn from the concepts the main case plants gaps on, leaving out the first, the
    concepts that need the first, and every concept the question's concept needs, directly or through
    others. So one gap is behind the question, and the trace, which only looks back from the question,
    never considers the other: that is what the links are for here.
    """
    after = {e["gap"]: student.steps_to(cmap, e["gap"]) for e in plan}  # a gap to the concepts that need it
    out: Rows = []
    for entry in plan:
        others = [g for g in after if g not in after[entry["gap"]] and entry["concept"] not in after[g]]
        out.append({**entry, "otherGap": rng_for("second-gap", entry["gap"]).choice(others)})
    return out


def invent_two_gaps(cmap: extract.ConceptMap, qset: questions.QuestionSet, spec: Dict[str, Any],
                    other: str) -> Dict[str, Any]:
    """Sam's script, with a second gap on ``other``.

    All the script knows about the gap comes from ``student.steps_to``: how many links each concept is
    after it. For this one call that gives each concept's distance after the nearer of the two gaps, so
    both gaps and the concepts after them are answered as a single gap's would be.
    """
    own = student.steps_to
    nearer = own(cmap, spec["gap"])
    for concept, distance in own(cmap, other).items():
        nearer[concept] = min(distance, nearer.get(concept, distance))
    student.steps_to = lambda *_: nearer
    try:
        return student.invent(cmap, qset, spec)
    finally:
        student.steps_to = own


def random_options_spec(entry: Dict[str, Any]) -> Dict[str, Any]:
    """The main case's student, except that every wrong option is drawn at random from the question's wrong
    ones, so no choice leans towards the gap."""
    spec = student_spec(entry, "randomOptions")
    spec["chanceGapOption"] = 0.0
    return spec


HIDE_LABELS = "MATCH (:Misconception)-[r:ABOUT]->(:Concept) DELETE r"  # run on the copies of the store only


def without_labels(course: Course) -> Course:
    """The course as the baselines see it when no wrong option says what it is about."""
    hidden = copy.copy(course)
    hidden.about = {}
    return hidden


def evidence_counts(course: Course, attempts: Rows,
                    as_of: int) -> Tuple[Dict[str, int], Dict[str, int], Dict[str, int], Dict[str, int]]:
    """For each concept, what queries/trace.cypher counts up to ``as_of``: right and wrong answers to its
    own questions (its ``passes`` and ``fails``), wrong options on other questions that show a
    misunderstanding about it (``hits``), and the right answers to its own questions given after the last
    of those wrong answers and options (``since``)."""
    right: Dict[str, int] = defaultdict(int)
    wrong: Dict[str, int] = defaultdict(int)
    shown: Dict[str, int] = defaultdict(int)
    passed: Dict[str, List[int]] = defaultdict(list)  # when each right answer was given
    last_against: Dict[str, int] = defaultdict(int)  # 0 with nothing against, as the query has it
    for a in attempts:
        if a["atMs"] > as_of:
            continue
        tested = course.concept[a["question"]]
        if a["correct"]:
            right[tested] += 1
            passed[tested].append(a["atMs"])
            continue
        wrong[tested] += 1
        last_against[tested] = max(last_against[tested], a["atMs"])
        about = course.about.get(a["option"])
        if about is not None and about != tested:
            shown[about] += 1
            last_against[about] = max(last_against[about], a["atMs"])
    since = {c: sum(at > last_against[c] for at in times) for c, times in passed.items()}
    return dict(right), dict(wrong), dict(shown), {c: k for c, k in since.items() if k}


def suspects_by_evidence(course: Course, attempts: Rows, as_of: int) -> Dict[str, int]:
    """The concepts queries/trace.cypher would call suspect on these answers, wherever the map puts them,
    each with its score. As there: the score is the answers against a concept (``fails`` and ``hits``) less
    its ``passes``; a concept with CLEAR or more right answers since the last one against it is cleared;
    any other with a score of NEED or more is a suspect."""
    right, wrong, shown, since = evidence_counts(course, attempts, as_of)
    score = {c: wrong.get(c, 0) + shown.get(c, 0) - right.get(c, 0) for c in set(wrong) | set(shown)}
    return {c: k for c, k in score.items() if since.get(c, 0) < CLEAR and k >= NEED}


def blame_by_evidence(course: Course, attempts: Rows, as_of: int, asked: Optional[str] = None) -> Optional[str]:
    """The trace's counts and its test for a suspect, with no link: every concept is a candidate.

    The suspect with the highest score is blamed. The trace ranks its suspects by the score plus half of
    ``downstream``, the answers on the concepts that need each one; that looks along links, so it is left
    out here, and a tie goes to the earlier concept in the course, then to the smaller id. With ``asked``,
    the candidates are only the concepts the course introduces no later than that one: the course's order
    standing in for the links.
    """
    score = suspects_by_evidence(course, attempts, as_of)
    suspects = [c for c in score if asked is None or course.position[c] <= course.position[asked]]
    return min(suspects, key=lambda c: (-score[c], course.position[c], c), default=None)


def by_evidence(course: Course, record: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """``blame_by_evidence`` at a student's last wrong answer, both ways."""
    attempts, attempt = record["attempts"], last_wrong(record["attempts"])
    return {"evidenceNoLinks": blame_by_evidence(course, attempts, attempt["atMs"]),
            "evidenceEarlier": blame_by_evidence(course, attempts, attempt["atMs"],
                                                 course.concept[attempt["question"]])}


METHODS = {  # the trace's row key, then every method that reads no link, as the report names them
    "named": "the trace",
    "mostMistakes": "most wrong answers",
    "mostMistakesByMisunderstanding": "count of misunderstandings",
    "searchTop": "top passage",
    "searchWithRecord": "text search with the record",
    "evidenceNoLinks": "the trace's counts over every concept",
    "evidenceEarlier": "the same, no later in the course than the question",
}


def case_figures(rows: Rows) -> Dict[str, Any]:
    """For each method a case ran: how often it named the planted gap behind the question, how often it
    named nothing and, with two gaps, how often it named the other one.

    Every method sees the same students, so each is also set against the trace student by student:
    ``onlyTrace`` is how often the trace found the gap and the method did not, ``onlyThis`` the reverse.
    """
    n = len(rows)
    out: Dict[str, Any] = {}
    for key in (k for k in METHODS if k in rows[0]):
        figures = {"found": figure(sum(r[key] == r["gap"] for r in rows), n),
                   "declined": figure(sum(r[key] is None for r in rows), n)}
        if "otherGap" in rows[0]:
            figures["namedOtherGap"] = figure(sum(r[key] == r["otherGap"] for r in rows), n)
        if key != "named":
            figures["onlyTrace"] = figure(sum(r["named"] == r["gap"] != r[key] for r in rows), n)
            figures["onlyThis"] = figure(sum(r[key] == r["gap"] != r["named"] for r in rows), n)
        out["trace" if key == "named" else key] = figures
    return out


def accusations(rows: Rows) -> Dict[str, Any]:
    """For students with no gap: how often each method named a concept all the same."""
    return {"trace" if key == "named" else key: figure(sum(r[key] is not None for r in rows), len(rows))
            for key in METHODS if key in rows[0]}


CASES_ABOUT = ("The main case (oneGap) beside three added after its first run came out level with counting each wrong "
               "option's misunderstanding; the trace's rule was changed after that run too. All use the same map, "
               "which the students are made from. twoGaps: each student "
               "also has a gap that is not behind the last question; found means the one behind it is named. "
               "noLabels: the main case's students, with what each wrong option is about hidden from every method. "
               "randomOptions: wrong options drawn at random.")


def run_cases(shards: "Shards", searcher: Searcher, course: Course, cmap: extract.ConceptMap,
              qset: questions.QuestionSet, plan: Rows, cohorts: Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any]]]],
              students: Rows, no_gap: Rows) -> Tuple[Dict[str, Any], Dict[str, Rows]]:
    """The figures of the cases, and a row for each student of the three added ones.

    The main case's rows (``students``, ``no_gap``) are given the two methods that count with no link. The
    new students are written into the shards, and the labels are then deleted from every copy, so this
    runs after everything that needs them.
    """
    for rows, label in ((students, "gap"), (no_gap, "noGap")):
        for row, (_, record) in zip(rows, cohorts[label]):
            row.update(by_evidence(course, record))

    two = plan_two_gaps(cmap, plan)
    cohorts["twoGaps"] = [(e, invent_two_gaps(cmap, qset, student_spec(e, "twoGaps"), e["otherGap"])) for e in two]
    cohorts["randomOptions"] = [(e, student.invent(cmap, qset, random_options_spec(e))) for e in plan]
    for label in ("twoGaps", "randomOptions"):
        for _, record in cohorts[label]:
            shards.add(record)

    def rows_for(label: str, known: Course) -> Rows:
        """The trace and the baselines on a cohort, each at its last wrong answer, knowing what ``known`` holds."""
        out: Rows = []
        for entry, record in cohorts[label]:
            who, attempts = record["student"]["id"], record["attempts"]
            attempt = last_wrong(attempts)
            traced = diagnose(shards.where[who], who, attempt, attempt["atMs"])
            search = blame_by_search(searcher, known, attempt, attempts, attempt["atMs"])
            row = {k: entry[k] for k in ("gap", "otherGap", "distance", "question", "concept") if k in entry}
            row.update(answers=len(attempts), **outcome(traced, None if label == "noGap" else entry["gap"]),
                       mostMistakes=blame_most_mistakes(known, attempts, attempt["atMs"], False))
            if known.about:  # with no labels there is nothing for this count to read
                row["mostMistakesByMisunderstanding"] = blame_most_mistakes(known, attempts, attempt["atMs"], True)
            row.update(searchTop=search["top"], searchWithRecord=search["withRecord"], **by_evidence(known, record))
            out.append(row)
        return out

    new = {label: rows_for(label, course) for label in ("twoGaps", "randomOptions")}
    for graph in shards.graphs:
        graph.run(HIDE_LABELS)
    new["noLabels"] = rows_for("gap", without_labels(course))
    new["noLabelsNoGap"] = rows_for("noGap", without_labels(course))

    cases: Dict[str, Any] = {"about": CASES_ABOUT}
    for name, rows in (("oneGap", students), ("twoGaps", new["twoGaps"]), ("noLabels", new["noLabels"]),
                       ("randomOptions", new["randomOptions"])):
        cases[name] = {"students": len(rows), "methods": case_figures(rows)}
    cases["oneGap"]["noGap"] = accusations(no_gap)
    cases["noLabels"]["noGap"] = accusations(new["noLabelsNoGap"])
    return cases, new


# --- The whole benchmark --------------------------------------------------------------------------


class Shards:
    """The students, spread over several copies of store/example under work/.

    The copies were kept small for the trace's first version, which took longer the more students a
    store held. The trace now reads one student's answers and was timed the same with 160 students in a
    copy, but the size is left as it was. Nothing is written to store/example: each copy is made with
    ``shutil.copytree`` and the copy is what is opened for writing.
    """

    def __init__(self, work: Path, size: int = SHARD_SIZE) -> None:
        work = work.resolve()
        if WORK_DIR.resolve() not in work.parents:
            raise SystemExit(f"Refusing to use {work}: the benchmark builds its stores under work/.")
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        self.work, self.size = work, size
        self.graphs: List[Graph] = []
        self.where: Dict[str, Graph] = {}
        self._held = 0

    def add(self, record: Dict[str, Any]) -> None:
        """Write one student's record into the copy that has room."""
        if not self.graphs or self._held >= self.size:
            folder = self.work / f"store-{len(self.graphs) + 1:02d}"
            shutil.copytree(EXAMPLE_STORE, folder)
            self.graphs.append(Graph(folder, read_only=False))
            self._held = 0
        load_student(self.graphs[-1], record)
        self.where[record["student"]["id"]] = self.graphs[-1]
        self._held += 1

    def close(self) -> None:
        for graph in self.graphs:
            graph.close()

    def __enter__(self) -> "Shards":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


# --- A second student model, written separately ---------------------------------------------------
#
# studymapper/second_students.py was written by a different AI coding tool from a brief that held only the
# course data and the task; it was told to read nothing else. Its docstring lists what it says it read. It is
# run as it was handed over.

SECOND_HELD_BACK = 7001  # a second seed for its students, beside SEED, so one draw's luck can be seen
SECOND_METHODS = ("named", "mostMistakesByMisunderstanding", "mostMistakes", "searchWithRecord")
SECOND_ABOUT = ("The students of studymapper/second_students.py, a model written by a different AI coding tool from a "
                "brief that held only the course data and the task; it was told to read nothing else. Found means the "
                "concept named is one of the student's one or two gaps. cutOffAccused: a concept that is not a gap was "
                "named although the record stops before the first answer for or against any gap.")


def second_inputs(graph: Graph) -> Tuple[Rows, Rows, Rows]:
    """The course as its ``students()`` takes it: concepts, links in use and questions, read from the store as
    they were exported for its author."""
    concepts = graph.run("MATCH (c:Concept) RETURN c.id AS id, c.name AS name, c.position AS position "
                         "ORDER BY c.position, c.id")
    links = graph.run("MATCH (a:Concept)-[r:REQUIRES {status: 'active'}]->(b:Concept) "
                      "RETURN a.id AS later, b.id AS earlier, r.kind AS kind ORDER BY a.id, b.id")
    asked: Dict[str, Dict[str, Any]] = {}
    for r in graph.run("MATCH (q:Question)-[:TESTS]->(c:Concept) MATCH (q)-[:HAS_OPTION]->(o:Option) "
                       "OPTIONAL MATCH (o)-[:SHOWS]->(:Misconception)-[:ABOUT]->(m:Concept) "
                       "RETURN q.id AS question, c.id AS concept, o.id AS option, o.correct AS correct, m.id AS about "
                       "ORDER BY q.position, q.id, o.position"):
        q = asked.setdefault(r["question"], {"id": r["question"], "concept": r["concept"], "options": []})
        q["options"].append({"id": r["option"], "correct": r["correct"], "about": r["about"]})
    return ([{"id": c["id"], "name": c["name"], "order": n} for n, c in enumerate(concepts, 1)],
            [{"from": r["later"], "to": r["earlier"], "kind": r["kind"]} for r in links], list(asked.values()))


def second_record(raw: Dict[str, Any], prefix: str, options: Dict[str, Tuple[str, bool]]) -> Dict[str, Any]:
    """One of its students as ``load_student`` takes a record. An answer that does not fit its question stops
    the run: the store would otherwise drop it without a word."""
    who = f"{prefix}-{raw['id']}"
    sessions: Rows = []
    attempts: Rows = []
    for number, session in enumerate(raw["sessions"], 1):
        sessions.append({"id": f"{who}-s{number:02d}", "startMs": session["startMs"]})
        for a in session["answers"]:
            if options.get(a["option"]) != (a["question"], a["correct"]):
                raise ValueError(f"{who}: answer does not fit its question: {a}")
            attempts.append({"id": f"{who}-a{len(attempts) + 1:03d}", "session": sessions[-1]["id"],
                             "question": a["question"], "option": a["option"], "correct": a["correct"],
                             "atMs": a["atMs"]})
    return {"student": {"id": who, "name": who, "about": "Invented by the second student model."},
            "sessions": sessions, "attempts": attempts}


def links_back(links: Dict[str, List[str]], start: str, goals: Sequence[str]) -> Optional[int]:
    """The fewest links from ``start`` back to one of ``goals``, however far, or None."""
    seen, queue = {start}, deque([(start, 0)])
    while queue:
        here, depth = queue.popleft()
        if here in goals:
            return depth
        for there in links.get(here, []):
            if there not in seen:
                seen.add(there)
                queue.append((there, depth + 1))
    return None


def second_rows(shards: "Shards", searcher: Searcher, course: Course, links: Dict[str, List[str]],
                cohort: List[Tuple[List[str], Dict[str, Any]]]) -> Rows:
    """What the trace and the three methods that read no link named for each of its students: at the last
    wrong answer, and again (``cutOff``) with the record stopped before it shows anything about a gap."""
    out: Rows = []
    for gaps, record in cohort:
        who, attempts = record["student"]["id"], record["attempts"]
        attempt = last_wrong(attempts)
        asked = course.concept[attempt["question"]]
        shown = [t for t in (evidence_start(course, attempts, g) for g in gaps) if t is not None]
        row = {"gaps": gaps, "concept": asked, "answers": len(attempts), "linksBack": links_back(links, asked, gaps)}
        for cut, when in ((False, attempt["atMs"]), (True, min(shown) - 1 if shown else attempt["atMs"])):
            traced = diagnose(shards.where[who], who, attempt, when)
            top = first_suspect(traced)
            named = {"named": top["id"] if top else None,
                     "mostMistakesByMisunderstanding": blame_most_mistakes(course, attempts, when, True),
                     "mostMistakes": blame_most_mistakes(course, attempts, when, False),
                     "searchWithRecord": blame_by_search(searcher, course, attempt, attempts, when)["withRecord"]}
            if cut:
                row["cutOff"] = {"answers": sum(a["atMs"] <= when for a in attempts), **named}
            else:
                row.update(named)
                row["gapRank"] = min((n for n, r in enumerate(traced, 1) if r["id"] in gaps), default=None)
        out.append(row)
    return out


def second_figures(rows: Rows) -> Dict[str, Any]:
    """The measures of the main table that these students allow: all of them have a gap, so there is no
    "no gap" figure."""
    n = len(rows)
    methods: Dict[str, Any] = {}
    for key in SECOND_METHODS:
        figures = {"found": figure(sum(r[key] in r["gaps"] for r in rows), n),
                   "declined": figure(sum(r[key] is None for r in rows), n),
                   "namedAnother": figure(sum(r[key] not in (None, *r["gaps"]) for r in rows), n),
                   "cutOffAccused": figure(sum(r["cutOff"][key] not in (None, *r["gaps"]) for r in rows), n)}
        if key == "named":
            figures["firstOrSecond"] = figure(sum(r["gapRank"] is not None and r["gapRank"] <= 2 for r in rows), n)
        else:
            figures["onlyTrace"] = figure(sum(r["named"] in r["gaps"] and r[key] not in r["gaps"] for r in rows), n)
            figures["onlyThis"] = figure(sum(r[key] in r["gaps"] and r["named"] not in r["gaps"] for r in rows), n)
        methods["trace" if key == "named" else key] = figures
    return {"students": n, "twoGaps": sum(len(r["gaps"]) == 2 for r in rows),
            "gapWithinReach": figure(sum(r["linksBack"] is not None and r["linksBack"] <= TRACE_REACH for r in rows), n),
            "methods": methods}


def run_second_model(work: Path, course: Course) -> Tuple[Dict[str, Any], Dict[str, Rows]]:
    """The second model's figures on SEED and on the held-back seed, and a row for each of its students."""
    with Graph(EXAMPLE_STORE) as graph:
        concepts, links_in_use, asked = second_inputs(graph)
    options = {o["id"]: (q["id"], o["correct"]) for q in asked for o in q["options"]}
    links: Dict[str, List[str]] = defaultdict(list)
    for link in links_in_use:
        links[link["from"]].append(link["to"])
    seeds = (("main", SEED), ("heldBack", SECOND_HELD_BACK))
    with Shards(work, size=100) as shards:
        cohorts: Dict[str, List[Tuple[List[str], Dict[str, Any]]]] = {}
        for label, seed in seeds:
            made = second_students.students(copy.deepcopy(concepts), copy.deepcopy(links_in_use),
                                            copy.deepcopy(asked), seed)
            cohorts[label] = [(list(s["gaps"]), second_record(s, f"second-{label}", options)) for s in made]
            for _, record in cohorts[label]:
                shards.add(record)
        searcher = Searcher(shards.graphs[0])
        rows = {label: second_rows(shards, searcher, course, links, cohorts[label]) for label, _ in seeds}
    figures = {label: {"seed": seed, **second_figures(rows[label])} for label, seed in seeds}
    return {"about": SECOND_ABOUT, **figures}, rows


def run(work: Path = BENCHMARK_DIR) -> Dict[str, Any]:
    """Run the whole benchmark and return its results, the dict that data/benchmark/results.json holds."""
    course_data = read_course(SOURCES_DIR)
    cmap = extract.build_map(course_data, client=None, log=lambda *_: None)
    qset = questions.build_questions(course_data, cmap, client=None, log=lambda *_: None)
    course = Course(cmap, qset)
    base = student.settings()

    plan = plan_students(cmap, qset)
    thin_map, thin_excluded = thinner(cmap, REMOVED, "students-from-a-thinner-map")
    thin_plan = plan_students(thin_map, qset)
    active = sorted((l.source, l.target) for l in cmap.links if l.status == "active")
    links: Dict[str, List[str]] = defaultdict(list)
    for a, b in active:
        links[a].append(b)

    results: Dict[str, Any] = {}
    with Shards(work) as shards:
        # Write every student into a copy of the store, and keep each one's record.
        cohorts: Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any]]]] = {}
        for label, source, entries, with_gap in (("gap", cmap, plan, True), ("noGap", cmap, plan, False),
                                                 ("thinnerMap", thin_map, thin_plan, True)):
            cohorts[label] = []
            for entry in entries:
                record = student.invent(source, qset, student_spec(entry, label, with_gap))
                shards.add(record)
                cohorts[label].append((entry, record))
        searcher = Searcher(shards.graphs[0])  # the passages and their full-text index are the same in every copy

        def trace_all(label: str, as_of=None, excluded: Sequence[str] = ()) -> List[Rows]:
            """The trace for each student of a cohort, at ``as_of(entry, record)`` or the last answer's time."""
            out = []
            for entry, record in cohorts[label]:
                attempt = last_wrong(record["attempts"])
                when = attempt["atMs"] if as_of is None else as_of(entry, record)
                out.append(diagnose(shards.where[record["student"]["id"]], record["student"]["id"], attempt,
                                    when, excluded))
            return out

        def baseline_row(record: Dict[str, Any], when: int) -> Dict[str, Any]:
            attempts, attempt = record["attempts"], last_wrong(record["attempts"])
            by_search = blame_by_search(searcher, course, attempt, attempts, when)
            return {"mostMistakes": blame_most_mistakes(course, attempts, when, False),
                    "mostMistakesByMisunderstanding": blame_most_mistakes(course, attempts, when, True),
                    "searchTop": by_search["top"], "searchTopAny": by_search["topAny"],
                    "searchCandidates": by_search["candidates"], "searchWithRecord": by_search["withRecord"]}

        # 1. The headline and the baselines, on the students with a gap.
        gap_rows = trace_all("gap")
        students: Rows = []
        for (entry, record), rows in zip(cohorts["gap"], gap_rows):
            base_row = baseline_row(record, last_wrong(record["attempts"])["atMs"])
            attempt = last_wrong(record["attempts"])
            by_k = {str(k): blame_by_search(searcher, course, attempt, record["attempts"], attempt["atMs"], k)
                    ["withRecord"] for k in SEARCH_SENSITIVITY}
            top_any = base_row.pop("searchTopAny")
            covers, held = entry["gap"] in top_any, entry["gap"] in base_row.pop("searchCandidates")
            tied = tied_for_most(course, record["attempts"], attempt["atMs"], entry["gap"])
            students.append({"gap": entry["gap"], "distance": entry["distance"], "question": entry["question"],
                             "concept": entry["concept"], "answers": len(record["attempts"]),
                             **outcome(rows, entry["gap"]), **base_row, "searchTopAny": covers,
                             "searchTopIsAsked": entry["concept"] in top_any,
                             "searchCandidatesHoldGap": held, "searchWithRecordByPassages": by_k,
                             "gapTiedForMostMistakes": tied})

        n = len(students)
        found = sum(r["named"] == r["gap"] for r in students)
        declined = sum(r["named"] is None for r in students)
        results["headline"] = figure(found, n)
        results["trace"] = {
            "found": figure(found, n),
            "declined": figure(declined, n),
            "namedAnother": figure(n - found - declined, n),
            "namedNearer": figure(sum(r["named"] not in (None, r["gap"]) and r["hops"] < r["distance"]
                                      for r in students), n),
            "namedFarther": figure(sum(r["named"] not in (None, r["gap"]) and r["hops"] > r["distance"]
                                       for r in students), n),
            "gapFirstOrSecond": figure(sum(r["gapRank"] is not None and r["gapRank"] <= 2 for r in students), n),
            "byDistance": {str(d): figure(sum(r["named"] == r["gap"] for r in students if r["distance"] == d),
                                          sum(r["distance"] == d for r in students)) for d in DISTANCES},
        }
        results["baselines"] = {
            "mostMistakes": figure(sum(r["mostMistakes"] == r["gap"] for r in students), n),
            "mostMistakesGapTied": figure(sum(r["gapTiedForMostMistakes"] for r in students), n),
            "mostMistakesFoundOnATie": figure(sum(r["gapTiedForMostMistakes"] and r["mostMistakes"] == r["gap"]
                                                  for r in students), n),
            "mostMistakesByMisunderstanding": figure(sum(r["mostMistakesByMisunderstanding"] == r["gap"] for r in students), n),
            "searchTop": figure(sum(r["searchTop"] == r["gap"] for r in students), n),
            "searchTopAny": figure(sum(r["searchTopAny"] for r in students), n),
            "searchTopIsAsked": figure(sum(r["searchTopIsAsked"] for r in students), n),
            "searchWithRecord": figure(sum(r["searchWithRecord"] == r["gap"] for r in students), n),
            "searchCandidatesHoldGap": figure(sum(r["searchCandidatesHoldGap"] for r in students), n),
            "searchWithRecordByPassages": {
                str(k): figure(sum(r["searchWithRecordByPassages"][str(k)] == r["gap"] for r in students), n)
                for k in SEARCH_SENSITIVITY},
        }

        # 2. Cases where the right result is to decline.
        def declines(rows: Rows) -> Dict[str, Any]:
            m = len(rows)
            return {"students": m,
                    "trace": {"declined": figure(sum(r["named"] is None for r in rows), m),
                              "accused": figure(sum(r["named"] is not None for r in rows), m)},
                    "baselines": {k: {"declined": figure(sum(r[k] is None for r in rows), m),
                                      "accused": figure(sum(r[k] is not None for r in rows), m)}
                                  for k in ("mostMistakes", "mostMistakesByMisunderstanding", "searchTop", "searchWithRecord")}}

        no_gap: Rows = []
        for (entry, record), rows in zip(cohorts["noGap"], trace_all("noGap")):
            base_row = baseline_row(record, last_wrong(record["attempts"])["atMs"])
            for key in ("searchTopAny", "searchCandidates"):
                base_row.pop(key)
            no_gap.append({"gap": entry["gap"], "answers": len(record["attempts"]), **outcome(rows, None), **base_row})

        def before_the_gap_shows(entry, record):
            """One millisecond before the first answer that counts for or against the planted gap."""
            first = evidence_start(course, record["attempts"], entry["gap"])
            if first is None:
                raise ValueError(f"{record['student']['id']} has no answer about its own gap")
            return first - 1

        cut_off: Rows = []
        for (entry, record), rows in zip(cohorts["gap"], trace_all("gap", before_the_gap_shows)):
            when = before_the_gap_shows(entry, record)
            base_row = baseline_row(record, when)
            for key in ("searchTopAny", "searchCandidates"):
                base_row.pop(key)
            cut_off.append({"gap": entry["gap"], "answers": sum(a["atMs"] <= when for a in record["attempts"]),
                            **outcome(rows, entry["gap"]), **base_row})

        results["declines"] = {"noGap": declines(no_gap), "cutOff": declines(cut_off)}
        results["declines"]["cutOff"]["gapNamed"] = figure(sum(r["named"] == r["gap"] for r in cut_off), n)

        # 3a. Cut one link on the chain from the last question's concept to the gap.
        cuts: Rows = []
        for (entry, record), rows, row in zip(cohorts["gap"], gap_rows, students):
            if row["named"] != entry["gap"]:
                continue
            chain = next(r["chain"] for r in rows if r["id"] == entry["gap"])
            pairs = [f"{a}>{b}" for a, b in zip(chain, chain[1:])]
            cut = rng_for("cut", entry["gap"]).choice(pairs)
            attempt = last_wrong(record["attempts"])
            after = outcome(diagnose(shards.where[record["student"]["id"]], record["student"]["id"], attempt,
                                     attempt["atMs"], [cut]), entry["gap"])
            cuts.append({"gap": entry["gap"], "cut": cut, "chain": len(pairs),
                         "otherRoute": reachable(links, entry["concept"], entry["gap"], {cut}),
                         "named": after["named"], "hops": after["hops"]})
        other = [c for c in cuts if c["otherRoute"]]
        sole = [c for c in cuts if not c["otherRoute"]]
        results["controls"] = {"linkCut": {
            "students": len(cuts),
            "diagnosisChanged": figure(sum(c["named"] != c["gap"] for c in cuts), len(cuts)),
            "onlyRoute": {"cuts": len(sole),
                          "diagnosisChanged": figure(sum(c["named"] != c["gap"] for c in sole), len(sole)),
                          "declined": figure(sum(c["named"] is None for c in sole), len(sole)),
                          "namedAnother": figure(sum(c["named"] not in (None, c["gap"]) for c in sole), len(sole))},
            "otherRoute": {"cuts": len(other),
                           "diagnosisKept": figure(sum(c["named"] == c["gap"] for c in other), len(other))},
        }}

        # 3b. The trace reads a map that is not the one the students came from.
        def tally(rows_per_student: List[Rows], label: str) -> Dict[str, Any]:
            gaps = [e["gap"] for e, _ in cohorts[label]]
            named = [(first_suspect(r) or {}).get("id") for r in rows_per_student]
            return {"found": figure(sum(a == g for a, g in zip(named, gaps)), len(gaps)),
                    "declined": figure(sum(a is None for a in named), len(gaps))}

        draws = []
        for d in range(1, REMOVAL_DRAWS + 1):
            _, gone = thinner(cmap, REMOVED, f"trace-reads-fewer-links-{d}")
            draws.append({"draw": d, "removed": len(gone), **tally(trace_all("gap", None, gone), "gap")})
        results["controls"]["otherMap"] = {
            "removedFromTrace": {"share": REMOVED, "draws": draws},
            "studentsFromThinnerMap": {
                "students": len(cohorts["thinnerMap"]), "linksSetAside": len(thin_excluded),
                "traceReadsFullMap": tally(trace_all("thinnerMap"), "thinnerMap"),
                "traceReadsThinnerMap": tally(trace_all("thinnerMap", None, thin_excluded), "thinnerMap")},
        }

        # The links the checks rejected, put back in use for the trace (in this copy of the store only).
        rejected = [(l.source, l.target) for l in cmap.links if l.status == "rejected"]
        flip = "MATCH (a:Concept {id: $from})-[r:REQUIRES]->(b:Concept {id: $to}) SET r.status = $status"
        for copy_of_store in shards.graphs:
            for a, b in rejected:
                copy_of_store.run(flip, {"from": a, "to": b, "status": "active"})
        back = tally(trace_all("gap"), "gap")
        for copy_of_store in shards.graphs:
            for a, b in rejected:
                copy_of_store.run(flip, {"from": a, "to": b, "status": "rejected"})
        results["controls"]["otherMap"]["rejectedPutBack"] = {"links": len(rejected), **back}

        # 4. The cases where the walk should matter. Last: it deletes the labels from the copies.
        results["cases"], case_rows = run_cases(shards, searcher, course, cmap, qset, plan, cohorts, students, no_gap)

    # 5. The students of the second model, in copies of their own (the ones above have lost their labels).
    results["secondModel"], second = run_second_model(work / "second", course)
    case_rows = {**case_rows, "secondModel": second["main"], "secondModelHeldBack": second["heldBack"]}

    settings = {
        "seed": SEED, "distances": list(DISTANCES), "need": NEED, "clear": CLEAR, "excluded": [],
        "chances": {k: base[k] for k in ("chanceRight", "chanceGapOption", "questionsPerConcept", "daysBetweenSessions")},
        "review": {"stepsAfterGap": base["review"]["stepsAfterGap"]},
        "searchPassages": SEARCH_PASSAGES, "removedShare": REMOVED, "removalDraws": REMOVAL_DRAWS,
        "map": {"concepts": len(cmap.concepts), "linksInUse": len(active), "questions": len(qset.questions),
                "eligibleGaps": len(plan)},
    }
    return {"about": ABOUT, "settings": settings, **results,
            "students": {"gap": students, "noGap": no_gap, "cutOff": cut_off, "linkCut": cuts, **case_rows}}


ABOUT = ("How often the trace (queries/trace.cypher) names a gap that a script planted, against two methods that "
         "never read a prerequisite link. The students are invented by studymapper/student.py from the map the "
         "trace reads, which flatters it. Made by `python -m studymapper benchmark --write`; every figure is a "
         "count with a 95% Wilson interval.")


def to_json(results: Dict[str, Any]) -> str:
    """The results as text: the figures indented, each student's row on one line, the same bytes every run."""

    def plain(v: Any) -> bool:
        """A value that fits on a line: not a list of dicts, and not a dict holding anything but plain values."""
        if isinstance(v, dict):
            return all(not isinstance(x, dict) and not (isinstance(x, list) and x and isinstance(x[0], dict))
                       for x in v.values())
        return not (isinstance(v, list) and v and isinstance(v[0], dict))

    def lay(v: Any, depth: int) -> str:
        pad = "  " * depth
        if plain(v) and isinstance(v, dict):
            return json.dumps(v, ensure_ascii=False)
        if isinstance(v, dict):
            inner = ",\n".join(f"{pad}  {json.dumps(k)}: {lay(x, depth + 1)}" for k, x in v.items())
            return "{\n" + inner + "\n" + pad + "}"
        if isinstance(v, list) and v and isinstance(v[0], dict):  # a row to a line
            return "[\n" + ",\n".join(f"{pad}  {json.dumps(x, ensure_ascii=False)}" for x in v) + "\n" + pad + "]"
        return json.dumps(v, ensure_ascii=False)

    return lay(results, 0) + "\n"


def committed() -> Optional[Dict[str, Any]]:
    return json.loads(RESULTS_FILE.read_text(encoding="utf-8")) if RESULTS_FILE.is_file() else None


def _says(f: Dict[str, Any]) -> str:
    """'35 of 53 (66%, 95% interval 53% to 77%)'"""
    low, high = f["wilson95"] if f["wilson95"] else (0, 0)
    return (f"{f['count']} of {f['of']} ({percent(f['count'], f['of'])}, 95% interval "
            f"{round(100 * low)}% to {round(100 * high)}%)")


def report(r: Dict[str, Any]) -> str:
    """What the command prints: the headline, both baselines, the decline cases and the controls."""
    t, b, d, c = r["trace"], r["baselines"], r["declines"], r["controls"]
    n = t["found"]["of"]
    lines = [
        f"StudyMapper benchmark: how often the trace finds a planted gap ({n} invented students, seed {r['settings']['seed']})",
        "",
        f"The trace names the planted gap first for {_says(t['found'])}.",
        f"  It named a concept nearer the question than the gap for {_says(t['namedNearer'])}, a farther one for "
        f"{_says(t['namedFarther'])}, and declined for {_says(t['declined'])}.",
        f"  Gap two links before the question: {_says(t['byDistance']['2'])}; three links: {_says(t['byDistance']['3'])}.",
        "",
        "Methods that never read a prerequisite link:",
        f"  (a) the concept with the most wrong answers: {_says(b['mostMistakes'])}",
        f"      the gap shared the most wrong answers with another concept for {_says(b['mostMistakesGapTied'])}; "
        f"the tie rule (the earlier concept in the course) gave it to the gap for {b['mostMistakesFoundOnATie']['count']}",
        f"      counting each wrong answer against what its option's misunderstanding is about: "
        f"{_says(b['mostMistakesByMisunderstanding'])}",
        f"  (b) the concept the best-matching passage introduces, for the last wrong question's words: {_says(b['searchTop'])}",
        f"      crediting every concept that passage introduces: {_says(b['searchTopAny'])}",
        f"      the {r['settings']['searchPassages']} best passages, then the most wrong answers among their concepts: "
        f"{_says(b['searchWithRecord'])}",
        "",
        "Where the right result is to name no gap:",
    ]
    for key, what in (("noGap", "students with no gap"), ("cutOff", "students cut off before any answer about their gap")):
        x = d[key]
        lines.append(f"  {what} ({x['students']}): the trace declined {_says(x['trace']['declined'])} and "
                     f"accused a concept {_says(x['trace']['accused'])}")
        lines.append("      the baselines accused: " + "; ".join(
            f"{name} {_says(x['baselines'][k]['accused'])}" for name, k in (
                ("(a)", "mostMistakes"), ("(a, by misunderstanding)", "mostMistakesByMisunderstanding"),
                ("(b, top passage)", "searchTop"), ("(b, with the record)", "searchWithRecord"))))
    cut = c["linkCut"]
    lines += ["", "Controls:",
              f"  One link cut on the chain to the gap: the diagnosis changed for {_says(cut['diagnosisChanged'])}.",
              f"    Where no other route of four links or fewer reached the gap: changed for "
              f"{_says(cut['onlyRoute']['diagnosisChanged'])}; where one did: kept for {_says(c['linkCut']['otherRoute']['diagnosisKept'])}."]
    other = c["otherMap"]
    found = [x["found"]["count"] for x in other["removedFromTrace"]["draws"]]
    lines.append(f"  The trace reads a map with {round(100 * other['removedFromTrace']['share'])}% of its links removed "
                 f"(each of {len(found)} draws): found {', '.join(str(k) for k in found)} of {n}; the first draw "
                 f"{_says(other['removedFromTrace']['draws'][0]['found'])}.")
    put = other["rejectedPutBack"]
    lines.append(f"  The {put['links']} links the review rejected put back in use: {_says(put['found'])}.")
    thin = other["studentsFromThinnerMap"]
    lines.append(f"  Students made from a map with {thin['linksSetAside']} links set aside ({thin['students']} students), "
                 f"traced on the full map: {_says(thin['traceReadsFullMap']['found'])}; "
                 f"on the thinner map they came from: {_says(thin['traceReadsThinnerMap']['found'])}.")
    cases = r["cases"]
    lines += ["", "Cases added after the main case's first run came out level with counting misunderstandings (same map):"]
    for key, what in (("oneGap", "the main case, one gap"),
                      ("twoGaps", "two gaps, naming the one behind the question"),
                      ("noLabels", "one gap, no wrong option says what it is about"),
                      ("randomOptions", "one gap, wrong options drawn at random")):
        case = cases[key]
        lines.append(f"  {what[0].upper()}{what[1:]} ({case['students']} students):")
        for method, figures in case["methods"].items():
            more = ""
            if "namedOtherGap" in figures:
                more += f"; the other gap {figures['namedOtherGap']['count']}"
            if "noGap" in case:
                more += f"; accused with no gap {case['noGap'][method]['count']}"
            if method != "trace":
                more += (f"; only the trace found {figures['onlyTrace']['count']}, "
                         f"only this {figures['onlyThis']['count']}")
            lines.append(f"      {METHODS['named' if method == 'trace' else method]}: {_says(figures['found'])}{more}")
    lines += ["", "A second student model, written separately (studymapper/second_students.py):"]
    for key, what in (("main", "seed"), ("heldBack", "held-back seed")):
        run_ = r["secondModel"][key]
        lines.append(f"  {what[0].upper()}{what[1:]} {run_['seed']} ({run_['students']} students, {run_['twoGaps']} of "
                     f"them with two gaps; a gap within four links of the question for "
                     f"{run_['gapWithinReach']['count']}):")
        for method, figures in run_["methods"].items():
            more = (f"; first or second {figures['firstOrSecond']['count']}" if method == "trace" else
                    f"; only the trace found {figures['onlyTrace']['count']}, only this {figures['onlyThis']['count']}")
            lines.append(f"      {METHODS['named' if method == 'trace' else method]}: {_says(figures['found'])}"
                         f"; named nothing {figures['declined']['count']}; cut off, accused "
                         f"{figures['cutOffAccused']['count']}{more}")
    return "\n".join(lines)

"""The trace's rules, each on a few concepts made for it: when a concept is suspected, how right answers
clear it, and how the suspects are ranked. Then the same on a throwaway copy of the example store, where
two right answers lift Sam's suspicion. Offline."""

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from studymapper import benchmark, student
from studymapper.build import EXAMPLE_STORE, WORK_DIR
from studymapper.graph import Graph
from studymapper.model import REPO_DIR


class Course:
    """One student on a handful of concepts, in an in-memory Relate. Each concept has one question, and
    every answer is given one millisecond after the one before."""

    def __init__(self, test, concepts, needs=()):
        self.graph = Graph(":memory:", read_only=False)
        test.addCleanup(self.graph.close)
        self.clock = 0
        self.graph.run("CREATE (:Student {id: 'x'})-[:HAD]->(:Session {id: 'x-s'})")
        for concept in concepts:
            self.graph.run("CREATE (:Question {id: $id})-[:TESTS]->(:Concept {id: $id, name: $id})", {"id": concept})
        for concept, needed in needs:
            self.graph.run("MATCH (a:Concept {id: $a}), (b:Concept {id: $b}) CREATE (a)-[:REQUIRES "
                           "{status: 'active', kind: 'uses', origin: 'extracted', quote: 'q', passageId: 'p'}]->(b)",
                           {"a": concept, "b": needed})

    def answer(self, concept, right=False, about=None, times=1):
        """Answer the question on ``concept``; a wrong choice may show a misunderstanding ``about`` a concept.
        Returns the id of the last answer given."""
        for _ in range(times):
            self.clock += 1
            ids = {"attempt": f"a{self.clock}", "option": f"o{self.clock}"}
            self.graph.run("MATCH (s:Session {id: 'x-s'}), (q:Question {id: $q}) "
                           "CREATE (s)-[:INCLUDES]->(a:Attempt {id: $attempt, atMs: $at, correct: $right})-[:ANSWERS]->(q) "
                           "CREATE (a)-[:CHOSE]->(:Option {id: $option})",
                           {"q": concept, "at": self.clock, "right": right, **ids})
            if about:
                self.graph.run("MATCH (o:Option {id: $option}), (c:Concept {id: $about}) "
                               "CREATE (o)-[:SHOWS]->(:Misconception {id: $option})-[:ABOUT]->(c)",
                               {"option": ids["option"], "about": about})
        return f"a{self.clock}"

    def trace(self, attempt, as_of=None, excluded=(), need=3, clear=2):
        return self.graph.run_named("trace", {"student": "x", "attempt": attempt, "excluded": list(excluded),
                                              "asOf": self.clock if as_of is None else as_of,
                                              "need": need, "clear": clear})


def of(rows, concept):
    return next(r for r in rows if r["id"] == concept)


def said(row, *columns):
    return tuple(row[c] for c in columns)


def suspects(rows):
    return [r["id"] for r in rows if r["verdict"] == "suspect"]


class SuspectTest(unittest.TestCase):
    def setUp(self):
        self.course = Course(self, ["start", "gap"], [("start", "gap")])
        self.last = self.course.answer("start")

    def test_suspect_takes_need_more_answers_against_than_for(self):
        self.course.answer("gap", times=2)
        self.assertEqual(said(of(self.course.trace(self.last), "gap"), "score", "verdict"), (2, "unclear"))
        self.course.answer("gap")
        self.assertEqual(said(of(self.course.trace(self.last), "gap"), "score", "verdict"), (3, "suspect"))
        self.course.answer("gap", right=True)
        self.assertEqual(said(of(self.course.trace(self.last), "gap"), "score", "verdict"), (2, "unclear"))
        self.assertEqual(of(self.course.trace(self.last, need=2), "gap")["verdict"], "suspect")

    def test_a_wrong_choice_counts_once_whether_or_not_it_names_its_own_concept(self):
        self.course.answer("gap", about="gap")
        self.course.answer("start", about="gap")
        row = of(self.course.trace(self.last), "gap")
        self.assertEqual(said(row, "passes", "fails", "hits", "score"), (0, 1, 1, 2))


class ClearingTest(unittest.TestCase):
    def setUp(self):
        self.course = Course(self, ["start", "gap"], [("start", "gap")])
        self.last = self.course.answer("start")

    def gap(self, **changes):
        return said(of(self.course.trace(self.last, **changes), "gap"), "since", "score", "verdict")

    def test_two_right_answers_after_the_mistakes_clear_a_concept_however_many_mistakes(self):
        self.course.answer("gap", times=5)
        self.assertEqual(self.gap(), (0, 5, "suspect"))
        self.course.answer("gap", right=True)
        self.assertEqual(self.gap(), (1, 4, "suspect"))
        self.course.answer("gap", right=True)
        self.assertEqual(self.gap(), (2, 3, "cleared"))  # the score alone would still suspect it
        self.assertNotIn("gap", suspects(self.course.trace(self.last)))
        self.course.answer("gap")  # a new mistake starts the count again, and the old ones still count
        self.assertEqual(self.gap(), (0, 4, "suspect"))

    def test_a_right_answer_before_the_last_mistake_does_not_count_towards_clearing(self):
        self.course.answer("gap", right=True, times=2)
        self.course.answer("gap", times=6)
        self.course.answer("gap", right=True)
        self.assertEqual(self.gap(), (1, 3, "suspect"))
        self.assertEqual(of(self.course.trace(self.last), "gap")["passes"], 3)

    def test_a_misunderstanding_shown_on_another_question_starts_the_count_again(self):
        self.course.answer("gap", times=3)
        self.course.answer("gap", right=True, times=2)
        self.assertEqual(self.gap(), (2, 1, "cleared"))
        self.course.answer("start", about="gap")
        self.assertEqual(self.gap(), (0, 2, "unclear"))
        self.course.answer("gap", right=True)
        self.assertEqual(self.gap(), (1, 1, "unclear"))

    def test_with_nothing_against_it_since_is_every_right_answer(self):
        self.course.answer("gap", right=True)
        self.assertEqual(self.gap(), (1, -1, "unclear"))
        self.course.answer("gap", right=True)
        self.assertEqual(self.gap(), (2, -2, "cleared"))

    def test_answers_after_as_of_neither_count_nor_clear(self):
        self.course.answer("gap", times=3)
        then = self.course.clock
        self.course.answer("gap", right=True, times=2)
        self.assertEqual(self.gap(as_of=then), (0, 3, "suspect"))


class RankingTest(unittest.TestCase):
    def test_failures_on_the_concepts_that_need_it_can_outrank_a_higher_score(self):
        course = Course(self, ["start", "a", "b", "later"], [("start", "a"), ("start", "b"), ("later", "a")])
        last = course.answer("start")
        course.answer("a", times=3)
        course.answer("b", times=4)
        course.answer("later", times=3)
        rows = course.trace(last)
        self.assertEqual(said(of(rows, "a"), "score", "downstream"), (3, 4))  # 3 + 4/2 = 5
        self.assertEqual(said(of(rows, "b"), "score", "downstream"), (4, 1))  # 4 + 1/2 = 4.5
        self.assertEqual(suspects(rows), ["a", "b"])
        cut = course.trace(last, excluded=["later>a"])  # a link left out is left out of downstream too
        self.assertEqual(said(of(cut, "a"), "score", "downstream"), (3, 1))
        self.assertEqual(suspects(cut), ["b", "a"])

    def test_right_answers_on_the_concepts_that_need_it_rank_it_lower(self):
        course = Course(self, ["start", "a", "b", "later"], [("start", "a"), ("start", "b"), ("later", "a")])
        last = course.answer("start")
        course.answer("a", times=4)
        course.answer("b", times=3)
        course.answer("later", right=True, times=4)
        rows = course.trace(last)
        self.assertEqual(of(rows, "a")["downstream"], -3)
        self.assertEqual(suspects(rows), ["b", "a"])

    def test_downstream_looks_two_links_on_and_no_farther(self):
        course = Course(self, ["start", "gap", "one", "two", "three"],
                        [("start", "gap"), ("one", "gap"), ("two", "one"), ("three", "two")])
        last = course.answer("start")
        for concept in ("one", "two", "three"):
            course.answer(concept)
        self.assertEqual(of(course.trace(last), "gap")["downstream"], 3)  # start, one and two

    def test_a_tie_goes_to_the_farther_back_then_to_the_smaller_id(self):
        course = Course(self, ["start", "a", "b", "mid", "z"],
                        [("start", "a"), ("start", "b"), ("start", "mid"), ("mid", "z")])
        last = course.answer("start")
        for concept in ("b", "a", "z"):
            course.answer(concept, times=3)
        rows = course.trace(last)
        self.assertEqual({said(of(rows, c), "score", "downstream") for c in ("a", "b", "z")}, {(3, 1)})
        self.assertEqual(suspects(rows), ["z", "a", "b"])


class ExampleStudentTest(unittest.TestCase):
    """The parameters the demo, the benchmark and the page pass, on a copy of the example store."""

    def test_two_right_answers_lift_sams_suspicion_and_the_trace_moves_on(self):
        sam = student.settings()
        WORK_DIR.mkdir(exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="trace-test-", dir=WORK_DIR))
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        shutil.copytree(EXAMPLE_STORE, work / "store")
        with Graph(work / "store", read_only=False) as graph:
            last = graph.run("MATCH (:Student {id: $s})-[:HAD]->()-[:INCLUDES]->(a:Attempt) "
                             "RETURN a.id AS id, a.atMs AS atMs ORDER BY a.atMs DESC LIMIT 1", {"s": sam["id"]})[0]
            answers = graph.run("MATCH (:Concept {id: $gap})<-[:TESTS]-(q:Question)-[:HAS_OPTION]->(o:Option {correct: true}) "
                                "RETURN q.id AS question, o.id AS option ORDER BY question LIMIT 2", {"gap": sam["gap"]})
            graph.run("MATCH (s:Student {id: $s}) CREATE (s)-[:HAD]->(:Session {id: 'visit', startMs: $at})",
                      {"s": sam["id"], "at": last["atMs"] + 1})

            def diagnosis(as_of):
                rows = graph.run_named("trace", {"student": sam["id"], "attempt": last["id"], "asOf": as_of,
                                                 "excluded": [], "need": benchmark.NEED, "clear": benchmark.CLEAR})
                return rows[0]["id"], said(of(rows, sam["gap"]), "since", "verdict")

            self.assertEqual(diagnosis(last["atMs"]), (sam["gap"], (0, "suspect")))
            seen = []
            for n, answer in enumerate(answers, 1):
                graph.run("MATCH (se:Session {id: 'visit'}), (q:Question {id: $question}), (o:Option {id: $option}) "
                          "CREATE (se)-[:INCLUDES]->(a:Attempt {id: $id, atMs: $at, correct: true})-[:ANSWERS]->(q) "
                          "CREATE (a)-[:CHOSE]->(o)", {**answer, "id": f"visit-{n}", "at": last["atMs"] + n})
                seen.append(diagnosis(last["atMs"] + n))
        self.assertEqual(seen, [(sam["gap"], (1, "suspect")), ("binary-heap", (2, "cleared"))])

    def test_every_place_that_runs_the_trace_passes_the_benchmarks_values(self):
        wanted = (str(benchmark.NEED), str(benchmark.CLEAR))
        patterns = {
            "studymapper/cli.py": r'"need": (\d+), "clear": (\d+)',
            "tools/check_mcp.py": r'"need": (\d+), "clear": (\d+)',
            "studymapper/web/static/console.js": r"need: (\d+), clear: (\d+)",
            "studymapper/web/static/study.js": r"need: (\d+), clear: (\d+)",
            "studymapper/web/static/trace.js": r"NEED = (\d+), CLEAR = (\d+)",
        }
        for name, pattern in patterns.items():
            with self.subTest(file=name):
                found = re.findall(pattern, (REPO_DIR / name).read_text(encoding="utf-8"))
                self.assertTrue(found)
                self.assertEqual(set(found), {wanted})


if __name__ == "__main__":
    unittest.main()

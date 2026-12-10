"""The benchmark: its students, its baselines, and every figure the README and docs/benchmark.md quote
from it, worked out again.

One class runs the whole benchmark (about a minute and a half, offline, no key), compares it with
data/benchmark/results.json byte for byte, and checks each figure that the README section "How well it
finds a gap" and docs/benchmark.md quote against that run, the way tests/test_store.py checks the link
checks. The figures docs/benchmark.md gives for other seeds and other rules are not run here.
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from studymapper import benchmark, extract, questions, second_students, student
from studymapper.build import EXAMPLE_STORE, SOURCES_DIR, WORK_DIR
from studymapper.graph import Graph
from studymapper.ingest import read_course
from studymapper.model import REPO_DIR
from tests.test_store import fingerprint, wilson

README = REPO_DIR / "README.md"


def says(f, noun=""):
    """'35 of 53 (66%, 53% to 77%)', as the README writes a figure (Python's round, a tie to the even number)."""
    low, high = f["wilson95"]
    k, n = f["count"], f["of"]
    return f"{k} of {n}{' ' + noun if noun else ''} ({round(100 * k / n)}%, {round(100 * low)}% to {round(100 * high)}%)"


class SmallPartsTest(unittest.TestCase):
    """The pieces that need no store."""

    def test_a_figure_is_a_count_with_the_link_checks_wilson_interval(self):
        for k, n in ((35, 53), (0, 53), (53, 53), (1, 2)):
            f = benchmark.figure(k, n)
            self.assertEqual(f, {"count": k, "of": n, "wilson95": wilson(k, n)})
        self.assertNotIn("-0.0", json.dumps(benchmark.figure(0, 53)))

    def test_a_tie_in_a_percentage_goes_to_the_even_number(self):
        self.assertEqual(benchmark.percent(5, 8), "62%")  # 62.5
        self.assertEqual(benchmark.percent(7, 8), "88%")  # 87.5
        self.assertEqual(benchmark.percent(1, 8), "12%")  # 12.5

    def test_search_words_are_the_stem_without_brackets_or_quotes(self):
        self.assertEqual(benchmark.search_words("Why is O(log V) charged? It's a vertex's label."),
                         "why is o log v charged it s a vertex s label")

    def test_most_mistakes_needs_need_and_a_tie_goes_to_the_earlier_concept(self):
        course = SimpleNamespace(position={"a": 1, "b": 2, "c": 3},
                                 concept={"q1": "a", "q2": "b", "q3": "b", "q4": "c", "q5": "c"},
                                 about={"o1": "a", "o2": "a", "o3": "b", "o4": "b", "o5": "c"})

        def wrong(*pairs):  # (question, option) pairs, wrong, one millisecond apart
            return [{"question": q, "option": o, "correct": False, "atMs": n} for n, (q, o) in enumerate(pairs)]

        self.assertEqual(benchmark.NEED, 3)
        attempts = wrong(("q2", "o3"), ("q3", "o4"), ("q3", "o4"), ("q4", "o5"), ("q5", "o5"), ("q5", "o5"), ("q1", "o1"))
        self.assertEqual(benchmark.count_mistakes(course, attempts, 99, False), {"b": 3, "c": 3, "a": 1})
        self.assertEqual(benchmark.blame_most_mistakes(course, attempts, 99, False), "b")  # a tie: the earlier
        self.assertTrue(benchmark.tied_for_most(course, attempts, 99, "c"))
        self.assertEqual(benchmark.count_mistakes(course, attempts, 99, True), {"b": 3, "c": 3, "a": 1})
        two_each = [attempts[0], attempts[1], attempts[3], attempts[4], attempts[6]]
        self.assertIsNone(benchmark.blame_most_mistakes(course, two_each, 99, False))  # none has three
        self.assertIsNone(benchmark.blame_most_mistakes(course, attempts, 1, False))  # only the first two count
        self.assertEqual(benchmark.blame_most_mistakes(course, attempts, 2, False), "b")  # the first three
        right = [dict(a, correct=True) for a in attempts]
        self.assertEqual(benchmark.count_mistakes(course, right, 99, False), {})

    def test_the_counts_with_no_link_are_blamed_by_the_traces_rule(self):
        self.assertEqual((benchmark.NEED, benchmark.CLEAR), (3, 2))
        course = SimpleNamespace(position={"a": 1, "b": 2, "c": 3},
                                 concept={"qa": "a", "qb": "b", "qc": "c"},
                                 about={"c-says-a": "a", "c-says-c": "c", "b-says-b": "b"})

        def answers(*given):  # (question, option) pairs one millisecond apart; an option of None is a right answer
            return [{"question": q, "option": o, "correct": o is None, "atMs": n} for n, (q, o) in enumerate(given, 1)]

        def suspects(given, as_of=99):
            return benchmark.suspects_by_evidence(course, given, as_of)

        three_on_c = answers(*[("qc", "c-says-a")] * 3)
        self.assertEqual(benchmark.evidence_counts(course, three_on_c, 99), ({}, {"c": 3}, {"a": 3}, {}))
        self.assertEqual(suspects(three_on_c), {"a": 3, "c": 3})
        self.assertEqual(benchmark.blame_by_evidence(course, three_on_c, 99), "a")  # a tie: the earlier concept
        self.assertEqual(suspects(three_on_c, as_of=2), {})  # two answers against are not enough
        self.assertIsNone(benchmark.blame_by_evidence(course, three_on_c, 2))
        # a wrong option about the concept tested counts once, as a wrong answer
        own = answers(("qc", "c-says-c"))
        self.assertEqual(benchmark.evidence_counts(course, own, 99), ({}, {"c": 1}, {}, {}))
        # a right answer takes one from the score: three against and one for is no suspect
        one_for = answers(*[("qc", "c-says-a")] * 3, ("qa", None))
        self.assertEqual(benchmark.evidence_counts(course, one_for, 99), ({"a": 1}, {"c": 3}, {"a": 3}, {"a": 1}))
        self.assertEqual(suspects(one_for), {"c": 3})
        self.assertEqual(benchmark.blame_by_evidence(course, one_for, 99), "c")
        # the higher score is blamed, wherever the concept comes in the course
        five = answers(*[("qc", "c-says-a")] * 5, ("qa", None))
        self.assertEqual(suspects(five), {"a": 4, "c": 5})
        self.assertEqual(benchmark.blame_by_evidence(course, five, 99), "c")
        # CLEAR right answers since the last one against it clear a concept its score would still suspect
        cleared = answers(*[("qc", "c-says-a")] * 5, ("qa", None), ("qa", None))
        self.assertEqual(benchmark.evidence_counts(course, cleared, 99)[3], {"a": 2})
        self.assertEqual(suspects(cleared), {"c": 5})  # a: five against, two for, and those two came last
        self.assertEqual(suspects(cleared, as_of=6), {"a": 4, "c": 5})  # before the second right answer
        # a new answer against it starts that count again, and the old ones still count
        again = answers(*[("qc", "c-says-a")] * 5, ("qa", None), ("qa", None), ("qc", "c-says-a"))
        self.assertEqual(benchmark.evidence_counts(course, again, 99)[3], {})
        self.assertEqual(suspects(again), {"a": 4, "c": 6})
        # right answers before the last one against it do not clear it
        early = answers(("qa", None), ("qa", None), *[("qc", "c-says-a")] * 5)
        self.assertEqual(suspects(early), {"a": 3, "c": 5})
        # told the concept asked, only the concepts the course introduces no later than it are candidates
        late = answers(*[("qc", "c-says-c")] * 3, *[("qb", "b-says-b")] * 3, ("qc", "c-says-c"))
        self.assertEqual(benchmark.blame_by_evidence(course, late, 99), "c")
        self.assertEqual(benchmark.blame_by_evidence(course, late, 99, asked="b"), "b")
        self.assertIsNone(benchmark.blame_by_evidence(course, late, 99, asked="a"))

    def test_a_course_without_labels_is_a_copy_that_counts_no_misunderstanding(self):
        course = SimpleNamespace(position={"a": 1, "c": 3}, concept={"qc": "c"}, about={"says-a": "a"})
        hidden = benchmark.without_labels(course)
        self.assertEqual((hidden.about, course.about), ({}, {"says-a": "a"}))
        attempts = [{"question": "qc", "option": "says-a", "correct": False, "atMs": n} for n in range(1, 4)]
        self.assertEqual(benchmark.evidence_counts(course, attempts, 99), ({}, {"c": 3}, {"a": 3}, {}))
        self.assertEqual(benchmark.evidence_counts(hidden, attempts, 99), ({}, {"c": 3}, {}, {}))
        self.assertEqual(benchmark.blame_by_evidence(hidden, attempts, 99), "c")

    def test_a_case_counts_each_method_and_where_only_one_of_it_and_the_trace_found_the_gap(self):
        def row(named, count):
            return {"gap": "a", "otherGap": "b", "named": named, "mostMistakes": count}

        got = benchmark.case_figures([row("a", "a"), row("a", "b"), row("a", None), row("c", "a")])
        self.assertEqual(set(got), {"trace", "mostMistakes"})
        self.assertEqual({k: v["count"] for k, v in got["trace"].items()},
                         {"found": 3, "declined": 0, "namedOtherGap": 0})
        self.assertEqual({k: v["count"] for k, v in got["mostMistakes"].items()},
                         {"found": 2, "declined": 1, "namedOtherGap": 1, "onlyTrace": 2, "onlyThis": 1})
        self.assertEqual(got["mostMistakes"]["onlyTrace"], benchmark.figure(2, 4))
        one_gap = benchmark.case_figures([{"gap": "a", "named": "a", "mostMistakes": "a"}])
        self.assertNotIn("namedOtherGap", one_gap["trace"])

    def test_reachable_follows_links_up_to_four_and_skips_the_ones_left_out(self):
        links = {"a": ["b"], "b": ["c"], "c": ["d"], "d": ["e"], "e": ["f"], "x": ["y", "d"]}
        self.assertTrue(benchmark.reachable(links, "a", "e", set()))  # four links
        self.assertFalse(benchmark.reachable(links, "a", "f", set()))  # five
        self.assertFalse(benchmark.reachable(links, "a", "e", {"c>d"}))
        self.assertTrue(benchmark.reachable(links, "x", "e", {"x>y"}))  # another route
        self.assertTrue(benchmark.reachable(links, "a", "a", set()))

    def test_the_json_is_laid_out_the_same_way_each_time(self):
        value = {"a": {"count": 1, "of": 2, "wilson95": [0.1, 0.2]}, "rows": [{"x": 1, "y": [1, 2], "z": {"k": "v"}}]}
        text = benchmark.to_json(value)
        self.assertEqual(json.loads(text), value)
        self.assertEqual(text, '{\n  "a": {"count": 1, "of": 2, "wilson95": [0.1, 0.2]},\n'
                               '  "rows": [\n    {"x": 1, "y": [1, 2], "z": {"k": "v"}}\n  ]\n}\n')


class MapTest(unittest.TestCase):
    """The students' plan and the thinner map, from the recorded map and questions."""

    @classmethod
    def setUpClass(cls):
        course = read_course(SOURCES_DIR)
        cls.cmap = extract.build_map(course, client=None, log=lambda *_: None)
        cls.qset = questions.build_questions(course, cls.cmap, client=None, log=lambda *_: None)

    def test_one_student_for_each_gap_with_a_question_two_or_three_links_after_it(self):
        plan = benchmark.plan_students(self.cmap, self.qset)
        self.assertEqual(plan, benchmark.plan_students(self.cmap, self.qset))  # the same every time
        self.assertEqual(len({e["gap"] for e in plan}), len(plan))  # each on a different concept
        self.assertGreater(len({e["seed"] for e in plan}), len(plan) - 2)  # each with a seed of its own
        asked = {q.id: q.concept for q in self.qset.questions}
        for entry in plan:
            with self.subTest(gap=entry["gap"]):
                steps = student.steps_to(self.cmap, entry["gap"])
                self.assertIn(entry["distance"], benchmark.DISTANCES)
                self.assertEqual(steps[entry["concept"]], entry["distance"])
                self.assertEqual(asked[entry["question"]], entry["concept"])
        # ...and no other concept has such a question after it
        with_after = {c.id for c in self.cmap.concepts
                      if any(d in benchmark.DISTANCES for d in student.steps_to(self.cmap, c.id).values())}
        self.assertEqual({e["gap"] for e in plan}, with_after)

    def test_a_student_with_no_gap_has_no_chance_to_miss_but_the_same_last_session(self):
        entry = benchmark.plan_students(self.cmap, self.qset)[0]
        gap, none = benchmark.student_spec(entry, "gap"), benchmark.student_spec(entry, "noGap", with_gap=False)
        self.assertEqual(gap["chanceRight"], student.settings()["chanceRight"])  # Sam's chances
        self.assertEqual(gap["chanceGapOption"], student.settings()["chanceGapOption"])
        self.assertEqual(none["chanceRight"]["gap"], none["chanceRight"]["known"])
        self.assertEqual(set(none["chanceRight"]["afterGap"]), {none["chanceRight"]["known"]})
        self.assertEqual(none["chanceGapOption"], 0.0)
        for key in ("seed", "gap", "review"):
            self.assertEqual(gap[key], none[key])
        self.assertNotEqual(gap["id"], none["id"])

    def test_sams_own_settings_are_left_as_they_are(self):
        before = student.settings()
        benchmark.student_spec(benchmark.plan_students(self.cmap, self.qset)[0], "gap", with_gap=False)
        self.assertEqual(student.settings(), before)

    def test_the_thinner_map_sets_aside_a_tenth_of_the_links_in_use(self):
        active = [(l.source, l.target) for l in self.cmap.links if l.status == "active"]
        thin, gone = benchmark.thinner(self.cmap, benchmark.REMOVED, "test")
        self.assertEqual(gone, benchmark.thinner(self.cmap, benchmark.REMOVED, "test")[1])  # seeded
        self.assertNotEqual(gone, benchmark.thinner(self.cmap, benchmark.REMOVED, "another")[1])
        self.assertEqual(len(gone), round(benchmark.REMOVED * len(active)))
        self.assertEqual(len(set(gone)), len(gone))
        self.assertEqual(len([l for l in thin.links if l.status == "active"]), len(active) - len(gone))
        self.assertEqual(len([l for l in self.cmap.links if l.status == "active"]), len(active))  # the map is not changed
        self.assertTrue(set(gone) <= {f"{a}>{b}" for a, b in active})

    def test_a_second_gap_is_never_behind_the_last_question(self):
        plan = benchmark.plan_students(self.cmap, self.qset)
        two = benchmark.plan_two_gaps(self.cmap, plan)
        self.assertEqual(two, benchmark.plan_two_gaps(self.cmap, plan))  # drawn from the seed
        self.assertEqual([{k: v for k, v in e.items() if k != "otherGap"} for e in two], plan)  # the same students
        self.assertGreater(len({e["otherGap"] for e in two}), 20)  # not one concept for everybody
        gaps = {e["gap"] for e in plan}
        for entry in two:
            with self.subTest(gap=entry["gap"]):
                first = student.steps_to(self.cmap, entry["gap"])
                other = student.steps_to(self.cmap, entry["otherGap"])
                self.assertIn(entry["otherGap"], gaps - {entry["gap"]})  # a concept gaps are planted on
                self.assertNotIn(entry["concept"], other)  # the question's concept does not need it
                self.assertNotIn(entry["otherGap"], first)  # and neither gap needs the other
                self.assertNotIn(entry["gap"], other)

    def test_a_two_gap_student_is_sams_script_with_both_gaps(self):
        entry = benchmark.plan_two_gaps(self.cmap, benchmark.plan_students(self.cmap, self.qset))[0]
        spec = benchmark.student_spec(entry, "twoGaps")
        original = student.steps_to
        record = benchmark.invent_two_gaps(self.cmap, self.qset, spec, entry["otherGap"])
        self.assertIs(student.steps_to, original)  # put back afterwards
        self.assertEqual(record, benchmark.invent_two_gaps(self.cmap, self.qset, spec, entry["otherGap"]))
        # a second gap on the first one changes nothing: the script itself is Sam's
        self.assertEqual(benchmark.invent_two_gaps(self.cmap, self.qset, spec, entry["gap"]),
                         student.invent(self.cmap, self.qset, spec))
        last = record["attempts"][-1]
        self.assertEqual((last["question"], last["correct"]), (entry["question"], False))
        # the review asks the third question of both gaps
        third = {q.concept: q.id for q in self.qset.questions if q.position == 3}
        review = {a["question"] for a in record["attempts"] if a["session"] == last["session"]}
        self.assertTrue({third[entry["gap"]], third[entry["otherGap"]]} <= review)

    def test_two_gap_students_get_the_second_gap_wrong_far_more_often(self):
        tested = {q.id: q.concept for q in self.qset.questions}
        plan = benchmark.plan_two_gaps(self.cmap, benchmark.plan_students(self.cmap, self.qset))

        def right_on_other(invented):
            marks = [a["correct"] for entry, record in zip(plan, invented)
                     for a in record["attempts"] if tested[a["question"]] == entry["otherGap"]]
            return sum(marks) / len(marks)

        one = [student.invent(self.cmap, self.qset, benchmark.student_spec(e, "gap")) for e in plan]
        two = [benchmark.invent_two_gaps(self.cmap, self.qset, benchmark.student_spec(e, "twoGaps"), e["otherGap"])
               for e in plan]
        self.assertGreater(right_on_other(one), 0.75)  # 88% by the script
        self.assertLess(right_on_other(two), 0.40)  # 25% by the script

    def test_random_wrong_options_change_only_how_a_wrong_option_is_chosen(self):
        entry = benchmark.plan_students(self.cmap, self.qset)[0]
        usual, drawn = benchmark.student_spec(entry, "gap"), benchmark.random_options_spec(entry)
        self.assertEqual(drawn["chanceGapOption"], 0.0)
        differ = {k for k in usual if usual[k] != drawn[k]}
        self.assertEqual(differ, {"id", "name", "chanceGapOption"})


class SecondModelPartsTest(unittest.TestCase):
    """The pieces that run the second student model's students."""

    def test_a_record_takes_the_stores_shape_and_an_answer_that_does_not_fit_stops_the_run(self):
        options = {"q1-a": ("q1", False), "q1-b": ("q1", True)}
        raw = {"id": "x001", "gaps": ["g"], "sessions": [
            {"startMs": 1, "answers": [{"question": "q1", "option": "q1-b", "correct": True, "atMs": 2}]},
            {"startMs": 3, "answers": [{"question": "q1", "option": "q1-a", "correct": False, "atMs": 4}]}]}
        record = benchmark.second_record(raw, "second-main", options)
        self.assertEqual(record["student"]["id"], "second-main-x001")
        self.assertEqual([a["id"] for a in record["attempts"]], ["second-main-x001-a001", "second-main-x001-a002"])
        self.assertEqual([a["session"] for a in record["attempts"]], [s["id"] for s in record["sessions"]])
        raw["sessions"][0]["answers"][0]["correct"] = False
        with self.assertRaises(ValueError):
            benchmark.second_record(raw, "second-main", options)

    def test_links_back_is_the_fewest_links_to_either_gap(self):
        links = {"a": ["b", "c"], "b": ["d"]}
        self.assertEqual(benchmark.links_back(links, "a", ["d", "c"]), 1)
        self.assertEqual(benchmark.links_back(links, "a", ["d"]), 2)
        self.assertIsNone(benchmark.links_back(links, "c", ["a"]))

    def test_found_means_either_gap_and_naming_neither_with_nothing_to_go_on_is_an_accusation(self):
        def row(named, count, gaps=("g", "h"), rank=1, cut=None):
            names = {"named": named, "mostMistakesByMisunderstanding": count, "mostMistakes": None,
                     "searchWithRecord": None}
            return {**names, "gaps": list(gaps), "gapRank": rank, "linksBack": 1,
                    "cutOff": {"answers": 0, **{k: cut for k in names}}}

        figures = benchmark.second_figures(
            [row("h", "z"), row("z", "g", rank=3, cut="z"), row(None, None, gaps=("g",), rank=None)])
        self.assertEqual((figures["students"], figures["twoGaps"]), (3, 2))
        trace = figures["methods"]["trace"]
        self.assertEqual([trace[k]["count"] for k in ("found", "namedAnother", "declined", "firstOrSecond",
                                                      "cutOffAccused")], [1, 1, 1, 1, 1])
        count = figures["methods"]["mostMistakesByMisunderstanding"]
        self.assertEqual([count[k]["count"] for k in ("found", "onlyTrace", "onlyThis")], [1, 1, 1])


class BenchmarkRunTest(unittest.TestCase):
    """The whole run, against the committed results and the README."""

    @classmethod
    def setUpClass(cls):
        WORK_DIR.mkdir(exist_ok=True)
        cls.work = Path(tempfile.mkdtemp(prefix="benchmark-test-", dir=WORK_DIR))
        cls.before = fingerprint(EXAMPLE_STORE)
        cls.results = benchmark.run(cls.work)
        cls.after = fingerprint(EXAMPLE_STORE)
        cls.readme = README.read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_the_example_store_is_left_as_it_was(self):
        self.assertEqual(self.after, self.before)

    def test_the_committed_results_are_what_a_full_run_gives(self):
        self.assertTrue(benchmark.RESULTS_FILE.is_file(), "run `python -m studymapper benchmark --write`")
        self.assertEqual(benchmark.to_json(self.results), benchmark.RESULTS_FILE.read_text(encoding="utf-8"))

    def test_every_count_has_its_wilson_interval_and_the_outcomes_add_up(self):
        def figures(value):
            if isinstance(value, dict) and set(value) == {"count", "of", "wilson95"}:
                yield value
            elif isinstance(value, dict):
                for item in value.values():
                    yield from figures(item)
            elif isinstance(value, list):
                for item in value:
                    yield from figures(item)

        seen = list(figures({k: v for k, v in self.results.items() if k not in ("about", "settings", "students")}))
        self.assertGreater(len(seen), 40)
        for f in seen:
            self.assertEqual(f, benchmark.figure(f["count"], f["of"]))
            self.assertLessEqual(f["count"], f["of"])
        t, d = self.results["trace"], self.results["declines"]
        self.assertEqual(t["found"]["count"] + t["declined"]["count"] + t["namedAnother"]["count"], t["found"]["of"])
        same_distance = sum(r["named"] not in (None, r["gap"]) and r["hops"] == r["distance"]
                            for r in self.results["students"]["gap"])
        self.assertEqual(t["namedNearer"]["count"] + t["namedFarther"]["count"] + same_distance,
                         t["namedAnother"]["count"])
        for run in d.values():
            for who in [run["trace"], *run["baselines"].values()]:
                self.assertEqual(who["declined"]["count"] + who["accused"]["count"], run["students"])

    def test_the_students_and_the_trace_run_as_the_demo_runs_it(self):
        s = self.results["settings"]
        self.assertEqual((s["need"], s["clear"], s["excluded"]), (3, 2, []))  # cmd_demo's parameters
        self.assertEqual(s["chances"]["chanceRight"], student.settings()["chanceRight"])
        rows = self.results["students"]["gap"]
        self.assertEqual(len(rows), s["map"]["eligibleGaps"])
        self.assertEqual(len({r["gap"] for r in rows}), len(rows))
        self.assertTrue(all(r["distance"] in benchmark.DISTANCES for r in rows))
        for run in ("noGap", "cutOff"):
            self.assertEqual([r["gap"] for r in self.results["students"][run]], [r["gap"] for r in rows])
        self.assertEqual(self.results["headline"], self.results["trace"]["found"])
        self.assertEqual(self.results["headline"]["count"], sum(r["named"] == r["gap"] for r in rows))

    def test_a_student_cut_off_before_the_gap_shows_cannot_have_the_gap_named(self):
        self.assertEqual(self.results["declines"]["cutOff"]["gapNamed"]["count"], 0)
        for row in self.results["students"]["cutOff"]:
            with self.subTest(gap=row["gap"]):
                self.assertNotEqual(row["named"], row["gap"])

    def test_cutting_the_only_route_always_changes_the_diagnosis(self):
        cut = self.results["controls"]["linkCut"]
        self.assertEqual(cut["onlyRoute"]["diagnosisChanged"]["count"], cut["onlyRoute"]["cuts"])
        # The ranking also reads the concepts that need a candidate, so a cut elsewhere can still move it.
        self.assertGreaterEqual(cut["otherRoute"]["diagnosisKept"]["count"], cut["otherRoute"]["cuts"] - 1)
        self.assertEqual(cut["onlyRoute"]["cuts"] + cut["otherRoute"]["cuts"], self.results["trace"]["found"]["count"])

    def test_every_case_is_run_on_the_same_gaps_and_questions(self):
        cases, rows = self.results["cases"], self.results["students"]
        for name in ("twoGaps", "noLabels", "randomOptions"):
            with self.subTest(case=name):
                self.assertEqual([(r["gap"], r["question"]) for r in rows[name]],
                                 [(r["gap"], r["question"]) for r in rows["gap"]])
                self.assertEqual(cases[name]["students"], len(rows[name]))
        self.assertEqual([r["answers"] for r in rows["noLabels"]], [r["answers"] for r in rows["gap"]])
        one = cases["oneGap"]["methods"]  # the main case, with the two methods added to it
        self.assertEqual(one["trace"]["found"], self.results["headline"])
        for method in ("mostMistakes", "mostMistakesByMisunderstanding", "searchTop", "searchWithRecord"):
            self.assertEqual(one[method]["found"], self.results["baselines"][method])
        for name, case in cases.items():
            if name == "about":
                continue
            for method, figures in case["methods"].items():
                with self.subTest(case=name, method=method):
                    key = "named" if method == "trace" else method
                    of = rows["gap" if name == "oneGap" else name]
                    self.assertEqual(figures["found"]["count"], sum(r[key] == r["gap"] for r in of))
                    self.assertEqual(figures["declined"]["count"], sum(r[key] is None for r in of))

    def test_with_the_labels_hidden_no_method_counts_a_misunderstanding(self):
        cases, rows = self.results["cases"], self.results["students"]
        self.assertTrue(any(r["namedEvidence"][2] for r in rows["gap"] if r["named"]))  # with labels, some count
        for name in ("noLabels", "noLabelsNoGap"):
            for row in rows[name]:
                for key in ("namedEvidence", "gapEvidence"):
                    if row.get(key):
                        self.assertEqual(row[key][2], 0, (name, row["gap"], key))
                self.assertNotIn("mostMistakesByMisunderstanding", row)
        self.assertNotIn("mostMistakesByMisunderstanding", cases["noLabels"]["methods"])

    def test_the_trace_cannot_name_the_second_gap(self):
        two = self.results["cases"]["twoGaps"]["methods"]
        self.assertEqual(two["trace"]["namedOtherGap"]["count"], 0)  # it is not behind the question
        self.assertGreater(two["mostMistakes"]["namedOtherGap"]["count"], 0)  # but its wrong answers are there

    def test_the_counts_with_no_link_are_the_counts_the_trace_makes(self):
        course_data = read_course(SOURCES_DIR)
        cmap = extract.build_map(course_data, client=None, log=lambda *_: None)
        qset = questions.build_questions(course_data, cmap, client=None, log=lambda *_: None)
        sam = student.invent(cmap, qset)  # Sam, as store/example holds Sam
        attempt = benchmark.last_wrong(sam["attempts"])
        with Graph(EXAMPLE_STORE) as graph:
            rows = benchmark.diagnose(graph, sam["student"]["id"], attempt, attempt["atMs"])
        course = benchmark.Course(cmap, qset)
        right, wrong, shown, since = benchmark.evidence_counts(course, sam["attempts"], attempt["atMs"])
        suspects = benchmark.suspects_by_evidence(course, sam["attempts"], attempt["atMs"])
        self.assertTrue(any(r["hits"] for r in rows))
        self.assertTrue(any(r["since"] for r in rows))
        self.assertTrue({"suspect", "cleared", "unclear"} <= {r["verdict"] for r in rows})
        for r in rows:
            with self.subTest(concept=r["id"]):
                self.assertEqual((r["passes"], r["fails"], r["hits"], r["since"]),
                                 (right.get(r["id"], 0), wrong.get(r["id"], 0), shown.get(r["id"], 0),
                                  since.get(r["id"], 0)))
                self.assertEqual(r["verdict"] == "suspect", r["id"] in suspects)  # the same test for a suspect
                if r["id"] in suspects:
                    self.assertEqual(r["score"], suspects[r["id"]])

    def test_whatever_the_trace_suspects_the_count_over_every_concept_suspects_too(self):
        rows = self.results["students"]
        for name in ("gap", "noGap", "twoGaps", "randomOptions", "noLabels", "noLabelsNoGap"):
            for row in rows[name]:
                with self.subTest(students=name, gap=row["gap"]):
                    self.assertIn("evidenceNoLinks", row)
                    if row["named"] is not None:  # its suspect is one of every concept's, so that method names one
                        self.assertIsNotNone(row["evidenceNoLinks"])

    # --- the README ---------------------------------------------------------------------------------

    def test_the_readme_section_is_where_it_should_be_and_the_link_check_is_still_a_models(self):
        headings = [self.readme.index(h) for h in ("## Setup and run", "## How well it finds a gap",
                                                   "## Checking the map", "## Limitations")]
        self.assertEqual(headings, sorted(headings))
        self.assertEqual(self.readme.count("## How well it finds a gap"), 1)
        self.assertIn("(docs/benchmark.md)", self.readme)  # where the method and the intervals are
        for text in (self.readme, (REPO_DIR / "docs" / "checking-the-map.md").read_text(encoding="utf-8")):
            self.assertIn("These are models' checks, not a person's", text)

    def test_the_readmes_table_and_sentences_are_what_the_benchmark_finds(self):
        r = self.results
        t, b, d = r["trace"], r["baselines"], r["declines"]
        section = self.readme.split("## How well it finds a gap", 1)[1].split("\n## ", 1)[0]
        doc = (REPO_DIR / "docs" / "benchmark.md").read_text(encoding="utf-8")
        detail = doc.split("\n## The benchmark\n", 1)[1].split("\n## ", 1)[0]
        count = "mostMistakesByMisunderstanding"
        independent = r["secondModel"]["main"]["methods"]

        def of(f):
            return f"{f['count']} of {f['of']}"

        comparisons = (("First student model", t["found"], b[count]),
                       ("Independent student model", independent["trace"]["found"], independent[count]["found"]))
        for label, traced, counted in comparisons:
            with self.subTest(simulation=label):
                self.assertIn(f"| {label} | {of(traced)} | {of(counted)} |", section)
        self.assertLess(independent["trace"]["found"]["count"], independent[count]["found"]["count"])

        # The full first simulation table lives with its method and intervals.
        rows = [("The trace", of(t["found"]), of(t["gapFirstOrSecond"]), of(d["noGap"]["trace"]["accused"]),
                 of(d["cutOff"]["trace"]["accused"]))]
        for label, key in (("Count of misunderstandings", "mostMistakesByMisunderstanding"),
                           ("Most wrong answers", "mostMistakes"),
                           ("Text search, then the record", "searchWithRecord")):
            rows.append((label, of(b[key]), "not measured", of(d["noGap"]["baselines"][key]["accused"]),
                         of(d["cutOff"]["baselines"][key]["accused"])))
        for row in rows:
            with self.subTest(method=row[0]):
                self.assertIn("| " + " | ".join(row) + " |", detail)

        # What the figures must show for the sentences to be true.
        found, counted = t["found"]["count"], b[count]["count"]
        self.assertGreater(found, counted)  # "finds N more gaps than the count"
        accused = d["noGap"]["trace"]["accused"]["count"]
        self.assertLess(accused, d["noGap"]["baselines"][count]["accused"]["count"])  # "accuses fewer students who have none"
        for key in ("mostMistakes", "searchWithRecord"):  # "accuse fewer still, and find far fewer gaps"
            self.assertLess(d["noGap"]["baselines"][key]["accused"]["count"], accused)
            self.assertLess(b[key]["count"], counted)
        for claim in (f"makes {r['settings']['map']['eligibleGaps']} invented students",
                      f"The trace finds the gap for {says(t['found'], 'students')}.",
                      f"The trace finds {found - counted} more gaps than the count of misunderstandings",
                      "all of that lead comes from its ranking"):
            with self.subTest(claim=claim):
                self.assertIn(claim, detail)
        self.assertIn(f"the trace still names one for {of(d['noGap']['trace']['accused'])} students", self.readme)
        why = doc.split("\n## Why walk the graph at all\n", 1)[1].split("\n## ", 1)[0]
        for claim in (f"the trace finds {of(t['found'])} planted gaps and counting the misunderstandings behind wrong "
                      f"answers finds {counted}",
                      f"even reading the record afterwards, finds {of(b['searchWithRecord'])}.",
                      "that lead comes from a ranking chosen after the first run, on students whose script feeds it",
                      "the benchmark does not show that real students need the walk",
                      "No comparison with a model given the textbook has been run."):
            with self.subTest(claim=claim):
                self.assertIn(claim, why)
        self.assertEqual(self.readme.count("No comparison with a model given the textbook has been run."), 1)
        for caveat in ("Both scripts made their students from the map the trace reads",
                       "threshold and ranking were chosen after the first run",
                       "miss more questions on concepts that depend on their gap, the pattern the ranking uses",
                       "the second simulation, where the count found more gaps than the trace",
                       "No real student has tried StudyMapper, so neither result estimates how often it finds a learner's gap"):
            with self.subTest(caveat=caveat):
                self.assertIn(caveat, section)
                self.assertEqual(self.readme.count(caveat), 1)

    def test_the_sentence_on_the_added_cases_is_what_the_benchmark_finds(self):
        # The detailed comparison and the figures for the added cases are in docs/benchmark.md.
        cases = self.results["cases"]
        count = "mostMistakesByMisunderstanding"
        added = ("twoGaps", "noLabels", "randomOptions")

        def found(case, method):
            return cases[case]["methods"][method]["found"]["count"]

        def best_without_links(case):
            return max(f["found"]["count"] for method, f in cases[case]["methods"].items() if method != "trace")

        self.assertEqual({cases[c]["students"] for c in ("oneGap", *added)}, {self.results["headline"]["of"]})
        doc = (REPO_DIR / "docs" / "benchmark.md").read_text(encoding="utf-8")
        doc = doc.split("\n## Cases added after the first result\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("Of the three cases, "
                      "the walk gains most when a student has two gaps and only one is behind the question: "
                      f"it names that one for {found('twoGaps', 'trace')} students, against {found('twoGaps', count)} "
                      f"for the count and at most {best_without_links('twoGaps')} for any method that reads no link, "
                      "though the script feeds its ranking there too.", doc)
        # "gains most": the trace's lead over the best method that reads no link is widest with two gaps
        lead = {case: found(case, "trace") - best_without_links(case) for case in ("oneGap", *added)}
        self.assertEqual(max(lead, key=lambda case: lead[case]), "twoGaps")
        self.assertEqual(sorted(lead.values())[-2:].count(lead["twoGaps"]), 1)  # and no other case ties it

    def test_docs_benchmark_quotes_what_the_benchmark_finds(self):
        r, rows = self.results, self.results["students"]
        s, t, b, d, c = r["settings"], r["trace"], r["baselines"], r["declines"], r["controls"]
        n, found = t["found"]["of"], t["found"]["count"]
        section = (REPO_DIR / "docs" / "benchmark.md").read_text(encoding="utf-8")
        misses = [x for x in rows["gap"] if x["named"] != x["gap"]]
        thin, other = c["otherMap"]["studentsFromThinnerMap"], c["otherMap"]
        draws = [x["found"]["count"] for x in other["removedFromTrace"]["draws"]]
        queue = next(x for x in rows["gap"] if x["gap"] == "priority-queue")
        asked = [x["answers"] for x in rows["cutOff"]]
        order = ("mostMistakes", "mostMistakesByMisunderstanding", "searchTop", "searchWithRecord")
        by = b["searchWithRecordByPassages"]
        cut = c["linkCut"]

        # What the figures must show for the sentences below to be true.
        lead = found - b["mostMistakesByMisunderstanding"]["count"]
        self.assertGreater(lead, 0)  # "N more gaps than the count", "N fewer than the trace"
        self.assertEqual(s["need"], 3)  # "three wrong answers", "the same need of three", "three more answers against"
        self.assertEqual(s["clear"], 2)  # "fewer than two right answers since"
        self.assertGreater(2 * b["mostMistakesFoundOnATie"]["count"], b["mostMistakes"]["count"])  # "most of its finds"
        self.assertEqual(other["rejectedPutBack"]["found"]["count"], found)  # "as before"
        self.assertEqual((queue["named"], queue["hops"]), ("dijkstras-algorithm", 1))
        counts = [by[str(k)]["count"] for k in (5, 10, 20, 40)]
        self.assertEqual(counts, sorted(counts))  # "the more passages it reads the closer it gets to (a)"
        self.assertLessEqual(counts[-1], b["mostMistakes"]["count"])
        for run in d.values():  # "(a) and the fairer text search accuse fewer than the trace, and find far fewer gaps"
            for k in ("mostMistakes", "searchWithRecord"):
                self.assertLess(run["baselines"][k]["accused"]["count"], run["trace"]["accused"]["count"])
                self.assertLess(b[k]["count"], b["mostMistakesByMisunderstanding"]["count"])
        self.assertLess(d["noGap"]["trace"]["accused"]["count"],  # "accuses fewer students who have no gap"
                        d["noGap"]["baselines"]["mostMistakesByMisunderstanding"]["accused"]["count"])
        self.assertTrue(all(x["gapVerdict"] in ("suspect", "unclear") for x in misses))  # "fewer than three more"
        self.assertEqual(s["searchPassages"], 10)
        self.assertEqual(s["chances"]["chanceGapOption"], 0.75)  # "three times in four"
        self.assertEqual(round(100 * s["chances"]["chanceRight"]["known"]), 88)
        self.assertEqual(len(other["removedFromTrace"]["draws"]), 5)  # "in five draws"

        claims = [
            f"It makes {s['map']['eligibleGaps']} invented students",
            f"(`$need` {s['need']}, `$clear` {s['clear']}, nothing excluded",
            # the trace
            f"**The trace finds the gap for {says(t['found'], 'students')}.**",
            f"It declined for {says(t['declined'])}.",
            f"Of the {len(misses)} it missed, those {t['declined']['count']} it declined, {t['namedNearer']['count']} got "
            f"a concept nearer the question than the gap, "
            f"{says(t['namedNearer'])}, and {t['namedFarther']['count']} a farther one, {says(t['namedFarther'])}.",
            f"with {queue['namedEvidence'][1]} wrong answers to its own questions and {queue['namedEvidence'][2]} "
            f"wrong options that show a misunderstanding of it, against the priority queue's "
            f"{queue['gapEvidence'][0]} right answer, {queue['gapEvidence'][1]} wrong answers and "
            f"{queue['gapEvidence'][2]} such options",
            f"In {sum(x['gapVerdict'] != 'suspect' for x in misses)} of the {len(misses)} misses the gap was not even a suspect",
            f"The gap was first or second of the concepts the trace ranked for {says(t['gapFirstOrSecond'])}.",
            f"it was found for {says(t['byDistance']['2'])}",
            f"with the gap three links before it for {says(t['byDistance']['3'])}",
            # where the lead comes from, and when the rule was chosen
            "Its threshold and its ranking were chosen after seeing the first run",
            f"The trace finds {lead} more gaps than the count of misunderstandings in (a), and all of that lead comes "
            f"from its ranking",
            "which is exactly what that ranking looks for",
            "It is not evidence about real students.",
            # baseline (a)
            "A concept needs three wrong answers (the trace's `$need`)",
            f"It names the gap for {says(b['mostMistakes'], 'students')}.",
            f"The gap shared the most wrong answers with another concept for {says(b['mostMistakesGapTied'])}, and the "
            f"tie rule gave it to the gap for {b['mostMistakesFoundOnATie']['count']} of those",
            f"finds {says(b['mostMistakesByMisunderstanding'])}, {lead} fewer than the trace",
            f"Besides those {lead}, the walk accuses fewer students who have no gap",
            # baseline (b)
            f"It names the gap for {says(b['searchTop'])}, and {says(b['searchTopAny'])} if the passage is credited",
            f"introduces the concept the question tests for {says(b['searchTopIsAsked'])}",
            f"takes the {s['searchPassages']} best passages",
            f"It names the gap for {says(b['searchWithRecord'])}.",
            f"is among the concepts it chooses from for {says(b['searchCandidatesHoldGap'])}",
            f"with 20 passages it finds {says(by['20'])}, with 40 passages {says(by['40'])}",
            # when the right result is no gap
            f"({round(100 * s['chances']['chanceRight']['known'])}% right everywhere)",
            f"it declined for {says(d['noGap']['trace']['declined'])} and accused a concept for "
            f"{says(d['noGap']['trace']['accused'])}",
            f"(after {min(asked)} to {max(asked)} answers), it declined for {says(d['cutOff']['trace']['declined'])} and "
            f"accused a concept that is not the gap for {says(d['cutOff']['trace']['accused'])}",
            "they accused " + ", ".join(
                f"{says(d['noGap']['baselines'][k]['accused'])} for {what}" for k, what in zip(
                    order, ("(a)", "(a) by misunderstanding", "the top passage, and", "the fairer text search")))
            .replace(", and,", ", and") + "; for the cut-off students "
            + ", ".join(says(d["cutOff"]["baselines"][k]["accused"]) for k in order[:3]) + " and "
            + says(d["cutOff"]["baselines"][order[3]]["accused"]),
            # the controls
            f"For each of the {cut['students']} students the trace found",
            f"The diagnosis changed for {says(cut['diagnosisChanged'])}: for all {says(cut['onlyRoute']['diagnosisChanged'])} "
            f"where no other route of four links or fewer reached the gap ({cut['onlyRoute']['namedAnother']['count']} "
            f"named another concept and {cut['onlyRoute']['declined']['count']} declined), and for "
            f"{cut['otherRoute']['cuts'] - cut['otherRoute']['diagnosisKept']['count']} of the "
            f"{cut['otherRoute']['cuts']} where one did, the other {cut['otherRoute']['diagnosisKept']['count']} keeping "
            f"the gap, {says(cut['otherRoute']['diagnosisKept'])}",
            f"With {round(100 * other['removedFromTrace']['share'])}% of the links in use "
            f"({other['removedFromTrace']['draws'][0]['removed']} of {s['map']['linksInUse']}), drawn at random, taken out "
            f"of what the trace reads, in five draws, it found {', '.join(str(k) for k in draws[:-1])} and {draws[-1]} "
            f"of {n}; the first draw {says(other['removedFromTrace']['draws'][0]['found'])}, against {found}",
            f"With the {other['rejectedPutBack']['links']} links the review rejected put back in use it found "
            f"{says(other['rejectedPutBack']['found'])}",
            f"For students made from a map with {thin['linksSetAside']} links set aside ({thin['students']} students",
            f"the trace on the full map found {says(thin['traceReadsFullMap']['found'])}, against "
            f"{says(thin['traceReadsThinnerMap']['found'])} on the thinner map",
            # the limits
            f"so {round(100 * found / n)}% is what it does when the answers carry that signature",
            f"the intervals count the {n} students",
            "The trace's threshold and ranking were chosen after the first run of this benchmark",
        ]
        for claim in claims:
            with self.subTest(claim=claim[:70]):
                self.assertIn(claim, section)

    def test_the_second_models_students_keep_the_limits_its_author_was_given(self):
        with Graph(EXAMPLE_STORE) as graph:
            concepts, links, asked = benchmark.second_inputs(graph)
        for key in ("main", "heldBack"):
            made = second_students.students(concepts, links, asked, self.results["secondModel"][key]["seed"])
            rows = self.results["students"]["secondModel" if key == "main" else "secondModelHeldBack"]
            self.assertEqual((len(made), len(rows)), (100, 100))
            self.assertEqual([s["gaps"] for s in made], [r["gaps"] for r in rows])
            self.assertGreaterEqual(len({g for r in rows for g in r["gaps"]}), 40)
            for raw, row in zip(made, rows):
                answers = [a for s in raw["sessions"] for a in s["answers"]]
                times = [a["atMs"] for a in answers]
                self.assertIn(len(raw["gaps"]), (1, 2))
                self.assertTrue(3 <= len(raw["sessions"]) <= 10 and 40 <= len(answers) <= 300)
                self.assertTrue(all(a < b for a, b in zip(times, times[1:])))
                self.assertFalse(answers[-1]["correct"])
                self.assertGreater(row["linksBack"], 0)  # the last question needs a gap and is not on one

    def test_docs_benchmark_gives_the_second_model(self):
        second = self.results["secondModel"]
        main, held = second["main"], second["heldBack"]
        section = (REPO_DIR / "docs" / "benchmark.md").read_text(encoding="utf-8")
        count = "mostMistakesByMisunderstanding"
        for label, method in (("The trace", "trace"), ("Count of misunderstandings", count),
                              ("Most wrong answers", "mostMistakes"),
                              ("Text search, then the record", "searchWithRecord")):
            a, b = main["methods"][method], held["methods"][method]
            cells = [label, says(a["found"]), says(b["found"]),
                     *(f"{a[k]['count']} / {b[k]['count']}" for k in ("namedAnother", "declined", "cutOffAccused"))]
            with self.subTest(method=method):
                self.assertIn("| " + " | ".join(cells) + " |", section)

        trace, other = main["methods"]["trace"], main["methods"][count]
        later, other_later = held["methods"]["trace"], held["methods"][count]
        self.assertEqual(main["twoGaps"], held["twoGaps"])
        self.assertEqual(main["gapWithinReach"], held["gapWithinReach"])
        claims = [
            f"On these students the trace found fewer gaps than the count of misunderstandings: "
            f"{trace['found']['count']} of {trace['found']['of']} against {other['found']['count']}, and "
            f"{later['found']['count']} against {other_later['found']['count']} on a held-back seed.",
            f"It named a wrong concept for {trace['namedAnother']['count']} against the count's "
            f"{other['namedAnother']['count']} ({later['namedAnother']['count']} against "
            f"{other_later['namedAnother']['count']}), and named nothing for {trace['declined']['count']} against "
            f"{other['declined']['count']} ({later['declined']['count']} against {other_later['declined']['count']}). "
            f"It had a gap first or second for {trace['firstOrSecond']['count']} ({later['firstOrSecond']['count']}).",
            "Nothing in the trace, the other methods or the model was tuned on these students.",
            "written by a different AI coding tool from a brief that held only the course data and the task; "
            "it was told to read nothing else.",
            f"seed {main['seed']} | Found, held-back seed {held['seed']} |",
            f"({main['twoGaps']} of the {main['students']} lack two)",
            f"for {main['gapWithinReach']['count']} of the {main['students']} a gap lies within the four links",
            # the files its author says it read, quoted from its docstring
            "> Task files read: " + " ".join(second_students.__doc__.split("Task files read:")[1].split()),
        ]
        for claim in claims:
            with self.subTest(claim=claim[:70]):
                self.assertIn(claim, section)
        for run in (main, held):  # "finds less", "more cautious"
            ours, theirs = run["methods"]["trace"], run["methods"][count]
            self.assertLess(ours["found"]["count"], theirs["found"]["count"])
            self.assertLess(ours["namedAnother"]["count"], theirs["namedAnother"]["count"])
            self.assertGreater(ours["declined"]["count"], theirs["declined"]["count"])

    def test_docs_benchmark_gives_the_added_cases_and_the_rule_that_was_shipped(self):
        r, cases = self.results, self.results["cases"]
        t, d = r["trace"], r["declines"]
        n = t["found"]["of"]
        section = (REPO_DIR / "docs" / "benchmark.md").read_text(encoding="utf-8")
        count, earlier, every = "mostMistakesByMisunderstanding", "evidenceEarlier", "evidenceNoLinks"
        names = ("oneGap", "twoGaps", "noLabels", "randomOptions")

        def cell(case, method):
            figures = cases[case]["methods"].get(method)
            return says(figures["found"]) if figures else "cannot run"

        for label, method in (("The trace", "trace"), ("Count of misunderstandings", count),
                              ("Most wrong answers", "mostMistakes"), ("Top passage", "searchTop"),
                              ("Text search with the record", "searchWithRecord"),
                              ("The trace's counts, every concept", every),
                              ("The trace's counts, course order", earlier)):
            with self.subTest(method=method):
                self.assertIn("| " + " | ".join([label, *(cell(case, method) for case in names)]) + " |", section)

        two, none, random_options = (cases[case]["methods"] for case in names[1:])
        accused = cases["noLabels"]["noGap"]

        def paired(methods, method):
            return methods[method]["onlyTrace"]["count"], methods[method]["onlyThis"]["count"]

        claims = [
            f"The count of misunderstandings named the other gap for {two[count]['namedOtherGap']['count']} students, "
            f"and the trace's counts in course order for {two[earlier]['namedOtherGap']['count']}.",
            "the trace found the gap where that count did not for {}, and the reverse for {}; against the counts in "
            "course order, {} and {}.".format(*paired(two, count), *paired(two, earlier)),
            "The trace found the gap where the counts in course order did not for {} students, and the reverse for {}: "
            "a small lead".format(*paired(none, earlier)),
            f"It declined for {none['trace']['declined']['count']} of the {n}.",
            f"the trace accused {accused['trace']['count']} of {n}, the text search with the record "
            f"{accused['searchWithRecord']['count']}, the trace's counts in course order {accused[earlier]['count']} and "
            f"over every concept {accused[every]['count']}, most wrong answers {accused['mostMistakes']['count']} and the "
            f"top passage {accused['searchTop']['count']}.",
            "The trace found the gap where the counts in course order did not for {} students, and the reverse for {}. "
            "With the first rule".format(*paired(random_options, earlier)),
            # the rule that was shipped, on the committed seed: found / first or second / no gap accused / cut off accused
            f"(shipped)** | {t['found']['count']} / {t['gapFirstOrSecond']['count']} / "
            f"{d['noGap']['trace']['accused']['count']} / {d['cutOff']['trace']['accused']['count']} |",
            "These runs are not part of `benchmark`",
        ]
        for claim in claims:
            with self.subTest(claim=claim[:70]):
                self.assertIn(claim, section)
        # the count needing 3, on the committed seed (how often it had the gap first or second is not kept here)
        baselines = r["baselines"][count]["count"], *(d[run]["baselines"][count]["accused"]["count"]
                                                     for run in ("noGap", "cutOff"))
        self.assertRegex(section, r"\| The same, needing 3 \| {} / \d+ / {} / {} \|".format(*baselines))
        self.assertEqual(two["trace"]["namedOtherGap"]["count"], 0)  # "it cannot name the other"


if __name__ == "__main__":
    unittest.main()

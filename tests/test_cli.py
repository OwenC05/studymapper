"""What the commands print in a terminal: `python -m studymapper ...`, on the committed store, offline."""

import contextlib
import io
import os
import re
import unittest
from unittest import mock

from studymapper import cli, student
from studymapper.build import EXAMPLE_STORE
from studymapper.graph import Graph
from studymapper.model import REPO_DIR
from studymapper.web.server import STATIC_DIR

SAM = student.settings()


def run(*argv, uv=True):
    """What a command prints, and what it returns. ``uv`` says whether it is run as `uv run` runs it."""
    out = io.StringIO()
    with mock.patch.dict(os.environ):
        for name in ("UV", "UV_RUN_RECURSION_DEPTH"):
            os.environ.pop(name, None)
        if uv:
            os.environ["UV"] = "uv"
        with contextlib.redirect_stdout(out):
            code = cli.main(list(argv))
    return out.getvalue(), code


def sams_trace():
    """The trace's rows for Sam's last wrong answer, asked of the store directly."""
    with Graph(EXAMPLE_STORE, read_only=True) as graph:
        last = graph.run("MATCH (:Student {id: $s})-[:HAD]->()-[:INCLUDES]->(a:Attempt {correct: false}) "
                         "RETURN a.id AS id, a.atMs AS atMs ORDER BY a.atMs DESC LIMIT 1", {"s": SAM["id"]})[0]
        return graph.run_named("trace", {"student": SAM["id"], "attempt": last["id"], "asOf": last["atMs"],
                                         "excluded": [], **cli.RULE})


class DemoTest(unittest.TestCase):
    """`demo` is the first command the README gives, so it is the first thing a reader sees run."""

    @classmethod
    def setUpClass(cls):
        cls.text, cls.code = run("demo")
        cls.lines = cls.text.splitlines()
        cls.rows = sams_trace()

    def test_it_ends_well_and_every_line_fits_80_columns(self):
        self.assertEqual(self.code, 0)
        self.assertEqual([line for line in self.lines if len(line) > cli.WIDTH], [])
        self.assertLess(cli.WIDTH, 80)

    def test_the_diagnosis_is_read_before_the_course_and_the_map(self):
        top = self.rows[0]
        self.assertEqual(top["id"], SAM["gap"])
        named = self.lines.index(f"    {top['name']}")
        self.assertLess(named, 15)  # on the first screen, under the question it starts from
        self.assertLess(named, next(n for n, line in enumerate(self.lines) if line.startswith("The course:")))
        self.assertLess(named, self.lines.index("The map:"))

    def test_it_counts_the_answers_for_and_against_as_the_trace_does(self):
        top = self.rows[0]
        self.assertEqual((top["passes"], top["fails"], top["hits"]), (1, 2, 7))
        self.assertIn("  Suspected: 1 answer for it, 9 against.", self.lines)
        text = " ".join(self.text.split())
        self.assertIn("Against it: two wrong answers to its own questions, and seven wrong answers to other "
                      "questions that show a misunderstanding of it. For it: one right answer.", text)

    def test_it_gives_every_verdict_in_the_pages_words_with_how_many_concepts_have_it(self):
        self.assertIn(f"The trace reached {len(self.rows)} concepts, up to four links back.", self.text)
        for verdict, word, _ in cli.VERDICTS:
            with self.subTest(verdict=verdict):
                count = sum(1 for r in self.rows if r["verdict"] == verdict)
                self.assertTrue(any(re.match(rf" *{count}  {word}: ", line) for line in self.lines), word)
        self.assertEqual({r["verdict"] for r in self.rows} - {v for v, _, _ in cli.VERDICTS}, set())
        suspects = [r for r in self.rows if r["verdict"] == "suspect"]
        self.assertGreater(len(suspects), 1)
        for r in suspects:
            self.assertIn(f"{r['name']} ({r['passes']} for, {r['fails'] + r['hits']} against)", self.text)

    def test_its_verdict_words_and_what_they_mean_are_the_pages(self):
        page = (STATIC_DIR / "trace.js").read_text(encoding="utf-8")
        self.assertEqual([word for _, word, _ in cli.VERDICTS], ["Suspected", "Unclear", "No answers yet", "Ruled out"])
        for _, word, means in cli.VERDICTS:
            with self.subTest(word=word):
                self.assertIn(f'"{word}"', page)
                # the part of the sentence the page does not fill in from its own NEED, CLEAR or student
                fixed = max(re.split(r"\{\w+\}", means), key=len).strip()
                self.assertIn(fixed, page)

    def test_it_shows_the_chain_with_the_books_words_and_where_they_are_from(self):
        text = " ".join(self.text.split())
        names = {r["id"]: r["name"] for r in self.rows}
        links = self.rows[0]["links"]
        self.assertEqual(len(links), 2)
        for link in links:
            self.assertIn(f"{names[link['from']]} needs {names[link['to']]} (uses it) \"{link['quote']}\"", text)
        self.assertIn("Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree", text)
        # a bound is not broken over two lines
        self.assertTrue(any("O(E log V)" in line for line in self.lines))

    def test_it_names_the_query_file_it_ran_and_the_time_it_took(self):
        said = re.search(r"One read query, (\S+), worked this out in (\d+) ms, with no model\.",
                         " ".join(self.text.split()))
        self.assertTrue(said, self.text)
        self.assertTrue((REPO_DIR / said.group(1)).is_file(), said.group(1))
        self.assertEqual(said.group(1), "studymapper/queries/trace.cypher")

    def test_it_says_sam_is_invented_and_that_no_file_is_changed(self):
        text = " ".join(self.text.split())
        self.assertIn("Sam is an invented student: a script wrote all 257 of Sam's answers, over 10 sessions.", text)
        self.assertIn("(opened read-only; no file is changed)", self.lines[1])

    def test_it_ends_with_what_to_run_next_as_this_run_was_started(self):
        tail = self.lines[self.lines.index("Next:"):]
        self.assertEqual(tail[1], "  uv run --locked python -m studymapper serve")
        self.assertIn("  uv run --locked python -m studymapper --help", tail)
        plain, _ = run("demo", uv=False)  # the README's pip path: no uv to run
        self.assertIn("\n  python -m studymapper serve\n", plain)
        self.assertNotIn("uv run", plain)

    def test_with_no_suspect_it_says_so_and_names_no_concept(self):
        asked = Graph.run_named

        def nothing_suspected(graph, name, params=None):
            rows = asked(graph, name, params)
            return [{**r, "verdict": "unclear"} for r in rows] if name == "trace" else rows

        with mock.patch.object(Graph, "run_named", nothing_suspected):
            text, code = run("demo")
        self.assertEqual(code, 0)
        said = " ".join(text.split())
        self.assertIn("Sam's own answers point to no one concept: none has at least three more answers against it "
                      "than for it. The script planted one gap in Sam's answers: Heap property.", said)
        self.assertNotIn("Suspected:", text.split("Its verdict on each:")[0])
        self.assertIn("   0  Suspected: ", text)
        self.assertEqual([line for line in text.splitlines() if len(line) > cli.WIDTH], [])


if __name__ == "__main__":
    unittest.main()

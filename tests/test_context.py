"""The tutor pack follows the trace, cites the stored text, and matches the example in the docs."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from studymapper import context, student
from studymapper.build import EXAMPLE_STORE, SOURCES_DIR, WORK_DIR
from studymapper.graph import Graph
from studymapper.ingest import find_quote, read_course
from studymapper.model import REPO_DIR


def command(*args):
    return subprocess.run([sys.executable, "-m", "studymapper", "context", *args], cwd=REPO_DIR,
                          capture_output=True, text=True, encoding="utf-8")


class ContextPackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.student = student.settings()["id"]
        cls.graph = Graph(EXAMPLE_STORE, read_only=True)
        cls.addClassCleanup(cls.graph.close)
        cls.pack = context.build(cls.graph, cls.student)
        cls.history = cls.graph.run_named("answers", {"student": cls.student})

    def test_repeatable_from_a_fresh_read_only_connection(self):
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            repeat = context.build(graph, self.student)
        self.assertEqual(self.pack, repeat)
        self.assertEqual(context.render_markdown(self.pack), context.render_markdown(repeat))
        self.assertEqual(context.render_json(self.pack), context.render_json(repeat))
        self.assertEqual(json.loads(context.render_json(self.pack)), self.pack)

    def test_last_wrong_answer_and_first_two_rows_are_the_stores_own(self):
        last = next(a for a in self.history if not a["correct"])
        self.assertEqual(self.pack["attempt"]["id"], last["attempt"])
        question = self.graph.run_named("question", {"question": last["question"]})[0]
        right = next(o for o in question["options"] if o["correct"])
        self.assertEqual(self.pack["question"], {"id": last["question"], "stem": last["stem"],
                                                 "chosen": last["chose"], "right": right["text"]})
        rows = self.graph.run_named("trace", {"student": self.student, "attempt": last["attempt"],
                                             "asOf": last["atMs"], "excluded": [], "need": 3, "clear": 2})
        keys = ("id", "name", "verdict", "hops", "passes", "fails", "hits", "since", "score", "downstream")
        self.assertEqual(self.pack["concepts"], [{key: row[key] for key in keys} for row in rows[:2]])
        self.assertEqual([c["id"] for c in self.pack["chain"]], rows[0]["chain"])
        names = {row["id"]: row["name"] for row in rows}
        self.assertEqual([c["name"] for c in self.pack["chain"]], [names[c] for c in rows[0]["chain"]])
        keys = ("from", "to", "kind", "quote", "passageId")
        self.assertEqual([[link[k] for k in keys] for link in self.pack["links"]],
                         [[link[k] for k in keys] for link in rows[0]["links"]])

    def test_every_book_quote_and_the_entire_reread_are_verbatim_in_both_formats(self):
        stored = {p["id"]: p for p in self.graph.run(
            "MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage) RETURN p.id AS id, p.text AS text, "
            "p.heading AS heading, p.locator AS locator, m.book AS book")}
        pack = json.loads(context.render_json(self.pack))
        quotes = []
        for citation in [*pack["links"], pack["reread"]]:
            passage = stored[citation["passageId"]]
            self.assertEqual((citation["heading"], citation["locator"]), (passage["heading"], passage["locator"]))
            self.assertEqual(citation["book"], {"ods": "Open Data Structures", "erickson": "Algorithms"}[passage["book"]])
            quote = citation.get("quote", citation.get("text"))
            self.assertEqual(find_quote(passage["text"], quote), quote)
            quotes.append(quote)
        reread = pack["reread"]
        self.assertEqual(reread["passageId"], self.graph.run_named("concept", {"concept": pack["concepts"][0]["id"]})[0]["passageId"])
        original = stored[reread["passageId"]]["text"]
        self.assertTrue(original.startswith(reread["text"]))
        self.assertEqual(reread["text"].split(), original.split()[:120])
        # Check the printed block quotes too, including internal paragraph breaks.
        blocks = re.findall(r"^>.*(?:\n>.*)*", context.render_markdown(pack), re.M)
        self.assertEqual(["\n".join(line[2:] for line in block.splitlines()) for block in blocks], quotes)

    def check_evidence(self, pack, selected):
        chain = {c["id"] for c in pack["chain"]}
        rows = [r for r in self.history if r["atMs"] <= selected["atMs"]
                and (r["concept"] in chain or r["about"] in chain)]
        expected = []
        for row in sorted(rows, key=lambda r: (r["atMs"], r["attempt"])):
            date = datetime.fromtimestamp(row["atMs"] / 1000, timezone.utc).date().isoformat()
            expected.append({"attempt": row["attempt"], "date": date, "tested": row["conceptName"],
                             "correct": row["correct"], "about": row["aboutName"], "misconception": row["misconception"]})
        self.assertEqual(pack["answers"], expected)

    def test_answers_on_the_chain_include_wrong_choices_elsewhere_once(self):
        self.check_evidence(self.pack, next(a for a in self.history if not a["correct"]))

    def test_explicit_attempt_stops_at_its_date_and_json_counts_what_it_prints(self):
        earlier = next(a for a in self.history if not a["correct"] and a["atMs"] < self.pack["attempt"]["atMs"])
        result = command("--student", self.student, "--attempt", earlier["attempt"], "--store", str(EXAMPLE_STORE),
                         "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        rendered, summary = result.stdout.rstrip("\n").rsplit("\n", 1)
        pack = json.loads(rendered)
        self.assertEqual((pack["attempt"]["id"], pack["attempt"]["atMs"]), (earlier["attempt"], earlier["atMs"]))
        self.check_evidence(pack, earlier)
        self.assertEqual(summary.split(". ")[0], f"This pack: {len(rendered.split())} words")

    def test_word_counts_against_the_original_chapter_files(self):
        course = read_course(SOURCES_DIR)
        concepts = {c["id"] for c in self.pack["chain"]}
        introduced = self.graph.run("MATCH (p:Passage)-[:INTRODUCES]->(c:Concept) WHERE c.id IN $concepts "
                                    "RETURN p.id AS id", {"concepts": list(concepts)})
        used = {p["id"] for p in introduced} | {link["passageId"] for link in self.pack["links"]}
        modules = [m for m in course.modules if any(p.id in used for p in m.passages)]
        chapter_words = sum(len(p.text.split()) for m in modules for p in m.passages)
        course_words = sum(len(p.text.split()) for p in course.passages())
        self.assertEqual(context.sizes(self.graph, self.pack),
                         (len(context.render_markdown(self.pack).split()), chapter_words, course_words))
        for render in (context.render_markdown, context.render_json):
            rendered = render(self.pack)
            self.assertEqual(context.sizes(self.graph, self.pack, rendered),
                             (len(rendered.split()), chapter_words, course_words))

    def test_documented_block_is_the_complete_output_of_the_default_command(self):
        result = command()
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = (REPO_DIR / "docs" / "context-pack.md").read_text(encoding="utf-8")
        blocks = re.findall(r"^```text\n(.*?)^```$", doc, re.M | re.S)
        self.assertEqual(blocks, [result.stdout])
        pack, summary = result.stdout.rstrip("\n").rsplit("\n", 1)
        self.assertTrue(pack.endswith("\n"))  # the size line is outside the final Markdown block quote
        self.assertTrue(summary.startswith(f"This pack: {len(pack.split())} words."))


class OneConceptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        WORK_DIR.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=WORK_DIR)
        cls.addClassCleanup(tmp.cleanup)
        cls.store = Path(tmp.name) / "store"
        with Graph(cls.store, read_only=False) as graph:
            graph.run("CREATE (:Course {id: 'c'})-[:HAS_MODULE]->(:Module {id: 'm', book: 'Book'})"
                      "-[:HAS_PASSAGE]->(p:Passage {id: 'p', heading: 'Chapter', text: $text, "
                      "locator: 'book#p'})-[:INTRODUCES]->(c:Concept {id: 'root', name: 'Root'}) "
                      "CREATE (q:Question {id: 'q', stem: 'Which?'})-[:TESTS]->(c) "
                      "CREATE (q)-[:HAS_OPTION]->(y:Option {id: 'y', text: 'Yes', correct: true, position: 1}) "
                      "CREATE (q)-[:HAS_OPTION]->(n:Option {id: 'n', text: 'No', correct: false, position: 2}) "
                      "CREATE (n)-[:SHOWS]->(:Misconception {id: 'wrong', text: 'Mistakes one for two.'})-[:ABOUT]->(c) "
                      "CREATE (:Student {id: 'kit', name: 'Kit', invented: true})-[:HAD]->(:Session)-[:INCLUDES]->"
                      "(wrong:Attempt {id: 'kit-1', correct: false, atMs: 1})-[:ANSWERS]->(q) "
                      "CREATE (wrong)-[:CHOSE]->(n) "
                      "CREATE (:Student {id: 'lee', name: 'Lee', invented: true})-[:HAD]->(:Session)-[:INCLUDES]->"
                      "(right:Attempt {id: 'lee-1', correct: true, atMs: 1})-[:ANSWERS]->(q) "
                      "CREATE (right)-[:CHOSE]->(y)", {"text": "First  two\nparagraphs."})
            graph.run("CREATE (:Course {id: 'other'})-[:HAS_MODULE]->(:Module {id: 'outside'})-[:HAS_PASSAGE]->"
                      "(:Passage {id: 'extra', text: 'This belongs to another course.'})")

    def test_one_row_chain_has_no_links_and_its_short_passage_is_kept_whole(self):
        with Graph(self.store, read_only=True) as graph:
            pack = context.build(graph, "kit")
            self.assertEqual([c["id"] for c in pack["concepts"]], ["root"])
            self.assertEqual(pack["links"], [])
            self.assertEqual(pack["reread"]["text"], "First  two\nparagraphs.")
            self.assertEqual(context.sizes(graph, pack)[1:], (3, 3))

    def test_student_with_only_right_answers_gets_status_one_and_a_clear_message(self):
        for extra in ([], ["--attempt", "lee-1"], ["--attempt", "kit-1"]):
            with self.subTest(extra=extra):
                result = command("--store", str(self.store), "--student", "lee", *extra)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("No wrong answer for student 'lee'", result.stderr)
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()

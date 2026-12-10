"""What the page shows: the trace of a wrong answer, the export the browser rebuilds the store from, and
the local server. All of it on the committed store, offline."""

import contextlib
import io
import json
import re
import threading
import unittest
import urllib.error
import urllib.request
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer

from studymapper import cli, extract, questions, student
from studymapper.build import EXAMPLE_STORE, SOURCES_DIR
from studymapper.export import export_store, replay
from studymapper.graph import QUERY_DIR, Graph, query_text
from studymapper.ingest import read_course
from studymapper.web.server import STATIC_DIR, make_handler

SAM = student.settings()
# The queries the page runs (the write_ ones build the store).
PAGE_QUERIES = sorted(p.stem for p in QUERY_DIR.glob("*.cypher") if not p.stem.startswith("write_"))


class TraceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = Graph(EXAMPLE_STORE, read_only=True)
        cls.last = cls.graph.run(
            "MATCH (:Student {id: $s})-[:HAD]->()-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question) "
            "RETURN a.id AS id, a.atMs AS atMs, a.correct AS correct, q.id AS question ORDER BY a.atMs DESC LIMIT 1",
            {"s": SAM["id"]})[0]

    @classmethod
    def tearDownClass(cls):
        cls.graph.close()

    def trace(self, **changes):
        params = {"student": SAM["id"], "attempt": self.last["id"], "asOf": self.last["atMs"],
                  "excluded": [], "need": 3, "clear": 2, **changes}
        return self.graph.run_named("trace", params)

    def test_the_demo_answer_is_the_scripted_wrong_one(self):
        self.assertEqual(self.last["question"], SAM["review"]["lastQuestion"])
        self.assertFalse(self.last["correct"])

    def test_the_trace_finds_the_planted_gap(self):
        rows = self.trace()
        self.assertEqual(rows[0]["verdict"], "suspect")
        self.assertEqual(rows[0]["id"], SAM["gap"])
        # The chain it shows runs from the question's concept to the gap, one link per hop, each with its quote.
        chain, links = rows[0]["chain"], rows[0]["links"]
        self.assertEqual(chain[0], "dijkstra-running-time")
        self.assertEqual(len(links), rows[0]["hops"])
        self.assertEqual([(l["from"], l["to"]) for l in links], list(zip(chain, chain[1:])))
        self.assertTrue(all(l["quote"] and l["passageId"] for l in links))

    def test_without_the_last_link_the_gap_is_not_reached(self):
        chain = self.trace()[0]["chain"]
        rows = self.trace(excluded=[f"{chain[-2]}>{chain[-1]}"])
        self.assertNotIn(SAM["gap"], [r["id"] for r in rows])
        self.assertEqual(rows[0]["id"], chain[-2])

    def test_before_any_answer_nothing_is_suspected(self):
        rows = self.trace(asOf=0)
        self.assertTrue(rows)
        self.assertEqual({r["verdict"] for r in rows}, {"untested"})

    def test_sam_is_made_again_exactly_from_the_seed(self):
        course = read_course(SOURCES_DIR)
        cmap = extract.build_map(course, client=None, log=lambda *_: None)
        qset = questions.build_questions(course, cmap, client=None, log=lambda *_: None)
        record = student.invent(cmap, qset)
        stored = self.graph.run(
            "MATCH (:Student {id: $s})-[:HAD]->(se:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question), "
            "(a)-[:CHOSE]->(o:Option) RETURN a.id AS id, se.id AS session, q.id AS question, o.id AS option, "
            "a.correct AS correct, a.atMs AS atMs ORDER BY a.atMs", {"s": SAM["id"]})
        made = [{k: a[k] for k in ("id", "session", "question", "option", "correct", "atMs")}
                for a in sorted(record["attempts"], key=lambda a: a["atMs"])]
        self.assertEqual(stored, made)


def page_statement(name):
    """One of study.js's write statements, as the page sends it."""
    literal = r'"(?:[^"\\]|\\.)*"'
    found = re.search(rf"const {name} = ((?:{literal}[\s+]*)+);", (STATIC_DIR / "study.js").read_text(encoding="utf-8"))
    assert found, f"study.js has no {name}"
    return "".join(json.loads(part) for part in re.findall(literal, found.group(1)))


class StudyWritesTest(unittest.TestCase):
    """What the study section writes into the tab's store, run on a copy of the store as the browser holds it."""

    @classmethod
    def setUpClass(cls):
        cls.export = export_store(EXAMPLE_STORE)

    def setUp(self):
        self.conn = replay(self.export)
        self.addCleanup(self.conn.close)
        last = self.rows(query_text("answers"), {"student": SAM["id"]})
        self.last_wrong = next(a["attempt"] for a in last if not a["correct"])
        self.later = last[0]["atMs"] + 1000
        self.rows(page_statement("WRITE_SESSION"), {"student": SAM["id"], "session": "visit", "startMs": self.later})

    def rows(self, cypher, params=None):
        return [row.to_dict() for row in self.conn.execute(cypher, params).fetchall()]

    def read(self):
        params = {"student": SAM["id"], "attempt": self.last_wrong, "asOf": self.later + 60000, "excluded": [],
                  "need": 3, "clear": 2, "concept": SAM["gap"]}
        return {name: self.rows(query_text(name), params)
                for name in ("trace", "mastery", "ready_next", "answers", "evidence")}

    def test_an_answer_is_counted_by_the_trace(self):
        before = next(r for r in self.read()["trace"] if r["id"] == SAM["gap"])
        right = self.rows("MATCH (q:Question)-[:TESTS]->(:Concept {id: $c}), (q)-[:HAS_OPTION]->(o:Option {correct: true}) "
                          "RETURN q.id AS question, o.id AS option ORDER BY question LIMIT 1", {"c": SAM["gap"]})[0]
        self.rows(page_statement("WRITE_ATTEMPT"),
                  {"session": "visit", "id": "visit-1", "atMs": self.later, "correct": True, **right})
        after = self.read()
        self.assertEqual(after["answers"][0]["attempt"], "visit-1")
        now = next(r for r in after["trace"] if r["id"] == SAM["gap"])
        self.assertEqual((now["passes"], now["fails"], now["hits"]), (before["passes"] + 1, before["fails"], before["hits"]))

    def test_an_explanation_is_kept_on_its_session_and_concept_and_nothing_counts_it(self):
        before = self.read()
        write = page_statement("WRITE_EXPLANATION")
        # saved as it is compared; then two points ticked on the first, and none on the second
        for number in (1, 2):
            self.rows(write, {"session": "visit", "concept": SAM["gap"], "id": f"visit-{number}", "atMs": self.later,
                              "text": "No value is smaller than its parent's."})
        self.rows(page_statement("WRITE_COVERS"), {"id": "visit-1", "covered": [1, 3]})
        kept = self.rows(
            "MATCH (:Student {id: $s})-[:HAD]->(se:Session)-[:WROTE]->(e:Explanation)-[:EXPLAINS]->(c:Concept) "
            "RETURN e.id AS id, se.id AS session, c.id AS concept, e.text AS text, "
            "COLLECT { MATCH (e)-[:COVERS]->(p:Point)<-[:HAS_POINT]-(c) RETURN p.position ORDER BY p.position } AS covered "
            "ORDER BY id", {"s": SAM["id"]})
        self.assertEqual([(k["id"], k["session"], k["concept"], k["covered"]) for k in kept],
                         [("visit-1", "visit", SAM["gap"], [1, 3]), ("visit-2", "visit", SAM["gap"], [])])
        self.assertEqual(kept[0]["text"], "No value is smaller than its parent's.")
        self.assertEqual(self.read(), before)


def static(name):
    return (STATIC_DIR / name).read_text(encoding="utf-8")


def first_group(pattern, source):
    """The first group of a pattern that has to be there."""
    match = re.search(pattern, source)
    assert match, f"{pattern} is not in the file"
    return match.group(1)


def stated(source, name):
    """A number study.js or explore.js holds under a name."""
    return float(first_group(rf"\b{name} = ([0-9.]+)", source))


class StudyWordsTest(unittest.TestCase):
    """What the study section says about rules that live elsewhere, held to where they live."""

    def test_the_sentences_about_the_trace_take_their_numbers_from_its_parameters(self):
        code = "\n".join(re.sub(r"(^|\s)//.*", "", line) for line in static("study.js").splitlines())
        # no count the rule turns on is written into a sentence: the page says the $need and $clear it passed
        self.assertEqual(re.findall(r"(?i)\b(?:two|three)\b|\b[2-9] (?:more|right|wrong|answers?)\b", code), [])
        for said in ("S.need = params.need", "S.clear = params.clear", "word(S.need)", "word(S.clear)"):
            self.assertIn(said, code)
        # and there is one pair of values to say: no second place in the file holds its own
        self.assertEqual(len(set(re.findall(r"need: (\d+), clear: (\d+)", code))), 1)

    def test_the_figures_it_quotes_are_the_ones_in_force(self):
        study = static("study.js")
        self.assertEqual(stated(study, "SHOWN"), stated(static("explore.js"), "SHOWN"))
        step = stated(study, "SCORE_STEP")
        self.assertIn(f"{1 - step:g} * score + {step:g} * x", query_text("mastery"))
        self.assertIn(f"[0..{stated(study, 'READY_LAST'):g}]", query_text("ready_next"))

    def test_a_link_is_labelled_as_the_trace_labels_it(self):
        labels = re.findall(r'"([^"]+)"', first_group(r"const CHECKED = \{([^}]*)\};", static("study.js")))
        self.assertEqual(len(labels), 2)
        for label in labels:
            self.assertIn(label, static("trace.js"))

    def test_every_quote_the_reading_step_underlines_is_in_its_passage(self):
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            rows = graph.run("MATCH (p:Passage)-[i:INTRODUCES]->(c:Concept) "
                             "RETURN c.id AS concept, p.text AS text, i.quote AS quote")
        self.assertTrue(rows)
        self.assertEqual([r["concept"] for r in rows if r["quote"] not in r["text"]], [])


class LinkCheckTest(unittest.TestCase):
    def test_each_links_origin_is_what_the_checks_record(self):
        # The trace labels each link by its origin: `reviewed` ones a check judged, `extracted` ones none drew.
        found = extract.verdicts()
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            links = graph.run("MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) "
                              "RETURN a.id AS a, b.id AS b, r.origin AS origin, r.status AS status")
        for link in links:
            verdict = found.get((link["a"], link["b"]))
            expected = ("extracted", "active") if verdict is None else (
                "reviewed", "rejected" if verdict == "wrong" else "active")
            self.assertEqual((link["origin"], link["status"]), expected, (link["a"], link["b"]))
        self.assertEqual({link["origin"] for link in links}, {"extracted", "reviewed"})
        # and the page says the checks were models': so must every file they are recorded in
        for path in extract.REVIEW_FILES:
            self.assertIn("a model's check and not a person's",
                          json.loads(path.read_text(encoding="utf-8"))["checkedBy"])


class DemoTest(unittest.TestCase):
    def test_the_demo_prints_the_diagnosis_and_the_chain_to_it(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["demo"]), 0)
        text = " ".join(out.getvalue().split())
        self.assertIn("Open Data Structures, ch. 10: Heaps", text)
        self.assertIn("Sam's own answers point to: Heap property", text)
        self.assertIn("It is the gap the script planted in Sam's answers.", text)
        self.assertIn("BinaryHeap needs Heap property (uses it)", text)


class ExportTest(unittest.TestCase):
    def test_the_browser_copy_answers_every_page_query_as_the_store_does(self):
        export = export_store(EXAMPLE_STORE)
        conn = replay(export)
        try:
            with Graph(EXAMPLE_STORE, read_only=True) as graph:
                last = graph.run("MATCH (a:Attempt) RETURN a.id AS id, a.atMs AS atMs ORDER BY a.atMs DESC LIMIT 1")[0]
                params = {"student": SAM["id"], "attempt": last["id"], "asOf": last["atMs"], "excluded": [],
                          "need": 3, "clear": 2, "question": SAM["review"]["lastQuestion"],
                          "concept": SAM["gap"], "passage": "ods-10.1", "target": "dijkstra-running-time"}
                for name in PAGE_QUERIES:
                    with self.subTest(query=name):
                        expected = graph.run_named(name, params)
                        got = [row.to_dict() for row in conn.execute(query_text(name), params).fetchall()]
                        # Sam has answered every concept, so find_gap_next has nothing left to ask.
                        self.assertTrue(expected or name == "find_gap_next", name)
                        self.assertEqual(json.dumps(got, sort_keys=True), json.dumps(expected, sort_keys=True))
                self.assertEqual(export["counts"], graph.run_named("counts")[0])
        finally:
            conn.close()


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = Graph(EXAMPLE_STORE, read_only=True)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.graph, "store/example"))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.graph.close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=30) as response:
            return response.status, response.read()

    def post(self, body):
        request = urllib.request.Request(self.base + "/api/run", data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())

    def test_serves_the_page_its_settings_and_the_query_text(self):
        status, page = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"StudyMapper", page)
        config = json.loads(self.get("/config.json")[1])
        self.assertEqual((config["engine"], config["readOnly"]), ("python", True))
        self.assertEqual(self.get("/queries/trace.cypher")[1].decode("utf-8"), query_text("trace"))
        # the sentences the reviews found untrue stay gone
        self.assertIn(b"Each with a quote from the book", page)
        for untrue in (b"sentence that shows it", b"What a judge asks", b"earliest concept"):
            self.assertNotIn(untrue, page)
        self.assertNotIn(b"every query on the page counts it", self.get("/study.js")[1])

    def test_runs_a_named_query_and_typed_cypher(self):
        answer = self.post({"name": "counts"})
        self.assertEqual(answer["rows"][0]["questions"], len(self.graph.run("MATCH (q:Question) RETURN q.id")))
        answer = self.post({"cypher": "MATCH (c:Concept {id: $id}) RETURN c.name AS name", "params": {"id": SAM["gap"]}})
        self.assertEqual(answer["columns"], ["name"])
        self.assertEqual(answer["rows"], [{"name": "Heap property"}])

    def test_refuses_writes_and_reports_errors(self):
        self.assertIn("error", self.post({"cypher": "CREATE (:Concept {id: 'x'})"}))
        self.assertIn("error", self.post({"cypher": "MATCH (n RETURN n"}))
        self.assertEqual(self.graph.run("MATCH (c:Concept {id: 'x'}) RETURN c.id"), [])

    def test_serves_nothing_outside_its_folders(self):
        for path in ("/../README.md", "/%2e%2e/README.md", "/queries/../graph.py", "/queries/write_links.cypher.bak",
                     "/fonts/../../graph.py"):
            with self.subTest(path=path):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.get(path)
                self.assertEqual(caught.exception.code, 404)


class Outline(HTMLParser):
    """The page's elements, each with its parent and the text inside it: enough to say what is in what."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open, self.nodes = [], []

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": dict(attrs), "parent": self.open[-1] if self.open else None, "text": ""}
        self.nodes.append(node)
        if tag not in self.VOID:
            self.open.append(node)

    def handle_endtag(self, tag):
        for at in range(len(self.open) - 1, -1, -1):
            if self.open[at]["tag"] == tag:
                del self.open[at:]
                break

    def handle_data(self, data):
        for node in self.open:
            node["text"] += data


def words(node):
    return " ".join(node["text"].split())


def classes(node):
    return (node["attrs"].get("class") or "").split()


# The rows of "Look closer": the section each opens, its title and its one line.
ROWS = [
    ("trace", "The full trace", "Every concept it weighed, the book's words on each link, and what happens when you cut one."),
    ("study", "Study as Sam", "Answer, read the passage, explain it back. Each answer is written to the graph."),
    ("made", "How the map was made", "A model proposed it from two open textbooks. Code kept only links whose quote is in the text."),
    ("checks", "How it was checked", "Models reviewed the links, and the trace ran on invented students. The limits are here."),
    ("query", "The Cypher console", "Run the page's queries, or your own, on the store in this tab."),
    ("faq", "Common questions", "Who Sam is, who checked the links, and what is not shown yet."),
]


class ShortPageTest(unittest.TestCase):
    """The page's shape: a short main flow, and everything else one click away, in a row of "Look closer"."""

    @classmethod
    def setUpClass(cls):
        outline = Outline()
        outline.feed(static("index.html"))
        cls.nodes = outline.nodes
        cls.ids = {n["attrs"]["id"]: n for n in cls.nodes if n["attrs"].get("id")}

    def inside(self, node, ancestor):
        while node is not None and node is not ancestor:
            node = node["parent"]
        return node is ancestor

    def test_the_main_flow_is_the_hero_and_four_sections_in_order(self):
        main = next(n for n in self.nodes if n["tag"] == "main")
        flow = [n for n in self.nodes if n["parent"] is main]
        self.assertEqual([n["tag"] for n in flow], ["section"] * 5)
        self.assertIn("hero", classes(flow[0]))
        self.assertEqual([n["attrs"].get("id") for n in flow[1:]], ["you", "map", "statement", "closer"])
        said = {
            "you": "Find your own gap Pick a topic and answer a few questions. A Cypher query chooses each one to "
                   "halve what is left, the way git bisect does.",
            "map": "Every arrow means needs, and carries the textbook's own words. Pick a concept.",
            "statement": "The trace is one Cypher query",
            "closer": "Look closer Everything behind the demo, one click each.",
        }
        for section, sentence in said.items():
            self.assertIn(sentence, words(self.ids[section]), section)
        # the two ways on from the query: the console, and the whole of it in the trace's row
        ways = [(n["tag"], words(n), n["attrs"].get("href")) for n in self.nodes
                if self.inside(n, self.ids["statement"]) and "btn" in classes(n)]
        self.assertEqual(ways, [("button", "Open it in the console", None), ("a", "Read all of it", "#t-query")])

    def test_the_other_six_sections_are_closed_rows_of_look_closer(self):
        rows = [n for n in self.nodes if "sm-row" in classes(n)]
        self.assertEqual(len(rows), len(ROWS))
        for row, (section_id, title, line) in zip(rows, ROWS):
            with self.subTest(row=section_id):
                self.assertTrue(self.inside(row, self.ids["closer"]))
                head, section = [n for n in self.nodes if n["parent"] is row]
                # a button, so that Enter and Space open it, which says what it opens and that it is closed
                self.assertEqual((head["tag"], head["attrs"].get("type"), head["attrs"]["aria-controls"],
                                  head["attrs"]["aria-expanded"]), ("button", "button", section_id, "false"))
                self.assertEqual(words(head), f"{title} {line}".strip())
                # every row has its line, and the button is named by the title and described by the line, so a
                # screen reader says the name first and the line after it
                self.assertTrue(line, section_id)
                named, described = head["attrs"]["aria-labelledby"], head["attrs"]["aria-describedby"]
                self.assertEqual((words(self.ids[named]), words(self.ids[described])), (title, line))
                # the section as it was, under its old id, and not on the page until its row is opened
                self.assertEqual((section["tag"], section["attrs"]["id"]), ("section", section_id))
                self.assertIn("hidden", section["attrs"])
                self.assertIn(section["attrs"]["aria-labelledby"], self.ids)

    def test_the_bar_and_the_footer_point_at_the_new_places(self):
        bar = [(words(n), n["attrs"]["href"]) for n in self.nodes if n["tag"] == "a" and "nav__link" in classes(n)]
        self.assertEqual(bar, [("Try it", "#you"), ("Map", "#map"), ("The query", "#statement"), ("Look closer", "#closer")])
        columns = [n for n in self.nodes if "footer__col" in classes(n)]
        links = [[(words(a), a["attrs"]["href"]) for a in self.nodes if a["tag"] == "a" and self.inside(a, column)]
                 for column in columns]
        self.assertLessEqual(len(columns), 4)
        self.assertTrue(all(len(column) == 2 for column in links), links)
        footer = dict(pair for column in links for pair in column)
        self.assertEqual(footer["Find your own gap"], "#you")
        # a footer link to a row is called what the row is called
        titles = {f"#{section_id}": title for section_id, title, _ in ROWS}
        for said, href in footer.items():
            if href in titles:
                self.assertEqual(said, titles[href])

    def test_every_link_within_the_page_names_something_on_it(self):
        # in the page and in what its scripts draw: a link into a row opens the row, so its id has to be there
        for path in sorted([*STATIC_DIR.glob("*.html"), *STATIC_DIR.glob("*.js")]):
            for target in re.findall(r'href="#([A-Za-z][\w-]*)"', path.read_text(encoding="utf-8")):
                with self.subTest(file=path.name, link=target):
                    self.assertIn(target, self.ids)

    def test_the_rows_say_who_made_and_checked_the_map(self):
        page = " ".join(static("index.html").split())
        self.assertIn("A model proposed", words(self.ids["made"]))
        self.assertIn("Claude models", words(self.ids["checks"]))
        for hype in ("leverage", "seamless", "robust"):
            self.assertNotIn(hype, page.lower())

    def test_the_own_course_answer_names_a_command_and_a_guide_that_exist(self):
        answer = next(n for n in self.nodes if "faq__item" in classes(n) and "my own course" in words(n))
        self.assertIn("build-course builds a store from a folder of files that describe your course", words(answer))
        self.assertIn("No command writes the questions for you.", words(answer))
        self.assertIn("build-course", cli._parser()[1])
        guide = [n["attrs"]["href"] for n in self.nodes if n["tag"] == "a" and self.inside(n, answer)]
        self.assertEqual(guide, ["https://github.com/OwenC05/studymapper/blob/main/docs/your-own-course.md"])
        self.assertTrue((STATIC_DIR.parents[2] / "docs" / "your-own-course.md").is_file())


if __name__ == "__main__":
    unittest.main()

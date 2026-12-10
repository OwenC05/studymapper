"""The first screen's picture is drawn from a file made when the page is built: the trace of Sam's last wrong
answer, run by Python on the store. These check that the file is that trace, with the parameters the page's own
trace view uses, that build-site writes it, and that `serve`, which has no built page, answers the same file
from the store it has open. All offline, on the committed store."""

import contextlib
import io
import json
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from studymapper import student
from studymapper.build import EXAMPLE_STORE
from studymapper.export import build_site, hero_trace
from studymapper.graph import Graph
from studymapper.web.server import STATIC_DIR, make_handler

SAM = student.settings()


def built(case):
    """A copy of the example store, and the page build-site makes from it, in a folder removed after the test."""
    scratch = tempfile.TemporaryDirectory()
    case.addCleanup(scratch.cleanup)
    root = Path(scratch.name).resolve()
    store = root / "store"
    shutil.copytree(EXAMPLE_STORE, store)
    wasm = root / "wasm"   # stand-ins for Relate's browser build: build_site only copies these files
    wasm.mkdir()
    for name in ("relate.js", "relate_bg.wasm", "trap.js", "README.md"):
        (wasm / name).write_bytes(b"")
    (wasm / "package.json").write_text(json.dumps({"version": "1.5.0"}), encoding="utf-8")
    return store, build_site(store, wasm, root / "site")


class HeroTrace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hero = hero_trace(EXAMPLE_STORE)
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            cls.answers = graph.run_named("answers", {"student": SAM["id"]})
            cls.rows = graph.run_named("trace", cls.hero["params"])

    def test_it_starts_from_the_last_wrong_answer_and_counts_every_answer(self):
        wrong = [a for a in self.answers if not a["correct"]]
        newest = max(wrong, key=lambda a: a["atMs"])
        self.assertEqual(self.hero["answer"], {"attempt": newest["attempt"], "atMs": newest["atMs"], "chose": newest["chose"]})
        self.assertTrue(newest["chose"])   # the option's own words, which the first screen quotes
        self.assertEqual(newest["question"], SAM["review"]["lastQuestion"])
        self.assertEqual(self.hero["params"]["attempt"], newest["attempt"])
        self.assertEqual(self.hero["params"]["asOf"], max(a["atMs"] for a in self.answers))
        self.assertEqual(self.hero["student"], {"id": SAM["id"], "name": SAM["name"]})

    def test_its_parameters_are_the_trace_views(self):
        # trace.js: const NEED = 3, CLEAR = 2; and the trace it draws first leaves no link out
        text = (STATIC_DIR / "trace.js").read_text(encoding="utf-8")
        need, clear = map(int, re.search(r"const NEED = (\d+), CLEAR = (\d+);", text).groups())
        params = self.hero["params"]
        self.assertEqual((params["need"], params["clear"], params["excluded"]), (need, clear, []))
        self.assertEqual(sorted(params), ["asOf", "attempt", "clear", "excluded", "need", "student"])

    def test_its_rows_are_the_querys_in_order_less_the_links(self):
        self.assertEqual(self.hero["rows"], [{k: v for k, v in row.items() if k != "links"} for row in self.rows])
        self.assertTrue(all("links" in row for row in self.rows), "the query no longer returns links to leave out")
        for row in self.rows:
            # the chain names every link the row carried, so the page can draw them without the quotes
            self.assertEqual([(link["from"], link["to"]) for link in row["links"]],
                             list(zip(row["chain"], row["chain"][1:])))
            self.assertEqual(row["hops"], len(row["chain"]) - 1)

    def test_it_names_the_planted_gap_first(self):
        first = self.hero["rows"][0]
        self.assertEqual((first["verdict"], first["id"]), ("suspect", SAM["gap"]))
        self.assertEqual(sum(row["hops"] == 0 for row in self.hero["rows"]), 1)

    def test_it_is_small(self):
        self.assertLess(len(json.dumps(self.hero, ensure_ascii=False).encode("utf-8")), 20_000)


class BuildSiteWritesIt(unittest.TestCase):
    def test_the_built_page_holds_the_same_trace(self):
        _, out = built(self)
        written = json.loads((out / "data" / "hero.json").read_text(encoding="utf-8"))
        self.assertEqual(written, hero_trace(EXAMPLE_STORE))
        # the script that draws it is in the same folder, and reads this file
        self.assertIn("data/hero.json", (out / "hero.js").read_text(encoding="utf-8"))


class ServeAnswersIt(unittest.TestCase):
    """Under `serve` no page is built, so no file is written: the server answers data/hero.json itself."""

    def serving(self, store):
        """The address of a server like `serve`'s on a store, opened read-only and stopped after the test."""
        graph = Graph(store, read_only=True)
        self.addCleanup(graph.close)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(graph, "store/example"))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{server.server_address[1]}/data/hero.json"

    def test_the_served_file_is_the_one_build_site_writes_for_the_same_store(self):
        store, out = built(self)
        with urllib.request.urlopen(self.serving(store), timeout=30) as reply:
            self.assertEqual((reply.status, reply.headers["Content-Type"]), (200, "application/json; charset=utf-8"))
            served = reply.read()
        self.assertEqual(served, (out / "data" / "hero.json").read_bytes())
        self.assertEqual(json.loads(served)["rows"][0]["id"], SAM["gap"])

    def test_a_store_without_the_students_answers_gets_a_404_in_a_sentence(self):
        url = self.serving(EXAMPLE_STORE)
        said = io.StringIO()   # the server's one line for a failed request
        with mock.patch("studymapper.export.hero_trace_of", side_effect=IndexError("no answers")), \
                contextlib.redirect_stderr(said), self.assertRaises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(url, timeout=30)
        self.assertEqual(refused.exception.code, 404)
        self.assertEqual(refused.exception.read(), b"This store has no trace for the first screen.")
        self.assertNotIn("Traceback", said.getvalue())


class ThePageItIsDrawnOn(unittest.TestCase):
    def setUp(self):
        self.page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.hero = self.page[self.page.index('<section class="hero'):]
        self.hero = self.hero[:self.hero.index("</section>")]

    def test_no_concept_count_or_evidence_is_typed_into_the_page_or_the_script(self):
        trace = hero_trace(EXAMPLE_STORE)
        top = next(row for row in trace["rows"] if row["verdict"] == "suspect")
        names = {row["id"]: row["name"] for row in trace["rows"]}
        script = (STATIC_DIR / "hero.js").read_text(encoding="utf-8")
        for at, concept in enumerate(top["chain"]):
            # the question's concept is where the trace starts, in the page from the first paint (pinned below)
            for text in ((self.hero, script) if at else (script,)):
                self.assertNotIn(concept, text)
                self.assertNotIn(names[concept], text)
        self.assertNotIn(trace["answer"]["chose"], script)
        for text in (self.hero, script):
            self.assertIsNone(re.search(r"\b%d concepts\b|\b\d+ of \d+ on it wrong|\b\d+ other mistakes" % len(trace["rows"]), text))

    def test_where_the_trace_starts_is_in_the_page_before_any_script_in_the_stores_words(self):
        # Sam's wrong answer, its day as util.js day() gives it (en-GB, UTC), the option chosen in quotation
        # marks, and the question's concept: the same words hero.js writes from data/hero.json
        trace = hero_trace(EXAMPLE_STORE)
        start = next(row for row in trace["rows"] if row["hops"] == 0)
        at = datetime.fromtimestamp(trace["answer"]["atMs"] / 1000, timezone.utc)
        said = lambda id: re.search(r'id="%s">([^<]+)<' % id, self.hero).group(1)
        self.assertEqual(said("hero-said"), f"{trace['student']['name']}'s wrong answer, {at:%a} {at.day} {at:%b}")
        self.assertEqual(said("hero-chose"), f"“{trace['answer']['chose']}”")
        self.assertEqual(said("hero-topic"), start["name"])
        self.assertRegex(self.hero, r'<div class="sm-hero__graph" id="hero-graph" aria-hidden="true"><div class="sm-hs" id="hero-start">')
        # Replay is offered once a play has finished, not on the picture before it
        self.assertRegex(self.hero, r'<button type="button" class="sm-hero__replay" id="hero-replay" hidden>')

    def test_the_sentence_under_the_headline(self):
        lead = re.search(r'<p class="hero__lead">([^<]+)</p>', self.hero).group(1)
        self.assertEqual(lead, "StudyMapper keeps a course as a graph in Relate. From a mistake, one Cypher query walks "
                               "back through the ideas it rests on and ranks them by the student's other answers.")

    def test_the_words_serve_changes_are_the_words_on_the_page(self):
        # under `serve` facts() in app.js rewrites the small line: the phrase it looks for must be there to find
        app = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        found = re.search(r'\$\("hero-proof"\)\.textContent\.replace\("([^"]+)", "([^"]+)"\)', app)
        self.assertIsNotNone(found)
        before, after = found.groups()
        proof = re.search(r'<p class="hero__proof" id="hero-proof">([^<]+)</p>', self.hero).group(1)
        self.assertIn(before, proof)
        self.assertIn("Python", after)
        self.assertNotIn("this tab", proof.replace(before, after))

    def test_the_picture_is_a_link_to_the_trace_and_the_script_is_started(self):
        self.assertRegex(self.hero, r'<a class="sm-hero__open" id="hero-open" href="#trace"')
        self.assertIn('<link rel="stylesheet" href="hero.css">', self.page)
        app = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn('import * as hero from "./hero.js";', app)
        self.assertIn("hero.start();", app)


if __name__ == "__main__":
    unittest.main()

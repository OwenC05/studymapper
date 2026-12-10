"""The first screen's picture is drawn from a file made when the page is built: the trace of Sam's last wrong
answer, run by Python on the store. These check that the file is that trace, with the parameters the page's own
trace view uses, and that build-site writes it. All offline, on the committed store."""

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from studymapper import student
from studymapper.build import EXAMPLE_STORE
from studymapper.export import build_site, hero_trace
from studymapper.graph import Graph
from studymapper.web.server import STATIC_DIR

SAM = student.settings()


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
        self.assertEqual(self.hero["answer"], {"attempt": newest["attempt"], "atMs": newest["atMs"]})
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
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        store = root / "store"
        shutil.copytree(EXAMPLE_STORE, store)
        wasm = root / "wasm"   # stand-ins for Relate's browser build: build_site only copies these files
        wasm.mkdir()
        for name in ("relate.js", "relate_bg.wasm", "trap.js", "README.md"):
            (wasm / name).write_bytes(b"")
        (wasm / "package.json").write_text(json.dumps({"version": "1.5.0"}), encoding="utf-8")
        out = build_site(store, wasm, root / "site")
        written = json.loads((out / "data" / "hero.json").read_text(encoding="utf-8"))
        self.assertEqual(written, hero_trace(EXAMPLE_STORE))
        # the script that draws it is in the same folder, and reads this file
        self.assertIn("data/hero.json", (out / "hero.js").read_text(encoding="utf-8"))


class ThePageItIsDrawnOn(unittest.TestCase):
    def setUp(self):
        self.page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.hero = self.page[self.page.index('<section class="hero'):]
        self.hero = self.hero[:self.hero.index("</section>")]

    def test_no_concept_count_or_evidence_is_typed_into_the_page_or_the_script(self):
        trace = hero_trace(EXAMPLE_STORE)
        top = next(row for row in trace["rows"] if row["verdict"] == "suspect")
        script = (STATIC_DIR / "hero.js").read_text(encoding="utf-8")
        for name in top["chain"]:
            self.assertNotIn(name, self.hero)
            self.assertNotIn(name, script)
        for text in (self.hero, script):
            self.assertIsNone(re.search(r"\b%d concepts\b|\b\d+ of \d+ on it wrong|\b\d+ other mistakes" % len(trace["rows"]), text))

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

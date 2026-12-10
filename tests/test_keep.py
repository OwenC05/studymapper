"""The study section's writes as the page keeps them in the browser (keep.js): each says how much it made, so
that a replay which does nothing is seen, and keep.js knows the engine's error for writes thrown away.
Offline, on the committed store; what the browser does with them is in tests/browser/check_site.cjs."""

import re
import unittest

from studymapper.build import EXAMPLE_STORE
from studymapper.export import export_store, replay
from studymapper.web.server import STATIC_DIR
from tests.test_page import SAM, page_statement


class KeptWritesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.export = export_store(EXAMPLE_STORE)

    def setUp(self):
        self.conn = replay(self.export)
        self.addCleanup(self.conn.close)

    def made(self, name, params):
        return self.conn.execute(page_statement(name), params).fetchall()[0].to_dict()["made"]

    def test_each_write_says_how_much_it_made(self):
        option = f"{SAM['review']['lastQuestion']}-a"
        session = {"student": SAM["id"], "session": "visit", "startMs": 1}
        answer = {"session": "visit", "question": SAM["review"]["lastQuestion"], "option": option,
                  "id": "visit-1", "atMs": 2, "correct": True}
        said = {"session": "visit", "concept": SAM["gap"], "id": "visit-2", "atMs": 3, "text": "in my words"}
        ticks = {"id": "visit-2", "covered": [1, 3]}
        # before the session is there, nothing that hangs on it is written, and each says so
        self.assertEqual(self.made("WRITE_ATTEMPT", answer), 0)
        self.assertEqual(self.made("WRITE_EXPLANATION", said), 0)
        self.assertEqual(self.made("WRITE_COVERS", ticks), 0)
        self.assertEqual(self.made("WRITE_SESSION", {**session, "student": "nobody"}), 0)
        self.assertEqual(self.made("WRITE_SESSION", session), 1)
        other = self.conn.execute("MATCH (q:Question)-[:HAS_OPTION]->(o:Option) WHERE q.id <> $q RETURN o.id AS id LIMIT 1",
                                  {"q": answer["question"]}).fetchall()[0].to_dict()["id"]
        self.assertEqual(self.made("WRITE_ATTEMPT", {**answer, "option": other}), 0)   # another question's option
        self.assertEqual(self.made("WRITE_ATTEMPT", answer), 1)
        self.assertEqual(self.made("WRITE_EXPLANATION", said), 1)
        self.assertEqual(self.made("WRITE_COVERS", ticks), len(ticks["covered"]))


class EngineErrorTest(unittest.TestCase):
    def test_keep_js_knows_the_error_for_writes_thrown_away(self):
        engine = (STATIC_DIR / "engine.js").read_text(encoding="utf-8")
        thrown = re.search(r"new QueryError\(`\$\{broke\}([^`]*)`\s*\+ \"([^\"]*)\"\)", engine)
        assert thrown, "engine.js no longer words that error as keep.js expects it"
        keep = (STATIC_DIR / "keep.js").read_text(encoding="utf-8")
        gone = re.search(r"^const GONE = /(.*)/;$", keep, re.MULTILINE)
        assert gone, "keep.js has no GONE pattern"
        self.assertRegex(thrown.group(1) + thrown.group(2), gone.group(1))


if __name__ == "__main__":
    unittest.main()

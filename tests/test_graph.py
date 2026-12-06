"""The Graph wrapper and the schema, on an in-memory store."""

import threading
import unittest

import relate

from studymapper.graph import SCHEMA_FILE, Graph, split_statements


class SplitStatementsTest(unittest.TestCase):
    def test_comments_and_semicolons(self):
        script = "// a comment\nCREATE (:A {id: 1});\nMATCH (n)\nRETURN n;\n// trailing\nRETURN 1"
        self.assertEqual(split_statements(script), ["CREATE (:A {id: 1})", "MATCH (n)\nRETURN n", "RETURN 1"])

    def test_schema_file(self):
        statements = split_statements(SCHEMA_FILE.read_text(encoding="utf-8"))
        self.assertTrue(all(s.startswith("CREATE ") for s in statements))


class GraphTest(unittest.TestCase):
    def setUp(self):
        self.graph = Graph(":memory:", read_only=False)
        self.graph.run_script(SCHEMA_FILE.read_text(encoding="utf-8"))

    def tearDown(self):
        self.graph.close()

    def test_threads_share_one_graph(self):
        # A relate connection refuses a statement from any thread but its own; the Graph's
        # worker thread runs them all, so these eight threads succeed.
        results, errors = [], []

        def ask(i):
            try:
                results.append(self.graph.run("RETURN $i AS i", {"i": i})[0]["i"])
            except Exception as error:  # pragma: no cover - reported below
                errors.append(error)

        threads = [threading.Thread(target=ask, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sorted(results), list(range(8)))

    def test_node_needs_an_id(self):
        with self.assertRaises(relate.IntegrityError):
            self.graph.run("CREATE (:Concept {name: 'no id'})")

    def test_id_is_unique(self):
        self.graph.run("CREATE (:Concept {id: 'heap'})")
        with self.assertRaises(relate.IntegrityError):
            self.graph.run("CREATE (:Concept {id: 'heap'})")

    def test_link_needs_its_quote_and_passage(self):
        self.graph.run("CREATE (:Concept {id: 'a'}), (:Concept {id: 'b'})")
        link = "MATCH (a:Concept {id: 'a'}), (b:Concept {id: 'b'}) CREATE (a)-[:REQUIRES $props]->(b)"
        whole = {"kind": "uses", "status": "active", "quote": "q", "passageId": "p"}
        for missing in whole:
            props = {k: v for k, v in whole.items() if k != missing}
            with self.subTest(missing=missing), self.assertRaises(relate.IntegrityError):
                self.graph.run(link, {"props": props})
        self.graph.run(link, {"props": whole})

    def test_a_relation_written_with_a_dynamic_type_keeps_the_rules_of_its_type(self):
        # write_relations takes each relationship's type from its row; the store still applies that type's rules.
        self.graph.run("CREATE (:Concept {id: 'a'}), (:Concept {id: 'b'})")
        row = {"from": "a", "to": "b", "type": "PART_OF", "quote": "q", "passageId": "p", "phrase": None}
        for missing in ("quote", "passageId"):
            with self.subTest(missing=missing), self.assertRaises(relate.IntegrityError):
                self.graph.write("write_relations", [{"relations": [dict(row, **{missing: None})]}])
        with self.assertRaises(relate.IntegrityError):  # RELATED_TO keeps the text's own linking words
            self.graph.write("write_relations", [{"relations": [dict(row, type="RELATED_TO")]}])
        self.graph.write("write_relations", [{"relations": [row, dict(row, type="RELATED_TO", phrase="sits on")]}])
        found = self.graph.run("MATCH (:Concept)-[r]->(:Concept) RETURN type(r) AS type ORDER BY type")
        self.assertEqual([r["type"] for r in found], ["PART_OF", "RELATED_TO"])

    def test_attempt_time_is_an_integer(self):
        with self.assertRaises(relate.IntegrityError):
            self.graph.run("CREATE (:Attempt {id: 'a1', atMs: 1.5})")
        with self.assertRaises(relate.IntegrityError):
            self.graph.run("CREATE (:Attempt {id: 'a2'})")
        self.graph.run("CREATE (:Attempt {id: 'a3', atMs: 1000})")

    def test_write_is_one_transaction(self):
        self.graph.run("CREATE (:Course {id: 'c'})")
        rows = [{"course": {"id": "c", "title": "T", "attribution": ""},
                 "modules": [{"id": "m", "title": "M", "position": 1, "book": "", "sourceUrl": "",
                              "licence": "", "attribution": ""}]},
                {"course": {"id": None, "title": "broken", "attribution": ""}, "modules": []}]
        with self.assertRaises(relate.Error):
            self.graph.write("write_course", rows)
        self.assertEqual(self.graph.run("MATCH (m:Module) RETURN count(m) AS n")[0]["n"], 0)


if __name__ == "__main__":
    unittest.main()

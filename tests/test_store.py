"""The committed example store: it opens read-only from a fresh clone, holds the course, keeps
its rules, and is byte-for-byte the same afterwards."""

import hashlib
import json
import math
import unittest
from pathlib import Path

from studymapper.build import EXAMPLE_STORE
from studymapper.extract import REVIEW_FILE
from studymapper.graph import Graph
from studymapper.ingest import find_quote
from studymapper.model import REPO_DIR


def fingerprint(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


class ExampleStoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = fingerprint(EXAMPLE_STORE)
        cls.graph = Graph(EXAMPLE_STORE, read_only=True)

    @classmethod
    def tearDownClass(cls):
        cls.graph.close()

    def test_committed_whole(self):
        # A read-only open of a directory store needs its marker files and its log segment.
        for name in (".relate.lock", ".relate.writer", "manifest.json", "graph.json"):
            self.assertTrue((EXAMPLE_STORE / name).is_file(), name)
        self.assertTrue(any(p.suffix == ".log" for p in (EXAMPLE_STORE / "wal").iterdir()))

    def test_holds_the_course(self):
        counts = self.graph.run_named("counts")[0]
        self.assertEqual(counts["courses"], 1)
        self.assertGreater(counts["modules"], 0)
        self.assertGreater(counts["passages"], 0)

    def test_rules_are_in_the_store(self):
        names = {r["name"] for r in self.graph.run("SHOW CONSTRAINTS YIELD name RETURN name")}
        for name in ("concept_id", "passage_id", "attempt_at_integer", "requires_quote", "requires_passage"):
            self.assertIn(name, names)
        indexes = {r["name"] for r in self.graph.run("SHOW INDEXES YIELD name RETURN name")}
        self.assertIn("passage_text", indexes)

    def test_every_quote_is_in_the_passage_it_names(self):
        texts = {r["id"]: r["text"] for r in self.graph.run("MATCH (p:Passage) RETURN p.id AS id, p.text AS text")}
        links = self.graph.run(
            "MATCH (a)-[r:REQUIRES|HAS_POINT]->(b) RETURN a.id AS a, type(r) AS type, b.id AS b, "
            "r.quote AS quote, r.passageId AS passageId")
        for link in links:
            with self.subTest(link=f"{link['a']} {link['type']} {link['b']}"):
                self.assertIn(link["passageId"], texts)
                self.assertEqual(find_quote(texts[link["passageId"]], link["quote"]), link["quote"])

    def test_every_concept_quote_is_in_the_passage_that_introduces_it(self):
        rows = self.graph.run("MATCH (p:Passage)-[r:INTRODUCES]->(c:Concept) WHERE r.quote IS NOT NULL "
                              "RETURN c.id AS concept, p.text AS text, r.quote AS quote")
        for row in rows:
            with self.subTest(concept=row["concept"]):
                self.assertEqual(find_quote(row["text"], row["quote"]), row["quote"])

    def test_extracted_links_point_to_earlier_concepts(self):
        backwards = self.graph.run(
            "MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) WHERE r.origin <> 'student' AND a.position <= b.position "
            "RETURN a.id AS a, b.id AS b")
        self.assertEqual(backwards, [])

    def test_links_in_use_have_no_cycle(self):
        cycle = self.graph.run(
            "MATCH (c:Concept)-[:REQUIRES {status: 'active'}]->+(c) RETURN c.id AS id LIMIT 1")
        self.assertEqual(cycle, [])

    def test_the_link_check_adds_up_in_the_file_the_store_and_the_readme(self):
        record = json.loads(REVIEW_FILE.read_text(encoding="utf-8"))
        links = record["links"]
        for link in links:  # each verdict is the majority of its votes
            with self.subTest(link=f"{link['from']} -> {link['to']}"):
                right = sum(vote == "right" for vote in link["votes"].values())
                self.assertEqual(link["verdict"], "right" if 2 * right > len(link["votes"]) else "wrong")
        n = len(links)
        wrong = {(l["from"], l["to"]) for l in links if l["verdict"] == "wrong"}
        right = n - len(wrong)
        unanimous = sum(len(set(l["votes"].values())) == 1 for l in links)
        z = 1.96  # Wilson score interval, 95%
        p, d = right / n, 1 + z * z / n
        centre, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
        low, high = round(centre - half, 3), round(centre + half, 3)
        self.assertEqual(record["result"], {"right": right, "wrong": len(wrong), "unanimous": unanimous,
                                            "wilson95": [low, high]})

        rows = self.graph.run("MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) "
                              "RETURN a.id AS a, b.id AS b, r.origin AS origin, r.status AS status")
        self.assertEqual({(r["a"], r["b"]) for r in rows if r["origin"] == "reviewed"},
                         {(l["from"], l["to"]) for l in links})
        self.assertEqual({(r["a"], r["b"]) for r in rows if r["status"] == "rejected"}, wrong)

        readme = (REPO_DIR / "README.md").read_text(encoding="utf-8")
        for claim in (f"A random sample of {n} links", f"Of the {n} links, {right} were judged right",
                      f"{round(100 * right / n)}%, with a 95% interval of {round(100 * low)}% to {round(100 * high)}%",
                      f"{unanimous} of the {n} verdicts were unanimous", f"The {len(wrong)} links judged wrong",
                      f"The other {len(rows) - n} links are unchecked"):
            self.assertIn(claim, readme)


class ReadOnlyOpenTest(unittest.TestCase):
    def test_opening_and_reading_changes_no_file(self):
        before = fingerprint(EXAMPLE_STORE)
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            graph.run_named("counts")
        self.assertEqual(fingerprint(EXAMPLE_STORE), before)


if __name__ == "__main__":
    unittest.main()

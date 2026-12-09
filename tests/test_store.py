"""The committed example store: it opens read-only from a fresh clone, holds the course, keeps
its rules, and is byte-for-byte the same afterwards."""

import hashlib
import json
import math
import re
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import relate

from studymapper.build import EXAMPLE_STORE
from studymapper.export import export_store
from studymapper.extract import CONTESTING, RELATION_TYPES, REVIEW_FILES, verdicts
from studymapper.graph import SCHEMA_FILE, Graph
from studymapper.ingest import find_quote
from studymapper.model import REPO_DIR
from studymapper.web.server import make_handler


RECALL_FILE = REPO_DIR / "data" / "review" / "recall-1.json"


def fingerprint(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def wilson(k: int, n: int, z: float = 1.96) -> list:
    """The Wilson score interval, 95%, rounded as the check files give it."""
    p, d = k / n, 1 + z * z / n
    centre, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(centre - half, 3), round(centre + half, 3)]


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

    def test_the_store_has_the_schema_files_rules_and_no_others(self):
        stated = set(re.findall(r"^CREATE CONSTRAINT (\w+)", SCHEMA_FILE.read_text(encoding="utf-8"), re.M))
        self.assertEqual({r["name"] for r in self.graph.run("SHOW CONSTRAINTS YIELD name RETURN name")}, stated)

    def test_every_rule_is_on_something_the_store_holds(self):
        held = {("NODE", r["name"]) for r in self.graph.run("MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT l AS name")}
        held |= {("RELATIONSHIP", r["name"])
                 for r in self.graph.run("MATCH ()-[r]->() RETURN DISTINCT type(r) AS name")}
        rules = self.graph.run("SHOW CONSTRAINTS YIELD entityType, labelsOrTypes RETURN entityType, labelsOrTypes")
        self.assertEqual(sorted({(r["entityType"], r["labelsOrTypes"][0]) for r in rules} - held), [])

    def test_every_quote_is_in_the_passage_it_names(self):
        texts = {r["id"]: r["text"] for r in self.graph.run("MATCH (p:Passage) RETURN p.id AS id, p.text AS text")}
        links = self.graph.run(
            "MATCH (a)-[r]->(b) WHERE type(r) IN $types RETURN a.id AS a, type(r) AS type, b.id AS b, "
            "r.quote AS quote, coalesce(r.passageId, a.id) AS passageId",  # a mention's passage is its start
            {"types": ["REQUIRES", "HAS_POINT", "MENTIONS", *RELATION_TYPES]})
        for link in links:
            with self.subTest(link=f"{link['a']} {link['type']} {link['b']}"):
                self.assertIn(link["passageId"], texts)
                self.assertEqual(find_quote(texts[link["passageId"]], link["quote"]), link["quote"])

    def test_no_relationship_type_outside_the_known_ones(self):
        # Relate accepts a relationship type that nothing declares, so a misspelt type would be stored silently.
        found = {r["type"] for r in self.graph.run("MATCH ()-[r]->() RETURN DISTINCT type(r) AS type")}
        known = {"HAS_MODULE", "HAS_PASSAGE", "INTRODUCES", "REQUIRES", "HAS_POINT", "MENTIONS", *RELATION_TYPES,
                 "TESTS", "HAS_OPTION", "SHOWS", "ABOUT", "HAD", "INCLUDES", "ANSWERS", "CHOSE"}
        self.assertLessEqual(found, known)

    def test_every_question_has_one_right_answer_and_wrong_ones_with_a_reason(self):
        rows = self.graph.run(
            "MATCH (q:Question)-[:TESTS]->(c:Concept) "
            "RETURN q.id AS id, c.id AS concept, "
            "COUNT { (q)-[:HAS_OPTION]->(:Option {correct: true}) } AS right, "
            "COUNT { (q)-[:HAS_OPTION]->(:Option {correct: false}) } AS wrong, "
            "COUNT { (q)-[:HAS_OPTION]->(:Option {correct: false})-[:SHOWS]->(:Misconception)-[:ABOUT]->(:Concept) } AS explained, "
            "COLLECT { MATCH (q)-[:HAS_OPTION]->(:Option)-[:SHOWS]->(:Misconception)-[:ABOUT]->(b:Concept) "
            "          RETURN DISTINCT b.id } AS about")
        self.assertTrue(rows)
        for row in rows:
            with self.subTest(question=row["id"]):
                self.assertEqual(row["right"], 1)
                self.assertGreaterEqual(row["wrong"], 2)
                self.assertEqual(row["explained"], row["wrong"])  # each wrong option shows one misunderstanding
                # ... about the concept tested, or one it builds on in the model's links (rejected ones included)
                earlier = {r["b"] for r in self.graph.run(
                    "MATCH (:Concept {id: $id})-[:REQUIRES]->(b:Concept) RETURN b.id AS b", {"id": row["concept"]})}
                self.assertLessEqual(set(row["about"]), {row["concept"]} | earlier)

    def test_every_question_quote_is_in_the_passage_it_names(self):
        rows = self.graph.run("MATCH (q:Question) WHERE q.quote IS NOT NULL "
                              "MATCH (p:Passage {id: q.passageId}) RETURN q.id AS id, p.text AS text, q.quote AS quote")
        self.assertTrue(rows)
        for row in rows:
            with self.subTest(question=row["id"]):
                self.assertEqual(find_quote(row["text"], row["quote"]), row["quote"])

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

    def test_the_link_checks_add_up_in_the_files_the_store_the_readme_and_the_docs(self):
        readme = (REPO_DIR / "README.md").read_text(encoding="utf-8")
        detail = (REPO_DIR / "docs" / "checking-the-map.md").read_text(encoding="utf-8")
        checks = [p for p in REVIEW_FILES if p.is_file()]
        self.assertTrue(checks)
        for path in checks:
            record = json.loads(path.read_text(encoding="utf-8"))
            for link in record["links"]:  # each verdict is the majority of its votes
                with self.subTest(check=path.name, link=f"{link['from']} -> {link['to']}"):
                    right = sum(vote == "right" for vote in link["votes"].values())
                    self.assertEqual(link["verdict"], "right" if 2 * right > len(link["votes"]) else "wrong")
            # A check's sample of the map's links, and (in a later check) links an earlier map had and this one lacks.
            for part, result, words in (("sample", "result", "links"), ("dropped", "droppedResult", "dropped links")):
                links = [l for l in record["links"] if l.get("set", "sample") == part]
                if not links:
                    self.assertNotIn(result, record, path.name)
                    continue
                n = len(links)
                right = sum(l["verdict"] == "right" for l in links)
                unanimous = sum(len(set(l["votes"].values())) == 1 for l in links)
                low, high = wilson(right, n)
                self.assertEqual(record[result], {"right": right, "wrong": n - right, "unanimous": unanimous,
                                                  "wilson95": [low, high]}, f"{path.name} {part}")
                for claim in (f"Of the {n} {words}, {right} were judged right",
                              f"{round(100 * right / n)}%, with a 95% interval of {round(100 * low)}% to "
                              f"{round(100 * high)}%", f"{unanimous} of the {n} verdicts were unanimous"):
                    self.assertIn(claim, detail, f"{path.name} {part}")

        # What the README says of the latest sample, with how many of its right verdicts were in doubt.
        latest = [l for l in json.loads(checks[-1].read_text(encoding="utf-8"))["links"]
                  if l.get("set", "sample") == "sample"]
        judged = [l for l in latest if l["verdict"] == "right"]
        doubted = sum(bool(l["notSure"]) for l in judged)
        self.assertIn(f"{len(judged)} of the {len(latest)} links were judged right "
                      f"({round(100 * len(judged) / len(latest))}%), though for {doubted} of those {len(judged)} "
                      f"at least one reviewer was not sure", readme)
        self.assertIn(f"{doubted} of the {len(judged)} had at least one reviewer who did, and "
                      f"{sum(len(l['notSure']) == len(l['votes']) for l in judged)} had all three", detail)

        # In the store, every link a check judged is marked reviewed, and rejected if its latest verdict is wrong.
        rows = self.graph.run("MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) "
                              "RETURN a.id AS a, b.id AS b, r.origin AS origin, r.status AS status")
        in_map = {(r["a"], r["b"]) for r in rows}
        if len(checks) > 1:
            # What the map, made again with the stricter prompt, kept of the first check's sample.
            first = json.loads(checks[0].read_text(encoding="utf-8"))["links"]
            right = [(l["from"], l["to"]) for l in first if l["verdict"] == "right"]
            wrong = [(l["from"], l["to"]) for l in first if l["verdict"] == "wrong"]
            self.assertIn(f"it kept {sum(p in in_map for p in wrong)} of those {len(wrong)} wrong links and "
                          f"{sum(p in in_map for p in right)} of the {len(right)} right ones, and made {len(rows)} "
                          f"links in all", detail)
            # What the relations step calls each link of the latest sample, against that link's verdict.
            typed = {(r["a"], r["b"]): r["typedAs"] for r in self.graph.run(
                "MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) RETURN a.id AS a, b.id AS b, r.typedAs AS typedAs")}
            sample = [l for l in json.loads(checks[-1].read_text(encoding="utf-8"))["links"] if l["set"] == "sample"]
            flagged = [l for l in sample if typed[(l["from"], l["to"])] in CONTESTING]
            others = [l for l in sample if l not in flagged]
            self.assertIn(f"of the {len(flagged)} sampled links it calls", detail)
            self.assertIn(f"{sum(l['verdict'] == 'wrong' for l in flagged)} were judged wrong, against "
                          f"{sum(l['verdict'] == 'wrong' for l in others)} of the other {len(others)}", detail)
        found = {pair: v for pair, v in verdicts(checks).items() if pair in in_map}
        self.assertEqual({(r["a"], r["b"]) for r in rows if r["origin"] == "reviewed"}, set(found))
        self.assertEqual({(r["a"], r["b"]) for r in rows if r["status"] == "rejected"},
                         {pair for pair, v in found.items() if v == "wrong"})
        for claim in (f"Of the {len(rows)} links in the store, {len(found)} have been checked",
                      f"the {sum(v == 'wrong' for v in found.values())} whose latest verdict is wrong",
                      f"The other {len(rows) - len(found)} links are unchecked"):
            self.assertIn(claim, readme)
            self.assertIn(claim, detail)

    @unittest.skipUnless(RECALL_FILE.is_file(), "no recall check yet")
    def test_the_recall_check_adds_up_in_the_file_the_store_and_the_docs(self):
        record = json.loads(RECALL_FILE.read_text(encoding="utf-8"))
        totals = {"reference": 0, "linked": 0, "reached": 0}
        for row in record["concepts"]:
            with self.subTest(concept=row["id"]):
                listed = [b for lst in row["lists"].values() for b in lst]
                reference = {b for b in listed if listed.count(b) >= 2}  # what at least two of three listed
                self.assertEqual(set(row["reference"]), reference)
                direct = {r["b"] for r in self.graph.run(
                    "MATCH (:Concept {id: $id})-[:REQUIRES {status: 'active'}]->(b:Concept) RETURN b.id AS b",
                    {"id": row["id"]})}
                reached = {r["b"] for r in self.graph.run(
                    "MATCH (:Concept {id: $id})-[:REQUIRES {status: 'active'}]->+(b:Concept) RETURN DISTINCT b.id AS b",
                    {"id": row["id"]})}
                self.assertEqual(set(row["linked"]), reference & direct)
                self.assertEqual(set(row["reached"]), reference & reached)
                for key in totals:
                    totals[key] += len(row[key])
        result = record["result"]
        self.assertEqual({key: result[key] for key in totals}, totals)
        detail = (REPO_DIR / "docs" / "checking-the-map.md").read_text(encoding="utf-8")
        n = len(record["concepts"])
        for claim in (f"For {n} concepts drawn at random", f"agreed on {totals['reference']} such needs",
                      f"has a direct link for {totals['linked']} of them and reaches {totals['reached']}"):
            self.assertIn(claim, detail)
        if "reachedBefore" in result:
            self.assertIn(f"the first prompt's map reached {result['reachedBefore']}", detail)


class BrowserCopyCheckTest(unittest.TestCase):
    """The counts the page compares its copy of the store with: engine.js does in the tab what is done here."""

    @classmethod
    def setUpClass(cls):
        cls.export = export_store(EXAMPLE_STORE)

    def test_the_export_says_what_the_store_holds(self):
        counts = {c["what"]: c["counts"] for c in self.export["checks"]}
        self.assertEqual(set(counts), {"nodes", "relationships", "links", "rules"})
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            self.assertEqual(sum(counts["nodes"].values()), graph.run("MATCH (n) RETURN count(n) AS n")[0]["n"])
            self.assertEqual(sum(counts["relationships"].values()),
                             graph.run("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"])
            held = graph.run_named("counts")[0]
            self.assertEqual(counts["links"], {"REQUIRES active": held["activeLinks"],
                                               "REQUIRES rejected": held["rejectedLinks"]})
            self.assertEqual(counts["rules"], {"rules": len(graph.run_named("constraints"))})

    def test_a_replayed_copy_holds_just_that_and_each_statement_writes_all_its_rows(self):
        conn = relate.connect(":memory:")
        try:
            for step in self.export["steps"]:
                cursor = conn.execute(step["q"], step.get("p"))
                if "p" in step:
                    self.assertEqual(cursor.fetchall()[0].to_dict()["made"], len(step["p"]["rows"]), step["of"])
            for check in self.export["checks"]:
                with self.subTest(check=check["what"]):
                    rows = [row.to_dict() for row in conn.execute(check["q"]).fetchall()]
                    self.assertEqual({r["name"]: r["count"] for r in rows}, check["counts"])
        finally:
            conn.close()

    def test_a_link_whose_ends_are_missing_is_dropped_without_an_error(self):
        # Why each data statement returns what it made: MATCH finds nothing, and nothing is raised.
        step = next(s for s in self.export["steps"] if s.get("of") == "REQUIRES")
        conn = relate.connect(":memory:")
        try:
            cursor = conn.execute(step["q"], {"rows": step["p"]["rows"][:2]})
            self.assertEqual(cursor.fetchall()[0].to_dict()["made"], 0)
        finally:
            conn.close()


class ServerRequestTest(unittest.TestCase):
    def test_a_request_of_the_wrong_shape_gets_a_400_and_a_message(self):
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(graph, "store/example"))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{server.server_address[1]}/api/run"
                for body in ([1], None, "RETURN 1", 1, {"cypher": "RETURN 1", "params": [1]}, {"name": 5}):
                    with self.subTest(body=body):
                        request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"))
                        with self.assertRaises(urllib.error.HTTPError) as caught:
                            urllib.request.urlopen(request, timeout=30)
                        self.assertEqual(caught.exception.code, 400)
                        self.assertIn("error", json.loads(caught.exception.read()))
            finally:
                server.shutdown()
                server.server_close()


class ReadOnlyOpenTest(unittest.TestCase):
    def test_opening_and_reading_changes_no_file(self):
        before = fingerprint(EXAMPLE_STORE)
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            graph.run_named("counts")
        self.assertEqual(fingerprint(EXAMPLE_STORE), before)


if __name__ == "__main__":
    unittest.main()

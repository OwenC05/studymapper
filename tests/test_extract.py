"""The concept map: the model proposes, code keeps only what the text shows, and the recorded
answers rebuild the same map with no model. A fake client stands in for the model."""

import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from studymapper import extract, model
from studymapper.build import load_map
from studymapper.graph import SCHEMA_FILE, Graph
from studymapper.ingest import Course, Module, Passage, load_course


def small_course() -> Course:
    return Course("test", "Test course", "", [
        Module("m1", "Arrays and stacks", 1, passages=[
            Passage("m1-01", "Arrays", "An array is a block of memory that holds n values. "
                    "Any value is reached by its index in constant time.", 1, "m1#1"),
            Passage("m1-02", "Stacks", "A stack supports push and pop. An array stack stores its values "
                    "in an array, and grows the array when it is full.", 2, "m1#2"),
        ]),
        Module("m2", "Heaps", 2, passages=[
            Passage("m2-01", "Binary heaps", "A binary heap is a complete binary tree that is stored in an "
                    "array, level by level.", 1, "m2#1"),
        ]),
    ])


def concept(cid, passage, quote):
    return {"id": cid, "name": cid.replace("-", " ").capitalize(), "summary": f"About {cid}.",
            "passageId": passage, "quote": quote}


def link(target, passage, quote, kind="uses"):
    return {"id": target, "kind": kind, "passageId": passage, "quote": quote}


CONCEPTS = {
    "Module 1:": [
        concept("array", "m1-01", "An array is a block of memory that holds n values."),
        concept("stack", "m1-02", "A stack supports push and pop."),
        concept("array-stack", "m1-02", "An array stack keeps its values in an array."),  # the text says "stores"
        concept("Bad Id", "m1-01", "An array is a block of memory"),
    ],
    "Module 2:": [
        concept("binary-heap", "m2-01", "A binary heap is a complete binary tree that is stored in an array,"),
        concept("array", "m2-01", "stored in an array"),  # introduced already
    ],
}
PREREQUISITES = {
    "stack": [link("binary-heap", "m1-02", "A stack supports push and pop.")],  # not offered: comes later
    "array-stack": [link("array", "m1-02", "stores its values in an array"),
                    link("stack", "m1-02", "An array stack is a kind of stack")],  # not in the text
    "binary-heap": [link("array", "m2-01", "stored in an  array"),
                    link("array", "m2-01", "stored in an array")],  # said twice
}


def relation(target, kind, passage, quote, phrase=""):
    return {"id": target, "kind": kind, "phrase": phrase, "passageId": passage, "quote": quote}


RELATIONS = {
    "stack": [relation("array", "related", "m1-02", "An array stack stores its values in an array",
                       "stores its values in")],
    "array-stack": [relation("stack", "kind_of", "m1-02", "An array stack stores its values in an array"),
                    relation("array", "builds_on", "m1-02", "stores its values in an array")],  # REQUIRES covers it
    "binary-heap": [relation("array", "mentions", "m2-01", "stored in an array"),  # step 2 made it a prerequisite
                    relation("array-stack", "illustrated_by", "m2-01", "stored in an array, level by level"),
                    relation("stack", "related", "m2-01", "A binary heap is a complete binary tree",
                             "sits on top of")],  # words the quote does not say
}


def concept_of(user):
    return re.search(r"^Concept: .* \(([a-z0-9-]+)\)\.", user, re.M).group(1)


def fake_answer(kwargs):
    user = kwargs["messages"][0]["content"]
    if kwargs["system"] == extract.CONCEPTS_SYSTEM:
        return {"concepts": next(v for k, v in CONCEPTS.items() if k in user)}
    if kwargs["system"] == extract.RELATIONS_SYSTEM:
        return {"relations": RELATIONS[concept_of(user)]}
    return {"prerequisites": PREREQUISITES[concept_of(user)]}


class FakeClient:
    """Answers like client.beta.messages.stream(...) does, and keeps every request it is sent."""

    def __init__(self, answer=fake_answer, stop_reason="end_turn"):
        self.requests = []
        self.answer = answer
        self.stop_reason = stop_reason
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    def stream(self, **kwargs):
        self.requests.append(kwargs)
        text = json.dumps(self.answer(kwargs))
        message = SimpleNamespace(
            stop_reason=self.stop_reason, stop_details=SimpleNamespace(category="test"),
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
            model=kwargs["model"], to_dict=lambda: {"usage": {"input_tokens": 10, "output_tokens": 5}})
        stream = SimpleNamespace(get_final_message=lambda: message, request_id="req_fake")
        return _Context(stream)


class _Context:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self.value

    def __exit__(self, *exc):
        return False


class BuildMapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "recordings"
        self.client = FakeClient()
        self.log = []
        self.cmap = extract.build_map(small_course(), client=self.client, root=self.root, log=self.log.append)

    def tearDown(self):
        self.tmp.cleanup()

    def test_concepts_in_order_of_introduction(self):
        self.assertEqual([(c.id, c.position) for c in self.cmap.concepts],
                         [("array", 1), ("stack", 2), ("array-stack", 3), ("binary-heap", 4)])

    def test_a_concept_quote_is_the_passages_own_words_or_none(self):
        quotes = {c.id: c.quote for c in self.cmap.concepts}
        self.assertEqual(quotes["stack"], "A stack supports push and pop.")
        self.assertIsNone(quotes["array-stack"])
        self.assertIn("concept 'array-stack': its quote is not in m1-02, kept without a quote", self.cmap.notes)

    def test_bad_and_repeated_concepts_are_refused(self):
        self.assertIn("concept 'Bad Id' in m1: refused, not a valid id", self.cmap.notes)
        self.assertIn("concept 'array' in m2: refused, already introduced", self.cmap.notes)

    def test_only_links_the_text_shows_are_kept(self):
        kept = [(l.source, l.target, l.passage_id, l.quote) for l in self.cmap.links]
        self.assertEqual(kept, [
            ("array-stack", "array", "m1-02", "stores its values in an array"),
            ("binary-heap", "array", "m2-01", "stored in an array"),
        ])
        self.assertIn("link stack -> binary-heap: refused, outside the list it was offered", self.cmap.notes)
        self.assertIn("link array-stack -> stack: refused, its quote is not in m1-02", self.cmap.notes)

    def test_every_link_points_to_an_earlier_concept(self):
        position = {c.id: c.position for c in self.cmap.concepts}
        for l in self.cmap.links:
            self.assertGreater(position[l.source], position[l.target])

    def test_the_model_is_offered_only_earlier_concepts(self):
        offered = {}
        for request in self.client.requests:
            if request["system"] == extract.PREREQUISITES_SYSTEM:
                schema = request["output_config"]["format"]["schema"]
                key = re.search(r"^Concept: .* \(([a-z0-9-]+)\)\.", request["messages"][0]["content"], re.M).group(1)
                offered[key] = schema["properties"]["prerequisites"]["items"]["properties"]["id"]["enum"]
        self.assertEqual(offered, {"stack": ["array"], "array-stack": ["array", "stack"],
                                   "binary-heap": ["array", "stack", "array-stack"]})

    def test_the_request_settings(self):
        request = self.client.requests[0]
        self.assertEqual(request["model"], model.configured_model())
        self.assertEqual(request["thinking"], {"type": "adaptive"})
        self.assertEqual(request["output_config"]["effort"], "high")
        self.assertEqual(request["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(request["fallbacks"], "default")
        self.assertIn(model.FALLBACK_BETA, request["betas"])

    def test_both_steps_are_shown_the_same_material(self):
        users = {}
        for request in self.client.requests:
            user = request["messages"][0]["content"]
            if request["system"] == extract.PREREQUISITES_SYSTEM:
                users.setdefault(concept_of(user), {})["links"] = user.split(extract.PREREQUISITES_TASK)[0]
            elif request["system"] == extract.RELATIONS_SYSTEM:
                users.setdefault(concept_of(user), {})["relations"] = user.split(extract.RELATIONS_TASK)[0]
        self.assertEqual(sorted(users), ["array-stack", "binary-heap", "stack"])
        for concept_id, parts in users.items():
            self.assertEqual(parts["links"], parts["relations"], concept_id)

    def test_other_relations_are_stored_one_way(self):
        self.assertEqual([(r.source, r.type, r.target, r.phrase) for r in self.cmap.relations], [
            ("stack", "RELATED_TO", "array", "stores its values in"),
            ("array-stack", "KIND_OF", "stack", None),
            ("array-stack", "EXAMPLE_OF", "binary-heap", None),  # "illustrated_by" read the other way
        ])
        self.assertIn("relation binary-heap -> stack: refused, 'related' without words from its quote",
                      self.cmap.notes)

    def test_a_passing_mention_runs_from_its_passage(self):
        self.assertEqual([(m.passage_id, m.concept, m.quote) for m in self.cmap.mentions],
                         [("m2-01", "array", "stored in an array")])

    def test_a_link_the_two_steps_disagree_on_is_kept_and_flagged(self):
        self.assertEqual([(l.source, l.target, l.status, l.typed_as) for l in self.cmap.links], [
            ("array-stack", "array", "active", "builds_on"),  # step 3 agrees
            ("binary-heap", "array", "active", "mentions"),  # step 3 says in passing: contested
        ])
        self.assertEqual([(l.source, l.target) for l in extract.contested(self.cmap)], [("binary-heap", "array")])

    def test_every_relation_type_has_its_rules_in_the_schema(self):
        schema = SCHEMA_FILE.read_text(encoding="utf-8")
        for rel_type in extract.RELATION_TYPES + ("MENTIONS",):
            self.assertRegex(schema, rf"FOR \(\)-\[r:{rel_type}\]-\(\) REQUIRE r\.quote IS NOT NULL", rel_type)
        for rel_type in extract.RELATION_TYPES:
            self.assertRegex(schema, rf"FOR \(\)-\[r:{rel_type}\]-\(\) REQUIRE r\.passageId IS NOT NULL", rel_type)

    def test_every_answer_is_recorded_with_who_answered(self):
        self.assertEqual(len(self.client.requests), 8)  # 2 modules, then 3 concepts with earlier ones, 2 steps each
        self.assertIn(f"  model answers: 8, of which 8 new and 0 replayed from {self.root}", self.log)
        record = json.loads((self.root / "concepts" / "m1.json").read_text(encoding="utf-8"))
        self.assertEqual(record["answeredBy"], model.configured_model())
        self.assertEqual(record["requestId"], "req_fake")
        self.assertEqual(record["output"]["concepts"][0]["id"], "array")

    def test_replay_rebuilds_the_same_map_without_a_model(self):
        again = extract.build_map(small_course(), client=None, root=self.root, log=lambda *_: None)
        self.assertEqual(extract.to_json(again), extract.to_json(self.cmap))

    def test_a_recording_for_another_prompt_is_refused(self):
        course = small_course()
        course.modules[1].passages[0].text += " Its root holds the smallest value."
        with self.assertRaises(model.StaleRecording):
            extract.build_map(course, client=None, root=self.root, log=lambda *_: None)

    def test_the_map_fits_the_store_rules(self):
        with Graph(":memory:", read_only=False) as graph:
            graph.run_script(SCHEMA_FILE.read_text(encoding="utf-8"))
            load_course(graph, small_course())
            load_map(graph, self.cmap)
            counts = graph.run_named("counts")[0]
            backwards = graph.run("MATCH (a:Concept)-[:REQUIRES]->(b:Concept) "
                                  "WHERE a.position <= b.position RETURN count(*) AS n")[0]["n"]
            quoted = graph.run("MATCH (:Passage)-[r:INTRODUCES]->(:Concept) "
                               "RETURN count(r) AS n, count(r.quote) AS quoted")[0]
            stored = graph.run("MATCH (a)-[r]->(b) WHERE type(r) IN $types "
                               "RETURN a.id AS a, type(r) AS type, b.id AS b, r.phrase AS phrase ORDER BY a, type",
                               {"types": list(extract.RELATION_TYPES) + ["MENTIONS"]})
            typed = graph.run("MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) "
                              "RETURN a.id AS a, b.id AS b, r.typedAs AS typedAs ORDER BY a")
        self.assertEqual((counts["concepts"], counts["activeLinks"], counts["rejectedLinks"]), (4, 2, 0))
        self.assertEqual((counts["relations"], counts["mentions"]), (3, 1))
        self.assertEqual(backwards, 0)
        self.assertEqual((quoted["n"], quoted["quoted"]), (4, 3))
        self.assertEqual([(r["a"], r["type"], r["b"], r["phrase"]) for r in stored], [
            ("array-stack", "EXAMPLE_OF", "binary-heap", None),
            ("array-stack", "KIND_OF", "stack", None),
            ("m2-01", "MENTIONS", "array", None),
            ("stack", "RELATED_TO", "array", "stores its values in"),
        ])
        self.assertEqual([(r["a"], r["b"], r["typedAs"]) for r in typed],
                         [("array-stack", "array", "builds_on"), ("binary-heap", "array", "mentions")])

    def test_a_link_judged_wrong_is_kept_but_rejected(self):
        review = Path(self.tmp.name) / "links-1.json"
        review.write_text(json.dumps({"links": [
            {"from": "array-stack", "to": "array", "verdict": "right"},
            {"from": "binary-heap", "to": "array", "verdict": "wrong"},
        ]}), encoding="utf-8")
        extract.apply_review(self.cmap, [review])
        self.assertEqual([(l.source, l.origin, l.status) for l in self.cmap.links],
                         [("array-stack", "reviewed", "active"), ("binary-heap", "reviewed", "rejected")])

    def test_a_later_check_replaces_an_earlier_verdict(self):
        first, second = Path(self.tmp.name) / "links-1.json", Path(self.tmp.name) / "links-2.json"
        first.write_text(json.dumps({"links": [{"from": "binary-heap", "to": "array", "verdict": "wrong"},
                                               {"from": "array-stack", "to": "array", "verdict": "right"}]}),
                         encoding="utf-8")
        second.write_text(json.dumps({"links": [{"from": "binary-heap", "to": "array", "verdict": "right"}]}),
                          encoding="utf-8")
        extract.apply_review(self.cmap, [first, second])
        self.assertEqual([(l.source, l.origin, l.status) for l in self.cmap.links],
                         [("array-stack", "reviewed", "active"), ("binary-heap", "reviewed", "active")])

    def test_the_review_sample_is_the_same_each_time(self):
        first = extract.review_sample(self.cmap.links, 1)
        self.assertEqual(first, extract.review_sample(list(reversed(self.cmap.links)), 1))
        self.assertEqual(len(extract.review_sample(self.cmap.links, 40)), 2)


class CallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.request = model.Request("concepts", "m1", "system", "user", {"type": "object"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_declined_or_cut_off_answer_is_not_recorded(self):
        for stop_reason in ("refusal", "max_tokens"):
            with self.subTest(stop_reason=stop_reason):
                client = FakeClient(answer=lambda kwargs: {}, stop_reason=stop_reason)
                with self.assertRaises(model.ModelError):
                    model.call(self.request, client, self.root)
                self.assertFalse(self.request.path(self.root).exists())

    def test_without_a_client_a_missing_answer_is_an_error(self):
        with self.assertRaises(model.MissingRecording):
            model.answer(self.request, None, self.root)


class DotenvTest(unittest.TestCase):
    def test_empty_values_and_names_already_set_are_skipped(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("# comment\nSTUDYMAPPER_TEST_EMPTY=\nSTUDYMAPPER_TEST_SET='from file'\n"
                           "STUDYMAPPER_TEST_KEPT=from file\n", encoding="utf-8")
            os.environ["STUDYMAPPER_TEST_KEPT"] = "from environment"
            try:
                model.load_dotenv(env)
                self.assertNotIn("STUDYMAPPER_TEST_EMPTY", os.environ)
                self.assertEqual(os.environ["STUDYMAPPER_TEST_SET"], "from file")
                self.assertEqual(os.environ["STUDYMAPPER_TEST_KEPT"], "from environment")
            finally:
                for name in ("STUDYMAPPER_TEST_SET", "STUDYMAPPER_TEST_KEPT"):
                    os.environ.pop(name, None)


if __name__ == "__main__":
    unittest.main()

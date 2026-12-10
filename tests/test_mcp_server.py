"""StudyMapper's own MCP server, spoken to through real pipes as a host such as Claude Code speaks to it.

Every server here is `python -m studymapper mcp` in a child process, on a temporary copy of store/example.
Offline: no model is called and nothing is fetched. store/example is checked byte for byte at the end.
Set REHEARSAL_WRITE=1 to write tests/rehearsal.txt again from a run of `rehearse`.
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from studymapper.graph import QUERY_DIR, Graph
from studymapper.mcp import TOOL_NAMES
from studymapper.rehearse import Client, ScriptedStudent, server_command

REPO = Path(__file__).resolve().parent.parent
EXAMPLE = REPO / "store" / "example"
KEPT = REPO / "tests" / "rehearsal.txt"
TARGET, GAP = "dijkstra-running-time", "heap-property"

_spec = importlib.util.spec_from_file_location("check_mcp", REPO / "tools" / "check_mcp.py")
check_mcp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_mcp)  # the four writes, the fingerprint and the quote check, from one place
BEFORE = {}


def setUpModule():
    BEFORE.update(check_mcp.fingerprint(EXAMPLE))


def tearDownModule():
    after = check_mcp.fingerprint(EXAMPLE)
    changed = sorted(k for k in set(BEFORE) | set(after) if BEFORE.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"store/example changed: {changed}")


def copy_of_example(folder):
    store = Path(folder) / "store"
    shutil.copytree(str(EXAMPLE), str(store))
    return store


def start(store, student="tester", scripted=True):
    client = Client(server_command(store, student, scripted))
    client.initialize()
    return client


def first_line_files(text):
    """The query files the first line of a result names."""
    return re.findall(r"([\w/]+\.cypher)", text.split("\n")[0])


def field(text, label):
    found = re.search(r"^" + re.escape(label) + r": (.*)$", text, re.M)
    return found.group(1) if found else None


def count(client, statement):
    failed, text = client.call("cypher", {"statement": statement})
    assert not failed, text
    return json.loads(text.split("\n")[1])["n"]


def json_lines_only(test, client):
    """Standard output held only JSON-RPC lines, UTF-8, each ending in \\n alone."""
    test.assertTrue(client.raw)
    for raw in client.raw:
        test.assertTrue(raw.endswith(b"\n") and not raw.endswith(b"\r\n"), raw[-20:])
        message = json.loads(raw.decode("utf-8"))
        test.assertEqual(message.get("jsonrpc"), "2.0")


class ProtocolTest(unittest.TestCase):
    """The handshake, the errors and the tool list, on one server."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix="sm-mcp-test-")
        cls.client = Client(server_command(copy_of_example(cls.folder)))
        with Graph(EXAMPLE, read_only=True) as graph:
            cls.counts = graph.run_named("counts")[0]

    @classmethod
    def tearDownClass(cls):
        cls.status = cls.client.close()
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_initialize_echoes_a_version_it_knows_and_names_its_own_otherwise(self):
        for asked, given in (("2025-06-18", "2025-06-18"), ("2025-03-26", "2025-03-26"),
                             ("2024-11-05", "2024-11-05"), ("1999-01-01", "2025-06-18")):
            result = self.client.initialize(asked)["result"]
            self.assertEqual(result["protocolVersion"], given)
        self.assertEqual(result["capabilities"], {"tools": {"listChanged": False}})
        self.assertEqual(result["serverInfo"], {"name": "studymapper", "title": "StudyMapper", "version": "0.1.0"})
        said = result["instructions"]
        self.assertIn(f"{self.counts['concepts']} concepts from two open textbooks", said)
        self.assertIn(f"{self.counts['questions']} multiple-choice questions", said)
        self.assertIn("Never invent a link, a quote, a question or a number.", said)

    def test_ping_and_a_notification(self):
        self.client.notify("notifications/initialized")
        self.client.notify("notifications/whatever")
        self.client.send({"jsonrpc": "2.0", "id": "p-1", "method": "ping"})
        reply = self.client.receive()  # the notifications got no reply: the next message is the ping's
        self.assertEqual(reply, {"jsonrpc": "2.0", "id": "p-1", "result": {}})

    def test_other_methods_get_method_not_found_at_once(self):
        for method in ("server/discover", "resources/list", "prompts/list", "no/such/method"):
            began = time.monotonic()
            reply = self.client.request(method)
            self.assertLess(time.monotonic() - began, 5)
            self.assertEqual(reply["error"]["code"], -32601, method)

    def test_a_broken_line_and_a_value_that_is_not_a_request(self):
        self.client.send_bytes(b"{this is not json\n")
        self.assertEqual(self.client.receive(), {"jsonrpc": "2.0", "id": None, "error": {
            "code": -32700, "message": "Parse error: the line is not JSON in UTF-8."}})
        for value in ([1, 2], 7, {"jsonrpc": "2.0", "id": 9}):
            self.client.send(value)
            self.assertEqual(self.client.receive()["error"]["code"], -32600, value)

    def test_an_unknown_tool_is_a_protocol_error_and_bad_arguments_are_a_tool_error(self):
        reply = self.client.request("tools/call", {"name": "write_cypher", "arguments": {}})
        self.assertEqual(reply["error"]["code"], -32602)
        for tool, arguments, says in (
                ("next_question", {}, "next_question needs target"),
                ("next_question", {"target": "heap-property", "extra": 1}, "has no argument extra"),
                ("next_question", {"target": 5}, "must be a string"),
                ("next_question", {"target": "no-such-concept"}, "There is no concept with the id"),
                ("answer", {"question": "no-such-question", "choice": "A"}, "There is no question with the id"),
                ("answer", {"question": "heap-property-q1", "choice": "Q"}, "is not one of this question's options"),
                ("record_explanation", {"concept": GAP, "text": "x", "covered": ["1"]}, "a list of whole numbers"),
                ("record_explanation", {"concept": GAP, "text": "x", "covered": [99]}, "has no key point 99"),
                ("passage", {"id": "no-such-passage"}, "There is no passage"),
                ("cypher", {"statement": "MATCH (n RETURN n"}, "Relate could not run the statement")):
            with self.subTest(tool=tool, arguments=arguments):
                failed, text = self.client.call(tool, arguments)
                self.assertTrue(failed, text)
                self.assertIn(says, text)
        failed, text = self.client.call("progress", {})  # the server goes on after every failure
        self.assertFalse(failed, text)

    def test_before_any_answer_the_gap_is_none_yet_and_progress_says_so(self):
        failed, text = self.client.call("gap", {"target": TARGET})
        self.assertFalse(failed, text)
        self.assertEqual(field(text, "Likely gap"), "none yet")
        self.assertIn("Questions asked: 0. Concepts in reach: 31.", text)
        failed, text = self.client.call("progress", {})
        self.assertIn("No answers from scripted-student in this store yet.", text)

    def test_tools_list_gives_the_ten_tools_with_their_schemas_and_annotations(self):
        tools = self.client.request("tools/list")["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["find_concept", "next_question", "answer", "gap", "question_on",
                                                      "concept", "passage", "progress", "record_explanation", "cypher"])
        self.assertEqual(TOOL_NAMES, [t["name"] for t in tools])
        required = {"find_concept": [], "next_question": ["target"], "answer": ["question", "choice"],
                    "gap": ["target"], "question_on": ["concept"], "concept": ["id"], "passage": ["id"],
                    "progress": [], "record_explanation": ["concept", "text", "covered"], "cypher": ["statement"]}
        for tool in tools:
            with self.subTest(tool=tool["name"]):
                schema, notes = tool["inputSchema"], tool["annotations"]
                self.assertEqual((schema["type"], schema["additionalProperties"]), ("object", False))
                self.assertEqual(schema["required"], required[tool["name"]])
                self.assertLessEqual(set(schema["required"]), set(schema["properties"]))
                writes = tool["name"] in ("answer", "record_explanation")
                self.assertEqual(notes["readOnlyHint"], not writes)
                self.assertEqual(notes["idempotentHint"], not writes)
                self.assertIs(notes["destructiveHint"], False)
                self.assertIs(notes["openWorldHint"], False)
                self.assertTrue(notes["title"])
        self.assertEqual(sorted(tools[-1]["inputSchema"]["properties"]), ["parameters", "statement"])
        self.assertIn("Examples:", tools[-1]["description"])


class SittingTest(unittest.TestCase):
    """One store, used in order: a sitting to the gap, a second chat on it, and two chats at once."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix="sm-mcp-test-")
        cls.store = copy_of_example(cls.folder)
        cls.student = ScriptedStudent(cls.store, TARGET, GAP)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_1_a_whole_sitting_finds_the_gap_the_student_lacks(self):
        client = start(self.store)
        try:
            failed, found = client.call("find_concept", {"words": "dijkstra running time"})
            self.assertFalse(failed, found)
            self.assertIn(f"[{TARGET}]", found)
            self.assertEqual(first_line_files(found), ["mcp/find_concept.cypher"])
            failed, text = client.call("next_question", {"target": TARGET})
            self.assertEqual(first_line_files(text), ["find_gap_next.cypher", "question.cypher"])
            asked = []
            while "Search over." not in text.split("\n"):
                question = field(text, "Question id")
                self.assertRegex(text, r"\nA\) .+\nB\) .+")
                attempts = count(client, "MATCH (a:Attempt) RETURN count(a) AS n")
                failed, text = client.call("answer", {"question": question, "choice": self.student.letter(question),
                                                      "target": TARGET})
                self.assertFalse(failed, text)
                self.assertEqual(count(client, "MATCH (a:Attempt) RETURN count(a) AS n"), attempts + 1)
                self.assertIn(field(text, "Recorded"), ("right", "wrong"))
                self.assertEqual(field(text, "Attempt id"), f"tester-a{len(asked) + 1:03d}")
                self.assertRegex(field(text, "Right answer"), r"^[A-D]\) ")
                self.assertTrue(field(text, "Why"))
                asked.append(question)
                failed, again = client.call("answer", {"question": question, "choice": "A"})
                self.assertTrue(failed)  # the same question twice in one session
                self.assertIn(f"tester-a{len(asked):03d}", again)
            self.assertEqual(len(asked), 6)
            self.assertEqual(field(text, "Likely gap"), f"Heap property ({GAP})")
            failed, gap = client.call("gap", {"target": TARGET})
            self.assertFalse(failed, gap)
            self.assertEqual(first_line_files(gap), ["find_gap_result.cypher", "mcp/cite.cypher"])
            self.assertIn("Questions asked: 6. Concepts in reach: 31.", gap)
            links = re.findall(r"^(.+) needs (.+) \((uses it|assumes it is known)\)\. (.+)\.\n  \"(.+)\" \((.+)\)$",
                               gap, re.M)
            self.assertEqual([(a, b) for a, b, *_ in links],
                             [("Dijkstra running time with a binary heap", "BinaryHeap"), ("BinaryHeap", "Heap property")])
            for *_, checked, quote, source in links:
                self.assertIn(checked, ("Judged right in a check by Claude models, not by a person", "Not yet checked"))
                book, heading = source.split(", ", 1)
                failed, rows = client.call("cypher", {"statement": "MATCH (p:Passage {heading: $h}) RETURN p.id AS id",
                                                      "parameters": {"h": heading}})
                failed, passage = client.call("passage", {"id": json.loads(rows.split("\n")[1])["id"]})
                self.assertFalse(failed, passage)
                self.assertEqual(field(passage, "Heading"), heading)
                self.assertTrue(field(passage, "Book").startswith(book))
                self.assertTrue(check_mcp.said_in(quote, passage), quote)
            self.assertEqual(field(gap, "Read next"), "ods-10.1 (Open Data Structures, 10.1 BinaryHeap: An Implicit "
                                                     "Binary Tree)")
            # then teach it: the concept, an explanation, a question on it
            failed, about = client.call("concept", {"id": GAP})
            self.assertFalse(failed, about)
            self.assertEqual(field(about, "Point 1")[:9], "In a heap")
            failed, wrote = client.call("record_explanation", {"concept": GAP, "text": "Each parent is no bigger than "
                                                               "its children, so the smallest is on top.",
                                                               "covered": [1, 2]})
            self.assertFalse(failed, wrote)
            self.assertEqual(field(wrote, "Explanation id"), "tester-e001")
            self.assertEqual(len(re.findall(r"^Covered: Point", wrote, re.M)), 2)
            self.assertEqual(len(re.findall(r"^Not covered: Point", wrote, re.M)), 2)
            self.assertEqual(count(client, "MATCH (:Session {id: 'tester-s01'})-[:WROTE]->(e:Explanation "
                                           "{markedBy: 'assistant'})-[:COVERS]->(p:Point) RETURN count(p) AS n"), 2)
            failed, check = client.call("question_on", {"concept": GAP})
            self.assertFalse(failed, check)
            self.assertNotIn(field(check, "Question id"), asked)
            failed, last = client.call("answer", {"question": field(check, "Question id"),
                                                  "choice": self.student.letter(field(check, "Question id"), right=True)})
            self.assertEqual(field(last, "Recorded"), "right")
            self.assertEqual(first_line_files(last), ["question.cypher", "write_attempts.cypher"])  # no target
            self.assertEqual(count(client, "MATCH (:Student {id: 'tester', invented: true})-[:HAD]->(s:Session) "
                                           "RETURN count(s) AS n"), 1)
            # the answers given in the search keep it; the one given after, without a target, does not
            self.assertEqual(count(client, f"MATCH (a:Attempt {{target: '{TARGET}'}}) RETURN count(a) AS n"), 6)
            self.assertEqual(count(client, "MATCH (a:Attempt) WHERE a.id STARTS WITH 'tester-' AND a.target IS NULL "
                                           "RETURN count(a) AS n"), 1)
            # back up the chain: with the gap now right, the graph names the next concept, then none is left
            failed, gap = client.call("gap", {"target": TARGET})
            self.assertEqual(field(gap, "Likely gap"), "BinaryHeap (binary-heap)")
            failed, check = client.call("question_on", {"concept": "binary-heap"})
            question = field(check, "Question id")
            client.call("answer", {"question": question, "choice": self.student.letter(question, right=True)})
            failed, gap = client.call("gap", {"target": TARGET})
            self.assertFalse(failed, gap)
            self.assertEqual(field(gap, "Likely gap"), "none left")
            self.assertEqual(first_line_files(gap), ["find_gap_result.cypher", "mcp/find_gap_reach.cypher"])
            self.assertIn("has since been answered right", gap)
        finally:
            status = client.close()
        self.assertEqual(status, 0)  # standard input closed: the server closes the store and stops
        json_lines_only(self, client)
        self.assertFalse(any("Traceback" in line for line in client.stderr), client.stderr)

    def test_2_a_second_chat_on_the_store_knows_the_earlier_answers(self):
        client = start(self.store)
        try:
            failed, text = client.call("progress", {})
            self.assertFalse(failed, text)
            self.assertEqual(first_line_files(text), ["mcp/searches.cypher", "find_gap_result.cypher", "mastery.cypher",
                                                      "ready_next.cypher", "answers.cypher"])
            self.assertRegex(text, r"\nSearch: Dijkstra running time with a binary heap \(dijkstra-running-time\), "
                                   r"\w+ \d+ \w+ to \w+ \d+ \w+: no gap left; no answer on it yet\.\n")
            self.assertTrue(field(text, "Answers").startswith("8 over 1 session"), text)
            self.assertEqual(field(text, "Wrong before, right since"),
                             "BinaryHeap (binary-heap); Heap property (heap-property)")
            self.assertEqual(field(text, "Latest answer wrong"), "none")
            failed, text = client.call("question_on", {"concept": GAP})
            self.assertEqual(field(text, "Question id"), "heap-property-q3")  # the one question on it not yet answered
            failed, text = client.call("answer", {"question": field(text, "Question id"), "choice": "A"})
            self.assertFalse(failed, text)
            self.assertEqual(field(text, "Attempt id"), "tester-a009")
            self.assertEqual(first_line_files(text), ["question.cypher", "mcp/write_session.cypher",
                                                      "write_attempts.cypher"])
            self.assertEqual(count(client, "MATCH (:Student {id: 'tester'})-[:HAD]->(s:Session) RETURN count(s) AS n"),
                             2)
            times = count(client, "MATCH (:Student {id: 'tester'})-[:HAD]->(s:Session)-[:INCLUDES]->(a:Attempt) "
                                  "WITH a ORDER BY a.atMs WITH collect(a.atMs) AS t "
                                  "RETURN size([i IN range(1, size(t) - 1) WHERE t[i] <= t[i - 1]]) AS n")
            self.assertEqual(times, 0)  # each later than the last
        finally:
            self.assertEqual(client.close(), 0)

    def test_3_two_chats_at_once_the_second_reads_and_does_not_record(self):
        first = start(self.store)
        second = None
        try:
            second = start(self.store)
            failed, text = second.call("progress", {})
            self.assertFalse(failed, text)
            self.assertTrue(field(text, "Answers").startswith("9 over 2 sessions"), text)
            failed, text = second.call("answer", {"question": "priority-queue-q2", "choice": "A"})
            self.assertTrue(failed)
            self.assertIn("Another chat has this store open for writing", text)
            failed, text = second.call("record_explanation", {"concept": GAP, "text": "words", "covered": []})
            self.assertTrue(failed)
            self.assertIn("Another chat has this store open for writing", text)
            # the first records, and the second sees it at its next call
            failed, text = first.call("answer", {"question": "priority-queue-q2", "choice": "A"})
            self.assertFalse(failed, text)
            self.assertEqual(count(second, "MATCH (a:Attempt {id: 'tester-a010'}) RETURN count(a) AS n"), 1)
        finally:
            if second is not None:
                self.assertEqual(second.close(), 0)
            self.assertEqual(first.close(), 0)

    def test_4_cypher_refuses_the_four_writes_and_the_store_is_unchanged(self):
        client = start(self.store)
        try:
            counts = "RETURN COUNT { MATCH (n) } AS n"
            before = count(client, counts)
            for label, statement in check_mcp.WRITES_TO_READ_CYPHER:
                with self.subTest(write=label):
                    failed, text = client.call("cypher", {"statement": statement})
                    self.assertTrue(failed, text)
                    self.assertIn("Relate refused the statement", text)
            self.assertEqual(count(client, counts), before)
            self.assertEqual(count(client, "MATCH (c:Concept {id: 'check-mcp-must-not-exist'}) RETURN count(c) AS n"), 0)
            self.assertEqual(count(client, "MATCH (c:Concept {id: 'heap-property'}) "
                                           "RETURN CASE WHEN c.name = 'Heap property' THEN 1 ELSE 0 END AS n"), 1)
            failed, text = client.call("cypher", {"statement": "MATCH (c:Concept) RETURN c.id AS id"})
            self.assertFalse(failed, text)
            lines = text.split("\n")
            self.assertEqual(len(lines), 52)  # the first line, 50 rows and the count
            self.assertEqual(lines[-1], "Rows: 50 of 117: the rest are not shown")  # the number shown comes first
            failed, text = client.call("cypher", {"statement": "MATCH (p:Passage {id: 'ods-10.1'}) RETURN p.text AS t"})
            self.assertRegex(text.split("\n")[1], r"\.\.\. \[cut: \d+ characters in all\]\"\}$")
            failed, text = client.call("cypher", {"statement": "MATCH (n) RETURN n"})  # every node, whole
            self.assertFalse(failed, text)
            self.assertLessEqual(len(text), 16100)
            shown = re.match(r"^Rows: (\d+) of \d+: the rest are not shown$", text.split("\n")[-1])
            self.assertTrue(shown, text[-200:])
            self.assertEqual(int(shown.group(1)), len(text.split("\n")) - 2)
        finally:
            self.assertEqual(client.close(), 0)


class CommandTest(unittest.TestCase):
    def run_command(self, *words, stdin=b""):
        return subprocess.run([sys.executable, "-m", "studymapper", *words], cwd=str(REPO), input=stdin,
                              capture_output=True, timeout=120)

    def test_store_example_is_refused_with_exit_status_2(self):
        for given in ("store/example", str(EXAMPLE / "wal")):
            done = self.run_command("mcp", "--store", given)
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertEqual(done.stdout, b"")
            self.assertIn(b"store/example is the committed example", done.stderr)

    def test_a_folder_that_is_not_a_store_is_refused_and_a_new_one_is_made(self):
        with tempfile.TemporaryDirectory() as folder:
            done = self.run_command("mcp", "--store", folder)
            self.assertEqual(done.returncode, 2)
            self.assertIn(b"no manifest.json", done.stderr)
            made = Path(folder) / "new"
            done = self.run_command("mcp", "--store", str(made))  # standard input is empty: it stops at once
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue((made / "manifest.json").is_file())
            self.assertIn(b"as a copy of store/example", done.stderr)
            self.assertEqual(done.stdout, b"")

    def test_the_queries_it_names_are_files(self):
        source = (REPO / "studymapper" / "mcp.py").read_text(encoding="utf-8")
        named = set(re.findall(r"\"((?:mcp/)?[a-z_]+)\", \{", source)) | set(re.findall(r"run_named\(\"([\w/]+)\"", source))
        self.assertGreater(len(named), 15)
        for name in named:
            self.assertTrue((QUERY_DIR / f"{name}.cypher").is_file(), name)

    def test_rehearse_finds_the_gap_and_says_what_the_kept_copy_says(self):
        done = self.run_command("rehearse")
        out = done.stdout.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        said = normalised(out)
        lines = said.split("\n")
        self.assertTrue(lines[0].startswith("Scripted rehearsal: a script played the student and the assistant, and "
                                            "no model was called."))
        self.assertTrue(said.rstrip("\n").endswith("a script played both sides, and no model was called."))
        if os.environ.get("REHEARSAL_WRITE"):
            KEPT.write_bytes(said.encode("utf-8"))
        self.assertEqual(said, KEPT.read_text(encoding="utf-8"))


def normalised(text):
    """The rehearsal's words with every time and every day replaced by a fixed word."""
    text = re.sub(r"\b\d+ ms\b", "N ms", text)
    return re.sub(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b",
                  "DAY", text)


if __name__ == "__main__":
    unittest.main()

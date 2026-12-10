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
from studymapper.mcp import CARDS, TOOL_NAMES, UI_EXTENSION, UI_MIME, UI_TOOLS, UI_URI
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
    """A line's value, less the mark on an id that is for tools only."""
    found = re.search(r"^" + re.escape(label) + r": (.*?)(?: \(for tools only\))?$", text, re.M)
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
        self.assertEqual(result["capabilities"], {"tools": {"listChanged": False}, "prompts": {"listChanged": False},
                                                  "resources": {}})
        self.assertEqual(result["serverInfo"], {"name": "studymapper", "title": "StudyMapper", "version": "0.1.0"})
        said = result["instructions"]
        self.assertIn(f"{self.counts['concepts']} concepts from two open textbooks", said)
        self.assertIn(f"{self.counts['questions']} multiple-choice questions", said)
        self.assertIn("Never invent a link, a quote, a question or a number.", said)
        self.assertEqual(said.count("\n\n"), 4)  # five paragraphs: a host that draws no cards gets them as before
        self.assertNotIn(CARDS, said)

    def test_ping_and_a_notification(self):
        self.client.notify("notifications/initialized")
        self.client.notify("notifications/whatever")
        self.client.send({"jsonrpc": "2.0", "id": "p-1", "method": "ping"})
        reply = self.client.receive()  # the notifications got no reply: the next message is the ping's
        self.assertEqual(reply, {"jsonrpc": "2.0", "id": "p-1", "result": {}})

    def test_other_methods_get_method_not_found_at_once(self):
        for method in ("server/discover", "resources/subscribe", "completion/complete", "logging/setLevel",
                       "no/such/method"):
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
        # each says first when a model should reach for it, in the student's situation; the first names StudyMapper
        opens = {t["name"]: t["description"].split(":")[0].split(",")[0] for t in tools}
        self.assertIn("StudyMapper course", tools[0]["description"])
        self.assertEqual(opens, {
            "find_concept": "When a student is stuck on",
            "next_question": "When a student is stuck",
            "answer": "When the student has chosen an option",
            "gap": "When the student asks why they keep getting a topic wrong",
            "question_on": "To check one concept after teaching it",
            "concept": "To teach a concept from the book",
            "passage": "To quote the book while teaching",
            "progress": "At the start of any study chat",
            "record_explanation": "After the student explains a concept back in their own words",
            "cypher": "For a question about the course or the student's answers that no other tool answers"})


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
            self.assertIn(f"({TARGET}): introduced in", found)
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
            self.assertEqual(first_line_files(gap), ["find_gap_result.cypher", "mcp/cite.cypher",
                                                     "mcp/search_wrong.cypher"])
            self.assertIn("Questions asked: 6. Concepts in reach: 31.", gap)
            links = re.findall(r"^(.+) needs (.+) \((uses it|assumes it is known)\)\. (.+)\.\n  \"(.+)\" \((.+)\)$",
                               gap, re.M)
            self.assertEqual([(a, b) for a, b, *_ in links],
                             [("Dijkstra running time with a binary heap", "BinaryHeap"), ("BinaryHeap", "Heap property")])
            for *_, checked, quote, source in links:
                self.assertIn(checked, ("Judged right in a check by Claude models, not by a person",
                                        "A model drew this link from the book; the link check's sample did not "
                                        "include it"))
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
            self.assertEqual(first_line_files(text), ["mcp/searches.cypher", "find_gap_result.cypher",
                                                      "mcp/find_gap_reach.cypher", "mastery.cypher",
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

    def test_3_two_chats_at_once_both_record_and_each_sees_the_others_answers(self):
        # Claude Desktop starts two processes on one store at once; whichever serves the chat, every answer is kept.
        first = start(self.store)
        second = None
        try:
            second = start(self.store)
            failed, text = second.call("progress", {})
            self.assertFalse(failed, text)
            self.assertTrue(field(text, "Answers").startswith("9 over 2 sessions"), text)
            failed, text = second.call("answer", {"question": "priority-queue-q2", "choice": "A"})
            self.assertFalse(failed, text)
            self.assertEqual(field(text, "Attempt id"), "tester-a010")
            failed, text = first.call("answer", {"question": "priority-queue-q1", "choice": "A"})
            self.assertFalse(failed, text)
            self.assertEqual(field(text, "Attempt id"), "tester-a011")  # numbered after the other process's
            failed, text = second.call("record_explanation", {"concept": GAP, "text": "words", "covered": [1]})
            self.assertFalse(failed, text)
            self.assertEqual(field(text, "Explanation id"), "tester-e002")
            # each sees the other's at its next read
            both = "MATCH (a:Attempt) WHERE a.id IN ['tester-a010', 'tester-a011'] RETURN count(a) AS n"
            self.assertEqual(count(first, both), 2)
            self.assertEqual(count(second, both), 2)
            self.assertEqual(count(first, "MATCH (:Explanation {id: 'tester-e002'})-[:COVERS]->(p) "
                                          "RETURN count(p) AS n"), 1)
            self.assertEqual(count(first, "MATCH (:Student {id: 'tester'})-[:HAD]->(s:Session) RETURN count(s) AS n"),
                             4)  # each chat its own session
        finally:
            if second is not None:
                self.assertEqual(second.close(), 0)
            self.assertEqual(first.close(), 0)
        self.assertFalse(any("read-only" in line for line in first.stderr + second.stderr),
                         first.stderr + second.stderr)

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
            # one row longer than a result may be: cut to fit, never left out
            failed, text = client.call("cypher", {"statement": "MATCH (q:Question) RETURN collect(q.stem) AS stems"})
            self.assertFalse(failed, text)
            lines = text.split("\n")
            self.assertEqual(lines[-1], "Rows: 1")
            self.assertLessEqual(len(text), 16100)
            stems = json.loads(lines[1])["stems"]
            self.assertRegex(stems[-1], r"^\.\.\. \[cut: \d+ items in all\]$")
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

    def test_a_store_of_another_course_is_named_in_the_instructions(self):
        folder = tempfile.mkdtemp(prefix="sm-mcp-course-")
        try:
            store = Path(folder) / "fractions"
            done = self.run_command("build-course", "--out", str(store), "examples/fractions")
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            client = Client(server_command(store, "tester", True))
            said = client.initialize()["result"]["instructions"]
            self.assertEqual(client.close(), 0)
            self.assertIn("concepts from the course \"Fractions on a strip\", the prerequisite links", said)
            self.assertNotIn("Pat Morin", said)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_rehearse_says_so_when_the_target_is_itself_the_gap(self):
        done = self.run_command("rehearse", "--target", GAP, "--gap", GAP)
        out = done.stdout.decode("utf-8")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertIn("Your answers point to Heap property (heap-property) itself: everything it needs, you got "
                      "right.", out)
        self.assertNotIn("It is not", out)


def normalised(text):
    """The rehearsal's words with every time and every day replaced by a fixed word."""
    text = re.sub(r"\b\d+ ms\b", "N ms", text)
    return re.sub(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b",
                  "DAY", text)


class SharedStoreTest(unittest.TestCase):
    """What Claude Desktop showed and the independent review found: any number of processes share one store, a new
    student starts a real search, one student action is one transaction, and progress says what gap says."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="sm-mcp-shared-")
        self.store = copy_of_example(self.folder)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def students(self, client, student):
        return count(client, f"MATCH (s:Student {{id: '{student}'}}) RETURN count(s) AS n")

    def test_a_new_student_starts_a_search_with_another_chat_open_on_the_store(self):
        other = start(self.store, "tester")
        try:
            client = start(self.store, "newcomer")
            try:
                failed, text = client.call("next_question", {"target": TARGET})
                self.assertFalse(failed, text)
                self.assertNotIn("Search over.", text)
                self.assertTrue(field(text, "Question id"), text)
                self.assertEqual(self.students(other, "newcomer"), 1)  # made by the new chat, seen by the other
            finally:
                self.assertEqual(client.close(), 0)
        finally:
            self.assertEqual(other.close(), 0)

    def test_an_answer_that_cannot_get_the_writer_records_nothing_and_a_retry_records_it_whole(self):
        import relate

        client = start(self.store, "waiter")
        try:
            client.call("progress", {})  # a tool call waits until the server has made its student, which writes
            held = relate.connect(str(self.store), read_only=False)  # another process mid-write, for 10 s and more
            try:
                began = time.monotonic()
                failed, text = client.call("answer", {"question": "heap-property-q1", "choice": "A"})
                waited = time.monotonic() - began
            finally:
                held.close()
            self.assertTrue(failed, text)
            self.assertIn("kept this store busy for 10 s, so nothing was recorded", text)
            self.assertGreaterEqual(waited, 9.5)
            sessions = "MATCH (:Student {id: 'waiter'})-[:HAD]->(s:Session) RETURN count(s) AS n"
            self.assertEqual(count(client, sessions), 0)  # no session left without its answer
            failed, text = client.call("answer", {"question": "heap-property-q1", "choice": "A"})
            self.assertFalse(failed, text)
            self.assertEqual(first_line_files(text), ["question.cypher", "mcp/write_session.cypher",
                                                      "write_attempts.cypher"])
            self.assertEqual(count(client, sessions), 1)
            self.assertEqual(count(client, "MATCH (:Student {id: 'waiter'})-[:HAD]->()-[:INCLUDES]->(a:Attempt) "
                                           "RETURN count(a) AS n"), 1)
        finally:
            self.assertEqual(client.close(), 0)

    def test_each_tool_call_writes_one_line_to_standard_error_without_the_students_words(self):
        client = start(self.store, "logged")
        client.call("find_concept", {"words": "my private words"})
        client.call("next_question", {"target": TARGET})
        client.call("record_explanation", {"concept": GAP, "text": "MY OWN EXPLANATION", "covered": []})
        client.call("question_on", {"concept": "no-such-concept"})
        client.call("cypher", {"statement": "RETURN 'A STATEMENT' AS s"})
        self.assertEqual(client.close(), 0)
        calls = [line for line in client.stderr if re.search(r": \d+ ms, (ok|error)$", line)]
        self.assertEqual(len(calls), 5, client.stderr)
        self.assertRegex(calls[0], r"^studymapper mcp: find_concept: \d+ ms, ok$")
        self.assertRegex(calls[1], r"^studymapper mcp: next_question target=dijkstra-running-time: \d+ ms, ok$")
        self.assertRegex(calls[2], r"^studymapper mcp: record_explanation concept=heap-property: \d+ ms, ok$")
        self.assertRegex(calls[3], r"^studymapper mcp: question_on concept=no-such-concept: \d+ ms, error$")
        self.assertRegex(calls[4], r"^studymapper mcp: cypher: \d+ ms, ok$")
        said = "\n".join(client.stderr)
        for private in ("my private words", "MY OWN EXPLANATION", "A STATEMENT"):
            self.assertNotIn(private, said)

    def test_progress_says_for_each_search_what_gap_says(self):
        client = start(self.store, "searcher")
        try:
            said = []
            failed, text = client.call("next_question", {"target": TARGET})
            for _ in range(3):  # the review's case first: one answer into a search, then two more
                question = field(text, "Question id")
                if question is None:
                    break
                failed, text = client.call("answer", {"question": question, "choice": "D", "target": TARGET})
                failed, gap = client.call("gap", {"target": TARGET})
                failed, progress = client.call("progress", {})
                verdict = field(gap, "Likely gap")
                line = field(progress, "Search")
                expected = {"none yet": "likely gap: none yet", "none left": "no gap left"}.get(
                    verdict, f"likely gap: {verdict}")
                self.assertIn(f": {expected}; ", line, (gap, progress))
                said.append(verdict)
                text = text.split("\n\n")[-1]  # the next question, after the recorded answer
            self.assertTrue(said)
        finally:
            self.assertEqual(client.close(), 0)


class WhatTheStudentSeesTest(unittest.TestCase):
    """The full Claude Desktop test chat: ids and tool names reached the student, a link outside the check's sample
    read as not checked, and the next day's progress left out the explanation and the evidence for the gap."""

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="sm-mcp-words-")
        self.store = copy_of_example(self.folder)
        self.student = ScriptedStudent(self.store, TARGET, GAP)

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def search(self, client):
        failed, text = client.call("next_question", {"target": TARGET})
        while "Search over." not in text.split("\n"):
            question = field(text, "Question id")
            failed, text = client.call("answer", {"question": question, "choice": self.student.letter(question),
                                                  "target": TARGET})
            self.assertFalse(failed, text)
        return text

    def test_ids_are_marked_for_tools_and_the_instructions_say_never_to_show_them(self):
        client = start(self.store)
        said = client.initialize()["result"]["instructions"]
        self.assertIn("Never show the student an id or a tool's name: call questions, concepts and passages by their "
                      "names.", said)
        failed, found = client.call("find_concept", {"words": "heap"})
        for line in found.split("\n")[1:-1]:
            self.assertRegex(line, r"^.+ \([a-z0-9-]+\): introduced in ")  # a name, then its id in parentheses
        self.assertIn("for tools only", found.split("\n")[-1])
        failed, text = client.call("next_question", {"target": TARGET})
        self.assertRegex(text, r"\nQuestion id: [a-z0-9-]+ \(for tools only\)\n")
        failed, text = client.call("answer", {"question": field(text, "Question id"), "choice": "A",
                                              "target": TARGET})
        self.assertRegex(text, r"\nAttempt id: tester-a001 \(for tools only\)\n")
        failed, about = client.call("concept", {"id": GAP})
        self.assertNotIn(f"{GAP}-q", about)  # its questions are counted, not listed by id
        self.assertIn("Questions on it: 3.", about)
        self.assertIn("Introduced in: Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree (ods-10.1)", about)
        failed, passage = client.call("passage", {"id": "ods-10.1"})
        self.assertEqual(passage.split("\n")[1], "Passage id: ods-10.1 (for tools only)")
        failed, wrote = client.call("record_explanation", {"concept": GAP, "text": "My words.", "covered": [1]})
        self.assertRegex(wrote, r"\nExplanation id: tester-e001 \(for tools only\)\n")
        failed, now = client.call("progress", {})
        last = now.split("Last answers:\n")[1].split("\n")
        self.assertRegex(last[0], r"^\w{3} \d{1,2} \w{3}: (right|wrong) on a question on [^()]+$")
        self.assertEqual(client.close(), 0)

    def test_a_link_outside_the_checks_sample_says_so_and_progress_gives_what_the_next_chat_needs(self):
        client = start(self.store)
        failed, now = client.call("progress", {})
        failed, text = client.call("answer", {"question": "array-resize-q1", "choice": "D"})
        failed, now = client.call("progress", {})
        self.assertIn("Shown: no concept yet; a concept counts as shown once your answers on it score 0.6 of 1 or "
                      "more", now)
        self.assertRegex(now, r"\nReady next: (.+; and )?\d+ concepts you could start on: none needs an earlier "
                              r"concept, and your answers have not shown them yet\.\n")
        over = self.search(client)
        self.assertNotIn("Not yet checked", over)
        self.assertIn("Dijkstra running time with a binary heap needs BinaryHeap (uses it). A model drew this link "
                      "from the book; the link check's sample did not include it.", over)
        evidence = re.search(r"^Wrong answers behind it: \d+\. .+$", over, re.M).group(0)
        self.assertIn("1 on Heap property", evidence)  # the rehearsal's kept copy shows one on BinaryHeap too
        failed, wrote = client.call("record_explanation", {"concept": GAP, "text": "Parents are no bigger, so the "
                                                           "smallest is on top.", "covered": [1, 2]})
        self.assertIn("Next, before going up the chain: one question on Heap property itself, from question_on with "
                      f"concept \"{GAP}\", recorded with answer.", wrote)
        self.assertEqual(client.close(), 0)
        later = start(self.store)  # the next chat
        failed, now = later.call("progress", {})
        self.assertFalse(failed, now)
        lines = now.split("\n")
        search = next(i for i, line in enumerate(lines) if line.startswith("Search: "))
        self.assertIn("likely gap: Heap property (heap-property)", lines[search])
        self.assertEqual(lines[search + 1], evidence)
        self.assertRegex(now, r"\nExplained in their own words: Heap property, \w{3} \d{1,2} \w{3}: 2 of 4 key "
                              r"points covered\. Missed point 3: After add\(x\), .+; point 4: Restoring .+\.\n")
        self.assertEqual(later.close(), 0)


class OneActionOneTransactionTest(unittest.TestCase):
    """In this process, so a failure can be made half way through a student action."""

    def setUp(self):
        from studymapper.mcp import Store, Tools

        self.folder = tempfile.mkdtemp(prefix="sm-mcp-atomic-")
        self.store = Store(copy_of_example(self.folder), "solo", True)
        self.tools = Tools(self.store)
        self.store.wait()

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def count(self, statement):
        self.store.fresh()
        return self.store.read_only_handle().run(statement)[0]["n"]

    def test_an_explanation_and_its_covers_are_kept_together_or_not_at_all(self):
        from unittest import mock

        from studymapper import graph

        real = graph.query_text

        def broken(name):
            return "THIS IS NOT CYPHER" if name == "mcp/write_covers" else real(name)

        with mock.patch("studymapper.graph.query_text", broken):
            with self.assertRaises(Exception):
                self.tools.record_explanation(GAP, "Every parent is no bigger than its children.", [1, 2])
        self.assertEqual(self.count("MATCH (e:Explanation) WHERE e.id STARTS WITH 'solo-' RETURN count(e) AS n"), 0)
        self.assertEqual(self.count("MATCH (:Student {id: 'solo'})-[:HAD]->(s) RETURN count(s) AS n"), 0)
        text = self.tools.record_explanation(GAP, "Every parent is no bigger than its children.", [1, 2])
        explanation = field(text, "Explanation id")
        self.assertEqual(self.count(f"MATCH (:Explanation {{id: '{explanation}'}})-[:COVERS]->(p) "
                                    "RETURN count(p) AS n"), 2)
        self.assertEqual(self.count("MATCH (e:Explanation) WHERE e.id STARTS WITH 'solo-' RETURN count(e) AS n"), 1)

    def test_a_saved_answer_is_said_to_be_saved_when_the_next_question_cannot_be_read(self):
        from unittest import mock

        from studymapper.mcp import ToolError, Tools

        with mock.patch.object(Tools, "_next", side_effect=RuntimeError("the read failed")):
            text = self.tools.answer("heap-property-q1", "A", TARGET)
        attempt = field(text, "Attempt id")
        self.assertIn(f"The answer is saved ({attempt}), but the next question could not be read: the read failed. "
                      f"Call next_question with target \"{TARGET}\" to go on.", text)
        self.assertEqual(self.count(f"MATCH (a:Attempt {{id: '{attempt}', target: '{TARGET}'}}) "
                                    "RETURN count(a) AS n"), 1)
        with self.assertRaises(ToolError) as refused:  # the same answer again is the one already kept
            self.tools.answer("heap-property-q1", "A", TARGET)
        self.assertIn(f"answered already in this chat ({attempt}", str(refused.exception))
        self.assertIn("Question id:", self.tools.next_question(TARGET))


# The prompts, the study view and the switches, for a host such as Claude Desktop.

UI_HOST = {"extensions": {UI_EXTENSION: {"mimeTypes": [UI_MIME]}}}  # what a host that draws MCP Apps declares
STAND_IN = "<!DOCTYPE html>\n<title>stand-in</title>\n<p>A stand-in for the study view: é, ✓.</p>\n"
PLAIN = "Put it to the student word for word, with the lettered options, and wait for their choice."


def closing(text):
    return text.rstrip("\n").split("\n")[-1]


class PromptsAndViewTest(unittest.TestCase):
    """prompts/list and prompts/get, the study view as a resource, _meta.ui, cards for a host that draws them,
    --no-ui and STUDYMAPPER_NO_UI, and STUDYMAPPER_STORE. The view is studymapper/assistant_ui/study.html, another
    builder's file: these servers run from a copy of the package holding a stand-in, so the checkout is untouched."""

    @classmethod
    def setUpClass(cls):
        # Resolved, as the server resolves --store before it names it: macOS's temp folder is under /var, a link
        # to /private/var, so the unresolved path would never match the "Serving ..." line.
        cls.folder = Path(tempfile.mkdtemp(prefix="sm-mcp-ui-")).resolve()
        cls.store = copy_of_example(cls.folder)
        cls.code = cls.folder / "code"  # python -m studymapper, run here, imports this copy first
        shutil.copytree(str(REPO / "studymapper"), str(cls.code / "studymapper"),
                        ignore=shutil.ignore_patterns("__pycache__", "assistant_ui"))
        cls.view = cls.code / "studymapper" / "assistant_ui" / "study.html"
        cls.view.parent.mkdir()
        cls.view.write_bytes(STAND_IN.encode("utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(str(cls.folder), ignore_errors=True)

    def serve(self, *flags, env=None, store=True, capabilities=None):
        command = [sys.executable, "-m", "studymapper", "mcp", "--student", "tester", "--scripted"] + list(flags)
        if store:
            command += ["--store", str(self.store)]
        client = Client(command, cwd=self.code, env=dict({"STUDYMAPPER_STORE": None, "STUDYMAPPER_NO_UI": None},
                                                         **(env or {})))
        self.addCleanup(lambda: self.assertEqual(client.close(), 0))
        reply = client.initialize(capabilities=capabilities)
        return client, reply["result"]

    def test_the_two_prompts_are_the_students_words_then_the_journey(self):
        client, result = self.serve()
        self.assertEqual(result["capabilities"]["prompts"], {"listChanged": False})
        listed = client.request("prompts/list")["result"]["prompts"]
        self.assertEqual([(p["name"], p["title"]) for p in listed],
                         [("stuck", "I'm stuck on a topic"), ("today", "What should I study today?")])
        self.assertEqual(listed[0]["arguments"], [{"name": "topic", "required": True,
                                                   "description": "What you keep getting wrong, in your own words"}])
        self.assertEqual(listed[1]["arguments"], [])
        journey = result["instructions"].split("\n\n", 1)[1]  # every paragraph after the one about the course
        self.assertTrue(journey.startswith("At the start of a chat, call progress"))
        got = client.request("prompts/get", {"name": "stuck", "arguments": {"topic": "  Dijkstra's\nrunning time "}})
        message = got["result"]["messages"]
        self.assertEqual([m["role"] for m in message], ["user"])
        self.assertEqual(message[0]["content"]["text"],
                         "I keep getting Dijkstra's running time wrong. Use StudyMapper to find the earlier idea I'm "
                         "missing: ask me its questions one at a time, then teach me what I'm missing from the book "
                         "and check I've got it.\n\n" + journey)
        got = client.request("prompts/get", {"name": "today"})
        self.assertEqual(got["result"]["messages"][0]["content"]["text"],
                         "What should I study today? Start from what StudyMapper has kept of my earlier sessions.\n\n"
                         + journey)
        for params in ({"name": "explain"}, {"name": "stuck"}, {"name": "stuck", "arguments": {"topic": "  "}},
                       {"name": "stuck", "arguments": ["heaps"]}, {}):
            with self.subTest(params=params):
                self.assertEqual(client.request("prompts/get", params)["error"]["code"], -32602)
        self.assertIn("The prompts are stuck and today.",
                      client.request("prompts/get", {"name": "explain"})["error"]["message"])

    def test_the_view_is_one_resource_read_from_its_file_when_asked(self):
        client, result = self.serve(capabilities=UI_HOST)
        self.assertEqual(result["capabilities"]["resources"], {})
        listed = client.request("resources/list")["result"]["resources"]
        self.assertEqual([(r["uri"], r["mimeType"], r["_meta"]) for r in listed],
                         [(UI_URI, "text/html;profile=mcp-app", {"ui": {"prefersBorder": True}})])
        self.assertEqual(client.request("resources/templates/list")["result"], {"resourceTemplates": []})
        read = client.request("resources/read", {"uri": UI_URI})["result"]
        self.assertEqual(read, {"contents": [{"uri": UI_URI, "mimeType": UI_MIME, "text": STAND_IN,
                                              "_meta": {"ui": {"prefersBorder": True}}}]})
        self.assertEqual(client.request("resources/read", {"uri": "ui://studymapper/other"})["error"]["code"], -32602)
        # read at request time: a changed file is served changed, and a missing one is an error that says so
        self.view.write_bytes(b"<!DOCTYPE html><p>changed</p>")
        try:
            read = client.request("resources/read", {"uri": UI_URI})["result"]
            self.assertEqual(read["contents"][0]["text"], "<!DOCTYPE html><p>changed</p>")
            self.view.unlink()
            error = client.request("resources/read", {"uri": UI_URI})["error"]
            self.assertEqual(error["code"], -32603)
            self.assertIn("The study view is missing: there is no ", error["message"])
            self.assertIn("study.html", error["message"])
            failed, text = client.call("progress", {})  # the tools go on without it
            self.assertFalse(failed, text)
        finally:
            self.view.write_bytes(STAND_IN.encode("utf-8"))

    def test_five_tools_name_the_view_and_the_other_five_do_not(self):
        client, _ = self.serve(capabilities=UI_HOST)
        tools = client.request("tools/list")["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], TOOL_NAMES)
        for tool in tools:
            with self.subTest(tool=tool["name"]):
                if tool["name"] in ("next_question", "answer", "gap", "question_on", "progress"):
                    self.assertEqual(tool["_meta"], {"ui": {"resourceUri": "ui://studymapper/study"}})
                else:
                    self.assertNotIn("_meta", tool)
        self.assertEqual(len(UI_TOOLS), 5)

    def test_a_host_that_draws_cards_is_told_so_and_one_that_does_not_sees_the_text_as_before(self):
        client, result = self.serve(capabilities=UI_HOST)
        paragraphs = result["instructions"].split("\n\n")
        self.assertEqual(len(paragraphs), 6)
        self.assertTrue(paragraphs[2].startswith("When the student is stuck on a topic"))
        self.assertEqual(paragraphs[3], "The student sees each question as a card with its options and can click "
                                        "one; do not write the question out again, ask them to choose, and wait.")
        failed, text = client.call("next_question", {"target": TARGET})
        self.assertFalse(failed, text)
        question = field(text, "Question id")
        self.assertEqual(closing(text), "The student sees each question as a card with its options and can click "
                                        "one; do not write the question out again, ask them to choose, and wait for "
                                        f"their choice. Then call answer with question \"{question}\", their letter "
                                        f"and target \"{TARGET}\".")
        failed, text = client.call("question_on", {"concept": GAP})
        self.assertTrue(closing(text).startswith("The student sees each question as a card"), text)
        self.assertTrue(closing(text).endswith("and their letter, without a target."), text)
        got = client.request("prompts/get", {"name": "today"})["result"]["messages"][0]["content"]["text"]
        self.assertIn("\n\n" + CARDS + "\n\n", got)
        # a host that declares the extension for other kinds of view only, and one that declares nothing
        for capabilities in ({"extensions": {UI_EXTENSION: {"mimeTypes": ["text/uri-list"]}}}, {},
                             {"extensions": {"io.example/other": {}}}):
            with self.subTest(capabilities=capabilities):
                client, result = self.serve(capabilities=capabilities)
                self.assertNotIn(CARDS, result["instructions"])
                tools = client.request("tools/list")["result"]["tools"]
                self.assertTrue(all("ui" not in t.get("_meta", {}) for t in tools))
                listed = client.request("resources/list")["result"]["resources"]
                contents = client.request("resources/read", {"uri": UI_URI})["result"]["contents"]
                for item in listed + contents:
                    self.assertEqual(item["uri"], UI_URI)
                    self.assertNotIn("ui", item.get("_meta", {}))
                failed, text = client.call("next_question", {"target": TARGET})
                self.assertTrue(closing(text).startswith(PLAIN), text)

    def test_no_ui_by_flag_or_by_the_environment_leaves_out_the_view_and_every_meta(self):
        for flags, env in ((["--no-ui"], None), ([], {"STUDYMAPPER_NO_UI": "1"})):
            with self.subTest(flags=flags, env=env):
                client, result = self.serve(*flags, env=env, capabilities=UI_HOST)
                self.assertEqual(result["capabilities"], {"tools": {"listChanged": False},
                                                          "prompts": {"listChanged": False}})
                self.assertNotIn(CARDS, result["instructions"])
                tools = client.request("tools/list")["result"]["tools"]
                self.assertEqual([t for t in tools if "_meta" in t], [])
                for method, params in (("resources/list", {}), ("resources/read", {"uri": UI_URI})):
                    self.assertEqual(client.request(method, params)["error"]["code"], -32601)
                offered = client.request("resources/list")["error"]["message"].split("This server offers ")[1]
                self.assertEqual(offered, "initialize, ping, tools/list, tools/call, prompts/list and prompts/get.")
                failed, text = client.call("next_question", {"target": TARGET})
                self.assertTrue(closing(text).startswith(PLAIN), text)
                self.assertEqual(len(client.request("prompts/list")["result"]["prompts"]), 2)
                self.assertEqual(client.close(), 0)
                self.assertTrue(any(line.endswith("over stdio, without the study view.") for line in client.stderr),
                                client.stderr)
        client, result = self.serve(env={"STUDYMAPPER_NO_UI": "0"})  # 0 means no switch
        self.assertIn("resources", result["capabilities"])

    def test_the_store_can_come_from_STUDYMAPPER_STORE_and_the_flag_wins(self):
        client, _ = self.serve(env={"STUDYMAPPER_STORE": str(self.store)}, store=False)
        failed, text = client.call("question_on", {"concept": "binary-heap"})
        question = field(text, "Question id")
        failed, text = client.call("answer", {"question": question, "choice": "A"})
        self.assertFalse(failed, text)
        attempt = field(text, "Attempt id")
        client.close()
        with Graph(self.store, read_only=True) as graph:  # the answer is in the store the variable named
            rows = graph.run(f"MATCH (a:Attempt {{id: '{attempt}'}}) RETURN count(a) AS n")
        self.assertEqual(rows[0]["n"], 1)
        self.assertTrue(any(f"Serving {self.store} for the student tester over stdio." in line
                            for line in client.stderr), client.stderr)
        not_a_store = self.folder / "not-a-store"
        not_a_store.mkdir(exist_ok=True)
        client, _ = self.serve(env={"STUDYMAPPER_STORE": str(not_a_store)})  # --store is given, and wins
        failed, text = client.call("progress", {})
        self.assertFalse(failed, text)


if __name__ == "__main__":
    unittest.main()

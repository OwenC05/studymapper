"""StudyMapper's own MCP server: a student's assistant studies with the graph.

    python -m studymapper mcp [--store FOLDER] [--student ID]

The student talks to their own assistant as usual. The assistant connects here over MCP (stdio, one JSON-RPC
message a line) and gets ten tools over the queries in queries/. A Cypher query in Relate chooses each question
and names the likely gap; every answer is written to the student's own copy of the store, so the next chat starts
from it. Nothing here calls a model or needs a key: the assistant is the student's own.

Standard output carries protocol messages only. Everything else, a stray print included, goes to standard error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, Callable, Dict, List, Optional, Tuple

from studymapper import __version__
from studymapper.outputs import EXAMPLE_STORE

if TYPE_CHECKING:
    from studymapper.graph import Graph, Row

REPO_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STORE = REPO_DIR / "work" / "my-store"
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "studymapper", "title": "StudyMapper", "version": __version__}
LETTERS = "ABCDEFGH"
MAX_ROWS = 50          # rows the cypher tool shows
MAX_STRING = 400       # characters of one string the cypher tool shows
MAX_TEXT = 16000       # characters of one cypher result: JSON at about 3 characters a token stays near 5,000
                       # tokens, well under the 10,000 a host warns at (the longest concept result is 9,452)
SHOWN = 0.6            # web/static/explore.js: the mastery score that reads as shown
OPEN_WAIT_S = 20.0     # how long initialize waits for the store's counts
LOCK_WAIT_S = 10.0     # how long a write waits for another process's writer to close
LOGGED = ("target", "concept", "id", "question", "choice")  # the arguments a tool call's log line may show

# The study view, for hosts with the MCP Apps extension (specification 2026-01-26): one HTML file, read when asked.
UI_EXTENSION = "io.modelcontextprotocol/ui"
UI_URI = "ui://studymapper/study"
UI_MIME = "text/html;profile=mcp-app"
UI_META = {"ui": {"prefersBorder": True}}
UI_TOOLS = ("next_question", "answer", "gap", "question_on", "progress")
STUDY_VIEW = Path(__file__).resolve().parent / "assistant_ui" / "study.html"
UI_RESOURCE = {"uri": UI_URI, "name": "study", "title": "StudyMapper study view",
               "description": "Each question as a card with its options, the chain from a topic back to the gap, "
                              "and progress, drawn from the text of the tools' results.",
               "mimeType": UI_MIME}
CARDS = ("The student sees each question as a card with its options and can click one; do not write the question out "
         "again, ask them to choose, and wait.")

PERSON = {"name": "You", "about": "A person, answering through their own assistant over MCP.", "invented": False}
SCRIPT = {"name": "A scripted student", "about": "Invented: a script gave every answer.", "invented": True}

KINDS = {"uses": "uses it", "assumes": "assumes it is known"}
CHECKED = {"reviewed": "Judged right in a check by Claude models, not by a person",
           "extracted": "A model drew this link from the book; the link check's sample did not include it"}
FOR_TOOLS = " (for tools only)"  # after an id the assistant needs for its next call, never for the student

INSTRUCTIONS = (
    "StudyMapper keeps a course as a graph in Relate: {concepts} concepts from two open textbooks (Open Data "
    "Structures by Pat Morin and Algorithms by Jeff Erickson: data structures and graph algorithms), the "
    "prerequisite links between them with the book's words for each, {questions} multiple-choice questions, and "
    "this student's own answers, kept from one chat to the next. Use these tools, before explaining anything "
    "yourself, whenever the student is stuck on or confused by one of these topics, keeps getting it wrong, is "
    "revising for an exam or a quiz, asks you to quiz them, or asks what to study next.\n\n"
    "At the start of a chat, call progress: it says what this student worked on before and what the graph says "
    "now.\n\n"
    "When the student is stuck on a topic, find the earlier idea they are missing before you explain anything. "
    "find_concept gives the topic's id; then next_question. Put each question to the student word for word, with its "
    "lettered options, and wait for their choice; if they are unsure, ask for their best guess. Record it with "
    "answer, passing the target: that gives the next question, until the search ends and names the likely gap. The "
    "graph names the gap, not you. During the search say only whether they were right.\n\n"
    "Then show why: the chain of steps from their topic back to the gap, with the book's words for each, saying when "
    "a step was not in the link check's sample. Teach the gap from the book: concept and passage give its words, so quote them and "
    "say where they come from. Ask the student to explain it back in their own words; record that with "
    "record_explanation, marking the key points they covered, and tell them which they missed. Then, before "
    "anything else, ask one question on the gap itself (question_on with the gap's id) and record it with answer. "
    "When they get it right, go up the chain: call next_question with the same target again, and the graph goes "
    "on from what they have now shown. Check each concept it names the same way until no gap is left, then give them "
    "a question on the topic they came with (question_on).\n\n"
    "Never invent a link, a quote, a question or a number. Never show the student an id or a tool's name: call "
    "questions, concepts and passages by their names. In results, an id is in parentheses after a name, or marked "
    "for tools only. If a tool says it failed, tell the student."
)

CYPHER_SCHEMA = (
    "Labels: Course, Module, Passage {id, heading, text, locator}, Concept {id, name, summary, position}, "
    "Point {position, text}, Question {id, stem, reason, quote, passageId}, Option {id, position, text, correct}, "
    "Misconception {text}, Student {id, name, invented}, Session {id, startMs}, Attempt {id, atMs, correct, target (the search it was given in)}, "
    "Explanation {id, atMs, text, markedBy}. "
    "Relationships: (Course)-[:HAS_MODULE]->(Module)-[:HAS_PASSAGE]->(Passage)-[:INTRODUCES {quote}]->(Concept); "
    "(Concept)-[:REQUIRES {kind: 'uses'|'assumes', status: 'active'|'rejected', origin: 'reviewed'|'extracted', "
    "quote, passageId}]->(Concept), where the first needs the second; (Concept)-[:HAS_POINT {quote}]->(Point); "
    "(Question)-[:TESTS]->(Concept); (Question)-[:HAS_OPTION]->(Option)-[:SHOWS]->(Misconception)-[:ABOUT]->(Concept); "
    "(Student)-[:HAD]->(Session)-[:INCLUDES]->(Attempt)-[:ANSWERS]->(Question), (Attempt)-[:CHOSE]->(Option); "
    "(Session)-[:WROTE]->(Explanation)-[:EXPLAINS]->(Concept), (Explanation)-[:COVERS]->(Point); also "
    "(Passage)-[:MENTIONS]->(Concept) and other relations between concepts such as KIND_OF and PART_OF. "
    "Examples: MATCH (c:Concept {id: 'binary-heap'})-[r:REQUIRES {status: 'active'}]->(b:Concept) "
    "RETURN b.name, r.kind, r.quote | MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)"
    "-[:ANSWERS]->(q:Question)-[:TESTS]->(c:Concept) RETURN c.name, a.correct, a.atMs ORDER BY a.atMs DESC LIMIT 10"
)


def _tool(name: str, title: str, description: str, properties: Dict[str, Any], required: List[str],
          writes: bool = False) -> Dict[str, Any]:
    return {"name": name, "title": title, "description": description,
            "inputSchema": {"type": "object", "properties": properties, "required": required,
                            "additionalProperties": False},
            "annotations": {"title": title, "readOnlyHint": not writes, "destructiveHint": False,
                            "idempotentHint": not writes, "openWorldHint": False}}


CONCEPT_ID = {"type": "string", "description": "a concept id, such as heap-property (find_concept gives ids)"}
TOOLS = [
    _tool("find_concept", "Find a concept",
          "When a student is stuck on, confused by or keeps getting wrong a topic in data structures or graph "
          "algorithms (Dijkstra, heaps, binary search trees, linked lists, BFS and DFS, topological sort, shortest "
          "paths), or is revising it for an exam or wants to be quizzed on it, call this first to find it in their "
          "StudyMapper course. Gives up to eight matching concepts, each "
          "with its id, where the book introduces it and how many concepts it needs. With no words: the concepts "
          "with the most behind them.",
          {"words": {"type": "string", "description": "words the student used for the topic"}}, []),
    _tool("next_question", "Next question",
          "When a student is stuck, confused or keeps getting a topic wrong, or asks to be quizzed before an exam: to "
          "find which earlier idea they are missing, gives the one question from their course that best narrows it "
          "down, with its lettered options. Ask it word for word and wait for their letter, then "
          "record it with answer and the same target. When the search is over it says so and names the likely gap.",
          {"target": dict(CONCEPT_ID, description="the concept the student finds hard")}, ["target"]),
    _tool("answer", "Record an answer",
          "When the student has chosen an option: records it in their store and says right or wrong, the right "
          "answer and why, in the book's words. With the search's target, it then gives the next question, or the "
          "gap.",
          {"question": {"type": "string", "description": "the question id"},
           "choice": {"type": "string", "description": "the letter the student chose, A to D, or the option's id"},
           "target": dict(CONCEPT_ID, description="the target of the search, as given to next_question")},
          ["question", "choice"], writes=True),
    _tool("gap", "Likely gap",
          "When the student asks why they keep getting a topic wrong, or a search is over: the likely gap under "
          "that target so far, the chain of prerequisite links from the target back to it with the book's words "
          "for each, and the passage to read next.",
          {"target": dict(CONCEPT_ID, description="the target of the search")}, ["target"]),
    _tool("question_on", "Question on a concept",
          "To check one concept after teaching it, or when the student wants to practise it: a question this "
          "student has not answered, else the one they answered longest ago. Record the choice with answer, "
          "without a target.",
          {"concept": CONCEPT_ID}, ["concept"]),
    _tool("concept", "Concept",
          "To teach a concept from the book, the gap above all: its summary, the passage that introduces it in the "
          "book's words, its key points, what it needs and what needs it (each link with the book's words and "
          "whether it was checked), and how many questions it has.",
          {"id": CONCEPT_ID}, ["id"]),
    _tool("passage", "Passage",
          "To quote the book while teaching: one passage of the course text, whole, with heading, book, address "
          "and licence.",
          {"id": {"type": "string", "description": "a passage id, such as ods-10.1"}}, ["id"]),
    _tool("progress", "Progress",
          "At the start of any study chat, or when the student asks what to study: what this student worked on "
          "before and what is still open. Each earlier search and what the graph says of it now, with the wrong "
          "answers behind it, answers and sessions, what was wrong and is right since, each latest explanation and "
          "the key points it missed, the concepts shown and those ready next.",
          {}, []),
    _tool("record_explanation", "Record an explanation",
          "After the student explains a concept back in their own words: records the explanation in their store "
          "with the key points it covers (by position, from concept). The result names the points covered and not "
          "covered.",
          {"concept": CONCEPT_ID,
           "text": {"type": "string", "description": "the student's own words, as they wrote them"},
           "covered": {"type": "array", "items": {"type": "integer"},
                       "description": "the positions of the key points the explanation covers"}},
          ["concept", "text", "covered"], writes=True),
    _tool("cypher", "Read with Cypher",
          "For a question about the course or the student's answers that no other tool answers: one read-only "
          "Cypher statement on this student's store, which holds every answer written so far. "
          "At most 50 rows, each a JSON object; long strings are cut. Writes are refused. $student is this "
          "student's id when not given. " + CYPHER_SCHEMA,
          {"statement": {"type": "string", "description": "one Cypher statement that only reads"},
           "parameters": {"type": "object", "description": "the statement's parameters"}},
          ["statement"]),
]
TOOL_NAMES = [tool["name"] for tool in TOOLS]
SCHEMAS = {tool["name"]: tool["inputSchema"] for tool in TOOLS}
TOOLS_UI = [dict(tool, _meta={"ui": {"resourceUri": UI_URI}}) if tool["name"] in UI_TOOLS else tool for tool in TOOLS]


EXAMPLE_COURSE = "graphs"  # store/example's course, whose two books the instructions name
BOOKS_PHRASE = ("two open textbooks (Open Data Structures by Pat Morin and Algorithms by Jeff Erickson: data "
                "structures and graph algorithms)")


def instructions(counts: Dict[str, Any], cards: bool, course: Optional[Dict[str, Any]] = None) -> List[str]:
    """The instructions' paragraphs; with cards, the sentence for a host that draws the questions follows the search.
    For a store built from another course, that course is named in place of the example's two books."""
    text = INSTRUCTIONS.format(concepts=counts.get("concepts", "its"), questions=counts.get("questions", "its"))
    if course is not None and course.get("id") != EXAMPLE_COURSE:
        text = text.replace(BOOKS_PHRASE, f"the course \"{course.get('title') or course.get('id')}\"")
    paragraphs = text.split("\n\n")
    if cards:
        paragraphs.insert(3, CARDS)
    return paragraphs


# The prompts: the student's own words, then how to run the journey, since a host may not give the model the
# instructions.
PROMPTS = [
    {"name": "stuck", "title": "I'm stuck on a topic",
     "description": "Find the earlier idea you are missing under a topic you keep getting wrong, then learn it from "
                    "the book.",
     "arguments": [{"name": "topic", "description": "What you keep getting wrong, in your own words",
                    "required": True}]},
    {"name": "today", "title": "What should I study today?",
     "description": "Start from what StudyMapper has kept of your earlier sessions.", "arguments": []},
]
PROMPT_NAMES = [prompt["name"] for prompt in PROMPTS]
PROMPT_OPENINGS = {
    "stuck": "I keep getting {topic} wrong. Use StudyMapper to find the earlier idea I'm missing: ask me its questions "
             "one at a time, then teach me what I'm missing from the book and check I've got it.",
    "today": "What should I study today? Start from what StudyMapper has kept of my earlier sessions.",
}


class ToolError(Exception):
    """What went wrong inside a tool, in one or two sentences that say what to do instead."""


def _and(items: List[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _ms(seconds: float) -> int:
    return max(1, round(seconds * 1000))


class Steps:
    """What Relate did for one tool call, in order, with the time it took: the result's first line."""

    def __init__(self) -> None:
        self.parts: List[Tuple[str, str, List[str]]] = []  # (ran | wrote, what was written, files)
        self.seconds = 0.0

    def add(self, kind: str, name: str, what: str = "") -> None:
        if self.parts and self.parts[-1][0] == kind and self.parts[-1][1] == what:
            self.parts[-1][2].append(name + ".cypher")
        else:
            self.parts.append((kind, what, [name + ".cypher"]))

    @staticmethod
    def _files(files: List[str]) -> List[str]:
        """The files in order, a file run several times in a row named once with how many times."""
        out: List[str] = []
        for i, name in enumerate(files):
            if i and name == files[i - 1]:
                continue
            times = next((n for n in range(i, len(files)) if files[n] != name), len(files)) - i
            out.append(name if times == 1 else f"{name} ({times} times)")
        return out

    def line(self, weighed: str = "") -> str:
        said = [f"ran {_and(self._files(files))}" if kind == "ran" else f"wrote {what} ({', '.join(files)})"
                for kind, what, files in self.parts]
        if len(said) > 1:
            said[-1] = "then " + said[-1]
        text = f"Relate {said[0]} in {_ms(self.seconds)} ms" if len(said) == 1 else \
            f"Relate {', '.join(said)}, in {_ms(self.seconds)} ms"
        return text + (f": {weighed}" if weighed else "") + "."


def _log(text: str) -> None:
    print(f"studymapper mcp: {text}", file=sys.stderr, flush=True)


class Store:
    """The student's store, opened on a thread of its own when the server starts, and what it says of them."""

    """One student's view of one store, shared with any number of other processes.

    No process holds the writer: reads go to a read-only handle, a snapshot opened again whenever the store's files
    change, and each student action is written through a writer opened for it, waiting for the lock if another
    process is writing, and closed straight after. So two chats on one store both record, and each sees the other's
    answers at its next call.
    """

    def __init__(self, path: Path, student: str, scripted: bool) -> None:
        self.path, self.student, self.scripted = path, student, scripted
        self.kind = SCRIPT if scripted else PERSON
        self.graph: Optional[Graph] = None      # read-only, a snapshot of the files as `seen` says they were
        self.seen: Optional[List[Tuple[str, int, int]]] = None
        self.writable = True
        self.why_not = ""                       # why answers cannot be recorded here, when they cannot
        self.student_known = False              # the Student node is in the store
        self.counts: Dict[str, Any] = {}
        self.course: Optional[Dict[str, Any]] = None
        self.names: Dict[str, str] = {}
        self.session: Optional[str] = None
        self.numbers = {"s": 0, "a": 0, "e": 0}
        self.last_ms = 0
        self.answered: Dict[str, Tuple[str, bool]] = {}  # question -> (attempt id, right) in this chat's session
        self.error: Optional[BaseException] = None
        self.ready = threading.Event()   # the counts are read: initialize can answer
        self.opened = threading.Event()  # the student is found or made: tools can run
        self._thread = threading.Thread(target=self._open, name="studymapper-open", daemon=True)
        self._thread.start()

    def _open(self) -> None:
        try:
            self._reopen()
            assert self.graph is not None
            self.counts = self.graph.run_named("counts")[0]
            courses = self.graph.run_named("mcp/course")
            self.course = courses[0] if len(courses) == 1 else None  # named in the instructions
            self.ready.set()  # all initialize needs: it answers now, while the rest opens
            self.names = {row["id"]: row["name"] for row in self.graph.run_named("mcp/concept_names")}
            found = self.graph.run_named("mcp/student", {"id": self.student})
            if found and bool(found[0]["invented"]) != self.kind["invented"]:
                self.writable = False
                self.why_not = (f"The student {self.student} in this store is "
                                + ("invented: a script gave their answers" if found[0]["invented"] else "a person")
                                + ", so this chat does not record answers under that id. Start the server "
                                "again with --student and another id.")
                _log(self.why_not)
            self.student_known = bool(found)
            if not found:  # made now, so a first search has a student to start from
                try:
                    self.write(Steps(), "the student", lambda _: [], session=False)
                except ToolError as error:  # the first search or answer makes it instead
                    _log(f"The student {self.student} is not made yet: {error}")
        except BaseException as error:  # told to every tool call, so the student hears of it
            self.error = error
            _log(f"Could not open the store at {self.path}: {error}")
        finally:
            self.ready.set()
            self.opened.set()

    def _signature(self) -> List[Tuple[str, int, int]]:
        """The store's files, their sizes and times: a write by any process changes them."""
        found = []
        for folder, _, files in os.walk(str(self.path)):
            for name in files:
                try:
                    stat = os.stat(os.path.join(folder, name))
                except OSError:  # a file a writer is replacing at this moment
                    continue
                found.append((os.path.relpath(os.path.join(folder, name), str(self.path)), stat.st_size,
                              stat.st_mtime_ns))
        return sorted(found)

    def _reopen(self) -> None:
        from studymapper.graph import Graph

        seen = self._signature()  # taken first: a write in between only makes the next call open it again
        new = Graph(self.path, read_only=True, timeout_s=10.0)
        old, self.graph, self.seen = self.graph, new, seen
        if old is not None:
            old.close()

    def _numbers(self, state: Row) -> None:
        """Number new nodes after every one the store holds, whichever process wrote it."""
        for key, ids in (("s", state["sessions"]), ("a", state["attempts"]), ("e", state["explanations"])):
            pattern = re.compile(re.escape(self.student) + "-" + key + r"(\d+)$")
            self.numbers[key] = max([self.numbers[key]] + [int(m.group(1)) for m in map(pattern.match, ids) if m])
        self.last_ms = max([self.last_ms] + [t for t in state["times"] if t is not None])

    def wait(self) -> None:
        self.opened.wait()
        if self.error is not None:
            raise ToolError(f"StudyMapper could not open the store at {self.path}: {self.error}. Tell the student; "
                            "the server's log on standard error says more.")

    def fresh(self) -> None:
        """The read-only handle is a snapshot: open it again if any process has written since."""
        if self.graph is None or self._signature() != self.seen:
            self._reopen()

    def now(self) -> int:
        """The real time in milliseconds, later than any time this student's nodes already hold."""
        self.last_ms = max(int(time.time() * 1000), self.last_ms + 1)
        return self.last_ms

    def next_id(self, key: str) -> str:
        self.numbers[key] += 1
        return f"{self.student}-{key}{self.numbers[key]:{'02d' if key == 's' else '03d'}}"

    def read(self, steps: Steps, name: str, params: Dict[str, Any]) -> List[Row]:
        graph = self.read_only_handle()
        began = time.perf_counter()
        rows = graph.run_named(name, params)
        steps.seconds += time.perf_counter() - began
        steps.add("ran", name)
        return rows

    def write(self, steps: Steps, what: str, build: Callable[[Optional[str]], List[Tuple[str, Dict[str, Any]]]],
              session: bool = True) -> Optional[str]:
        """Write one student action in one transaction: the student and this chat's session first if they are not in
        the store yet, then the queries ``build(session id)`` gives. Returns the session id.

        The writer is opened for this and closed after, waiting up to LOCK_WAIT_S for another process's writer to
        close. New ids are numbered from what the store holds once the lock is held, so two processes writing for
        the same student never give two nodes one id."""
        import relate

        from studymapper.graph import query_text

        began = time.perf_counter()
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                conn = relate.connect(str(self.path), read_only=False)
                break
            except relate.OperationalError as error:
                if "locked" not in str(error):
                    raise
                if time.monotonic() >= deadline:
                    raise ToolError(f"Another chat kept this store busy for {LOCK_WAIT_S:.0f} s, so nothing was "
                                    "recorded. Try the same call again in a moment.") from None
                time.sleep(0.1)
        opened: Optional[str] = None
        parts: List[Tuple[str, Dict[str, Any]]] = []
        try:
            conn.statement_timeout = 30.0
            state = conn.execute(query_text("mcp/student_state"),
                                 {"student": self.student, "prefix": self.student + "-"}).fetchall()[0].to_dict()
            self._numbers(state)
            if not self.student_known:
                parts.append(("mcp/write_student_once", dict(self.kind, id=self.student)))
            if session and self.session is None:
                opened = self.next_id("s")
                parts.append(("mcp/write_session", {"student": self.student, "session": opened,
                                                    "startMs": self.now()}))
            parts += build(self.session or opened)
            conn.autocommit = False
            try:
                for name, params in parts:
                    conn.execute(query_text(name), params)
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        finally:
            conn.close()
        # Recorded: only now does this chat count the student and its session as there.
        self.student_known = True
        if opened is not None:
            self.session = opened
        self.seen = None  # the next read opens the store again, and sees this
        steps.seconds += time.perf_counter() - began
        for name, _ in parts:
            steps.add("wrote", name, what)
        return self.session

    def need_writable(self) -> None:
        if not self.writable:
            raise ToolError(self.why_not or "This store cannot be written, so nothing can be recorded here.")

    def read_only_handle(self) -> Graph:
        """The read-only handle, opened again first if this chat has written since it was opened."""
        if self.graph is None or self.seen is None:
            self._reopen()
        assert self.graph is not None
        return self.graph

    def close(self) -> None:
        self._thread.join()
        if self.graph is not None:
            try:
                self.graph.close()
            except Exception as error:  # closing is the last thing done; say so and go on
                _log(f"Closing the store: {error}")
        self.graph = None


# The words of results.

def _book(book: Optional[str]) -> str:
    from studymapper.cli import BOOKS

    return BOOKS.get(book or "", book or "the book")


def _source(cite: Dict[str, Any]) -> str:
    return f"{_book(cite.get('book'))}, {cite.get('heading')}"


def _link(later: str, earlier: str, kind: Optional[str], origin: Optional[str]) -> str:
    return (f"{later} needs {earlier} ({KINDS.get(kind or '', kind or 'needs it')}). "
            f"{CHECKED.get(origin or '', CHECKED['extracted'])}.")


def _question_lines(q: Row) -> List[str]:
    lines = [f"Question id: {q['id']}{FOR_TOOLS}", f"On: {q['conceptName']} ({q['concept']})", q["stem"]]
    lines += [f"{LETTERS[i]}) {option['text']}" for i, option in enumerate(q["options"])]
    return lines


def _plural(n: int, thing: str) -> str:
    return f"{n} {thing}{'' if n == 1 else 'es' if thing.endswith(('s', 'ch')) else 's'}"


class Tools:
    """The ten tools. Each returns the text of its result, or raises ToolError."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.cards = False  # the host draws each question as a card: set at initialize, for this connection

    def _ask(self, question: str, rest: str) -> str:
        """A question result's closing line: how to put it to the student, then how to record the choice."""
        first = (CARDS[:-len("and wait.")] + "and wait for their choice." if self.cards else
                 "Put it to the student word for word, with the lettered options, and wait for their choice.")
        return f"{first} Then call answer with question \"{question}\"{rest}"

    def name(self, concept: str) -> str:
        return self.store.names.get(concept, concept)

    def known(self, concept: str) -> None:
        if concept not in self.store.names:
            raise ToolError(f"There is no concept with the id {concept!r}. Call find_concept with the student's "
                            "words to get its id.")

    def _question(self, steps: Steps, question: str) -> Row:
        rows = self.store.read(steps, "question", {"question": question})
        if not rows:
            raise ToolError(f"There is no question with the id {question!r}. Use the id next_question or "
                            "question_on gave.")
        return rows[0]

    # find_concept

    def find_concept(self, words: str = "") -> str:
        steps = Steps()
        said = [w for w in re.split(r"[\s,;:]+", words.lower()) if w]
        rows = self.store.read(steps, "mcp/find_concept", {"words": said})
        if not rows:
            return "\n".join([steps.line("no concept matches"),
                              f"No concept's name, id or summary holds {words!r}. Try fewer or other words, or call "
                              "find_concept with no words for the concepts with the most behind them."])
        weighed = (f"{_plural(len(rows), 'concept')} with the most behind them" if not said else
                   f"{_plural(len(rows), 'concept')} that match")
        lines = [steps.line(weighed)]
        for row in rows:
            lines.append(f"{row['name']} ({row['id']}): introduced in {_book(row['book'])}, {row['heading']}; "
                         f"needs {_plural(row['needs'], 'concept')} within four links.")
        lines.append("The id in parentheses after each name is for tools only: pass it as the target of "
                     "next_question, or to concept.")
        return "\n".join(lines)

    # next_question, gap and answer

    def _next(self, steps: Steps, target: str) -> Tuple[str, List[str]]:
        """(what was weighed, the lines) of next_question for this target, the first line left to the caller."""
        if not self.store.student_known and self.store.writable:
            # A student not in the store yet would have no answers to search from, and the search would read as
            # over before it began: make them first.
            self.store.write(steps, "the student", lambda _: [], session=False)
        rows = self.store.read(steps, "find_gap_next", {"student": self.store.student, "target": target})
        if not rows:
            weighed, lines = self._gap(steps, target, over=True)
            return "the search is over, and " + weighed, ["Search over."] + lines
        row = rows[0]
        q = self._question(steps, row["question"])
        weighed = (f"{_plural(row['open'], 'concept')} in reach could still hold the gap, and a right answer here "
                   f"rules out {row['below']} of them")
        lines = _question_lines(q) + [self._ask(q["id"], f", their letter and target \"{target}\".")]
        return weighed, lines

    def next_question(self, target: str) -> str:
        self.known(target)
        steps = Steps()
        weighed, lines = self._next(steps, target)
        return "\n".join([steps.line(weighed)] + lines)

    def _gap(self, steps: Steps, target: str, over: bool = False) -> Tuple[str, List[str]]:
        student = self.store.student
        rows = self.store.read(steps, "find_gap_result", {"student": student, "target": target})
        if not rows:
            reach = self.store.read(steps, "mcp/find_gap_reach", {"student": student, "target": target})[0]
            counted = f"Questions asked: {reach['asked']}. Concepts in reach: {reach['reach']}."
            if reach["wrong"]:
                return "no gap is left", [
                    "Likely gap: none left", counted,
                    f"Every concept this student got wrong within four links of {self.name(target)} has since been "
                    "answered right" + (", and the search has nothing left to ask." if over else
                                        "; next_question may still have more to ask.")]
            lines = ["Likely gap: none yet", counted]
            if over:
                lines.append("Every answer within four links of the target was right: nothing missing was found.")
            else:
                lines.append("No answer within four links of the target is wrong yet. Go on with next_question.")
            return ("nothing missing was found" if over else "no wrong answer yet"), lines
        passages = sorted({link["passageId"] for row in rows for link in row["links"] if link.get("passageId")})
        cites = {c["id"]: c for c in self.store.read(steps, "mcp/cite", {"passages": passages,
                                                                     "concepts": [row["id"] for row in rows]})}
        lines = [f"Likely gap: {row['name']} ({row['id']})" for row in rows]
        if len(rows) > 1:
            lines.append("The wrong answers do not lie on one chain, so there is more than one likely gap.")
        lines.append(f"Questions asked: {rows[0]['asked']}. Concepts in reach: {rows[0]['reach']}.")
        lines.append(self._evidence(steps, target))
        for row in rows:
            if not row["links"]:
                lines.append(f"{row['name']} is the target itself: nothing it needs was answered wrong.")
            for link in row["links"]:
                lines.append(_link(self.name(link["from"]), self.name(link["to"]), link.get("kind"),
                                   link.get("origin")))
                cite = cites.get(link.get("passageId") or "")
                lines.append(f"  \"{link['quote']}\" ({_source(cite) if cite else link.get('passageId')})")
        for row in rows:
            intro = next((c for c in cites.values() if row["id"] in c["introduces"]), None)
            if intro:
                lines.append(f"Read next: {intro['id']} ({_source(intro)})")
        if over:
            lines.append("Now teach it from the book: concept and passage give its words.")
        names = " and ".join(row["name"] for row in rows)
        return f"the likely gap is {names}", lines

    def _evidence(self, steps: Steps, target: str) -> str:
        """The wrong answers behind a likely gap: how many, on which concepts, and which are right since."""
        rows = self.store.read(steps, "mcp/search_wrong", {"student": self.store.student, "target": target})
        said = [f"{r['wrong']} on {r['name']}" + (", answered right since" if r["latest"] else "") for r in rows]
        return f"Wrong answers behind it: {sum(r['wrong'] for r in rows)}. " + "; ".join(said) + "."

    def gap(self, target: str) -> str:
        self.known(target)
        steps = Steps()
        weighed, lines = self._gap(steps, target)
        return "\n".join([steps.line(weighed)] + lines)

    def answer(self, question: str, choice: str, target: Optional[str] = None) -> str:
        store = self.store
        store.need_writable()
        if target is not None:
            self.known(target)
        if question in store.answered:
            first, right = store.answered[question]
            raise ToolError(f"This question was answered already in this chat ({first}, {'right' if right else 'wrong'})"
                            ", and an answer is recorded once. Call next_question or question_on for another.")
        steps = Steps()
        q = self._question(steps, question)
        options = q["options"]
        picked = choice.strip()
        index = next((i for i, o in enumerate(options) if o["id"] == picked), None)
        letter = picked.rstrip(").").upper()
        if index is None and len(letter) == 1 and letter in LETTERS[:len(options)]:
            index = LETTERS.index(letter)
        if index is None:
            raise ToolError(f"{choice!r} is not one of this question's options. Pass the letter the student chose, "
                            f"{LETTERS[0]} to {LETTERS[len(options) - 1]}.")
        option = options[index]
        made: Dict[str, str] = {}

        def build(session: Optional[str]) -> List[Tuple[str, Dict[str, Any]]]:
            made["attempt"] = store.next_id("a")  # numbered once the writer is held
            row = {"id": made["attempt"], "session": session, "question": question, "option": option["id"],
                   "correct": bool(option["correct"]), "atMs": store.now()}
            if target is None:
                return [("write_attempts", {"attempts": [row]})]
            # the search it was given in is kept on the answer, for progress in a later chat
            return [("mcp/write_search_answer", {"attempts": [dict(row, target=target)]})]

        store.write(steps, "your answer", build)  # with this chat's session, if it is the first, in one transaction
        attempt = made["attempt"]
        store.answered[question] = (attempt, bool(option["correct"]))
        right = next(i for i, o in enumerate(options) if o["correct"])
        lines = [f"Recorded: {'right' if option['correct'] else 'wrong'}", f"Attempt id: {attempt}{FOR_TOOLS}",
                 f"Right answer: {LETTERS[right]}) {options[right]['text']}", f"Why: {q['reason']}"]
        if q.get("quote"):
            lines.append(f"The book: \"{q['quote']}\" ({_book(q.get('book'))}, {q.get('heading')})")
        if not option["correct"] and option.get("misconception"):
            lines.append(f"Misunderstanding: {option['misconception']} (about {option.get('aboutName')})")
        if target is not None:
            nested = Steps()
            try:
                weighed, more = self._next(nested, target)
            except Exception as error:  # the answer is saved all the same: say so, and how to go on
                _log(f"answer: the next question after {attempt} could not be read: {error}")
                lines += ["", f"The answer is saved ({attempt}), but the next question could not be read: {error}. "
                              f"Call next_question with target \"{target}\" to go on."]
                return "\n".join([steps.line()] + lines)
            steps.seconds += nested.seconds
            for kind, what, files in nested.parts:
                for file in files:
                    steps.add(kind, file[:-len(".cypher")], what)
            lines += ["", nested.line(weighed)] + more
        else:
            lines.append("Check another with question_on, or go on with next_question and a target.")
        return "\n".join([steps.line()] + lines)

    # question_on, concept, passage

    def question_on(self, concept: str) -> str:
        self.known(concept)
        steps = Steps()
        rows = self.store.read(steps, "mcp/question_on", {"concept": concept, "student": self.store.student,
                                                      "skip": sorted(self.store.answered)})
        if not rows:
            return "\n".join([steps.line("no question left"),
                              f"Every question on {self.name(concept)} has been answered in this chat, or it has none. "
                              "Call concept to see its questions."])
        row = rows[0]
        q = self._question(steps, row["question"])
        weighed = "a question this student has never answered" if row["last"] < 0 else \
            "this student has answered every question on it before, and this one longest ago"
        lines = _question_lines(q) + [self._ask(q["id"], " and their letter, without a target.")]
        return "\n".join([steps.line(weighed)] + lines)

    def concept(self, id: str) -> str:  # noqa: A002 - the tool's argument is called id
        steps = Steps()
        rows = self.store.read(steps, "concept", {"concept": id})
        if not rows:
            raise ToolError(f"There is no concept with the id {id!r}. Call find_concept with the student's words to "
                            "get its id.")
        c = rows[0]
        needs = [r for r in c["requires"] if r.get("status") == "active"]
        rejected = len(c["requires"]) - len(needs)
        needed = self.store.read(steps, "mcp/needed_by", {"concept": id})
        passages = sorted({r["passageId"] for r in needs + needed if r.get("passageId")} | {c["passageId"]})
        cites = {x["id"]: x for x in self.store.read(steps, "mcp/cite", {"passages": passages, "concepts": []})}

        def source(passage: Optional[str]) -> str:
            return _source(cites[passage]) if passage in cites else str(passage)

        lines = [steps.line(), f"Concept: {c['name']} ({c['id']})", f"Summary: {c['summary']}",
                 f"Introduced in: {source(c['passageId'])} ({c['passageId']})", f"The book: \"{c['quote']}\""]
        if c["points"]:
            lines.append("Key points:")
            for point in c["points"]:
                lines.append(f"Point {point['position']}: {point['text']}")
                if point.get("quote"):
                    lines.append(f"  \"{point['quote']}\"")
        lines.append("Needs:" if needs else "Needs: nothing else in the map.")
        for r in needs:
            lines.append(_link(c["name"], f"{r['name']} ({r['id']})", r.get("kind"), r.get("origin")))
            lines.append(f"  \"{r['quote']}\" ({source(r.get('passageId'))})")
        if rejected:
            lines.append(f"{_plural(rejected, 'other link')} from it were rejected in the check and are not used.")
        lines.append("Needed by:" if needed else "Needed by: nothing in the map.")
        for r in needed:
            lines.append(_link(f"{r['name']} ({r['id']})", c["name"], r.get("kind"), r.get("origin")))
            lines.append(f"  \"{r['quote']}\" ({source(r.get('passageId'))})")
        lines.append(f"Questions on it: {len(c['questions'])}. question_on gives one this student has not answered."
                     if c["questions"] else "Questions on it: none.")
        return "\n".join(lines)

    def passage(self, id: str) -> str:  # noqa: A002 - the tool's argument is called id
        from studymapper.cli import _module

        steps = Steps()
        rows = self.store.read(steps, "passage", {"passage": id})
        if not rows:
            raise ToolError(f"There is no passage with the id {id!r}. concept and gap name the passages to read.")
        p = rows[0]
        return "\n".join([steps.line(), f"Passage id: {p['id']}{FOR_TOOLS}", f"Heading: {p['heading']}",
                          f"Book: {_module(p['module'], p['book'])}", f"Address: {p['locator']}",
                          f"Licence: {p['licence']}", "", p["text"]])

    # progress

    def progress(self) -> str:
        from studymapper.cli import _day

        store, steps = self.store, Steps()
        searches = store.read(steps, "mcp/searches", {"student": store.student})
        said_now = []
        for search in searches:  # what gap would say for each search, as of now, from the same queries
            asked = {"student": store.student, "target": search["target"]}
            found = store.read(steps, "find_gap_result", asked)
            if found:
                now = "likely gap: " + " and ".join(f"{r['name']} ({r['id']})" for r in found)
            elif store.read(steps, "mcp/find_gap_reach", asked)[0]["wrong"]:
                now = "no gap left"  # gap says "none left": everything got wrong in reach is right since
            else:
                now = "likely gap: none yet"  # gap says "none yet": no wrong answer in reach
            last_on = search["onTarget"][0] if search["onTarget"] else None
            on_it = "no answer on it yet" if last_on is None else \
                f"latest answer on it {'right' if last_on else 'wrong'}"
            said_now.append(f"Search: {search['name']} ({search['target']}), {_day(search['firstMs'])} to "
                            f"{_day(search['lastMs'])}: {now}; {on_it}.")
            if found:  # what the gap rests on, so the next chat does not have to guess
                said_now.append(self._evidence(steps, search["target"]))
        params = {"student": store.student, "asOf": max(int(time.time() * 1000), store.last_ms)}
        mastery = store.read(steps, "mastery", params)
        ready = store.read(steps, "ready_next", params)
        answers = store.read(steps, "answers", {"student": store.student})
        if not answers:
            return "\n".join([steps.line("no answers yet"),
                              f"No answers from {store.student} in this store yet. Start with find_concept and "
                              "next_question."])
        sessions = {a["session"] for a in answers}
        lines = [steps.line(f"{_plural(len(searches), 'search')} and {_plural(len(answers), 'answer')} over "
                            f"{_plural(len(sessions), 'session')}")]
        lines += said_now or ["Search: none yet (answer with a target records one)."]
        lines.append(f"Answers: {len(answers)} over {_plural(len(sessions), 'session')}, from "
                     f"{_day(answers[-1]['atMs'])} to {_day(answers[0]['atMs'])}.")
        latest: Dict[str, Row] = {}
        for a in answers:  # newest first
            latest.setdefault(a["concept"], a)
        wrong = [f"{a['conceptName']} ({a['concept']})" for a in latest.values() if not a["correct"]]
        lines.append("Latest answer wrong: " + ("; ".join(wrong) if wrong else "none"))
        missed = {a["concept"] for a in answers if not a["correct"]}
        mended = [f"{a['conceptName']} ({a['concept']})" for a in latest.values()
                  if a["correct"] and a["concept"] in missed]
        lines.append("Wrong before, right since: " + ("; ".join(mended) if mended else "none"))
        for e in store.read(steps, "mcp/explanations", {"student": store.student}):  # the latest of each concept
            missed = [f"point {pos}: {text.rstrip('.')}" for pos, text in zip(e["positions"], e["points"])
                      if pos not in e["covered"]]
            lines.append(f"Explained in their own words: {e['name']}, {_day(e['atMs'])}: {len(set(e['covered']))} of "
                         f"{_plural(len(e['points']), 'key point')} covered. "
                         + ("Missed " + "; ".join(missed) + "." if missed else "Missed none."))
        shown = [m for m in mastery if m["answered"] and m["score"] >= SHOWN]
        lines.append("Shown: " + ("; ".join(f"{self.name(m['concept'])} ({m['concept']}): score {m['score']:.2f} of 1, "
                                            f"{m['tier']}" for m in shown[:20]) if shown else
                                f"no concept yet; a concept counts as shown once your answers on it score {SHOWN} of "
                                "1 or more")
                     + (f"; and {len(shown) - 20} more" if len(shown) > 20 else ""))
        built = [r for r in ready if r["builtOn"]]
        bare = len(ready) - len(built)
        said = [f"{r['name']} ({r['concept']}), built on {_and(r['builtOn'])}" for r in built[:10]]
        if len(built) > 10:
            said.append(f"{len(built) - 10} more built on what is shown")
        if bare:
            said.append(("and " if said else "") + f"{_plural(bare, 'concept')} you could start on: none needs an "
                        f"earlier concept, and your answers have not shown {'it' if bare == 1 else 'them'} yet")
        lines.append("Ready next: " + ("; ".join(said) if said else "nothing yet") + ".")
        lines.append("Last answers:")
        for a in answers[:5]:
            lines.append(f"{_day(a['atMs'])}: {'right' if a['correct'] else 'wrong'} on a question on "
                         f"{a['conceptName']}")
        return "\n".join(lines)

    # record_explanation

    def record_explanation(self, concept: str, text: str, covered: List[int]) -> str:
        store = self.store
        store.need_writable()
        self.known(concept)
        if not text.strip():
            raise ToolError("The explanation is empty. Pass the student's own words as they wrote them.")
        steps = Steps()
        points = store.read(steps, "mcp/points", {"concept": concept})
        positions = [p["position"] for p in points]
        unknown = sorted(set(covered) - set(positions))
        if unknown:
            raise ToolError(f"{self.name(concept)} has no key point {_and([str(n) for n in unknown])}; its points are "
                            f"{_and([str(n) for n in positions]) if positions else 'none'}. Call concept to see them.")
        made: Dict[str, str] = {}

        def build(session: Optional[str]) -> List[Tuple[str, Dict[str, Any]]]:
            made["id"] = store.next_id("e")  # numbered once the writer is held
            parts = [("mcp/write_explanation", {"session": session, "concept": concept, "id": made["id"],
                                                "atMs": store.now(), "text": text})]
            if covered:  # with its links, in the same transaction
                parts.append(("mcp/write_covers", {"id": made["id"], "covered": sorted(set(covered))}))
            return parts

        store.write(steps, "the explanation", build)
        explanation = made["id"]
        lines = [steps.line(f"{len(set(covered))} of {_plural(len(points), 'key point')} covered"),
                 f"Explanation id: {explanation}{FOR_TOOLS}", f"On: {self.name(concept)} ({concept})"]
        lines += [f"Covered: Point {p['position']}: {p['text']}" for p in points if p["position"] in covered]
        lines += [f"Not covered: Point {p['position']}: {p['text']}" for p in points if p["position"] not in covered]
        lines.append(f"Tell the student which points they missed. Next, before going up the chain: one question on "
                     f"{self.name(concept)} itself, from question_on with concept \"{concept}\", recorded with answer.")
        return "\n".join(lines)

    # cypher

    def cypher(self, statement: str, parameters: Optional[Dict[str, Any]] = None) -> str:
        store = self.store
        params = dict(parameters or {})
        if "$student" in statement:
            params.setdefault("student", store.student)
        graph = store.read_only_handle()
        report: Dict[str, Any] = {}
        began = time.perf_counter()
        try:
            _, rows = graph.run_table(statement, params, report)
        except Exception as error:
            text = str(error)
            if "ReadOnly" in text or "read-only" in text:
                raise ToolError("Relate refused the statement: this tool only reads, and the store is unchanged. "
                                "Answers and explanations are recorded with answer and record_explanation.")
            raise ToolError(f"Relate could not run the statement: {text}. Check it against the schema in this "
                            "tool's description.")
        took = time.perf_counter() - began
        stats = report.get("stats") or {}
        if any(stats.get(key) for key in stats):
            raise ToolError("The statement would change the store, and this tool only reads.")
        lines = [f"Relate ran your statement on a read-only handle in {_ms(took)} ms."]
        size = len(lines[0])
        shown = 0
        for row in rows[:MAX_ROWS]:
            line = json.dumps(_cut(row), ensure_ascii=False, default=str)
            if size + len(line) > MAX_TEXT:
                if shown:
                    break  # the Rows line says how many are not shown
                line = _fit(row, MAX_TEXT - size - 100)  # a first row too long is cut to fit, never dropped
            lines.append(line)
            size += len(line) + 1
            shown += 1
        lines.append(f"Rows: {shown}" + (f" of {len(rows)}: the rest are not shown" if shown < len(rows) else ""))
        return "\n".join(lines)


def _cut(value: Any, items: Optional[int] = None, chars: int = MAX_STRING) -> Any:
    """The value with every string longer than chars cut, and every list longer than items, saying so."""
    if isinstance(value, str) and len(value) > chars:
        return value[:chars] + f"... [cut: {len(value)} characters in all]"
    if isinstance(value, dict):
        return {key: _cut(item, items, chars) for key, item in value.items()}
    if isinstance(value, list):
        kept = [_cut(item, items, chars) for item in (value if items is None else value[:items])]
        return kept + ([f"... [cut: {len(value)} items in all]"] if items is not None and len(value) > items else [])
    return value


def _fit(row: Any, room: int) -> str:
    """One row as a JSON line of at most room characters: cut harder until it fits, never left out."""
    for items, chars in ((20, MAX_STRING), (5, 100), (1, 100), (0, 40)):
        line = json.dumps(_cut(row, items, chars), ensure_ascii=False, default=str)
        if len(line) <= room:
            return line
    text = json.dumps(row, ensure_ascii=False, default=str)
    return json.dumps({"row": text[:max(0, room - 80)] + f"... [cut: {len(text)} characters in all]"},
                      ensure_ascii=False)


# Arguments, checked against each tool's schema.

TYPES: Dict[str, Callable[[Any], bool]] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


def _check_arguments(name: str, arguments: Any) -> Dict[str, Any]:
    schema = SCHEMAS[name]
    takes = ", ".join(f"{key} ({spec['type']})" for key, spec in schema["properties"].items()) or "no arguments"
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ToolError(f"{name} takes an object of arguments: {takes}.")
    extra = sorted(set(arguments) - set(schema["properties"]))
    if extra:
        raise ToolError(f"{name} has no argument {_and(extra)}. It takes {takes}.")
    missing = [key for key in schema["required"] if key not in arguments]
    if missing:
        raise ToolError(f"{name} needs {_and(missing)}. It takes {takes}.")
    for key, value in arguments.items():
        spec = schema["properties"][key]
        ok = TYPES[spec["type"]](value)
        if ok and spec["type"] == "array":
            ok = all(TYPES[spec["items"]["type"]](item) for item in value)
        if not ok:
            want = "a list of whole numbers" if spec["type"] == "array" else f"a {spec['type']}"
            raise ToolError(f"{name}'s {key} must be {want}: {spec.get('description', '')}.")
    return arguments


# The protocol.

class Server:
    """MCP over stdio: one JSON-RPC message a line, in and out."""

    def __init__(self, store: Store, out: IO[bytes], ui: bool = True) -> None:
        self.store, self.out = store, out
        self.ui = ui  # offer the study view: off with --no-ui or STUDYMAPPER_NO_UI=1
        self.tools = Tools(store)

    def send(self, message: Dict[str, Any]) -> None:
        self.out.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        self.out.flush()

    def serve(self, lines: IO[bytes]) -> int:
        for raw in iter(lines.readline, b""):
            if not raw.strip():
                continue
            reply = self.handle(raw)
            if reply is not None:
                self.send(reply)
        self.store.close()
        _log("Input closed; the store is closed.")
        return 0

    @staticmethod
    def error(id: Any, code: int, message: str) -> Dict[str, Any]:  # noqa: A002 - JSON-RPC calls it id
        return {"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": message}}

    def handle(self, raw: bytes) -> Optional[Dict[str, Any]]:
        try:
            message = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.error(None, -32700, "Parse error: the line is not JSON in UTF-8.")
        if not isinstance(message, dict):
            return self.error(None, -32600, "Invalid request: send one JSON-RPC request object a line.")
        if "method" not in message and ("result" in message or "error" in message):
            return None  # a reply to a request this server never sends
        id_ = message.get("id")
        has_id = "id" in message
        good_id = isinstance(id_, (str, int)) and not isinstance(id_, bool)
        if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str) or (has_id and not good_id):
            return self.error(id_ if good_id else None, -32600,
                              "Invalid request: a JSON-RPC 2.0 request has jsonrpc \"2.0\", a method and an id that "
                              "is a string or a number.")
        if not has_id:
            return None  # a notification, notifications/initialized among them: never answered
        method, params = message["method"], message.get("params") or {}
        if not isinstance(params, dict):
            return self.error(id_, -32602, "Invalid params: params is an object.")
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": id_, "result": self.initialize(params)}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": id_, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": id_, "result": {"tools": TOOLS_UI if self.tools.cards else TOOLS}}
        if method == "tools/call":
            name = params.get("name")
            if name not in TOOL_NAMES:
                return self.error(id_, -32602, f"Unknown tool: {name}. The tools are {_and(TOOL_NAMES)}.")
            return {"jsonrpc": "2.0", "id": id_, "result": self.call(name, params.get("arguments"))}
        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": id_, "result": {"prompts": PROMPTS}}
        if method == "prompts/get":
            reply = self.prompt(id_, params)
            _log(f"prompts/get {params.get('name')}: {'error' if 'error' in reply else 'ok'}")
            return reply
        if self.ui and method == "resources/list":
            resource = dict(UI_RESOURCE, _meta=UI_META) if self.tools.cards else UI_RESOURCE
            return {"jsonrpc": "2.0", "id": id_, "result": {"resources": [resource]}}
        if self.ui and method == "resources/templates/list":
            return {"jsonrpc": "2.0", "id": id_, "result": {"resourceTemplates": []}}
        if self.ui and method == "resources/read":
            reply = self.resource(id_, params)
            _log(f"resources/read {params.get('uri')}: {'error' if 'error' in reply else 'ok'}")
            return reply
        offered = ["initialize", "ping", "tools/list", "tools/call", "prompts/list", "prompts/get"] + \
            (["resources/list", "resources/read"] if self.ui else [])
        return self.error(id_, -32601, f"Method not found: {method}. This server offers {_and(offered)}.")

    def initialize(self, params: Dict[str, Any]) -> Dict[str, Any]:
        asked = params.get("protocolVersion")
        capabilities = params.get("capabilities")
        extensions = capabilities.get("extensions") if isinstance(capabilities, dict) else None
        declared = extensions.get(UI_EXTENSION) if isinstance(extensions, dict) else None
        mimes = declared.get("mimeTypes") if isinstance(declared, dict) else None
        # The host draws the questions only if it says it shows this server's kind of view, and the view is offered.
        self.tools.cards = self.ui and isinstance(declared, dict) and (
            not isinstance(mimes, list) or UI_MIME in mimes)
        self.store.ready.wait(OPEN_WAIT_S)
        offered: Dict[str, Any] = {"tools": {"listChanged": False}, "prompts": {"listChanged": False}}
        if self.ui:
            offered["resources"] = {}
        return {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": offered,
                "serverInfo": SERVER_INFO,
                "instructions": "\n\n".join(instructions(self.store.counts, self.tools.cards, self.store.course))}

    def prompt(self, id_: Any, params: Dict[str, Any]) -> Dict[str, Any]:  # noqa: A002 - JSON-RPC calls it id
        name, given = params.get("name"), params.get("arguments") or {}
        if name not in PROMPT_NAMES:
            return self.error(id_, -32602, f"Unknown prompt: {name}. The prompts are {_and(PROMPT_NAMES)}.")
        if not isinstance(given, dict):
            return self.error(id_, -32602, "Invalid params: a prompt's arguments are an object of strings.")
        opening = PROMPT_OPENINGS[name]
        if name == "stuck":
            topic = given.get("topic")
            if not isinstance(topic, str) or not topic.strip():
                return self.error(id_, -32602, "The prompt stuck needs its argument topic: what you keep getting "
                                               "wrong, in your own words.")
            opening = opening.format(topic=" ".join(topic.split()))
        journey = instructions(self.store.counts, self.tools.cards, self.store.course)[1:]
        prompt = PROMPTS[PROMPT_NAMES.index(name)]
        return {"jsonrpc": "2.0", "id": id_, "result": {
            "description": prompt["description"],
            "messages": [{"role": "user", "content": {"type": "text", "text": "\n\n".join([opening] + journey)}}]}}

    def resource(self, id_: Any, params: Dict[str, Any]) -> Dict[str, Any]:  # noqa: A002 - JSON-RPC calls it id
        uri = params.get("uri")
        if uri != UI_URI:
            return self.error(id_, -32602, f"Unknown resource: {uri}. The one resource is {UI_URI}.")
        try:
            html = STUDY_VIEW.read_bytes().decode("utf-8")
        except FileNotFoundError:
            return self.error(id_, -32603, f"The study view is missing: there is no {STUDY_VIEW}. The tools work "
                                           "without it, as text.")
        except (OSError, UnicodeDecodeError) as error:
            return self.error(id_, -32603, f"The study view could not be read from {STUDY_VIEW}: {error}")
        content: Dict[str, Any] = {"uri": UI_URI, "mimeType": UI_MIME, "text": html}
        if self.tools.cards:
            content["_meta"] = UI_META
        return {"jsonrpc": "2.0", "id": id_, "result": {"contents": [content]}}

    def call(self, name: str, arguments: Any) -> Dict[str, Any]:
        began = time.perf_counter()
        try:
            given = _check_arguments(name, arguments)
            self.store.wait()
            self.store.fresh()
            text, failed = getattr(self.tools, name)(**given), False
        except ToolError as error:
            text, failed = str(error), True
        except Exception as error:  # a failure never stops the server: the student hears of it instead
            _log(f"{name} failed: {type(error).__name__}: {error}")
            text, failed = f"{name} failed: {error}. Tell the student; this is StudyMapper's fault, not theirs.", True
        # One line a call, for a host's log: the tool, its id-like arguments only, the time, ok or error. Never the
        # student's words (an explanation, find_concept's words) nor a Cypher statement.
        shown = arguments if isinstance(arguments, dict) else {}
        said = " ".join(f"{key}={shown[key]}" for key in LOGGED if isinstance(shown.get(key), str))
        _log(f"{name}{' ' + said if said else ''}: {_ms(time.perf_counter() - began)} ms, "
             f"{'error' if failed else 'ok'}")
        return {"content": [{"type": "text", "text": text}], "isError": failed}


# The command.

def _resolved(path: "str | Path") -> Path:
    return Path(os.path.abspath(str(path))).resolve()


def _store_folder(given: Optional[str]) -> Optional[Path]:
    """The store to serve, made as a copy of store/example if it is not there; None, said why, to exit with 2."""
    path = _resolved(given) if given else DEFAULT_STORE
    example = _resolved(EXAMPLE_STORE)
    if path == example or example in path.parents:
        _log(f"Refusing {path}: store/example is the committed example and never changes; pass a folder of your "
             "own with --store, or none for work/my-store.")
        return None
    if path.exists():
        if not (path / "manifest.json").is_file():
            _log(f"{path} is not a Relate store (it has no manifest.json); pass a folder that does not exist yet to "
                 "make a copy of store/example there.")
            return None
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.partial-{os.getpid()}")
    shutil.copytree(str(example), str(partial))
    try:
        os.replace(str(partial), str(path))
    except OSError:
        if not (path / "manifest.json").is_file():
            raise
        shutil.rmtree(str(partial), ignore_errors=True)  # another chat made it at the same moment: use that one
        return path
    _log(f"Made {path} as a copy of store/example. It still holds Sam's scripted answers; yours are under your own id.")
    return path


def cmd_mcp(args: argparse.Namespace) -> int:
    out = sys.stdout.buffer
    sys.stdout = sys.stderr  # a stray print cannot break the protocol
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.student or ""):
        _log(f"{args.student!r} is not a student id: use letters, digits, dots, dashes and underscores.")
        return 2
    # --store wins; else STUDYMAPPER_STORE, which a host's configuration can set; else work/my-store
    given = args.store or os.environ.get("STUDYMAPPER_STORE", "").strip() or None
    folder = _store_folder(os.path.expanduser(given) if given else None)
    if folder is None:
        return 2
    ui = not (args.no_ui or os.environ.get("STUDYMAPPER_NO_UI", "").strip() not in ("", "0"))
    store = Store(folder, args.student, args.scripted)
    _log(f"Serving {folder} for the student {args.student} over stdio"
         + ("." if ui else ", without the study view."))
    return Server(store, out, ui=ui).serve(sys.stdin.buffer)


def cmd_rehearse(args: argparse.Namespace) -> int:
    from studymapper.rehearse import rehearse

    return rehearse(store=args.store, target=args.target, gap=args.gap)


def register(commands: Any) -> None:
    """Add the ``mcp`` and ``rehearse`` subcommands to the command line's parsers."""
    from studymapper.cli import _examples, _python, _wrap  # cli.py is loaded whole by the time it calls this

    run = f"{_python()} -m studymapper"

    mcp_help = "serve the graph to your own assistant over MCP: it asks, Relate remembers (no key)"
    parser = commands.add_parser(
        "mcp", help=mcp_help,
        description=_wrap(mcp_help[0].upper() + mcp_help[1:] + ". It speaks MCP over stdio, for an assistant such "
                          "as Claude Code or Claude Desktop: ten tools over the queries in studymapper/queries, two "
                          "prompts, and a study view for hosts that draw one, with your answers written to your own "
                          "copy of the store. StudyMapper calls no model; your assistant does the talking."),
        epilog=_examples(f"{run} mcp", f"{run} mcp --store work/my-store --student you"))
    parser.add_argument("--store", metavar="FOLDER", default=None,
                        help="your store (default: STUDYMAPPER_STORE if set, else work/my-store; made as a copy of "
                             "store/example if it is not there)")
    parser.add_argument("--student", metavar="ID", default="you", help="whose answers these are (default: you)")
    parser.add_argument("--no-ui", action="store_true",
                        help="offer no study view to the host, only text (also STUDYMAPPER_NO_UI=1)")
    parser.add_argument("--scripted", action="store_true", help=argparse.SUPPRESS)
    parser.set_defaults(func=cmd_mcp)

    rehearse_help = "play a scripted chat through the MCP server, to see what the tools do (no model)"
    rehearsal = commands.add_parser(
        "rehearse", help=rehearse_help,
        description=_wrap(rehearse_help[0].upper() + rehearse_help[1:] + ". It starts the MCP server on a copy of "
                          "store/example and plays a scripted chat over its pipes: a script plays the student and the "
                          "assistant, and no model is called. It prints each tool call and what came back, and exits "
                          "with 0 when the gap found is --gap."),
        epilog=_examples(f"{run} rehearse", f"{run} rehearse --target dijkstra-running-time --gap heap-property"))
    rehearsal.add_argument("--store", metavar="FOLDER", default=None,
                           help="a store to use (default: a copy of store/example in a temporary folder)")
    rehearsal.add_argument("--target", metavar="ID", default="dijkstra-running-time",
                           help="the concept the scripted student finds hard (default: dijkstra-running-time)")
    rehearsal.add_argument("--gap", metavar="ID", default="heap-property",
                           help="the one concept the scripted student lacks (default: heap-property)")
    rehearsal.set_defaults(func=cmd_rehearse)

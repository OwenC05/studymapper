"""A scripted chat through StudyMapper's MCP server, to see what the tools do. No model is called.

    python -m studymapper rehearse [--store FOLDER] [--target ID] [--gap ID]

It copies store/example to a temporary folder (unless --store is given), starts the real server as a child
process, and plays both sides of a chat over its pipes:

* a scripted student who lacks exactly one concept, the gap: wrong on it and on every concept in reach that
  needs it, right elsewhere, as findgap.simulate's ideal student answers. When wrong, it picks the option whose
  misunderstanding is about the gap, else about a concept on the chain from the target to the gap, else the first
  wrong one;
* a scripted assistant that calls the tools in the order the server's instructions give, the student's journey:
  progress, find_concept, next_question and answer with the target until the search names the gap; concept and
  passage on the gap, record_explanation, then question_on the gap (from here the student answers right); then
  next_question on the same target again, checking each concept it names, until no gap is left; then a question
  on the target itself. Then a second server on the same store, as a later chat, whose progress names the search.

It prints what the student says, each tool call with its arguments, and each result's first line and labelled
lines. The exit status is 0 when the gap the server names is --gap, else 1 (2 if the server could not start).
In a real chat the student's own assistant does the talking, with the same tools on the same graph.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from studymapper.outputs import EXAMPLE_STORE

REPO_DIR = Path(__file__).resolve().parent.parent
STUDENT = "scripted-student"
TIMEOUT_S = 60.0
FIRST = ("Scripted rehearsal: a script played the student and the assistant, and no model was called. In a real "
         "chat the student's own assistant does the talking, with the same tools on the same graph.")
LAST = "End of the scripted rehearsal: a script played both sides, and no model was called."
LABELLED = re.compile(r"^(Relate |Search over\.|[A-Z][A-Za-z ,]{1,30}: |Point \d+: )")
LINK = re.compile(r" needs .+ \((uses it|assumes it is known)\)\. ")  # a link of a chain, its quote on the next line
OPTIONS = ("MATCH (q:Question)-[:HAS_OPTION]->(o:Option) "
           "OPTIONAL MATCH (o)-[:SHOWS]->(:Misconception)-[:ABOUT]->(c:Concept) "
           "RETURN q.id AS question, o.id AS option, o.correct AS correct, c.id AS about "
           "ORDER BY q.id, o.position")
TESTS = "MATCH (q:Question)-[:TESTS]->(c:Concept) RETURN q.id AS question, c.id AS concept"


class ServerError(Exception):
    """The server did not answer, or closed its output."""


class Client:
    """An MCP host's side of one stdio server: a reader thread per pipe, a queue, a timeout."""

    def __init__(self, command: List[str], cwd: Optional[Path] = None,
                 env: Optional[Dict[str, Optional[str]]] = None) -> None:
        """env: variables to set, or with None to unset, in the server's environment."""
        merged = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        for key, value in (env or {}).items():
            if value is None:
                merged.pop(key, None)
            else:
                merged[key] = value
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, cwd=str(cwd or REPO_DIR), env=merged)
        assert self.proc.stdin and self.proc.stdout and self.proc.stderr
        self.lines: "queue.Queue[Optional[bytes]]" = queue.Queue()
        self.raw: List[bytes] = []      # every line of standard output, as sent
        self.stderr: List[str] = []
        self.last_id = 0
        self.pumps = [threading.Thread(target=self._pump_out, daemon=True),
                      threading.Thread(target=self._pump_err, daemon=True)]
        for pump in self.pumps:
            pump.start()

    def _pump_out(self) -> None:
        assert self.proc.stdout
        for raw in iter(self.proc.stdout.readline, b""):
            self.raw.append(raw)
            self.lines.put(raw)
        self.lines.put(None)

    def _pump_err(self) -> None:
        assert self.proc.stderr
        for raw in iter(self.proc.stderr.readline, b""):
            self.stderr.append(raw.decode("utf-8", "replace").rstrip())

    def send_bytes(self, data: bytes) -> None:
        assert self.proc.stdin
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def send(self, message: Any) -> None:
        self.send_bytes(json.dumps(message).encode("utf-8") + b"\n")

    def receive(self, timeout: float = TIMEOUT_S) -> Dict[str, Any]:
        """The next message the server sends."""
        try:
            raw = self.lines.get(timeout=timeout)
        except queue.Empty:
            raise ServerError(f"no message from the server in {timeout:.0f} s") from None
        if raw is None:
            raise ServerError(f"the server closed its output (exit status {self.proc.poll()}); "
                              f"standard error: {' | '.join(self.stderr[-5:])}")
        return json.loads(raw.decode("utf-8"))

    def request(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.last_id += 1
        wanted = self.last_id
        self.send({"jsonrpc": "2.0", "id": wanted, "method": method, "params": params or {}})
        while True:
            reply = self.receive()
            if reply.get("id") == wanted:
                return reply

    def notify(self, method: str) -> None:
        self.send({"jsonrpc": "2.0", "method": method})

    def initialize(self, version: str = "2025-06-18",
                   capabilities: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        reply = self.request("initialize", {"protocolVersion": version, "capabilities": capabilities or {},
                                            "clientInfo": {"name": "studymapper-rehearse", "version": "1"}})
        self.notify("notifications/initialized")
        return reply

    def call(self, tool: str, arguments: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
        """(is_error, text) of one tools/call; a JSON-RPC error raises."""
        reply = self.request("tools/call", {"name": tool, "arguments": arguments or {}})
        if "error" in reply:
            raise ServerError(f"{tool}: {reply['error']}")
        result = reply["result"]
        return bool(result.get("isError")), "".join(part.get("text", "") for part in result["content"])

    def close(self, timeout: float = 30.0) -> int:
        """Close standard input, as a host does, and wait for the server to stop."""
        try:
            assert self.proc.stdin
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            status = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            status = self.proc.wait()
        for pump in self.pumps:  # each ends at the end of its pipe, now that the server has stopped
            pump.join(timeout=10)
        for pipe in (self.proc.stdout, self.proc.stderr):
            if pipe is not None:
                pipe.close()
        return status


def server_command(store: Path, student: str = STUDENT, scripted: bool = True) -> List[str]:
    return [sys.executable, "-m", "studymapper", "mcp", "--store", str(store), "--student", student] + \
        (["--scripted"] if scripted else [])


# The scripted student: what it knows of the course, read from the store before the server starts.

class ScriptedStudent:
    """Lacks exactly ``gap``: wrong on it and on every concept in reach that needs it, right elsewhere."""

    def __init__(self, store: Path, target: str, gap: str) -> None:
        from studymapper.findgap import lacking, needs, reach_of
        from studymapper.graph import Graph

        with Graph(store, read_only=True) as graph:
            need = needs(graph)
            self.options: Dict[str, List[Dict[str, Any]]] = {}
            for row in graph.run(OPTIONS):
                self.options.setdefault(row["question"], []).append(row)
            self.tests = {row["question"]: row["concept"] for row in graph.run(TESTS)}
        reach = reach_of(need, target)
        if gap not in reach:
            raise ValueError(f"{gap} is not within four links of {target}.")
        self.wrong = lacking(need, reach, gap)
        self.gap = gap
        self.chain = _chain(need, target, gap)
        self.learned = False  # set once the gap has been taught: then every answer is right

    def letter(self, question: str, right: Optional[bool] = None) -> str:
        """The letter this student picks for a question: right unless its concept is one it lacks."""
        options = self.options[question]
        if right is None:
            right = self.learned or self.tests[question] not in self.wrong
        if right:
            pick = next(i for i, o in enumerate(options) if o["correct"])
        else:
            wrong = [i for i, o in enumerate(options) if not o["correct"]]
            pick = next((i for i in wrong if options[i]["about"] == self.gap),
                        next((i for i in wrong if options[i]["about"] in self.chain), wrong[0]))
        return "ABCDEFGH"[pick]


def _chain(need: Dict[str, List[str]], target: str, gap: str) -> List[str]:
    """One shortest chain of prerequisite links from the target to the gap, both included."""
    came = {target: ""}
    todo = deque([target])
    while todo:
        here = todo.popleft()
        for earlier in sorted(need.get(here, [])):
            if earlier not in came:
                came[earlier] = here
                todo.append(earlier)
    chain, here = [], gap
    while here:
        chain.append(here)
        here = came.get(here, "")
    return chain[::-1]


# The scripted assistant, and the printing.

def _show(text: str) -> None:
    print(text, flush=True)


def _call(client: Client, tool: str, arguments: Dict[str, Any]) -> str:
    _show(f"Assistant calls {tool} {json.dumps(arguments, ensure_ascii=False)}")
    failed, text = client.call(tool, arguments)
    after_link = False
    links = tool != "concept"  # a concept's links run long; the chain of a search is the one to show
    for line in text.split("\n"):
        is_link = links and bool(LINK.search(line))
        if failed or LABELLED.match(line) or is_link or (after_link and line.startswith("  \"")):
            _show("    " + line)
        after_link = is_link
    if failed:
        raise ServerError(f"{tool} said it failed: {text}")
    return text


def _field(text: str, label: str) -> Optional[str]:
    """A line's value, less the mark on an id that is for tools only."""
    found = re.search(r"^" + re.escape(label) + r": (.*?)(?: \(for tools only\))?$", text, re.M)
    return found.group(1) if found else None


def _asks(text: str) -> None:
    """What the assistant says to the student: the question word for word, with its lettered options."""
    lines = text.split("\n")
    at = next(i for i, line in enumerate(lines) if line.startswith("On: "))
    _show("Assistant: " + lines[at + 1])
    for line in lines[at + 2:]:
        if not re.match(r"^[A-H]\) ", line):
            break
        _show("           " + line)


def _ask_and_answer(client: Client, student: ScriptedStudent, text: str, target: Optional[str] = None) -> str:
    """Put the question in ``text`` to the student, and record their letter (with the target, in a search)."""
    question = _field(text, "Question id")
    assert question, text
    _asks(text)
    letter = student.letter(question)
    _show(f"Student: {letter}")
    given = {"question": question, "choice": letter}
    if target is not None:
        given["target"] = target
    text = _call(client, "answer", given)
    over = "Search over." in text.split("\n")
    _show("Assistant: " + ("Right." if _field(text, "Recorded") == "right" else "Not quite.")
          + (" That was the last question." if over else " Next one." if target else ""))
    return text


def _search(client: Client, student: ScriptedStudent, target: str, text: str) -> str:
    """Answer the questions the search asks until it is over; the text that says so."""
    while "Search over." not in text.split("\n"):
        text = _ask_and_answer(client, student, text, target)
    return text


def _gap_id(text: str) -> Optional[str]:
    found = re.search(r"^Likely gap: .*\(([^()]+)\)$", text, re.M)
    return found.group(1) if found else None


def play(client: Client, student: ScriptedStudent, target: str) -> Optional[str]:
    """The first chat: the search to the gap, the teaching, and back up the chain. The gap named first, or None."""
    words = target.replace("-", " ")
    _show(f"Student: I keep getting questions on {words} wrong, and I do not know why. What am I missing?")
    _call(client, "progress", {})
    found = _call(client, "find_concept", {"words": words})
    if f"({target})" not in found:
        _show(f"Assistant: (the target {target} was not in what find_concept gave; asking about it anyway)")
    text = _search(client, student, target, _call(client, "next_question", {"target": target}))
    gap_id = _gap_id(text)
    if not gap_id:
        _show("Assistant: The search found no gap.")
        return None
    if gap_id == target:  # nothing it needs was answered wrong: the gap is the topic itself
        _show(f"Assistant: Your answers point to {_field(text, 'Likely gap')} itself: everything it needs, you got "
              "right. Here it is, in the book's words.")
    else:
        _show(f"Assistant: It is not {words} itself. Your answers point to {_field(text, 'Likely gap')}, "
              "further back. Here is the chain, in the book's words.")
    about = _call(client, "concept", {"id": gap_id})
    read = re.search(r"^Read next: (\S+)", text, re.M)
    if read:
        _call(client, "passage", {"id": read.group(1)})
    _show("Assistant: (teaches it from the passage, quoting the book) Can you explain it back in your own words?")
    points = re.findall(r"^Point (\d+): (.*)$", about, re.M)
    said = points[0][1] if points else "I am not sure."
    _show(f"Student: {said}")
    _call(client, "record_explanation", {"concept": gap_id, "text": said,
                                         "covered": [int(points[0][0])] if points else []})
    student.learned = True  # from here the scripted student answers right: it has been taught the gap
    _ask_and_answer(client, student, _call(client, "question_on", {"concept": gap_id}))
    # Back up the chain: the same search again, from what the student has now shown.
    while True:
        text = _search(client, student, target, _call(client, "next_question", {"target": target}))
        named = _gap_id(text)
        if not named:
            break
        _show(f"Assistant: Now the graph points to {_field(text, 'Likely gap')}. A question on it.")
        _ask_and_answer(client, student, _call(client, "question_on", {"concept": named}))
    _show(f"Assistant: No gap is left. Now a question on {words} itself, the topic you came with.")
    _ask_and_answer(client, student, _call(client, "question_on", {"concept": target}))
    return gap_id


def play_next_chat(client: Client) -> None:
    """The second chat on the same store: progress says what came of the search."""
    _show("Student: What should I study today?")
    _call(client, "progress", {})


def rehearse(store: Optional[str] = None, target: str = "dijkstra-running-time", gap: str = "heap-property") -> int:
    folder = Path(tempfile.mkdtemp(prefix="studymapper-rehearse-")) if store is None else None
    try:
        path = folder / "store" if folder else Path(store or "")
        if folder:
            shutil.copytree(str(EXAMPLE_STORE), str(path))
        if not (path / "manifest.json").is_file() and path.exists():
            print(f"No Relate store at {path}.", file=sys.stderr)
            return 2
        student = ScriptedStudent(path if path.exists() else EXAMPLE_STORE, target, gap)
        _show(FIRST)
        _show(f"The scripted student lacks exactly one concept, {gap}: it answers wrong on it and on every concept "
              f"within four links of {target} that needs it, and right on the rest.")
        _show("")
        statuses: List[int] = []
        found: Optional[str] = None
        for chat in (1, 2):
            if chat == 2:
                _show("")
                _show("A second chat on the same store, started later (in a real week, the next day): a new server "
                      "process, and the student's answers are still there.")
                _show("")
            client = Client(server_command(path))
            try:
                client.initialize()
                if chat == 1:
                    found = play(client, student, target)
                else:
                    play_next_chat(client)
            except ServerError as error:
                print(f"The rehearsal stopped: {error}", file=sys.stderr)
                client.close()
                return 2
            statuses.append(client.close())
        _show("")
        _show(f"The server named {found} as the gap; the script planted {gap}. "
              + ("They match." if found == gap else "They differ.")
              + " Each server stopped with exit status " + " and ".join(str(s) for s in statuses)
              + " when its input closed.")
        _show(LAST)
        return 0 if found == gap and statuses == [0, 0] else 1
    finally:
        if folder:
            shutil.rmtree(str(folder), ignore_errors=True)

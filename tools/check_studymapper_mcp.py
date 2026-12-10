"""Check StudyMapper's MCP server as an ordinary stdio host, against the course snapshot.

From the clone: python -I tools/check_studymapper_mcp.py [--python EXE].
Exit 0 on success, 1 for a broken contract and 2 if the server cannot start.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "store" / "example"
TARGET = "dijkstra-running-time"
GAP = "heap-property"
STUDENT = "checker"
PROTOCOL = "2025-06-18"
TIMEOUT = 60
LETTERS = "ABCD"
WRITERS = {"answer", "record_explanation"}


class Failure(Exception):
    """A response or a stored fact disagrees with the contract."""


class CannotStart(Exception):
    """There was no server to speak to."""


def require(condition, detail):
    if not condition:
        raise Failure(detail)


def equal(actual, expected, label):
    if actual != expected:
        raise Failure(f"{label}: expected {str(expected)[:250]!r}, got {str(actual)[:250]!r}")


def fingerprint(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


def plain(text):
    table = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                           "‐": "-", "‑": "-", "–": "-", "—": "-"})
    return " ".join(text.translate(table).split())


def said_in(quote, passage):
    return bool(plain(quote)) and plain(quote) in plain(passage)


def distances(start, neighbours, *, limit=None, allowed=None):
    found = {start: 0}
    pending = deque([start])
    while pending:
        here = pending.popleft()
        if found[here] == limit:
            continue
        for earlier in neighbours.get(here, ()):
            if earlier not in found and (allowed is None or earlier in allowed):
                found[earlier] = found[here] + 1
                pending.append(earlier)
    return found


class Snapshot:
    """Join the snapshot's numeric endpoints before looking up human-readable ids."""

    def __init__(self, store):
        graph = json.loads((store / "graph.json").read_text(encoding="utf-8"))
        nodes = {n["id"]: n["properties"] for n in graph["nodes"]}
        self.labels = defaultdict(dict)
        for node in graph["nodes"]:
            props = node["properties"]
            for label in node["labels"]:
                self.labels[label][props["id"]] = props

        edges = defaultdict(list)
        for rel in graph["relationships"]:
            edges[rel["type"]].append((nodes[rel["start_node"]], nodes[rel["end_node"]], rel["properties"]))
        self.concepts = self.labels["Concept"]
        self.questions = self.labels["Question"]
        self.passages = self.labels["Passage"]
        self.module = {p["id"]: m for m, p, _ in edges["HAS_PASSAGE"]}
        self.intro = {c["id"]: (p["id"], r["quote"]) for p, c, r in edges["INTRODUCES"]}
        self.tests = {q["id"]: c["id"] for q, c, _ in edges["TESTS"]}
        self.on = defaultdict(list)
        for qid, cid in self.tests.items():
            self.on[cid].append(qid)
        self.options = defaultdict(list)
        for q, o, _ in edges["HAS_OPTION"]:
            self.options[q["id"]].append(o)
        for options in self.options.values():
            options.sort(key=lambda o: o["position"])
        about = {m["id"]: c for m, c, _ in edges["ABOUT"]}
        self.mistake = {o["id"]: (m["text"], about[m["id"]]["name"]) for o, m, _ in edges["SHOWS"]}
        self.points = defaultdict(dict)
        for c, pt, rel in edges["HAS_POINT"]:
            self.points[c["id"]][pt["position"]] = (pt, rel)
        self.links = {(a["id"], b["id"]): rel for a, b, rel in edges["REQUIRES"] if rel["status"] == "active"}
        self.needs = defaultdict(set)
        for a, b in self.links:
            self.needs[a].add(b)

    def option(self, qid, right):
        for letter, option in zip(LETTERS, self.options[qid]):
            if option["correct"] is right:
                return letter, option
        raise Failure(f"no option with correct={right} in graph.json for {qid}")

    def names_book(self, text, pid):
        # The snapshot uses short book ids; a reader may see the full textbook title.
        module = self.module[pid]
        names = (module["book"], module["attribution"].split(",")[0].split(" (")[0])
        return any(re.search(r"(?<!\w)" + re.escape(plain(name)) + r"(?!\w)", plain(text), re.I) for name in names)

    def check_quote(self, line, quote, pid, *, allow_passage_id=False):
        # Use the outer quotes: textbook extracts themselves can contain quotation marks.
        match = re.search(r'"(.+)"', plain(line))
        require(match, f"missing quoted words for {pid}: {line[:150]}")
        equal(match[1], plain(quote), f"quoted words for {pid}")
        require(said_in(match[1], self.passages[pid]["text"]), f"quote absent from passage {pid}")
        source = plain(line)[:match.start()] + plain(line)[match.end():]
        by_id = re.search(r"(?<![\w.-])" + re.escape(pid) + r"(?![\w.-])", source)
        by_title = self.names_book(source, pid) and plain(self.passages[pid]["heading"]) in source
        require(by_title or (allow_passage_id and by_id), f"quote gives the wrong source for {pid}: {source}")


class Search:
    """Find the most even split among the concepts that the answers still leave open."""

    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.reach = distances(TARGET, snapshot.needs, limit=4)
        self.below = {cid: set(distances(cid, snapshot.needs, allowed=self.reach)) for cid in self.reach}

    def next_id(self, history):
        latest = {self.snapshot.tests[qid]: option["correct"] for qid, option in history}
        shown = set().union(*(self.below[c] for c in latest if latest[c]))
        failed = {c for c in latest if not latest[c]}
        remaining = set(self.reach) - shown - failed
        if failed:
            lowest = [c for c in failed if not (self.below[c] - {c}) & failed]
            remaining.intersection_update(set().union(*(self.below[c] for c in lowest)))
        asked = {q for q, _ in history}
        candidates = []
        for c in remaining:
            available = set(self.snapshot.on[c]) - asked
            if available:
                balance = abs(2 * len(self.below[c] & remaining) - len(remaining))
                candidates.append((balance, self.reach[c], c, min(available)))
        return min(candidates)[-1] if candidates else None


def field(text, label):
    values = [line[len(label) + 2:] for line in text.splitlines() if line.startswith(label + ": ")]
    require(len(values) == 1, f"expected one {label!r} line, found {len(values)}")
    return values[0]


def question(snapshot, text):
    qid = field(text, "Question id")
    require(qid in snapshot.questions, f"unknown question {qid}")
    cid = snapshot.tests[qid]
    equal(field(text, "On"), f"{snapshot.concepts[cid]['name']} ({cid})", "question's concept")
    lines = text.splitlines()
    options = [plain(line) for line in lines if re.match(r"^[A-Z]\)", line)]
    expected = [f"{letter}) {plain(o['text'])}" for letter, o in zip(LETTERS, snapshot.options[qid])]
    equal(options, expected, f"options in store order for {qid}")
    on_line = lines.index("On: " + field(text, "On"))
    first_option = next(i for i, line in enumerate(lines) if line.startswith("A)"))
    require(said_in(snapshot.questions[qid]["stem"], "\n".join(lines[on_line + 1:first_option])), f"wrong stem for {qid}")
    require(not re.search(r"^(Right answer|Recorded|Why|Misunderstanding):", text, re.M), "the question discloses its answer")
    return qid


def continuation(text):
    matches = list(re.finditer(r"^(?:Question id: [^\n]+|Search over\.)$", text, re.M))
    require(len(matches) == 1, "expected exactly one question or 'Search over.'")
    return text[matches[0].start():]


def feedback(snapshot, text, qid, chosen, attempt_id):
    right_letter, right = snapshot.option(qid, True)
    equal(field(text, "Recorded"), "right" if chosen["correct"] else "wrong", "recorded verdict")
    equal(field(text, "Attempt id"), attempt_id, "attempt id")
    equal(plain(field(text, "Right answer")), f"{right_letter}) {plain(right['text'])}", "right option")
    q = snapshot.questions[qid]
    equal(plain(field(text, "Why")), plain(q["reason"]), "reason")
    snapshot.check_quote(field(text, "The book"), q["quote"], q["passageId"])
    mistake = snapshot.mistake.get(chosen["id"])
    if mistake:
        equal(plain(field(text, "Misunderstanding")), plain(f"{mistake[0]} (about {mistake[1]})"), "misunderstanding")
    else:
        require(not re.search(r"^Misunderstanding:", text, re.M), "invented a misunderstanding for this option")


def check_gap(snapshot, search, text, asked):
    name = snapshot.concepts[GAP]["name"]
    equal(field(text, "Likely gap"), f"{name} ({GAP})" if asked else "none yet", "diagnosis")
    equal(field(text, "Questions asked"), f"{asked}. Concepts in reach: {len(search.reach)}.", "diagnosis counts")
    if not asked:
        return
    lines = text.splitlines()
    current = TARGET
    hops = 0
    for index, line in enumerate(lines):
        match = re.fullmatch(r"(.+) needs (.+) \((uses it|assumes it is known)\)\. (.+)\.", line)
        if not match:
            continue
        def named(label, cid):
            name = snapshot.concepts[cid]["name"]
            return label in (cid, name, f"{name} ({cid})")
        require(named(match[1], current), f"chain is disconnected at {line}")
        linked = [cid for cid in snapshot.needs[current] if named(match[2], cid)]
        require(len(linked) == 1, f"no unique active prerequisite for {line}")
        earlier = linked[0]
        rel = snapshot.links[current, earlier]
        equal(match[3], {"uses": "uses it", "assumes": "assumes it is known"}[rel["kind"]], "link kind")
        status = "Judged right in a check by Claude models, not by a person" if rel["origin"] == "reviewed" else "Not yet checked"
        equal(match[4], status, "link check status")
        require(index + 1 < len(lines), "no source after the prerequisite")
        snapshot.check_quote(lines[index + 1], rel["quote"], rel["passageId"], allow_passage_id=True)
        current = earlier
        hops += 1
    equal((current, hops), (GAP, search.reach[GAP]), "chain from target to gap")
    pid, _ = snapshot.intro[GAP]
    source = field(text, "Read next")
    require(source.startswith(pid + " (") and snapshot.names_book(source, pid)
            and plain(snapshot.passages[pid]["heading"]) in plain(source), f"wrong reading for {GAP}: {source}")


SCHEMAS = {
    "find_concept": ({"words": "string"}, []),
    "next_question": ({"target": "string"}, ["target"]),
    "answer": ({"question": "string", "choice": "string", "target": "string"}, ["question", "choice"]),
    "gap": ({"target": "string"}, ["target"]),
    "question_on": ({"concept": "string"}, ["concept"]),
    "concept": ({"id": "string"}, ["id"]),
    "passage": ({"id": "string"}, ["id"]),
    "progress": ({}, []),
    "record_explanation": ({"concept": "string", "text": "string", "covered": "array"}, ["concept", "text", "covered"]),
    "cypher": ({"statement": "string", "parameters": "object"}, ["statement"]),
}


def check_tools(result):
    listed = result.get("tools")
    require(isinstance(listed, list), "tools/list has no tools array")
    equal(sorted(t['name'] for t in listed), sorted(SCHEMAS), "tool names")
    for tool in listed:
        name = tool['name']
        types, needed = SCHEMAS[name]
        schema = tool.get('inputSchema', {})
        equal(schema.get('type'), 'object', name + ' input schema')
        require(schema.get('additionalProperties') is False, name + ' admits extra arguments')
        equal(sorted(schema.get('required', [None])), sorted(needed), name + ' required arguments')
        props = schema.get('properties', {})
        equal({k: v.get('type') for k, v in props.items()}, types, name + ' argument types')
        if name == 'record_explanation':
            equal(props['covered'].get('items', {}).get('type'), 'integer', 'covered positions')
        hints = tool.get('annotations', {})
        require(isinstance(hints.get('title'), str) and hints['title'].strip(), name + ' needs a title')
        for key, value in [('readOnlyHint', name not in WRITERS), ('destructiveHint', False), ('openWorldHint', False)]:
            require(hints.get(key) is value, f'{name} needs {key}={value}')
        require(type(hints.get('idempotentHint')) is bool, name + ' needs idempotentHint')
        if name not in WRITERS:
            require(hints['idempotentHint'], name + ' should say its reads are idempotent')
        if name == 'cypher':
            description = tool.get('description', '')
            require(all(word in description for word in ('Concept', 'Question', 'REQUIRES', 'id')),
                    'cypher description omits the graph schema')
            require(len(re.findall(r'\bRETURN\b', description, re.I)) >= 2, 'cypher description needs two example queries')


def check_receipt(tool, text, query_dir):
    first = text.splitlines()[0]
    # The shared contract illustrates a write with the more specific opening "Relate wrote".
    require(first.startswith('Relate ran ') or (tool in WRITERS and first.startswith('Relate wrote ')),
            f'{tool} has no Relate receipt: {first[:160]}')
    files = re.findall(r'(?<![\w.-])([\w-]+\.cypher)\b', first)
    require(files and re.search(r'\b\d+(?:\.\d+)?\s+ms\b', first), f'{tool} omits its files or time: {first}')
    for filename in files:
        require((query_dir / filename).is_file(), f'{tool} names a missing query file: {filename}')
    expected = {'gap': ['find_gap_result'], 'concept': ['concept'], 'passage': ['passage'],
                'progress': ['mastery', 'ready_next', 'answers']}.get(tool, [])
    if tool == 'next_question':
        expected = ['find_gap_next', 'find_gap_result' if 'Search over.' in text.splitlines() else 'question']
    for query in expected:
        require(query + '.cypher' in files, f'{tool} omits {query}.cypher from its receipt')
    if tool in WRITERS:
        require(re.search(r'writ|wrot|recorded|saved|created', first, re.I), f'{tool} does not say it wrote anything')


def invalid_constant(value):
    raise ValueError(f'{value} is not JSON')


def decode_reply(raw):
    require(raw.endswith(b'\n') and not raw.endswith(b'\r\n'), 'a stdout line does not end in LF alone')
    try:
        message = json.loads(raw.decode('utf-8'), parse_constant=invalid_constant)
    except ValueError as error:
        raise Failure(f'invalid UTF-8 or JSON on stdout: {error}') from error
    require(isinstance(message, dict) and message.get('jsonrpc') == '2.0', 'stdout contains a non-JSON-RPC message')
    require('id' in message and ('result' in message) != ('error' in message), 'expected a JSON-RPC response')
    return message


def rpc_result(reply):
    require(isinstance(reply.get('result'), dict), f'expected a result object, got {str(reply)[:180]}')
    return reply['result']


def rpc_error(reply, code):
    error = reply.get('error')
    require(isinstance(error, dict), f'expected JSON-RPC error {code}, got {str(reply)[:180]}')
    equal(error.get('code'), code, 'JSON-RPC error code')
    require(isinstance(error.get('message'), str) and error['message'].strip(), 'no JSON-RPC error message')


def tool_text(reply, expect_error):
    result = rpc_result(reply)
    require('structuredContent' not in result, 'tool returned structuredContent')
    require(result.get('isError', False) is expect_error, f"expected isError={expect_error}, got {str(result)[:220]}")
    blocks = result.get('content')
    require(isinstance(blocks, list) and len(blocks) == 1, 'expected one content block')
    block = blocks[0]
    require(isinstance(block, dict) and block.get('type') == 'text' and isinstance(block.get('text'), str)
            and block['text'].strip(), 'expected a nonempty text block')
    return block['text']


def parse_rows(text):
    lines = [line for line in text.splitlines()[1:] if line.strip()]
    require(lines and re.fullmatch(r'Rows: \d+', lines[-1]), 'cypher has no final Rows count')
    try:
        rows = [json.loads(line, parse_constant=invalid_constant) for line in lines[:-1]]
    except ValueError as error:
        raise Failure(f'cypher returned an invalid JSON row: {error}') from error
    require(all(isinstance(row, dict) for row in rows), 'a cypher row is not an object')
    equal(len(rows), int(lines[-1][6:]), 'number of cypher rows')
    require(len(rows) <= 50, f'cypher exposed {len(rows)} rows')
    return rows


def command(python, *args):
    return [python, '-m', 'studymapper', 'mcp', *map(str, args)]


def child_options(cwd):
    return dict(cwd=cwd, env=dict(os.environ, DO_NOT_TRACK='1', RELATE_TELEMETRY='0'),
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


class Host:
    """Speak JSON-RPC over binary pipes. Keep unexpected replies as failures, even after EOF."""

    def __init__(self, args, cwd):
        self.stderr = tempfile.TemporaryFile()
        try:
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.stderr,
                                         **child_options(cwd))
        except OSError as error:
            self.stderr.close()
            raise CannotStart(str(error)) from error
        self.query_dir = cwd / 'studymapper' / 'queries'
        self.sequence = 0
        self.seen_output = False
        self.wire_errors = []
        self.receipt_errors = []
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self._read_stdout, daemon=True)
        self.reader.start()

    def _read_stdout(self):
        try:
            for raw in self.proc.stdout:
                self.lines.put(raw)
        finally:
            self.lines.put(None)

    def closed(self):
        self.stderr.seek(0)
        lines = self.stderr.read().decode('utf-8', 'replace').splitlines()
        detail = lines[-1][:240] if lines else f'exit status {self.proc.poll()}'
        if not self.seen_output:
            raise CannotStart(detail)
        raise Failure(f'server stopped replying ({detail})')

    def write(self, raw):
        try:
            self.proc.stdin.write(raw + b'\n')
            self.proc.stdin.flush()
        except OSError:
            self.closed()

    def reply_to(self, request_id):
        deadline = time.monotonic() + TIMEOUT
        while True:
            try:
                raw = self.lines.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty:
                raise Failure(f'no reply to request {request_id} within {TIMEOUT} s') from None
            if raw is None:
                self.closed()
            self.seen_output = True
            try:
                reply = decode_reply(raw)
                require(type(reply['id']) is type(request_id) and reply['id'] == request_id,
                        f"unexpected reply id {reply['id']!r} while waiting for {request_id!r}")
                return reply
            except Failure as error:
                self.wire_errors.append(str(error))
                # Read the real reply as well to keep the following checks in sync.
                # A bad line ending is already a failure, but the payload can still be used.
                if raw.endswith(b'\r\n') or not raw.endswith(b'\n'):
                    try:
                        reply = decode_reply(raw.rstrip(b'\r\n') + b'\n')
                    except Failure:
                        continue
                    if type(reply['id']) is type(request_id) and reply['id'] == request_id:
                        return reply

    def request(self, method, params=None):
        self.sequence += 1
        message = {'jsonrpc': '2.0', 'id': self.sequence, 'method': method}
        if params is not None:
            message['params'] = params
        self.write(json.dumps(message).encode('utf-8'))
        return self.reply_to(self.sequence)

    def notify_then_ping(self):
        before = len(self.wire_errors)
        self.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}')
        equal(rpc_result(self.request('ping')), {}, 'ping result')
        equal(self.wire_errors[before:], [], 'messages before the ping reply')

    def tool(self, name, args=None, *, error=False):
        reply = self.request('tools/call', {'name': name, 'arguments': args if args is not None else {}})
        text = tool_text(reply, error)
        if not error:
            try:
                check_receipt(name, text, self.query_dir)
            except Failure as problem:
                self.receipt_errors.append(str(problem))
        return text

    def rows(self, statement, **parameters):
        args = {'statement': statement}
        if parameters:
            args['parameters'] = parameters
        return parse_rows(self.tool('cypher', args))

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            code = self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            code = self.proc.wait()
            self.wire_errors.append('did not stop when stdin closed')
        self.reader.join(timeout=5)
        self.proc.stdout.close()
        while not self.lines.empty():
            extra = self.lines.get_nowait()
            if extra is not None:
                self.wire_errors.append(f'unexpected stdout at shutdown: {extra[:120]!r}')
        self.stderr.seek(0)
        stderr = self.stderr.read().decode('utf-8', 'replace')
        self.stderr.close()
        return code, stderr


class Report:
    def __init__(self):
        self.failures = 0

    def check(self, label, fn, *args):
        try:
            fn(*args)
        except (Failure, CannotStart, KeyError, ValueError, TypeError, IndexError, OSError) as problem:
            print(f'FAIL  {label}: ' + ' '.join(str(problem).splitlines()), flush=True)
            self.failures += 1
            return False
        print(f'ok    {label}', flush=True)
        return True


def handshake(info, requested, snapshot):
    equal(info.get('protocolVersion'), requested if requested in (PROTOCOL, '2025-03-26', '2024-11-05') else PROTOCOL,
          'negotiated protocol')
    equal(info.get('serverInfo'), {'name': 'studymapper', 'title': 'StudyMapper', 'version': '0.1.0'}, 'serverInfo')
    equal(info.get('capabilities'), {'tools': {'listChanged': False}}, 'capabilities')
    instructions = info.get('instructions')
    require(isinstance(instructions, str), 'initialize has no instructions')
    for count, noun in [(len(snapshot.concepts), 'concepts'), (len(snapshot.questions), 'questions')]:
        require(re.search(rf'\b{count}\s+(?:multiple[- ]choice\s+)?{noun}\b', instructions, re.I),
                f'instructions omit the snapshot count of {count} {noun}')
    for name in SCHEMAS:
        require(name in instructions, f'instructions omit {name}')


@contextmanager
def session(report, title, python, args, version, snapshot, cwd=ROOT):
    host = Host(command(python, *args), cwd)
    try:
        reply = host.request('initialize', {'protocolVersion': version, 'capabilities': {},
                                            'clientInfo': {'name': 'check_studymapper_mcp', 'version': '1'}})
        report.check(f'{title} negotiates {version} and describes the store', lambda: handshake(rpc_result(reply), version, snapshot))
        report.check(f'{title} leaves notifications unanswered and answers ping', host.notify_then_ping)
        yield host
    finally:
        code, host.diagnostics = host.close()
        if host.seen_output:
            report.check(f'{title} exits cleanly at EOF', equal, code, 0, 'exit status')
            report.check(f'{title} emits only expected UTF-8 JSON-RPC lines ending in LF', equal, host.wire_errors, [], 'stdout')
            report.check(f'{title} names the Relate queries and time on each successful tool call',
                         equal, host.receipt_errors, [], 'receipts')

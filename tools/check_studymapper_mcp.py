"""Check StudyMapper's MCP server as an ordinary stdio host, against the course snapshot.

From the clone: python -I tools/check_studymapper_mcp.py [--python EXE].
Exit 0 on success, 1 for a broken contract and 2 if the server cannot start.
"""

from __future__ import annotations

import argparse
import datetime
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
from concurrent.futures import ThreadPoolExecutor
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
UI_URI = 'ui://studymapper/study'
UI_MIME = 'text/html;profile=mcp-app'
UI_TOOLS = {'next_question', 'answer', 'gap', 'question_on', 'progress'}
UNCHECKED_LINK = "A model drew this link from the book; the link check's sample did not include it"


class Failure(Exception):
    """A response or a stored fact disagrees with the contract."""


class CannotStart(Exception):
    """There was no server to speak to."""


class Disconnected(Exception):
    """Stop sending requests when the pipe no longer carries replies."""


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
        for other in self.passages:
            if other != pid and re.search(r'(?<![\w.-])' + re.escape(other) + r'(?![\w.-])', source):
                raise Failure(f'quote also names a different passage, {other}')


class Search:
    """Find the most even split among the concepts that the answers still leave open."""

    def __init__(self, snapshot, target=TARGET):
        self.snapshot = snapshot
        self.reach = distances(target, snapshot.needs, limit=4)
        self.below = {cid: set(distances(cid, snapshot.needs, allowed=self.reach)) for cid in self.reach}

    def lowest(self, failed):
        lowest = [c for c in failed if not (self.below[c] - {c}) & failed]
        return sorted(lowest, key=lambda c: (-self.reach[c], c))

    def next_id(self, history):
        latest = {self.snapshot.tests[qid]: option["correct"] for qid, option in history if self.snapshot.tests[qid] in self.reach}
        shown = set().union(*(self.below[c] for c in latest if latest[c]))
        failed = {c for c in latest if not latest[c]}
        remaining = set(self.reach) - shown - failed
        if failed:
            remaining.intersection_update(set().union(*(self.below[c] for c in self.lowest(failed))))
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


def tool_id(text, label):
    value = field(text, label)
    require(value.endswith(' (for tools only)'), f'{label} does not identify the id as being for tools')
    return value.removesuffix(' (for tools only)')


def question(snapshot, text):
    qid = tool_id(text, "Question id")
    require(qid in snapshot.questions, f"unknown question {qid}")
    cid = snapshot.tests[qid]
    equal(field(text, "On"), f"{snapshot.concepts[cid]['name']} ({cid})", "question's concept")
    lines = text.splitlines()
    options = [plain(line) for line in lines if re.match(r"^[A-Z]\)", line)]
    expected = [f"{letter}) {plain(o['text'])}" for letter, o in zip(LETTERS, snapshot.options[qid])]
    equal(options, expected, f"options in store order for {qid}")
    on_line = lines.index("On: " + field(text, "On"))
    first_option = next(i for i, line in enumerate(lines) if line.startswith("A)"))
    require(lines.index('Question id: ' + field(text, 'Question id')) < on_line < first_option, 'question labels are out of order')
    stem = plain('\n'.join(lines[on_line + 1:first_option]))
    equal(stem.removeprefix('Question: '), plain(snapshot.questions[qid]['stem']), f'stem of {qid}')
    require(not re.search(r"^(Right answer|Recorded|Why|Misunderstanding):", text, re.M), "the question discloses its answer")
    return qid


def continuation(text):
    matches = list(re.finditer(r"^(?:Question id: [^\n]+|Search over\.)$", text, re.M))
    require(len(matches) == 1, "expected exactly one question or 'Search over.'")
    return text[matches[0].start():]


def untimed(text):
    return '\n'.join(re.sub(r'\b\d+(?:\.\d+)?(?=\s+ms\b)', '<time>', line) if line.startswith('Relate ran ') else line
                     for line in text.splitlines()).strip()


def feedback(snapshot, text, qid, chosen, attempt_id):
    right_letter, right = snapshot.option(qid, True)
    equal(field(text, "Recorded"), "right" if chosen["correct"] else "wrong", "recorded verdict")
    equal(tool_id(text, "Attempt id"), attempt_id, "attempt id")
    equal(plain(field(text, "Right answer")), f"{right_letter}) {plain(right['text'])}", "right option")
    q = snapshot.questions[qid]
    equal(plain(field(text, "Why")), plain(q["reason"]), "reason")
    snapshot.check_quote(field(text, "The book"), q["quote"], q["passageId"])
    mistake = snapshot.mistake.get(chosen["id"])
    if mistake:
        equal(plain(field(text, "Misunderstanding")), plain(f"{mistake[0]} (about {mistake[1]})"), "misunderstanding")
    else:
        require(not re.search(r"^Misunderstanding:", text, re.M), "invented a misunderstanding for this option")


def check_gap(snapshot, search, text, asked, gap=GAP):
    if not asked:
        expected = 'none yet'
    elif gap is None:
        expected = 'none left'
    else:
        expected = f"{snapshot.concepts[gap]['name']} ({gap})"
    equal(field(text, "Likely gap"), expected, "diagnosis")
    equal(field(text, "Questions asked"), f"{asked}. Concepts in reach: {len(search.reach)}.", "diagnosis counts")
    if not asked:
        return
    if gap is None:
        explanation = ' '.join(line for line in text.splitlines() if not line.startswith(('Relate ', 'Likely gap:', 'Questions asked:')))
        require(re.search(r'\b(?:wrong|incorrect(?:ly)?|miss(?:ed|es)?)\b', explanation, re.I)
                and re.search(r'\b(?:right|correct(?:ly)?)\b', explanation, re.I),
                'the cleared diagnosis does not explain that the earlier misses were answered right')
        return
    lines = text.splitlines()
    current = TARGET
    hops = 0
    for index, line in enumerate(lines):
        match = re.fullmatch(r"(.+) needs (.+) \((uses it|assumes it is known)\)\. (.+)\.", line)
        if not match:
            if any(line.startswith(c['name'] + ' needs ') or line.startswith(c['id'] + ' needs ')
                   for c in snapshot.concepts.values()):
                raise Failure('malformed prerequisite line: ' + line)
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
        status = "Judged right in a check by Claude models, not by a person" if rel["origin"] == "reviewed" else UNCHECKED_LINK
        equal(match[4], status, "link check status")
        require(index + 1 < len(lines), "no source after the prerequisite")
        snapshot.check_quote(lines[index + 1], rel["quote"], rel["passageId"], allow_passage_id=True)
        current = earlier
        hops += 1
    equal((current, hops), (gap, search.reach[gap]), "chain from target to gap")
    pid, _ = snapshot.intro[gap]
    source = field(text, "Read next")
    require(source.startswith(pid + " (") and snapshot.names_book(source, pid)
            and plain(snapshot.passages[pid]["heading"]) in plain(source), f"wrong reading for {gap}: {source}")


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


def check_description(tool):
    name = tool['name']
    description = tool.get('description')
    require(isinstance(description, str) and description.strip(), name + ' has no description')
    opening = re.split(r'[.!?](?:\s|$)|\n', description.strip(), maxsplit=1)[0]
    words = re.findall(r"[\w]+", opening.casefold().replace('_', ' '))
    # Reject obvious noun labels without imposing a stock opening on English prose.
    nouns = set('a an the of for by in on and with its their s student students current course study graph '
                'concept concepts topic topics question questions answer answers progress history gap gaps '
                'lookup search result results list overview catalogue collection summary report details information explanation feedback '
                'passage text source book prerequisite prerequisites chain chains multiple choice read only cypher query tool'.split())
    imperative = re.match(r'(?:list|search|query|answer|study|report|record)\s+(?:for|the|your|a|an)\b', opening, re.I)
    require(len(words) > 1 and (imperative or not all(word in nouns for word in words)),
            name + ' opens with only a label: ' + opening)
    if name == 'find_concept':
        require('studymapper' in description.casefold(), 'find_concept does not name StudyMapper')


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
    files = re.findall(r'(?<![\w./-])((?:[\w-]+/)*[\w-]+\.cypher)\b', first)
    require(re.search(r'\b\d+(?:\.\d+)?\s+ms\b', first), f'{tool} omits its elapsed time: {first}')
    if tool == 'cypher':
        require(not files and re.search(r'\bread[ -]only\b', first, re.I)
                and re.search(r'\b(?:statement|query|cypher)\b', first, re.I)
                and re.search(r'\b(?:your|this|given|provided|supplied|requested|submitted|input|the (?:statement|query))\b', first, re.I),
                'cypher must describe running the supplied statement read-only without a query filename: ' + first)
        return
    require(files, f'{tool} names no .cypher file: {first}')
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
    return block['text'].replace('\r\n', '\n')


def parse_rows(text):
    lines = [line for line in text.splitlines()[1:] if line.strip()]
    count = re.fullmatch(r'Rows: (\d+)(?: of (\d+)(?:: [^\n]+)?)?', lines[-1]) if lines else None
    require(count, 'cypher has no final Rows count')
    try:
        rows = [json.loads(line, parse_constant=invalid_constant) for line in lines[:-1]]
    except ValueError as error:
        raise Failure(f'cypher returned an invalid JSON row: {error}') from error
    require(all(isinstance(row, dict) for row in rows), 'a cypher row is not an object')
    equal(len(rows), int(count[1]), 'number of cypher rows')
    if count[2] is not None:
        require(int(count[2]) >= len(rows), 'cypher reports fewer total rows than it shows')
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
            self.started_at = time.monotonic()
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.stderr,
                                         **child_options(cwd))
        except OSError as error:
            self.stderr.close()
            raise CannotStart(str(error)) from error
        self.query_dir = cwd / 'studymapper' / 'queries'
        self.sequence = 0
        self.seen_output = False
        self.wire_errors = []
        self.receipt_errors = {}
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
        detail = next((line.strip() for line in reversed(lines) if 'error:' in line.lower() or 'no module named' in line.lower()),
                      lines[-1].strip() if lines else f'exit status {self.proc.poll()}')
        detail = detail.split('. ', 1)[0][:240].rstrip('.')
        if not self.seen_output:
            raise CannotStart(detail)
        raise Disconnected(f'server stopped replying ({detail})')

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
                raise Disconnected(f'no reply to request {request_id} within {TIMEOUT} s') from None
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

    def send_request(self, method, params=None):
        self.sequence += 1
        message = {'jsonrpc': '2.0', 'id': self.sequence, 'method': method}
        if params is not None:
            message['params'] = params
        self.write(json.dumps(message, ensure_ascii=False).encode('utf-8'))
        return self.sequence

    def request(self, method, params=None):
        return self.reply_to(self.send_request(method, params))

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
                detail = str(problem)
                key = re.sub(r'\b\d+(?:\.\d+)?\s+ms\b', '<time> ms', detail)
                self.receipt_errors.setdefault(key, detail)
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
        self.contacted = False

    def check(self, label, fn, *args):
        previous_failures = self.failures
        try:
            fn(*args)
        except (Failure, CannotStart, KeyError, ValueError, TypeError, IndexError, OSError, subprocess.SubprocessError) as problem:
            print(f'FAIL  {label}: ' + ' '.join(str(problem).splitlines()), flush=True)
            self.failures += 1
            return False
        if self.failures != previous_failures:
            return False
        print(f'ok    {label}', flush=True)
        return True


def handshake(info, requested, snapshot):
    equal(info.get('protocolVersion'), requested if requested in (PROTOCOL, '2025-03-26', '2024-11-05') else PROTOCOL,
          'negotiated protocol')
    equal(info.get('serverInfo'), {'name': 'studymapper', 'title': 'StudyMapper', 'version': '0.1.0'}, 'serverInfo')
    equal(info.get('capabilities'), {'tools': {'listChanged': False}, 'prompts': {'listChanged': False}, 'resources': {}},
          'capabilities')
    instructions = info.get('instructions')
    require(isinstance(instructions, str), 'initialize has no instructions')
    for count, noun in [(len(snapshot.concepts), 'concepts'), (len(snapshot.questions), 'questions')]:
        require(re.search(rf'\b{count}\s+(?:multiple[- ]choice\s+)?{noun}\b', instructions, re.I),
                f'instructions omit the snapshot count of {count} {noun}')
    for name in SCHEMAS.keys() - {'cypher', 'gap'}:
        require(name in instructions, f'instructions omit {name}')
    require(re.search(r'start of (?:a|the|each) chat.{0,40}\bprogress\b', plain(instructions), re.I),
            'instructions do not say to call progress at the start of a chat')
    require(re.search(r'next_question.{0,64}same target', plain(instructions), re.I),
            'instructions do not resume the same search after the student learns the gap')


@contextmanager
def start_session(report, title, python, args, version, cwd=ROOT, capabilities=None):
    host = Host(command(python, *args), cwd)
    try:
        request_id = host.send_request('initialize', {'protocolVersion': version, 'capabilities': capabilities or {},
                                                     'clientInfo': {'name': 'check_studymapper_mcp', 'version': '1'}})
        yield host, request_id
    finally:
        code, host.diagnostics = host.close()
        if host.seen_output:
            report.check(f'{title} exits cleanly at EOF', equal, code, 0, 'exit status')
            report.check(f'{title} emits only expected UTF-8 JSON-RPC lines ending in LF', equal, host.wire_errors, [], 'stdout')
            report.check(f'{title} names the Relate queries and time on each successful tool call',
                         require, not host.receipt_errors, ' | '.join(host.receipt_errors.values()))


def finish_handshake(report, title, host, request_id, version, snapshot):
    reply = host.reply_to(request_id)
    report.contacted = True
    report.check(f'{title} negotiates {version} and describes the store', lambda: handshake(rpc_result(reply), version, snapshot))
    report.check(f'{title} leaves notifications unanswered and answers ping', host.notify_then_ping)


@contextmanager
def session(report, title, python, args, version, snapshot, cwd=ROOT, capabilities=None):
    with start_session(report, title, python, args, version, cwd, capabilities) as (host, request_id):
        finish_handshake(report, title, host, request_id, version, snapshot)
        yield host


STUDY = '(:Student {id: $student})-[:HAD]->(s:Session)'
ATTEMPTS = STUDY + '-[:INCLUDES]->(a:Attempt)'
COUNTS = ('RETURN COUNT { MATCH (:Concept) } AS concepts, COUNT { MATCH (:Attempt) } AS total, '
          'COUNT { MATCH (:Explanation) } AS explanations, COUNT { MATCH ' + STUDY + ' } AS sessions, '
          'COUNT { MATCH ' + ATTEMPTS + ' } AS attempts')
HISTORY = ('MATCH ' + ATTEMPTS + '-[:ANSWERS]->(q:Question) MATCH (a)-[:CHOSE]->(o:Option) '
           'RETURN a.id AS id, s.id AS session, a.atMs AS atMs, a.correct AS correct, a.target AS target, '
           'q.id AS question, o.id AS option ORDER BY atMs, id')
ATTEMPT_TARGET = 'MATCH ' + ATTEMPTS + ' WHERE a.id = $id RETURN a.target AS target'
SESSIONS = 'MATCH ' + STUDY + ' RETURN s.id AS id, s.startMs AS startMs ORDER BY id'
EXPLANATIONS = ('MATCH ' + STUDY + '-[:WROTE]->(e:Explanation)-[:EXPLAINS]->(c) '
                'RETURN e.id AS id, s.id AS session, e.atMs AS atMs, e.text AS text, '
                'e.markedBy AS markedBy, c.id AS concept, labels(c) AS labels ORDER BY id')
COVERED = ('MATCH (:Explanation {id: $id})-[:COVERS]->(p) '
           'RETURN p.id AS id, p.position AS position, labels(p) AS labels ORDER BY position')
PROFILE = ('MATCH (s:Student {id: $student}) RETURN s.name AS name, s.about AS about, s.invented AS invented')


def counts(host):
    rows = host.rows(COUNTS, student=STUDENT)
    equal(len(rows), 1, 'store count rows')
    require(all(type(rows[0].get(k)) is int for k in ('concepts', 'total', 'explanations', 'sessions', 'attempts')),
            f'invalid store counts: {rows[0]}')
    return rows[0]


def check_profile(host, student, scripted):
    rows = host.rows(PROFILE, student=student)
    expected = {'name': 'A scripted student' if scripted else 'You', 'invented': scripted,
                'about': 'Invented: a script gave every answer.' if scripted else 'A person, answering through their own assistant over MCP.'}
    equal(rows, [expected], 'student profile')
    require(rows[0]['invented'] is scripted, 'invented is not a boolean')


def raw_error(host, raw, code):
    host.write(raw)
    rpc_error(host.reply_to(None), code)


def check_prompts(host):
    prompts = rpc_result(host.request('prompts/list'))['prompts']
    equal(sorted(p['name'] for p in prompts), ['stuck', 'today'], 'prompt names')
    for prompt in prompts:
        name = prompt['name']
        arguments = [(a['name'], a.get('required')) for a in prompt.get('arguments', [])]
        equal(arguments, [('topic', True)] if name == 'stuck' else [], f'{name} arguments')
        params = {'name': name, 'arguments': {'topic': 'binary heaps'} if name == 'stuck' else {}}
        messages = rpc_result(host.request('prompts/get', params))['messages']
        equal([m['role'] for m in messages], ['user'], f'{name} message roles')
        content = messages[0]['content']
        equal(content['type'], 'text', f'{name} message type')
        opening = 'I keep getting binary heaps wrong.' if name == 'stuck' else 'What should I study today?'
        require(content['text'].startswith(opening), f'{name} prompt omits its opening')
    rpc_error(host.request('prompts/get', {'name': 'no_such_prompt'}), -32602)


def check_study_resource(host, supports_ui):
    resources = rpc_result(host.request('resources/list'))['resources']
    equal([(r['uri'], r['mimeType']) for r in resources], [(UI_URI, UI_MIME)], 'study resource')
    contents = rpc_result(host.request('resources/read', {'uri': UI_URI}))['contents']
    equal([(r['uri'], r['mimeType']) for r in contents], [(UI_URI, UI_MIME)], 'returned resource')
    for item in resources + contents:
        metadata = item.get('_meta', {})
        if supports_ui:
            require(metadata.get('ui', {}).get('prefersBorder') is True, 'study view omits its border preference')
        else:
            require('ui' not in metadata, 'study view advertises UI metadata to a text-only client')
    html = (ROOT / 'studymapper/assistant_ui/study.html').read_bytes().decode('utf-8')
    equal(contents[0]['text'], html, 'study view HTML')
    rpc_error(host.request('resources/read', {'uri': 'ui://studymapper/missing'}), -32602)


def check_view_tools(result, supports_ui):
    tools = result['tools']
    views = {t['name']: t['_meta']['ui'] for t in tools if 'ui' in t.get('_meta', {})}
    expected = {name: {'resourceUri': UI_URI} for name in UI_TOOLS} if supports_ui else {}
    equal(views, expected, 'study card metadata')


def check_protocol(report, host):
    report.check('prompts/list and prompts/get offer stuck and today', check_prompts, host)
    report.check('a text-only client can discover and read the study resource', check_study_resource, host, False)
    for method in ('server/discover', 'no/such/method'):
        report.check(method + ' gets method-not-found', lambda: rpc_error(host.request(method), -32601))
    report.check('malformed JSON gets a parse error with null id', raw_error, host, b'{not json', -32700)
    report.check('a JSON scalar gets invalid-request with null id', raw_error, host, b'17', -32600)
    report.check('an unknown tool is a JSON-RPC invalid-params error',
                 lambda: rpc_error(host.request('tools/call', {'name': 'no_such_tool', 'arguments': {}}), -32602))
    for label, name, args in [('a missing argument', 'next_question', {}), ('an extra argument', 'progress', {'x': 1}),
                              ('the wrong argument type', 'concept', {'id': 123}),
                              ('an unknown concept', 'concept', {'id': 'no-such-study-concept'}),
                              ('two Cypher statements', 'cypher', {'statement': 'RETURN 1 AS one; RETURN 2 AS two'})]:
        report.check(label + ' is a tool error', lambda: host.tool(name, args, error=True))
    report.check('the server answers after errors', lambda: equal(rpc_result(host.request('ping')), {}, 'ping'))
    tools = rpc_result(host.request('tools/list'))
    report.check('tools/list gives all ten schemas and annotations', check_tools, tools)
    report.check('a text-only client receives no study card metadata', check_view_tools, tools, False)
    for tool in tools.get('tools', []):
        report.check(f"{tool['name']} introduces when to use it", check_description, tool)


def lookup(host, snapshot, words=None):
    text = host.tool('find_concept', {} if words is None else {'words': words})
    # Verify whole ids (some ids are prefixes of others) and the names next to them.
    matches = []
    for line in text.splitlines()[1:]:
        ids = [cid for cid in snapshot.concepts if '[' + cid + ']' in line or '(' + cid + ')' in line]
        if ids:
            require(len(ids) == 1 and plain(snapshot.concepts[ids[0]]['name']) in plain(line), 'bad concept listing: ' + line)
            cid = ids[0]
            pid, _ = snapshot.intro[cid]
            require(pid in line or plain(snapshot.passages[pid]['heading']) in plain(line), f'{cid} omits its introduction')
            size = len(distances(cid, snapshot.needs, limit=4))
            # A count labelled "in reach" includes the target. A count of prerequisites excludes it.
            rest = plain(line)
            for piece in sorted((snapshot.concepts[cid]['name'], cid, pid, snapshot.passages[pid]['heading']), key=len, reverse=True):
                rest = rest.replace(plain(piece), '')
            require(re.search(rf'\b(?:{size}|{size - 1})\b', rest), f'{cid} omits its four-link count')
            matches.extend(ids)
    require(0 < len(matches) <= 8 and len(matches) == len(set(matches)), f'unexpected concept list: {matches}')
    if words is not None:
        require(TARGET in matches, f'{words!r} did not find {TARGET}: {matches}')
    else:
        reaches = {cid: len(distances(cid, snapshot.needs, limit=4)) for cid in snapshot.on}
        equal([reaches[cid] for cid in matches], sorted(reaches.values(), reverse=True)[:8], 'eight largest reaches, including ties')


def check_lesson(host, snapshot):
    text = host.tool('concept', {'id': GAP})
    pid, intro_quote = snapshot.intro[GAP]
    passage = snapshot.passages[pid]
    for piece in (snapshot.concepts[GAP]['summary'], pid, passage['heading'], intro_quote):
        require(said_in(piece, text), f'concept omits {piece[:100]}')
    require(field(text, 'Questions on it').startswith(f'{len(snapshot.on[GAP])}.'), 'wrong question count for the concept')
    require(snapshot.names_book(text, pid) and said_in(intro_quote, passage['text']), 'introduction has no book evidence')
    for position, (point, rel) in snapshot.points[GAP].items():
        require(said_in(f"Point {position}: {point['text']}", text), f'missing point {position}')
        require(said_in(rel['quote'], text) and said_in(rel['quote'], snapshot.passages[rel['passageId']]['text']),
                f'point {position} has no supporting words from its passage')
    for later, earlier in snapshot.links:
        if GAP in (later, earlier):
            other = later if earlier == GAP else earlier
            require(other in text or snapshot.concepts[other]['name'] in text, f'concept omits its link with {other}')
    text = host.tool('passage', {'id': pid})
    for piece in (passage['heading'], passage['locator'], snapshot.module[pid]['licence'], passage['text']):
        require(said_in(piece, text), f'passage omits {piece[:100]}')
    require(snapshot.names_book(text, pid), 'passage omits its book')


def check_cypher_display(host, snapshot):
    listing = host.tool('cypher', {'statement': 'MATCH (c:Concept) RETURN c.id AS id ORDER BY id'})
    rows = parse_rows(listing)
    equal([r['id'] for r in rows], sorted(snapshot.concepts)[:50], 'first 50 ordered rows')
    total = re.match(r'\d+ of (\d+)\b', field(listing, 'Rows'))
    if total:
        equal(int(total[1]), len(snapshot.concepts), 'total ordered concept rows')
    value = '0123456789' * 55 + 'END_OF_TEST_VALUE'
    text = host.tool('cypher', {'statement': 'RETURN $value AS sample', 'parameters': {'value': value}})
    rows = parse_rows(text)
    equal(len(rows), 1, 'parameter query rows')
    sample = rows[0]['sample']
    require(isinstance(sample, str) and sample.startswith(value[:20]) and not sample.startswith(value[:401])
            and 'END_OF_TEST_VALUE' not in sample, 'cypher did not cut the long string at 400 characters')
    require(re.search(r'\.\.\.|…|truncat|\bcut\b|shorten|omitt', text, re.I), 'cypher did not mark the cut')


def refused_writes(report, host):
    before = counts(host)
    name = "MATCH (c:Concept {id: $id}) RETURN c.name AS name"
    original = host.rows(name, id=GAP)
    indexes = 'SHOW INDEXES YIELD name RETURN name ORDER BY name'
    existing_indexes = []
    read_indexes = report.check('cypher reads the existing indexes', lambda: existing_indexes.extend(host.rows(indexes)))
    for label, statement in [
            ('CREATE', "CREATE (:Concept {id: 'checker-new-concept', name: 'checker'})"),
            ('SET', "MATCH (c:Concept {id: 'heap-property'}) SET c.name = 'checker was here' RETURN c.name"),
            ('DETACH DELETE', "MATCH (c:Concept {id: 'heap-property'}) DETACH DELETE c"),
            ('CREATE INDEX', 'CREATE INDEX checker_unwanted FOR (c:Concept) ON (c.name)')]:
        report.check('cypher refuses ' + label + ' with a tool error', lambda: host.tool('cypher', {'statement': statement}, error=True))
    equal(counts(host), before, 'counts after refused writes')
    equal(host.rows(name, id=GAP), original, 'concept after SET and DELETE')
    if read_indexes:
        equal(host.rows(indexes), existing_indexes, 'indexes after CREATE INDEX')


def check_instruction(text, target):
    last_option = max(i for i, line in enumerate(text.splitlines()) if re.match(r'^[A-D]\)', line))
    after = ' '.join(text.splitlines()[last_option + 1:]).casefold()
    require('answer' in after, 'no instruction to call answer after the choices')
    if target:
        require(('word for word' in after or 'word-for-word' in after or 'verbatim' in after) and ('letter' in after or 'choice' in after)
                and ('target' in after or TARGET in after), 'question omits how to ask or record it with the target')
    else:
        require(re.search(r'without[^.]*target|no target|omit[^.]*target|leave[^.]*target|do not[^.]*target', after),
                'question_on omits the instruction to answer without a target')


def fresh_question(host, snapshot, cid, history):
    text = host.tool('question_on', {'concept': cid})
    qid = question(snapshot, text)
    equal(snapshot.tests[qid], cid, 'question_on concept')
    require(qid not in {q for q, _ in history}, f'question_on chose an answered question: {qid}')
    check_instruction(text, False)
    return qid


def check_duplicate(host, snapshot, qid, chosen, attempt_id):
    before = counts(host)
    saved = host.rows(HISTORY, student=STUDENT)
    different, _ = snapshot.option(qid, not chosen['correct'])
    error = host.tool('answer', {'question': qid, 'choice': different, 'target': TARGET}, error=True)
    original_letter = next(letter for letter, o in zip(LETTERS, snapshot.options[qid]) if o['id'] == chosen['id'])
    verdict = 'right' if chosen['correct'] else 'wrong'
    names_choice = re.search(rf'\b(?:choice|option|chose|answered)\s*[:=]?\s*{original_letter}\b|\b{original_letter}\)', error, re.I)
    names_verdict = re.search(rf'\b(?:was|marked|recorded|answered)\s+{verdict}\b|\({verdict}\)', error, re.I)
    require(attempt_id in error or chosen['id'] in error or said_in(chosen['text'], error)
            or names_choice or names_verdict,
            'duplicate refusal does not identify the first answer: ' + error)
    equal(counts(host), before, 'counts after duplicate')
    equal(host.rows(HISTORY, student=STUDENT), saved, 'saved answer after duplicate')


def record_answer(report, host, snapshot, history, qid, chosen, choice, *, target=False):
    before = counts(host)
    args = {'question': qid, 'choice': choice}
    if target:
        args['target'] = TARGET
    text = host.tool('answer', args)
    history.append((qid, chosen))
    attempt_id = f'{STUDENT}-a{len(history):03d}'
    first_part = re.split(r'^(?:Question id: |Search over\.$)', text, maxsplit=1, flags=re.M)[0] if target else text
    report.check(qid + ' feedback agrees with its option, reason, book and misunderstanding',
                 feedback, snapshot, first_part, qid, chosen, attempt_id)
    after = counts(host)
    report.check(qid + ' adds one attempt to this student and one to the whole graph', equal,
                 (after['attempts'], after['total']), (before['attempts'] + 1, before['total'] + 1), 'attempt counts')
    if target:
        report.check(qid + ' saves the search target on the attempt',
                     lambda: equal(host.rows(ATTEMPT_TARGET, student=STUDENT, id=attempt_id), [{'target': TARGET}], 'attempt target'))
    report.check(qid + ' leaves progress and gap consistent with the answers',
                 check_search_verdicts, host, snapshot, history, [TARGET])
    return text


def sitting(report, host, snapshot, search, history):
    standalone = host.tool('next_question', {'target': TARGET})
    while 'Search over.' not in standalone.splitlines():
        tail = continuation(standalone)
        qid = question(snapshot, tail)
        cid = snapshot.tests[qid]
        require(cid in search.reach, f'{qid} lies outside the target reach')
        require(len(history) < len(search.reach), 'more questions than concepts in reach')
        require(qid not in {q for q, _ in history}, f'search repeated {qid}')
        report.check(qid + ' is the first open question by split, distance and id', equal,
                     qid, search.next_id(history), 'next question')
        report.check(qid + ' tells the assistant how to ask and record it', check_instruction, tail, True)
        letter, chosen = snapshot.option(qid, GAP not in search.below[cid])
        # Exercise both accepted letter cases. The option-id form is used after the restart.
        choice = letter.lower() if len(history) % 2 else letter
        result = record_answer(report, host, snapshot, history, qid, chosen, choice, target=True)
        if len(history) == 1:
            report.check('a second choice for the same question is refused and leaves the first intact',
                         check_duplicate, host, snapshot, qid, chosen, f'{STUDENT}-a001')
        embedded = continuation(result)
        prefix = result[:-len(embedded)]
        require(re.search(r'\n[ \t]*\n(?:Relate ran [^\n]*\n(?:[ \t]*\n)?)?\Z', prefix),
                'answer does not separate the follow-up with a blank line')
        standalone = host.tool('next_question', {'target': TARGET})
        report.check(f'answer to {qid} includes the current next_question', equal, untimed(embedded), untimed(continuation(standalone)), 'continuation')
    require(history and search.next_id(history) is None, 'search stopped while questions remained')
    check_gap(snapshot, search, standalone, len(history))
    diagnosis = host.tool('gap', {'target': TARGET})
    check_gap(snapshot, search, diagnosis, len(history))
    _, _, gap_body = diagnosis.partition('\n')
    after_search = continuation(standalone).removeprefix('Search over.').strip()
    require(gap_body.strip() and (after_search + '\n').startswith(gap_body.strip() + '\n'),
            'Search over. omits or changes the standalone gap text')


def count_in_prose(text, n, singular):
    words = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']
    number = str(n) + ('|' + words[n] if 0 <= n < len(words) else '')
    noun = rf'{singular}s?'
    return re.search(rf'\b(?:{number})\s+(?:recorded\s+)?{noun}\b|\b{noun}\s*(?:total\s*|given\s*)?[:=]?\s*(?:{number})\b', text, re.I)


def recent_answers(text, snapshot, history):
    # The prose has no fixed labels. Match separate entries, allowing a question, concept, or
    # attempt id to identify each entry and either the chosen option or the verdict to describe it.
    lines = [plain(line).casefold() for line in text.splitlines()]
    markers = [i for i, line in enumerate(lines) if re.search(r'\b(?:last (?:five|5)|recent|newest|latest)\s+answers?\b', line)]
    if markers:
        lines = lines[markers[-1]:]
    entries = []
    for i, (qid, option) in enumerate(history[-5:], start=max(1, len(history) - 4)):
        cid = snapshot.tests[qid]
        ids = (f'{STUDENT}-a{i:03d}', qid, snapshot.questions[qid]['stem'], cid, snapshot.concepts[cid]['name'])
        verdict = r'\b(?:right|correct|passed)\b|✓' if option['correct'] else r'\b(?:wrong|incorrect|failed|missed)\b|✗'
        entries.append((qid, [plain(s).casefold() for s in ids], option, verdict))
    blocks = []
    for line in lines:
        if any(key in line for _, keys, _, _ in entries for key in keys):
            blocks.append(line)
        elif blocks:
            blocks[-1] += ' ' + line
    used = set()
    for qid, keys, option, verdict in entries:
        for idx, block in enumerate(blocks):
            if idx in used or not any(key in block for key in keys):
                continue
            if re.search(verdict, block) or any(plain(s).casefold() in block for s in (option['id'], option['text'])):
                used.add(idx)
                break
        else:
            raise Failure(f'progress omits or misstates the recent answer to {qid}')


def mentions_day(text, milliseconds):
    date = datetime.datetime.fromtimestamp(milliseconds / 1000, datetime.timezone.utc).date()
    variants = [date.isoformat(), f'{date.day}/{date.month}/{date.year}', f'{date.month}/{date.day}/{date.year}',
                date.strftime('%d/%m/%Y'), date.strftime('%m/%d/%Y')]
    for month in (date.strftime('%b'), date.strftime('%B')):
        variants.extend([f'{date.day} {month}', f'{month} {date.day}'])
    return any(day.casefold() in text.casefold() for day in variants)


def check_progress(host, snapshot, history, sessions):
    text = host.tool('progress')
    require(count_in_prose(text, len(history), 'answer') or count_in_prose(text, len(history), 'attempt'),
            f'progress does not report {len(history)} answers')
    require(count_in_prose(text, sessions, 'session'), f'progress does not report {sessions} sessions')
    latest = {snapshot.tests[qid]: opt['correct'] for qid, opt in history}
    for cid, right in latest.items():
        if not right:
            require(cid in text or said_in(snapshot.concepts[cid]['name'], text), f'progress omits the latest wrong answer on {cid}')
    recent_answers(text, snapshot, history)
    attempts = host.rows(HISTORY, student=STUDENT)
    require(attempts and all(mentions_day(text, row['atMs']) for row in (attempts[0], attempts[-1])),
            'progress omits the first or last study day')


def leading_search(text, snapshot, target, answer_count):
    # Identify the target before its verdict. Another search can name this target as its gap.
    candidates = []
    for line in text.splitlines()[1:]:
        cue = re.search(r'\b(?:(?:likely )?gap\s*:|no gap\b|none (?:yet|left)\b)', line, re.I)
        if cue:
            prefix = line[:cue.start()]
            if any(re.search(r'(?<![\w-])' + re.escape(label) + r'(?![\w-])', prefix, re.I)
                   for label in (target, snapshot.concepts[target]['name'])):
                verdict = re.split(r';|,?\s+(?:the |your )?(?:latest|last) answer\b', line[cue.start():], maxsplit=1, flags=re.I)[0]
                candidates.append((line, verdict))
        elif (count_in_prose(line, answer_count, 'answer') or count_in_prose(line, answer_count, 'attempt')
              or re.search(r'\b(?:recent|last (?:five|5)) answers\b', line, re.I)):
            break
    equal(len(candidates), 1, 'leading search lines for ' + target)
    return candidates[0]


def verdict_values(snapshot, text):
    value = re.sub(r'^(?:likely )?gap\s*:\s*', '', plain(text), flags=re.I).strip(' .,')
    empty = re.fullmatch(r'(?:none|no gap) (yet|left)', value, re.I)
    if empty:
        return {'none ' + empty[1].lower()}
    labels = {plain(label).casefold(): cid for cid, concept in snapshot.concepts.items()
              for label in (cid, concept['name'], f"{concept['name']} ({cid})")}
    pattern = re.compile(r'(?<![\w-])(?:' + '|'.join(re.escape(s) for s in sorted(labels, key=len, reverse=True)) + r')(?![\w-])', re.I)
    found = {labels[m[0].casefold()] for m in pattern.finditer(value)}
    rest = re.sub(r'\band\b|[,\s&]+', '', pattern.sub('', value), flags=re.I)
    require(found and not rest, 'unrecognised gap verdict: ' + value)
    return found


def check_search_verdicts(host, snapshot, history, targets):
    progress = host.tool('progress')

    def compare(target):
        search = Search(snapshot, target)
        evidence = [(snapshot.tests[q], o['correct']) for q, o in history if snapshot.tests[q] in search.reach]
        failed = {cid for cid, right in dict(evidence).items() if not right}
        expected = set(search.lowest(failed)) or {'none left' if any(not right for _, right in evidence) else 'none yet'}
        gap = host.tool('gap', {'target': target})
        lines = [line for line in gap.splitlines() if line.startswith('Likely gap: ')]
        actual = set().union(*(verdict_values(snapshot, line) for line in lines))
        equal(actual, expected, 'gap for ' + target)
        _, words = leading_search(progress, snapshot, target, len(history))
        equal(verdict_values(snapshot, words), expected, 'progress for ' + target)

    failures = []
    for target in sorted(set(targets)):
        try:
            compare(target)
        except Failure as error:
            failures.append(str(error))
    require(not failures, ' | '.join(failures))


def search_in_progress(text, snapshot, attempts, gap, target_was_right):
    targeted = [a for a in attempts if a['target'] == TARGET]
    require(targeted, 'there are no recorded attempts for the original search')
    line, words = leading_search(text, snapshot, TARGET, len(attempts))
    equal(verdict_values(snapshot, words), {gap or 'none left'}, 'search verdict for ' + TARGET)
    require(all(mentions_day(line, row['atMs']) for row in (targeted[0], targeted[-1])), 'search omits its first or last day')
    if target_was_right:
        require(re.search(r'\bright\b|\bcorrect\b|✓', line, re.I), 'search omits the right answer on the original topic')


def check_search_summary(host, snapshot, gap, target_was_right):
    search_in_progress(host.tool('progress'), snapshot, host.rows(HISTORY, student=STUDENT), gap, target_was_right)


def review_misses(report, host, snapshot, search, history):
    # Rank the actual misses by the graph; do not assume the server will name the expected one.
    missed = {snapshot.tests[qid] for qid, option in history if not option['correct']}
    require(missed, 'the initial sitting has no misses to check again')
    while missed:
        cid = search.lowest(missed)[0]
        check_gap(snapshot, search, host.tool('gap', {'target': TARGET}), len(history), cid)
        qid = fresh_question(host, snapshot, cid, history)
        letter, option = snapshot.option(qid, True)
        record_answer(report, host, snapshot, history, qid, option, letter)
        missed.remove(cid)
        next_text = host.tool('next_question', {'target': TARGET})
        next_id = search.next_id(history)
        while next_id is not None:
            offered = question(snapshot, continuation(next_text))
            equal(offered, next_id, f'next question on the same target after correcting {cid}')
            if not missed:
                # Other ideas can remain untested even when every actual miss has been corrected.
                break
            letter, option = snapshot.option(offered, True)
            next_text = record_answer(report, host, snapshot, history, offered, option, letter, target=True)
            next_id = search.next_id(history)
        if next_id is None:
            require('Search over.' in next_text.splitlines(), 'next_question did not finish the resumed search')
            check_gap(snapshot, search, continuation(next_text), len(history), search.lowest(missed)[0] if missed else None)
    check_gap(snapshot, search, host.tool('gap', {'target': TARGET}), len(history), None)
    qid = fresh_question(host, snapshot, TARGET, history)
    letter, right = snapshot.option(qid, True)
    record_answer(report, host, snapshot, history, qid, right, letter)
    check_search_summary(host, snapshot, None, True)


def explanation_points(text, points, covered):
    seen = {}
    section = None
    for line in text.splitlines()[1:]:
        if re.search(r'not (?:yet )?covered|uncovered|missed|remaining|not marked|still to cover|did not cover', line, re.I):
            section = False
        elif re.search(r'\bcovered\b', line, re.I):
            section = True
        for pos, (point, _) in points.items():
            if said_in(point['text'], line):
                require(re.search(rf'\b{pos}\b', line), f'explanation omits point number {pos}')
                require(pos not in seen, f'explanation lists point {pos} twice')
                seen[pos] = section
    equal(seen, {p: p in covered for p in points}, 'covered and uncovered points in the reply')


def record_explanation(report, host, snapshot, number, starts_session=False):
    points = snapshot.points[GAP]
    positions = sorted(points)
    require(len(positions) >= 3, 'the sample concept needs at least three points for this check')
    covered = [positions[0], positions[-1]] if number == 1 else [positions[1]]
    words = "Each child's value is ≥ its parent's.\nEn résumé, the root holds the minimum."
    before = counts(host)
    result = host.tool('record_explanation', {'concept': GAP, 'text': words, 'covered': covered})
    report.check('the explanation reply names covered and uncovered points', explanation_points, result, points, covered)
    after = counts(host)
    equal(after, dict(before, explanations=before['explanations'] + 1, sessions=before['sessions'] + int(starts_session)),
          'counts after one explanation')
    rows = host.rows(EXPLANATIONS, student=STUDENT)
    equal(len(rows), number, 'explanations connected to the student, session and concept')
    row = rows[-1]
    eid = f'{STUDENT}-e{number:03d}'
    require('Concept' in row['labels'], 'EXPLAINS points at a non-concept')
    equal({k: v for k, v in row.items() if k not in ('atMs', 'labels')},
          {'id': eid, 'session': f'{STUDENT}-s{number:02d}', 'text': words, 'markedBy': 'assistant', 'concept': GAP},
          'stored explanation')
    targets = host.rows(COVERED, id=eid)
    require(all('Point' in p['labels'] for p in targets), 'COVERS points at a non-point')
    equal([(p['id'], p['position']) for p in targets], [(points[p][0]['id'], p) for p in sorted(covered)],
          'all COVERS edges out of the explanation')


def stored_history(host, history, first_size, session_count, started_ms, explanation_after):
    attempts = host.rows(HISTORY, student=STUDENT)
    sessions = host.rows(SESSIONS, student=STUDENT)
    explanations = host.rows(EXPLANATIONS, student=STUDENT)
    equal(len(attempts), len(history), 'number of linked attempts')
    equal([s['id'] for s in sessions], [f'{STUDENT}-s{n:02d}' for n in range(1, session_count + 1)], 'session ids')
    for index, (actual, (qid, option)) in enumerate(zip(attempts, history), start=1):
        expected = {'id': f'{STUDENT}-a{index:03d}', 'session': f'{STUDENT}-s{1 if index <= first_size else 2:02d}',
                    'question': qid, 'option': option['id'], 'correct': option['correct']}
        equal({k: v for k, v in actual.items() if k not in ('atMs', 'target')}, expected, 'persisted choice and verdict')
        require(actual['correct'] is option['correct'], 'stored verdict is not a boolean')
    equal(len(explanations), len(explanation_after), 'number of explanation timestamps')
    times = []
    for session_row in sessions:
        times.append(session_row['startMs'])
        for index, attempt in enumerate(attempts, start=1):
            if attempt['session'] == session_row['id']:
                times.append(attempt['atMs'])
                times.extend(e['atMs'] for e, after in zip(explanations, explanation_after)
                             if index == after and e['session'] == session_row['id'])
    now_ms = time.time_ns() // 1_000_000
    require(all(type(t) is int and started_ms - 1000 <= t <= now_ms + 1000 for t in times), 'times are not current epoch milliseconds')
    require(all(a < b for a, b in zip(times, times[1:])), 'session, attempt and explanation times do not strictly increase')


def competing_chats(report, python, store, snapshot):
    shutil.copytree(EXAMPLE, store)
    args = ['--store', store, '--scripted', '--student']
    history, targets, expected_rows = [], set(), []

    def shared_history(host):
        columns = ('id', 'session', 'question', 'option', 'correct', 'target')
        return [tuple(row[key] for key in columns) for row in host.rows(HISTORY, student=STUDENT)]

    def share(writer, observer, qid, right, target, session_number):
        letter, option = snapshot.option(qid, right)
        answer = writer.tool('answer', {'question': qid, 'choice': letter, 'target': target})
        history.append((qid, option))
        targets.add(target)
        aid = f'{STUDENT}-a{len(history):03d}'
        expected_rows.append((aid, f'{STUDENT}-s{session_number:02d}', qid, option['id'], right, target))
        # This is the observer's first read after the other process returned success.
        rows = shared_history(observer)
        report.check(qid + " is visible on the other chat's next read", equal, rows, expected_rows, 'shared committed attempts')
        report.check(qid + ' returns its unique attempt id', equal, tool_id(answer, 'Attempt id'), aid, 'attempt id')
        report.check(qid + ' leaves every shared search consistent', check_search_verdicts, observer, snapshot, history, targets)

    def write_together(first, second):
        # Separate pipes and a barrier exercise two writers without assuming which obtains the lock first.
        barrier = threading.Barrier(2, timeout=TIMEOUT)

        def submit(host, qid, session_number):
            letter, option = snapshot.option(qid, True)
            barrier.wait()
            result = host.tool('answer', {'question': qid, 'choice': letter})
            return (tool_id(result, 'Attempt id'), f'{STUDENT}-s{session_number:02d}', qid, option['id'], True, None)

        left, right = sorted(snapshot.on[GAP])[1:3]
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(submit, first, left, 1)
            b = pool.submit(submit, second, right, 2)
            records = [a.result(), b.result()]
        n = len(expected_rows)
        equal({row[0] for row in records}, {f'{STUDENT}-a{n + 1:03d}', f'{STUDENT}-a{n + 2:03d}'}, 'concurrent attempt ids')
        for observer in (first, second):
            equal(sorted(shared_history(observer)), sorted(expected_rows + records), 'both complete answers on the next read')

    with start_session(report, 'first Desktop process', python, [*args, STUDENT], PROTOCOL) as (first, first_id):
        # The first initialize request is already on its pipe. A slow reply must not postpone the second launch.
        time.sleep(max(0, first.started_at + 10 - time.monotonic()))
        with start_session(report, 'second Desktop process', python, [*args, STUDENT], '2099-01-01') as (second, second_id):
            elapsed = second.started_at - first.started_at
            report.check(f'Desktop processes overlap with launches {elapsed:.1f} seconds apart', require,
                         first.proc.poll() is None and abs(elapsed - 10) <= 2,
                         'the host did not reproduce two live processes launching about ten seconds apart')
            finish_handshake(report, 'first Desktop process', first, first_id, PROTOCOL, snapshot)
            finish_handshake(report, 'second Desktop process', second, second_id, '2099-01-01', snapshot)
            report.check('the first Desktop process opens an empty student history',
                         lambda: equal(first.rows(HISTORY, student=STUDENT), [], 'initial attempts'))
            report.check('the second Desktop process has read the store before the first answer',
                         lambda: equal(second.rows(HISTORY, student=STUDENT), [], 'initial attempts'))
            first_reach = distances(TARGET, snapshot.needs, limit=4)
            other = next(cid for cid in sorted(snapshot.on) if cid not in first_reach
                         and len(snapshot.on[cid]) >= 2 and GAP not in distances(cid, snapshot.needs, limit=4))
            q1, q2 = sorted(snapshot.on[other])[:2]
            report.check('the first Desktop process records an answer with its peer open',
                         share, first, second, min(snapshot.on[GAP]), True, TARGET, 1)
            report.check('the second Desktop process records a different answer for the same student',
                         share, second, first, q1, False, other, 2)
            report.check('the first Desktop process reuses its own session after its peer writes',
                         share, first, second, q2, True, other, 1)
            report.check('answers submitted at the same time remain distinct and visible to both chats', write_together, first, second)
        new_student = STUDENT + '-new'
        with session(report, 'new student with a peer open', python, [*args, new_student], PROTOCOL, snapshot) as fresh:
            report.check('a new student exists before their first search while a peer is open', check_profile, fresh, new_student, True)
            report.check('the first search for the new student asks the question predicted by the course graph',
                         lambda: equal(question(snapshot, fresh.tool('next_question', {'target': TARGET})),
                                       Search(snapshot).next_id([]), 'first question'))


def second_sitting(report, host, snapshot, history):
    qid = fresh_question(host, snapshot, GAP, history)
    _, chosen = snapshot.option(qid, True)
    record_answer(report, host, snapshot, history, qid, chosen, chosen['id'])
    report.check('a new answer after reopening creates the second session', equal, counts(host)['sessions'], 2, 'sessions')
    # Request the rest of this concept's questions. Once all are answered, the oldest is due again.
    outstanding = set(snapshot.on[GAP]) - {q for q, _ in history}
    for _ in range(len(outstanding)):
        qid = fresh_question(host, snapshot, GAP, history)
        letter, chosen = snapshot.option(qid, True)
        record_answer(report, host, snapshot, history, qid, chosen, letter)
    oldest = next(q for q, _ in history if snapshot.tests[q] == GAP)
    again = question(snapshot, host.tool('question_on', {'concept': GAP}))
    equal(again, oldest, 'oldest question once every question on the concept has been answered')


def check_store(report, python, store, snapshot):
    search = Search(snapshot)
    history = []
    args = ['--store', store, '--student', STUDENT, '--scripted']
    started = time.time_ns() // 1_000_000
    with session(report, 'first chat', python, args, PROTOCOL, snapshot) as host:
        report.check('a new student can open progress before the first answer', host.tool, 'progress')
        check_protocol(report, host)
        report.check('the scripted student is identified as invented', check_profile, host, STUDENT, True)
        initial = {'concepts': len(snapshot.concepts), 'total': len(snapshot.labels['Attempt']), 'explanations': len(snapshot.labels['Explanation']),
                   'sessions': 0, 'attempts': 0}
        report.check('opening the store preserves the course and starts no session', lambda: equal(counts(host), initial, 'initial counts'))
        report.check('find_concept finds Dijkstra by its words', lookup, host, snapshot, 'dijkstra running time')
        report.check('find_concept with no words ranks topics by reach', lookup, host, snapshot)
        report.check('cypher returns at most 50 rows and marks shortened strings', check_cypher_display, host, snapshot)
        report.check('no diagnosis precedes the first wrong answer',
                     lambda: check_gap(snapshot, search, host.tool('gap', {'target': TARGET}), 0))
        report.check('the sitting ends at Heap property with an active, quoted chain', sitting, report, host, snapshot, search, history)
        report.check('progress reflects the first sitting', check_progress, host, snapshot, history, 1)
        report.check('progress lists the Dijkstra search and its diagnosed gap', check_search_summary, host, snapshot, GAP, False)
        report.check('concept and passage reproduce the diagnosed heap lesson and its source', check_lesson, host, snapshot)
        report.check('question_on chooses an unanswered heap question', fresh_question, host, snapshot, GAP, history)
        explanation_after = [len(history)]
        report.check('one explanation has the right session, marker, concept and exact points', record_explanation, report, host, snapshot, 1)
        report.check('fresh right answers clear every missed concept and lead back to the original topic',
                     review_misses, report, host, snapshot, search, history)
        first_size = len(history)
        report.check('the saved first sitting matches every choice and has increasing real times',
                     stored_history, host, history, first_size, 1, started, explanation_after)
        saved = [host.rows(query, student=STUDENT) for query in (HISTORY, SESSIONS, EXPLANATIONS)]
    with session(report, 'reopened chat', python, args, '2025-03-26', snapshot) as host:
        report.check('the new chat recalls the Dijkstra search, its cleared gap and the right answer on Dijkstra',
                     check_search_summary, host, snapshot, None, True)
        report.check('reopening preserves earlier answers, explanations and session before writing',
                     lambda: equal([host.rows(q, student=STUDENT) for q in (HISTORY, SESSIONS, EXPLANATIONS)], saved, 'persisted records'))
        report.check('progress reads the earlier sitting on restart', check_progress, host, snapshot, history, 1)
        report.check('option ids work and question_on returns the oldest question after exhaustion', second_sitting, report, host, snapshot, history)
        explanation_after.append(len(history))
        report.check('the second explanation continues its own numbering', record_explanation, report, host, snapshot, 2)
        report.check('two sessions preserve every answer id, option, verdict and timestamp',
                     stored_history, host, history, first_size, 2, started, explanation_after)
        report.check('progress counts both sessions', check_progress, host, snapshot, history, 2)
        report.check('refused Cypher writes leave concept, attempt and index data intact', refused_writes, report, host)


def reject_store(python, cwd, path, one_sentence=False):
    result = subprocess.run(command(python, '--store', path, '--student', STUDENT, '--scripted'), input=b'',
                            capture_output=True, timeout=TIMEOUT, **child_options(cwd))
    equal(result.returncode, 2, 'refusal exit status')
    equal(result.stdout, b'', 'stdout on refusal')
    if one_sentence:
        lines = result.stderr.decode('utf-8').strip().splitlines()
        require(len(lines) == 1 and lines[0].strip(), 'expected one diagnostic line on stderr')


def protected_store(report, python, clone):
    protected = clone / 'store' / 'example'
    before = fingerprint(protected)

    def check_copy():
        for path in (Path('store') / 'example', protected.resolve()):
            reject_store(python, clone, path, one_sentence=True)
            equal(fingerprint(protected), before, 'protected copy fingerprints')

    if report.check('both paths to the protected example are refused without touching its disposable copy', check_copy):
        report.check('the actual store/example path exits with status 2', reject_store, python, ROOT, EXAMPLE, True)


def rejected_first_actions(host, snapshot):
    before = counts(host)
    equal((before['attempts'], before['sessions']), (0, 0), 'new student before invalid actions')
    points = sorted(snapshot.points[GAP])
    for name, args in [('answer', {'question': min(snapshot.on[GAP]), 'choice': 'Z', 'target': TARGET}),
                       ('record_explanation', {'concept': GAP, 'text': 'A parent comes first.',
                                               'covered': [points[0], points[-1] + 1]})]:
        host.tool(name, args, error=True)
        equal(counts(host), before, 'student and graph counts after rejected ' + name)


def startup_checks(report, python, scratch, snapshot):
    # Exercise defaults and preflight the protected path in a disposable clone. A broken guard
    # should be reported without letting that implementation open the real example for writing.
    clone = scratch / 'clone'
    clone.mkdir()
    for folder in ('studymapper', 'data'):
        shutil.copytree(ROOT / folder, clone / folder, ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy2(ROOT / 'pyproject.toml', clone / 'pyproject.toml')
    shutil.copytree(EXAMPLE, clone / 'store' / 'example')
    protected_store(report, python, clone)
    empty = scratch / 'no-manifest'
    empty.mkdir()
    report.check('an existing folder without a manifest exits with status 2', reject_store, python, ROOT, empty)
    with session(report, 'default chat', python, [], '2024-11-05', snapshot, cwd=clone) as host:
        report.check('the default student is identified as a person', check_profile, host, 'you', False)
        report.check('the default chat opens work/my-store', require, (clone / 'work' / 'my-store' / 'manifest.json').is_file(),
                     'no default store manifest')
        report.check('the default store retains the original student history',
                     lambda: equal(host.rows('MATCH (a:Attempt) RETURN count(a) AS n'), [{'n': len(snapshot.labels['Attempt'])}], 'seed attempts'))
    report.check('one stderr line announces the new default copy', require,
                 sum(bool(re.search(r'cop(?:y|ied)|creat|initiali[sz]', line, re.I)) for line in host.diagnostics.splitlines()) == 1,
                 'missing or repeated store creation notice')
    new_store = scratch / 'new-store'
    ui_client = {'extensions': {'io.modelcontextprotocol/ui': {'mimeTypes': [UI_MIME]}}}
    with session(report, 'new explicit store', python, ['--store', new_store, '--student', STUDENT, '--scripted'],
                 PROTOCOL, snapshot, capabilities=ui_client) as host:
        report.check('a client that supports study cards receives the view preference', check_study_resource, host, True)
        report.check('a client that supports study cards receives the five resource links',
                     lambda: check_view_tools(rpc_result(host.request('tools/list')), True))
        report.check('a missing explicit store is created from the course',
                     lambda: equal(host.rows('MATCH (c:Concept) RETURN count(c) AS n'), [{'n': len(snapshot.concepts)}], 'copied concepts'))
        report.check('rejected first actions leave no partial student records', rejected_first_actions, host, snapshot)
        report.check('an explanation can start the first session and persist its exact points',
                     record_explanation, report, host, snapshot, 1, True)
        qid = min(snapshot.on[GAP])
        letter, _ = snapshot.option(qid, True)
        host.tool('answer', {'question': qid, 'choice': letter})
        report.check('the first answer shares the session opened by the explanation',
                     lambda: equal(([s['id'] for s in host.rows(SESSIONS, student=STUDENT)],
                                    [a['session'] for a in host.rows(HISTORY, student=STUDENT)]),
                                   ([STUDENT + '-s01'], [STUDENT + '-s01']), 'sessions of the first explanation and answer'))
    require((new_store / 'manifest.json').is_file(), 'explicit store was not created in the requested folder')


def other_course(report, python, scratch):
    store = scratch / 'fractions-store'
    result = subprocess.run([python, '-m', 'studymapper', 'build-course', str(ROOT / 'examples' / 'fractions'), '--out', str(store)],
                            capture_output=True, timeout=TIMEOUT, **child_options(ROOT))
    require(result.returncode == 0, f'could not build the fractions fixture: {result.stderr[-200:]!r}')
    snapshot = Snapshot(store)
    with session(report, 'fractions chat', python, ['--store', store, '--student', STUDENT, '--scripted'], PROTOCOL, snapshot):
        pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--python', default=sys.executable, metavar='EXE', help='Python with the locked relate-db dependency')
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='backslashreplace')
    found = shutil.which(args.python)
    python = os.path.abspath(found) if found else args.python
    report = Report()
    try:
        before = fingerprint(EXAMPLE)
        snapshot = Snapshot(EXAMPLE)
    except (OSError, ValueError, KeyError) as error:
        print(f'Cannot read the example store ({error}).')
        return 2
    startup_error = None
    try:
        with tempfile.TemporaryDirectory(prefix='studymapper-mcp-check-') as tmp:
            scratch = Path(tmp)
            store = scratch / 'student-store'
            shutil.copytree(EXAMPLE, store)
            try:
                check_store(report, python, store, snapshot)
            except CannotStart as error:
                if not report.contacted:
                    raise
                report.check('a later server process starts', require, False, str(error))
            except (Failure, Disconnected) as error:
                report.check('the student sitting and restart can finish', require, False, str(error))
            report.check('overlapping Desktop processes share one store', competing_chats, report, python, scratch / 'shared-store', snapshot)
            report.check('startup handles default, missing and protected stores', startup_checks, report, python, scratch, snapshot)
            report.check('instructions also use the counts of a different course', other_course, report, python, scratch)
    except CannotStart as error:
        startup_error = ' '.join(str(error).splitlines())
    except (Failure, Disconnected, OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError) as error:
        report.check('the check can continue through the server contract', require, False, str(error))
    finally:
        after = fingerprint(EXAMPLE)
        changed = sorted(str(p) for p in before.keys() | after.keys() if before.get(p) != after.get(p))
        if startup_error is None or changed:
            report.check('every file under store/example is byte for byte unchanged', equal, changed, [], 'files with different SHA-256 or presence')
    if startup_error is not None:
        print(f'Cannot start the StudyMapper MCP server ({startup_error}).')
        return 1 if report.failures else 2
    return 1 if report.failures else 0


if __name__ == '__main__':
    sys.exit(main())

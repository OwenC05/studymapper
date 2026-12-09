"""Check Relate's own MCP server against the committed store, read-only.

Run from the root of the clone, once the pinned `relate` command is installed as the README's
"Ask it from a coding agent (MCP)" section shows:

    python -I tools/check_mcp.py [--relate PATH] [--store PATH]

It starts `relate serve --mcp stdio --database store/example --read-only`, speaks MCP to it over
stdio, and checks, with the standard library alone:

* the command is the version uv.lock pins for relate-db, and says so in its handshake;
* `tools/list` offers `read_cypher` and `get_schema` and no `write_cypher`;
* read queries through `read_cypher` give what store/example/graph.json holds, counted here
  without the server: the store's counts, what one concept needs two links back (with the
  book's words for each link), and the trace back from Sam's last wrong answer, the same
  query `python -m studymapper demo` runs;
* writes are refused: `write_cypher` is not a tool, and a write sent to `read_cypher` fails;
* afterwards every file of the store is byte for byte what it was, and git sees no change.

The server sends nothing in a run: the child gets DO_NOT_TRACK=1, which turns off the usage
event relate's command line sends when a command ends. Exit status: 0 if every check passed,
1 if one failed, 2 if relate or the store could not be found.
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
import threading
from collections import Counter
from pathlib import Path
from typing import Optional

ROOT =Path(__file__).resolve().parent.parent
STORE = ROOT / "store" / "example"
TRACE_QUERY = ROOT / "studymapper" / "queries" / "trace.cypher"
COUNTS_QUERY = ROOT / "studymapper" / "queries" / "counts.cypher"
SAM = ROOT / "data" / "student" / "sam.json"

# What the README says about the trace: Sam's last wrong answer is to a question on this concept,
# and the answers point two links back, to the heap property.
ASKED = "dijkstra-running-time"
GAP_HOPS = 2

TIMEOUT = 60  # seconds to wait for one answer

LAST_WRONG = (
    "MATCH (:Student {id: $s})-[:HAD]->()-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question) "
    "WHERE NOT a.correct RETURN a.id AS id, a.atMs AS atMs ORDER BY a.atMs DESC LIMIT 1"
)
TWO_BACK = (
    "MATCH (s:Concept {id: $id})-[r1:REQUIRES {status: 'active'}]->(a:Concept)"
    "-[r2:REQUIRES {status: 'active'}]->(b:Concept) "
    "RETURN a.id AS via, b.id AS twoBack, r1.quote AS quoteToVia, r1.passageId AS passageToVia, "
    "r2.quote AS quoteToTwoBack, r2.passageId AS passageToTwoBack ORDER BY via, twoBack"
)
PASSAGE_TEXT = "MATCH (p:Passage {id: $id}) RETURN p.text AS text"
CONCEPT_COUNT = "MATCH (c:Concept) RETURN count(c) AS concepts"

# Each of these must be refused by a server that opened the store read-only.
WRITES_TO_READ_CYPHER = [
    ("CREATE a node", "CREATE (:Concept {id: 'check-mcp-must-not-exist', name: 'x'})"),
    ("SET a property", "MATCH (c:Concept {id: 'heap-property'}) SET c.name = 'changed' RETURN c"),
    ("DELETE a node", "MATCH (c:Concept {id: 'heap-property'}) DETACH DELETE c"),
    ("CREATE an index", "CREATE INDEX check_mcp_must_not_exist FOR (n:Concept) ON (n.name)"),
]


class CheckError(Exception):
    """A check that cannot go on: the server did not answer, or answered nonsense."""


class Report:
    def __init__(self) -> None:
        self.failed = []
        self.passed = 0

    def check(self, label: str, ok: bool, detail: str = "") -> bool:
        if ok:
            self.passed += 1
            print(f"ok    {label}")
        else:
            self.failed.append(label)
            print(f"FAIL  {label}" + (f": {detail}" if detail else ""))
        return ok

    @staticmethod
    def note(text: str) -> None:
        print(f"      {text}")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fingerprint(folder: Path) -> dict:
    """Every file under the folder, dotfiles included, with its SHA-256."""
    return {p.relative_to(folder).as_posix(): sha256_of(p)
            for p in sorted(folder.rglob("*")) if p.is_file()}


class Server:
    """`relate serve --mcp stdio --read-only`, spoken to as an MCP host would."""

    def __init__(self, relate: str, store: Path) -> None:
        self.command = [relate, "serve", "--mcp", "stdio", "--database", str(store), "--read-only"]
        env = dict(os.environ, DO_NOT_TRACK="1", RELATE_TELEMETRY="0")
        self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=env)
        assert self.proc.stdin and self.proc.stdout and self.proc.stderr
        self.stdin, self.stdout, self.err = self.proc.stdin, self.proc.stdout, self.proc.stderr
        self.lines: "queue.Queue" = queue.Queue()
        self.stderr = []
        self.stray = []  # stdout lines that are not JSON: there should be none
        self.last_id = 0
        threading.Thread(target=self._pump_stdout, daemon=True).start()
        threading.Thread(target=self._pump_stderr, daemon=True).start()

    def _pump_stdout(self) -> None:
        for raw in iter(self.stdout.readline, b""):
            self.lines.put(raw.decode("utf-8", "replace").strip())
        self.lines.put(None)

    def _pump_stderr(self) -> None:
        for raw in iter(self.err.readline, b""):
            self.stderr.append(raw.decode("utf-8", "replace").rstrip())

    def _send(self, message: dict) -> None:
        self.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        self.stdin.flush()

    def request(self, method: str, params: Optional[dict] = None) -> dict:
        self.last_id += 1
        wanted = self.last_id
        self._send({"jsonrpc": "2.0", "id": wanted, "method": method, "params": params or {}})
        while True:
            try:
                line = self.lines.get(timeout=TIMEOUT)
            except queue.Empty:
                raise CheckError(f"no answer to {method} in {TIMEOUT} s")
            if line is None:
                raise CheckError(f"the server closed its output before answering {method} "
                                 f"(exit status {self.proc.poll()}); stderr: {' | '.join(self.stderr)}")
            if not line:
                continue
            try:
                reply = json.loads(line)
            except ValueError:
                self.stray.append(line)
                continue
            if reply.get("id") == wanted:
                return reply

    def notify(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def call(self, tool: str, arguments: dict) -> tuple:
        """(is_error, text) of one tools/call. A JSON-RPC error counts as a refusal too."""
        reply = self.request("tools/call", {"name": tool, "arguments": arguments})
        if "error" in reply:
            return True, str(reply["error"].get("message", reply["error"]))
        result = reply["result"]
        text = "".join(part.get("text", "") for part in result.get("content", []))
        return bool(result.get("isError")), text

    def read(self, statement: str, parameters: Optional[dict] = None) -> list:
        """The rows `read_cypher` returns; anything else is a failed check."""
        is_error, text = self.call("read_cypher", {"statement": statement, "parameters": parameters or {}})
        if is_error:
            raise CheckError(f"read_cypher refused a read: {text[:300]}")
        envelope = json.loads(text)
        if envelope.get("error"):
            raise CheckError(f"read_cypher returned an error: {envelope['error']}")
        return envelope["rows"]

    def close(self) -> int:
        """End stdin, as a host does, and wait for the server to stop."""
        try:
            self.stdin.close()
        except OSError:
            pass
        try:
            return self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            return self.proc.wait()


def snapshot_facts(store: Path) -> dict:
    """What the committed snapshot holds, counted without the server."""
    graph = json.loads((store / "graph.json").read_text(encoding="utf-8"))
    labels = {n["id"]: n["labels"] for n in graph["nodes"]}
    concepts = {n["id"]: n["properties"]["id"] for n in graph["nodes"] if "Concept" in n["labels"]}
    by_label = Counter(label for n in graph["nodes"] for label in n["labels"])
    between = [r for r in graph["relationships"]
               if r["start_node"] in concepts and r["end_node"] in concepts]
    requires = [r for r in between if r["type"] == "REQUIRES"]
    counts = {
        "courses": by_label["Course"], "modules": by_label["Module"], "passages": by_label["Passage"],
        "concepts": by_label["Concept"], "questions": by_label["Question"],
        "students": by_label["Student"], "attempts": by_label["Attempt"],
        "activeLinks": sum(r["properties"].get("status") == "active" for r in requires),
        "rejectedLinks": sum(r["properties"].get("status") == "rejected" for r in requires),
        "relations": sum(r["type"] != "REQUIRES" for r in between),
        "mentions": sum(r["type"] == "MENTIONS" and "Passage" in labels[r["start_node"]]
                        and r["end_node"] in concepts for r in graph["relationships"]),
    }
    active = {}
    for r in requires:
        if r["properties"].get("status") == "active":
            active.setdefault(r["start_node"], []).append(r)
    two_back = {}
    for start_node, concept_id in concepts.items():
        pairs = set()
        for first in active.get(start_node, []):
            for second in active.get(first["end_node"], []):
                if second["id"] != first["id"]:
                    pairs.add((concepts[first["end_node"]], concepts[second["end_node"]]))
        two_back[concept_id] = pairs
    return {"counts": counts, "labels": dict(by_label), "two_back": two_back}


def said_in(quote: str, text: str) -> bool:
    """Whether the passage says the quote, allowing for white space and typographic quote marks."""
    def plain(s: str) -> str:
        table = {"‘": "'", "’": "'", "“": '"', "”": '"',
                 "‐": "-", "‑": "-", "–": "-", "—": "-"}
        return " ".join("".join(table.get(ch, ch) for ch in s).split())
    return bool(quote) and plain(quote) in plain(text)


def pinned_version() -> str:
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    found = re.search(r'name = "relate-db"\s+version = "([^"]+)"', lock)
    if not found:
        raise CheckError("uv.lock does not pin relate-db")
    return found.group(1)


def find_relate(given: str) -> str:
    if given:
        return shutil.which(given) or given
    local = ROOT / "work" / "relate-cli" / ("relate.exe" if os.name == "nt" else "relate")
    return str(local) if local.is_file() else (shutil.which("relate") or "")


def git_changes(store: Path) -> Optional[str]:
    """`git status --porcelain` for the store, or None if git cannot say."""
    try:
        done = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", str(store)],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def run_checks(report: Report, server: Server, version: str, facts: dict) -> None:
    sam = json.loads(SAM.read_text(encoding="utf-8"))

    # The handshake: initialize, then the notification that it is done, then tools/list.
    reply = server.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                          "clientInfo": {"name": "check_mcp", "version": "1"}})
    info = reply.get("result", {})
    report.check("initialize answers with a protocol version and a tools capability",
                 bool(info.get("protocolVersion")) and "tools" in info.get("capabilities", {}), str(reply)[:300])
    report.check(f"the server names itself relate-mcp {version}",
                 info.get("serverInfo", {}).get("name") == "relate-mcp"
                 and info.get("serverInfo", {}).get("version") == version, str(info.get("serverInfo")))
    server.notify("notifications/initialized")

    listed = server.request("tools/list").get("result", {}).get("tools", [])
    names = [t["name"] for t in listed]
    report.check("tools/list offers read_cypher and get_schema, and no write_cypher",
                 sorted(names) == ["get_schema", "read_cypher"], str(names))
    report.check("both tools say they only read",
                 all(t.get("annotations", {}).get("readOnlyHint") is True for t in listed))
    report.note("tools: " + ", ".join(names))

    # Read 1: the store's counts, the query `demo` prints first.
    counts = server.read(COUNTS_QUERY.read_text(encoding="utf-8"))[0]
    report.check("counts through read_cypher equal what graph.json holds", counts == facts["counts"],
                 f"server {counts}, snapshot {facts['counts']}")
    report.note(", ".join(f"{v} {k}" for k, v in counts.items()))

    schema_is_error, schema_text = server.call("get_schema", {"sample_size": 5})
    schema = json.loads(schema_text) if not schema_is_error else {}
    report.check("get_schema lists every label with its count",
                 {k: v.get("count") for k, v in schema.items()} == facts["labels"], schema_text[:200])

    # Read 2: what one concept needs two links back, and the book's words for each link.
    rows = server.read(TWO_BACK, {"id": ASKED})
    pairs = {(r["via"], r["twoBack"]) for r in rows}
    report.check(f"{ASKED} two links back through read_cypher equals the snapshot's",
                 pairs == facts["two_back"][ASKED] and len(pairs) > 0, f"server {sorted(pairs)}")
    heap = [r for r in rows if r["twoBack"] == "heap-property"]
    report.check("the heap property is two links back, through binary-heap",
                 [r["via"] for r in heap] == ["binary-heap"], str([r["via"] for r in heap]))
    said = True
    for r in heap:
        for quote, passage in ((r["quoteToVia"], r["passageToVia"]), (r["quoteToTwoBack"], r["passageToTwoBack"])):
            text = (server.read(PASSAGE_TEXT, {"id": passage}) or [{"text": ""}])[0]["text"]
            said = said and said_in(quote, text)
    report.check("each link's quote is in the passage it names", said and bool(heap))
    for r in rows:
        report.note(f"{ASKED} -> {r['via']} -> {r['twoBack']}")
    for r in heap:
        report.note(f'"{r["quoteToVia"]}" ({r["passageToVia"]})')
        report.note(f'"{r["quoteToTwoBack"]}" ({r["passageToTwoBack"]})')

    # Read 3: the trace back from Sam's last wrong answer, as `demo` runs it.
    last = server.read(LAST_WRONG, {"s": sam["id"]})
    report.check("Sam has a last wrong answer", len(last) == 1)
    trace = server.read(TRACE_QUERY.read_text(encoding="utf-8"),
                        {"student": sam["id"], "attempt": last[0]["id"], "asOf": last[0]["atMs"],
                         "excluded": [], "need": 2, "clear": 2})
    start = next((r for r in trace if r["hops"] == 0), {})
    top = trace[0] if trace else {}
    report.check(f"the trace starts at {ASKED}", start.get("id") == ASKED, str(start.get("id")))
    report.check(f"the trace's first suspect is {sam['gap']}, {GAP_HOPS} links back, the gap Sam was made with",
                 top.get("id") == sam["gap"] and top.get("verdict") == "suspect" and top.get("hops") == GAP_HOPS,
                 str({k: top.get(k) for k in ("id", "verdict", "hops")}))
    report.check("the chain runs from the question's concept to it",
                 top.get("chain", [None])[0] == ASKED and top.get("chain", [None])[-1] == sam["gap"],
                 str(top.get("chain")))
    report.note(f"{top.get('name')}: {top.get('hops')} links back, {top.get('fails')} wrong and "
                f"{top.get('passes')} right answers to its own questions, {top.get('hits')} wrong options "
                f"that show a misunderstanding of it, verdict {top.get('verdict')}")

    # Writes: all refused, and the count of concepts is what it was.
    refused, text = server.call("write_cypher", {"statement": "CREATE (:Concept {id: 'check-mcp-must-not-exist'})"})
    report.check("write_cypher is refused", refused and "unknown tool" in text, text[:200])
    report.note(f"write_cypher: {text}")
    for label, statement in WRITES_TO_READ_CYPHER:
        refused, text = server.call("read_cypher", {"statement": statement})
        report.check(f"{label}, sent to read_cypher, is refused", refused and bool(text), text[:200])
        report.note(f"{label}: {text}")
    after = server.read(CONCEPT_COUNT)[0]["concepts"]
    stray = server.read("MATCH (c:Concept {id: 'check-mcp-must-not-exist'}) RETURN c.id AS id")
    report.check("after the refused writes the store holds the same concepts and no new one",
                 after == facts["counts"]["concepts"] and not stray, f"{after} concepts, stray {stray}")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--relate", default="", help="the relate command (default: work/relate-cli/relate, else PATH)")
    parser.add_argument("--store", default=str(STORE), help="the store to serve (default: store/example)")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    store = Path(args.store).resolve()
    relate = find_relate(args.relate)
    if not relate or not Path(relate).is_file():
        print("relate not found: install it as the README's MCP section shows, or pass --relate PATH")
        return 2
    relate = os.path.abspath(relate)
    if not (store / "graph.json").is_file():
        print(f"no Relate store with a graph.json at {store}")
        return 2

    report = Report()
    env = dict(os.environ, DO_NOT_TRACK="1", RELATE_TELEMETRY="0")
    printed = subprocess.run([relate, "--version"], capture_output=True, text=True, env=env, timeout=60)
    version = printed.stdout.split("\n")[0].strip()
    try:
        pinned = pinned_version()
    except CheckError as error:
        print(f"FAIL  {error}")
        return 1
    print(f"relate: {relate}")
    print(f"store:  {store}")
    report.check(f"relate --version is Relate v{pinned}, the version uv.lock pins for relate-db",
                 version == f"Relate v{pinned}", version)

    before = fingerprint(store)
    facts = snapshot_facts(store)
    server = Server(relate, store)
    print("serve:  " + " ".join(server.command[1:]))
    try:
        run_checks(report, server, pinned, facts)
    except CheckError as error:
        report.check("the checks ran to the end", False, str(error))
    finally:
        status = server.close()
    report.check("the server stops with exit status 0 when stdin closes", status == 0, f"exit status {status}")
    report.check("stdout held nothing but JSON-RPC", not server.stray, str(server.stray[:3]))
    report.check("the server said it opened the store read-only",
                 any("opened the store read-only" in line for line in server.stderr))
    for line in server.stderr:
        report.note("stderr: " + line)

    after = fingerprint(store)
    report.check("the store's files are the same, byte for byte", after == before,
                 str(sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))))
    report.note(f"{len(after)} files, SHA-256 of graph.json {after.get('graph.json', '')[:16]}...")
    changes = git_changes(store)
    if changes is None:
        report.note("git could not say; the hashes above are the check")
    else:
        report.check("git status --porcelain on the store is empty", changes == "", changes)

    print()
    if report.failed:
        print(f"FAILED {len(report.failed)} of {report.passed + len(report.failed)} checks")
        return 1
    print(f"PASSED {report.passed} checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())

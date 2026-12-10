"""The page, served on this computer: `python -m studymapper serve`.

The page is static HTML and JavaScript in web/static/. It asks this server to run the named queries in
studymapper/queries/ on the store, opened read-only, and shows the text of each query beside its answer;
its console sends Cypher of the reader's own. Python's built-in ThreadingHTTPServer answers requests on
several threads, and every database call is handed to the Graph's one owner thread, because a Relate
connection has to stay on the thread that opened it. The server listens on 127.0.0.1 only.
"""

from __future__ import annotations

import json
import re
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Type
from urllib.parse import urlparse

import relate

from studymapper.graph import QUERY_DIR, Graph, query_text

STATIC_DIR = Path(__file__).resolve().parent / "static"
REPO_DIR = Path(__file__).resolve().parent.parent.parent
# Files outside web/static/ that the page reads: the invented student's settings, the link checks and the
# benchmark's figures.
DATA_FILES = {
    "/data/sam.json": REPO_DIR / "data" / "student" / "sam.json",
    "/data/review/links-1.json": REPO_DIR / "data" / "review" / "links-1.json",
    "/data/review/links-2.json": REPO_DIR / "data" / "review" / "links-2.json",
    "/data/review/recall-1.json": REPO_DIR / "data" / "review" / "recall-1.json",
    "/data/benchmark/results.json": REPO_DIR / "data" / "benchmark" / "results.json",
}
TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".cypher": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2", ".svg": "image/svg+xml",
}
QUERY_NAME = re.compile(r"^[a-z_]+$")
MAX_BODY = 1_000_000


def make_handler(graph: Graph, store_label: str) -> Type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "StudyMapper"

        def log_message(self, format: str, *args: Any) -> None:  # one quiet line per failed request only
            if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
                super().log_message(format, *args)

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value: Any, status: int = 200) -> None:
            body = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
            self._send(status, body, TYPES[".json"])

        def do_GET(self) -> None:  # noqa: N802 (the name http.server calls)
            path = urlparse(self.path).path
            if path == "/":
                path = "/index.html"
            if path == "/config.json":
                self._json({"engine": "python", "relate": relate.__version__, "store": store_label,
                            "readOnly": True})
                return
            if path.startswith("/queries/") and path.endswith(".cypher"):
                name = path[len("/queries/"):-len(".cypher")]
                file = QUERY_DIR / f"{name}.cypher"
                if QUERY_NAME.match(name) and file.is_file():
                    self._send(200, file.read_bytes(), TYPES[".cypher"])
                else:
                    self._send(404, b"No such query.", TYPES[".txt"])
                return
            if path == "/data/hero.json":
                # The first screen's picture. `build-site` writes this file into the page it builds; here it is
                # asked of the open store, in the same words, so the picture does not wait for the first query.
                from studymapper.export import hero_trace_of  # export.py imports this module, so not at the top

                try:
                    hero = hero_trace_of(graph)
                except (relate.Error, LookupError, ValueError):  # a store without the invented student's answers
                    self._send(404, b"This store has no trace for the first screen.", TYPES[".txt"])
                    return
                self._send(200, json.dumps(hero, ensure_ascii=False).encode("utf-8"), TYPES[".json"])
                return
            if path in DATA_FILES:
                self._send(200, DATA_FILES[path].read_bytes(), TYPES[".json"])
                return
            file = (STATIC_DIR / path.lstrip("/")).resolve()
            if STATIC_DIR in file.parents and file.is_file():
                self._send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))
                return
            self._send(404, b"Not found.", TYPES[".txt"])

        def do_POST(self) -> None:  # noqa: N802
            if urlparse(self.path).path != "/api/run":
                self._send(404, b"Not found.", TYPES[".txt"])
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._json({"error": "The request is too large."}, 413)
                return
            try:
                body: Any = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._json({"error": "The request is not JSON."}, 400)
                return
            if not isinstance(body, dict):
                self._json({"error": 'The request must be a JSON object, such as {"cypher": "RETURN 1"}.'}, 400)
                return
            params = body.get("params") or {}
            name: Optional[str] = body.get("name")
            if not isinstance(params, dict) or not (name is None or isinstance(name, str)):
                self._json({"error": '"params" must be a JSON object and "name" a string.'}, 400)
                return
            if name is not None:
                if not QUERY_NAME.match(name) or not (QUERY_DIR / f"{name}.cypher").is_file():
                    self._json({"error": f"No query named {name}."}, 404)
                    return
                cypher = query_text(name)
            else:
                cypher = str(body.get("cypher") or "")
            started = time.perf_counter()
            report: Dict[str, Any] = {}
            try:
                columns, rows = graph.run_table(cypher, params, report)
            except relate.Error as error:  # a Cypher error, a refused write or a timeout: the page shows it
                self._json({"error": str(error)})
                return
            ms = round(1000 * (time.perf_counter() - started), 2)
            self._json({"columns": columns, "rows": rows, "ms": ms, **report})

    return Handler


class Server(ThreadingHTTPServer):
    """The server ``serve`` runs: ThreadingHTTPServer with a longer queue of connections waiting.

    A browser opening the page asks for its scripts and styles on several connections at once.
    http.server lets 5 wait to be accepted, and Windows refuses the ones past that. When a script was
    among them the page stayed on "Relate is starting" for good, with no error. With 128, bursts of 20
    connections were all answered.
    """

    request_queue_size = 128


def make_server(graph: Graph, port: int, store_label: str) -> Server:
    """The server for one open store, on 127.0.0.1 only. Port 0 takes any free port."""
    return Server(("127.0.0.1", port), make_handler(graph, store_label))


def serve(store: Path, port: int = 8765, open_browser: bool = True, store_label: str = "store/example") -> None:
    """Open the store read-only and serve the page until Ctrl+C."""
    with Graph(store, read_only=True) as graph:
        server = make_server(graph, port, store_label)
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"StudyMapper is on {url}")
        print(f"Relate {relate.__version__}, embedded in this Python process, has {store_label} open read-only. "
              "Ctrl+C stops it.")
        if open_browser:
            threading.Timer(0.5, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()
        finally:
            server.server_close()

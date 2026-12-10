"""Every statement StudyMapper runs goes through a Graph.

A relate-db connection is thread-affine (the module's DB-API ``threadsafety`` is 1):
it has to be opened, used and closed on one thread. A Graph owns one worker thread and
runs every statement there, so any other thread, such as a web request handler, can
share it. Relate's Python guide gives the same pattern for a threaded server.
"""

from __future__ import annotations

import concurrent.futures
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple, TypeVar

import relate

PACKAGE_DIR = Path(__file__).resolve().parent
QUERY_DIR = PACKAGE_DIR / "queries"
SCHEMA_FILE = PACKAGE_DIR / "schema.cypher"

T = TypeVar("T")
Row = Dict[str, Any]


def query_text(name: str) -> str:
    """The Cypher in ``queries/<name>.cypher``, exactly as it runs."""
    return (QUERY_DIR / f"{name}.cypher").read_text(encoding="utf-8")


def split_statements(script: str) -> List[str]:
    """Split a .cypher script into statements.

    A statement ends with a semicolon at the end of a line, and lines that start with
    ``//`` are comments. The scripts in this package never end a line inside a string
    with a semicolon.
    """
    statements: List[str] = []
    current: List[str] = []
    for line in script.splitlines():
        if line.lstrip().startswith("//"):
            continue
        current.append(line)
        if line.rstrip().endswith(";"):
            statements.append("\n".join(current).strip()[:-1].rstrip())
            current = []
    tail = "\n".join(current).strip()
    if tail:
        statements.append(tail)
    return [s for s in statements if s]


class Graph:
    """One Relate store, opened and used on a private thread.

    ``read_only=True`` loads the store once and refuses every write; StudyMapper opens
    the committed example store this way, so running it never changes a file.
    """

    def __init__(self, path: "str | Path", *, read_only: bool = True, timeout_s: Optional[float] = 30.0) -> None:
        self.path = str(path)
        self.read_only = read_only
        self._worker = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")
        self._conn: Any = None
        try:
            self._call(self._open, timeout_s)
        except BaseException:
            self._worker.shutdown(wait=True)
            raise

    def _call(self, fn: Callable[..., T], *args: Any) -> T:
        """Run ``fn`` on the worker thread and wait for its result or its exception."""
        return self._worker.submit(fn, *args).result()

    def _open(self, timeout_s: Optional[float]) -> None:
        conn = relate.connect(self.path, read_only=self.read_only)
        if timeout_s:
            # A statement that runs longer raises relate.OperationalError; the connection stays usable.
            conn.statement_timeout = timeout_s
        self._conn = conn

    def run(self, cypher: str, params: Optional[Mapping[str, Any]] = None) -> List[Row]:
        """Run one statement; return its rows as plain dicts (nodes and links become dicts too)."""

        def work() -> List[Row]:
            cursor = self._conn.execute(cypher, dict(params) if params else None)
            return [row.to_dict() for row in cursor.fetchall()]

        return self._call(work)

    def run_named(self, name: str, params: Optional[Mapping[str, Any]] = None) -> List[Row]:
        """Run ``queries/<name>.cypher``."""
        return self.run(query_text(name), params)

    def run_table(self, cypher: str, params: Optional[Mapping[str, Any]] = None,
                  report: Optional[Dict[str, Any]] = None) -> Tuple[List[str], List[Row]]:
        """Run one statement; return its column names, even when there are no rows, and its rows.

        ``report``, if given, is filled with what else Relate says of the statement: ``stats``, ``notifications``
        and ``plan`` (None unless it was run with EXPLAIN or PROFILE).
        """

        def work() -> Tuple[List[str], List[Row]]:
            cursor = self._conn.execute(cypher, dict(params) if params else None)
            rows = [row.to_dict() for row in cursor.fetchall()]
            columns = [d[0] for d in cursor.description] if cursor.description else []
            if report is not None:
                summary = cursor.consume()
                report.update(stats=cursor.stats, notifications=summary.notifications, plan=summary.plan)
            return columns, rows

        return self._call(work)

    def run_script(self, script: str) -> int:
        """Run each statement of a script in order, each committed on its own. Returns the count."""
        statements = split_statements(script)

        def work() -> int:
            for statement in statements:
                self._conn.execute(statement)
            return len(statements)

        return self._call(work)

    def write(self, name: str, batches: Iterable[Mapping[str, Any]]) -> None:
        """Run ``queries/<name>.cypher`` once per parameter set, all in one transaction."""
        cypher = query_text(name)
        param_sets = [dict(p) for p in batches]

        def work() -> None:
            self._conn.autocommit = False
            try:
                for params in param_sets:
                    self._conn.execute(cypher, params)
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise
            finally:
                self._conn.autocommit = True

        self._call(work)

    def close(self) -> None:
        """Close the connection on its own thread (a writable store checkpoints), then stop the thread."""

        def work() -> None:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

        try:
            self._call(work)
        finally:
            self._worker.shutdown(wait=True)

    def __enter__(self) -> "Graph":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

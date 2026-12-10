"""The browser page's copy of the store, for Relate's WebAssembly build, and the folder GitHub Pages serves.

Relate's browser build keeps a store in memory and cannot open a directory store, so the page rebuilds
the example from an export: the schema's statements, then every node and relationship, written by
generic statements in batches. The export also carries the store's counts, taken here; the page counts
the same in its copy and shows no answers from a copy whose counts differ. Counts only: not each value,
nor which nodes a link joins. A test replays the export into an in-memory Relate and checks that the
page's queries give the same answers as the committed store; CI checks the browser build against Python.
"""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import relate

from studymapper.graph import QUERY_DIR, SCHEMA_FILE, Graph, split_statements
from studymapper.web.server import DATA_FILES, STATIC_DIR

BATCH = 2000
# What the page counts in its copy once it has rebuilt it, to compare with the same counts of the store.
# Each query answers rows of {name, count}.
CHECKS = {
    "nodes": "MATCH (n) RETURN labels(n)[0] AS name, count(*) AS count",
    "relationships": "MATCH (a)-[r]->(b) RETURN labels(a)[0] + ' ' + type(r) + ' ' + labels(b)[0] AS name, "
                     "count(*) AS count",
    "links": "MATCH ()-[r:REQUIRES]->() RETURN 'REQUIRES ' + r.status AS name, count(*) AS count",
    "rules": "SHOW CONSTRAINTS YIELD name RETURN 'rules' AS name, count(*) AS count",
}


def _chunks(rows: List[Any], size: int = BATCH) -> List[List[Any]]:
    return [rows[i:i + size] for i in range(0, len(rows), size)] or [[]]


def export_store(store: Path) -> Dict[str, Any]:
    """Every statement, with its parameters, that rebuilds ``store`` in an empty Relate, in order, and
    what the rebuilt store should hold. A statement that writes data returns ``made``, how many rows it
    wrote: a row whose MATCH finds nothing is dropped without an error."""
    with Graph(store, read_only=True) as graph:
        checks = [{"what": what, "q": q, "counts": {row["name"]: row["count"] for row in graph.run(q)}}
                  for what, q in CHECKS.items()]
        nodes = graph.run("MATCH (n) RETURN labels(n) AS labels, properties(n) AS props")
        links = graph.run("MATCH (a)-[r]->(b) RETURN labels(a) AS fromLabels, a.id AS fromId, type(r) AS type, "
                          "properties(r) AS props, labels(b) AS toLabels, b.id AS toId")
        counts = graph.run_named("counts")[0]
    steps: List[Dict[str, Any]] = [{"q": s} for s in split_statements(SCHEMA_FILE.read_text(encoding="utf-8"))]

    by_label: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        if len(node["labels"]) != 1 or "id" not in node["props"]:
            raise ValueError(f"cannot export a node with labels {node['labels']} and no single id")
        by_label[node["labels"][0]].append(node["props"])
    for label in sorted(by_label):
        rows = sorted(by_label[label], key=lambda p: p["id"])
        keys = sorted({k for p in rows for k in p})
        statement = (f"UNWIND $rows AS r CREATE (:{label} {{{', '.join(f'{k}: r.{k}' for k in keys)}}}) "
                     "RETURN count(*) AS made")
        steps += [{"q": statement, "p": {"rows": chunk}, "of": label} for chunk in _chunks(rows)]

    by_type: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for link in links:
        by_type[(link["fromLabels"][0], link["type"], link["toLabels"][0])].append(
            {"a": link["fromId"], "b": link["toId"], "p": link["props"]})
    for (source, kind, target) in sorted(by_type):
        rows = sorted(by_type[(source, kind, target)], key=lambda r: (r["a"], r["b"], json.dumps(r["p"], sort_keys=True)))
        keys = sorted({k for r in rows for k in r["p"]})
        props = f" {{{', '.join(f'{k}: r.p.{k}' for k in keys)}}}" if keys else ""
        statement = (f"UNWIND $rows AS r MATCH (a:{source} {{id: r.a}}), (b:{target} {{id: r.b}}) "
                     f"CREATE (a)-[:{kind}{props}]->(b) RETURN count(*) AS made")
        steps += [{"q": statement, "p": {"rows": chunk}, "of": kind} for chunk in _chunks(rows)]
    return {"about": "The example store, as statements that rebuild it in an empty Relate. Made by "
                     "`python -m studymapper build-site` from store/example; do not edit.",
            "relate": relate.__version__, "counts": counts, "checks": checks, "steps": steps}


def replay(export: Dict[str, Any]) -> Any:
    """An in-memory Relate connection holding the exported store (the browser does the same in JavaScript)."""
    conn = relate.connect(":memory:")
    for step in export["steps"]:
        conn.execute(step["q"], step.get("p"))
    return conn


def hero_trace(store: Path) -> Dict[str, Any]:
    """What the page's first screen draws while Relate starts in the tab: trace.cypher's rows for the invented
    student's last wrong answer, counted up to their last answer, with the parameters the page's trace view
    gives it (trace.js), and the words of the option the student chose, which the first screen quotes.
    Each row is as the query returns it, less ``links``: the book's words for every link
    are long, and ``chain`` already names the links in order. The tab runs the same query once Relate is
    ready, and the page compares the two."""
    with Graph(store, read_only=True) as graph:
        return hero_trace_of(graph)


def hero_trace_of(graph: Graph) -> Dict[str, Any]:
    """The same, from a graph that is already open. ``serve`` answers data/hero.json with it from the store it
    holds, so that the first screen has its picture there too before the page's first query comes back."""
    from studymapper import student
    from studymapper.benchmark import CLEAR, NEED

    sam = student.settings()
    answers = graph.run_named("answers", {"student": sam["id"]})  # newest first
    last = next((a for a in answers if not a["correct"]), answers[0])
    params = {"student": sam["id"], "attempt": last["attempt"], "asOf": max(a["atMs"] for a in answers),
              "excluded": [], "need": NEED, "clear": CLEAR}
    rows = graph.run_named("trace", params)
    return {"about": "The trace of the invented student's last wrong answer, as queries/trace.cypher answers "
                     "it on the store. `python -m studymapper build-site` writes it into the page it builds, "
                     "and `serve` answers it from the store it has open. The first screen draws from it while "
                     "Relate starts; the page then runs the same query and compares. Do not edit.",
            "student": {"id": sam["id"], "name": sam["name"]},
            "answer": {"attempt": last["attempt"], "atMs": last["atMs"], "chose": last["chose"]},
            "params": params,
            "rows": [{key: value for key, value in row.items() if key != "links"} for row in rows]}


def build_site(store: Path, wasm_package: Path, out: Path) -> Path:
    """The folder GitHub Pages serves: the page, the queries, the data it reads, the export and Relate's browser build."""
    from studymapper.build import WORK_DIR
    from studymapper.outputs import checked_output

    out = checked_output(out, store)  # before anything is removed or written
    if out.exists():
        if WORK_DIR.resolve() not in out.parents:
            raise SystemExit(f"Refusing to overwrite {out}: build into a new folder or one under work/.")
        shutil.rmtree(out)
    shutil.copytree(STATIC_DIR, out)
    shutil.copytree(QUERY_DIR, out / "queries", ignore=shutil.ignore_patterns("write_*"))
    for served, source in DATA_FILES.items():
        target = out / served.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (out / "data" / "store.json").write_text(json.dumps(export_store(store), ensure_ascii=False), encoding="utf-8")
    (out / "data" / "hero.json").write_text(json.dumps(hero_trace(store), ensure_ascii=False), encoding="utf-8")
    relate_dir = out / "relate"
    relate_dir.mkdir()
    for name in ("relate.js", "relate_bg.wasm", "trap.js", "README.md", "package.json"):
        shutil.copyfile(wasm_package / name, relate_dir / name)
    if (wasm_package / "snippets").is_dir():
        shutil.copytree(wasm_package / "snippets", relate_dir / "snippets")
    version = json.loads((wasm_package / "package.json").read_text(encoding="utf-8"))["version"]
    (out / "config.json").write_text(json.dumps({"engine": "wasm", "relate": version, "store": "store/example"}),
                                     encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return out

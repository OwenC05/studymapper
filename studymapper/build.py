"""Rebuild the example store from the files under data/, with no model call and no key."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Dict

from studymapper import extract
from studymapper.graph import SCHEMA_FILE, Graph
from studymapper.ingest import load_course, read_course
from studymapper.model import RECORDINGS_DIR

REPO_DIR = Path(__file__).resolve().parent.parent
SOURCES_DIR = REPO_DIR / "data" / "sources"
EXAMPLE_STORE = REPO_DIR / "store" / "example"
WORK_DIR = REPO_DIR / "work"


def load_map(graph: Graph, cmap: extract.ConceptMap) -> None:
    """Write the concepts and prerequisite links (queries/write_concepts, write_links), in one transaction each."""
    concepts, links = extract.as_rows(cmap)
    graph.write("write_concepts", [{"concepts": concepts}])
    graph.write("write_links", [{"links": links}])


def build_example(out: Path) -> Dict[str, Any]:
    """Build a new store at ``out`` (a new folder, or one under work/) and return its counts."""
    course = read_course(SOURCES_DIR)
    # The concept map comes from the recorded model answers, replayed and checked again here.
    # It is worked out before the store is touched, so a missing recording leaves no half-built store.
    cmap = None
    if (RECORDINGS_DIR / "concepts").is_dir():
        cmap = extract.build_map(course, client=None, log=lambda *_: None)

    out = out.resolve()
    if out.exists():
        if WORK_DIR.resolve() not in out.parents:
            raise SystemExit(f"Refusing to overwrite {out}: build into a new folder or one under work/.")
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    # A store's codec is fixed when it is created. JSON keeps the committed store readable,
    # and a changed fact shows up in a diff of store/example/graph.json.
    os.environ["RELATE_SNAPSHOT_FORMAT"] = "json"

    with Graph(out, read_only=False) as graph:
        graph.run_script(SCHEMA_FILE.read_text(encoding="utf-8"))
        load_course(graph, course)
        if cmap is not None:
            load_map(graph, cmap)
        counts = graph.run_named("counts")[0]
    return counts


def replace_example(built: Path) -> None:
    """Put a freshly built store in place as store/example."""
    if EXAMPLE_STORE.exists():
        shutil.rmtree(EXAMPLE_STORE)
    EXAMPLE_STORE.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(built), str(EXAMPLE_STORE))

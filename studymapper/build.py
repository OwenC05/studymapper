"""Rebuild the example store from the files under data/, with no model call and no key."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Dict

from studymapper import extract, questions, student
from studymapper.graph import SCHEMA_FILE, Graph
from studymapper.ingest import load_course, read_course
from studymapper.model import RECORDINGS_DIR
from studymapper.outputs import checked_output

REPO_DIR = Path(__file__).resolve().parent.parent
SOURCES_DIR = REPO_DIR / "data" / "sources"
EXAMPLE_STORE = REPO_DIR / "store" / "example"
WORK_DIR = REPO_DIR / "work"


def load_map(graph: Graph, cmap: extract.ConceptMap) -> None:
    """Write the concepts, prerequisite links, other relations and passing mentions, one transaction each."""
    rows = extract.as_rows(cmap)
    for name in ("concepts", "links", "relations", "mentions"):
        graph.write(f"write_{name}", [{name: rows[name]}])


def load_questions(graph: Graph, qset: questions.QuestionSet) -> None:
    """Write the questions, their options, the misunderstandings behind the wrong ones, and the key points."""
    rows = questions.as_rows(qset)
    for name in ("questions", "options", "misconceptions", "points"):
        graph.write(f"write_{name}", [{name: rows[name]}])


def load_student(graph: Graph, record: Dict[str, Any]) -> None:
    """Write an invented student, their sessions and their answers."""
    graph.write("write_student", [{"student": record["student"], "sessions": record["sessions"]}])
    graph.write("write_attempts", [{"attempts": record["attempts"]}])


def build_example(out: Path) -> Dict[str, Any]:
    """Build a new store at ``out`` (a new folder, or one under work/) and return its counts."""
    out = checked_output(out)  # never the committed store, a folder inside it, or a folder that holds it
    course = read_course(SOURCES_DIR)
    # The concept map and the questions come from the recorded model answers, replayed and checked again
    # here, and the invented student from a seeded script. All of it is worked out before the store is
    # touched, so a missing recording leaves no half-built store.
    cmap = qset = sam = None
    if (RECORDINGS_DIR / "concepts").is_dir():
        cmap = extract.build_map(course, client=None, log=lambda *_: None)
    if cmap is not None and (RECORDINGS_DIR / "questions").is_dir():
        qset = questions.build_questions(course, cmap, client=None, log=lambda *_: None)
        sam = student.invent(cmap, qset)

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
        if qset is not None and sam is not None:
            load_questions(graph, qset)
            load_student(graph, sam)
        counts = graph.run_named("counts")[0]
    return counts


def replace_example(built: Path) -> None:
    """Put a freshly built store in place as store/example."""
    if EXAMPLE_STORE.exists():
        shutil.rmtree(EXAMPLE_STORE)
    EXAMPLE_STORE.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(built), str(EXAMPLE_STORE))

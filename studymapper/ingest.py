"""Material in, course out: cut text into modules and passages, and write them to the graph.

The example course is the Markdown under data/sources/. ``course.json`` lists the modules in
order and the books they come from. Each module file has one ``# `` title and then one passage
per ``## `` heading. In the example, each heading is followed by a line
``<!-- passage <id> <locator> -->`` that gives the passage a stable id and says where it is in
the original book. Pasted text without those lines works too: its passages are numbered in order.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from studymapper.graph import Graph

_MARK = re.compile(r"^<!--\s*passage\s+(\S+)\s+(\S+)\s*-->$")
_FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass
class Passage:
    id: str
    heading: str
    text: str
    position: int
    locator: str


@dataclass
class Module:
    id: str
    title: str
    position: int
    book: str = ""
    source_url: str = ""
    licence: str = ""
    attribution: str = ""
    passages: List[Passage] = field(default_factory=list)


@dataclass
class Course:
    id: str
    title: str
    attribution: str
    modules: List[Module]

    def passages(self) -> List[Passage]:
        return [p for m in self.modules for p in m.passages]


def cut_module(text: str, module_id: str, locator: str = "") -> Tuple[str, List[Passage]]:
    """Return a module's title and its passages, in order.

    The first ``# `` line is the title. Each ``## `` line starts a passage; an optional
    ``<!-- passage <id> <locator> -->`` line right after it names the passage. Headings
    inside fenced code blocks are ignored.
    """
    title = ""
    passages: List[Passage] = []
    heading: Optional[str] = None
    mark: Optional[Tuple[str, str]] = None
    body: List[str] = []
    in_fence = False

    def finish() -> None:
        if heading is None:
            return
        position = len(passages) + 1
        pid, where = mark if mark else (f"{module_id}-{position:02d}", f"{locator or module_id}#{position}")
        content = re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in body)).strip()
        if not content:
            raise ValueError(f"{module_id}: the passage under '{heading}' is empty")
        passages.append(Passage(pid, heading, content, position, where))

    for line in text.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            if line.startswith("# ") and not title and heading is None:
                title = line[2:].strip()
                continue
            if line.startswith("## "):
                finish()
                heading, mark, body = line[3:].strip(), None, []
                continue
            found = _MARK.match(line.strip())
            if found and heading is not None and mark is None and not "".join(body).strip():
                mark = (found.group(1), found.group(2))
                continue
        if heading is not None:
            body.append(line)
    finish()
    return title, passages


def _attribution(book: Dict[str, Any]) -> str:
    parts = [book.get("title", ""), book.get("edition", ""), "by " + book["author"] if book.get("author") else "",
             book.get("url", ""), book.get("licence", "")]
    return ", ".join(p for p in parts if p)


def read_course(sources_dir: Path) -> Course:
    """Read ``course.json`` and its module files. Raises ValueError on a malformed course."""
    spec = json.loads((sources_dir / "course.json").read_text(encoding="utf-8"))
    books: Dict[str, Dict[str, Any]] = spec.get("books", {})
    modules: List[Module] = []
    for entry in sorted(spec["modules"], key=lambda m: m["position"]):
        book = books.get(entry.get("book", ""), {})
        text = (sources_dir / entry["file"]).read_text(encoding="utf-8")
        title, passages = cut_module(text, entry["id"], entry.get("url", ""))
        if not passages:
            raise ValueError(f"{entry['file']}: no passages (no '## ' headings)")
        modules.append(Module(
            id=entry["id"], title=entry.get("title") or title, position=entry["position"],
            book=entry.get("book", ""), source_url=entry.get("url", ""), licence=book.get("licence", ""),
            attribution=_attribution(book), passages=passages,
        ))
    course = Course(spec["id"], spec["title"], "; ".join(_attribution(b) for b in books.values()), modules)
    seen: Dict[str, str] = {}
    for module in course.modules:
        for passage in module.passages:
            if passage.id in seen:
                raise ValueError(f"passage id {passage.id} is used in both {seen[passage.id]} and {module.id}")
            seen[passage.id] = module.id
    return course


def load_course(graph: Graph, course: Course) -> None:
    """Write the course, its modules and their passages (queries/write_course, write_passages)."""
    graph.write("write_course", [{
        "course": {"id": course.id, "title": course.title, "attribution": course.attribution},
        "modules": [
            {"id": m.id, "title": m.title, "position": m.position, "book": m.book,
             "sourceUrl": m.source_url, "licence": m.licence, "attribution": m.attribution}
            for m in course.modules
        ],
    }])
    graph.write("write_passages", [
        {"moduleId": m.id,
         "passages": [{"id": p.id, "heading": p.heading, "text": p.text, "position": p.position,
                       "locator": p.locator} for p in m.passages]}
        for m in course.modules
    ])


# Quotes. A link the model proposes is kept only if its quote is found word for word in the
# passage it names. Whitespace, typographic quote marks and dash widths may differ; the words
# may not. What is stored is the passage's own text, so the stored quote is always verbatim.

_EQUIVALENT = {
    "'": "['‘’]", "‘": "['‘’]", "’": "['‘’]",
    '"': "[\"“”]", "“": "[\"“”]", "”": "[\"“”]",
    "-": "[-‐‑–—]", "–": "[-‐‑–—]", "—": "[-‐‑–—]",
}


def find_quote(passage_text: str, quote: str) -> Optional[str]:
    """The span of ``passage_text`` that says ``quote``, or None if the passage does not say it."""
    words = quote.split()
    if not words:
        return None
    pattern = r"\s+".join("".join(_EQUIVALENT.get(ch, re.escape(ch)) for ch in word) for word in words)
    found = re.search(pattern, passage_text)
    return found.group(0) if found else None

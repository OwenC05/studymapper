"""From passages to a concept map: the model proposes, code decides what is kept.

Step 1, concepts: for each module in course order, the model lists the concepts the module
introduces, given the concepts introduced before it. Each comes with the passage that introduces
it and a quote from that passage.

Step 2, prerequisites: for each concept, the model chooses which earlier concepts its passages
rely on. It can only choose from the concepts introduced before this one (a closed list), and
must quote the words that show the reliance. Free extraction of prerequisite links scored badly
in the one published benchmark on this subject, which is why the choice is closed.

Code then keeps only what checks out: a quote must be found word for word in the passage it
names, and an id must be one the model was offered. Concepts are numbered in the order the course
introduces them, and a link always points from a concept to one numbered before it, so the
extracted links cannot form a cycle.
"""

from __future__ import annotations

import concurrent.futures
import json
import random
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from studymapper import model
from studymapper.ingest import Course, Module, Passage, find_quote

REVIEW_FILE = model.REPO_DIR / "data" / "review" / "links.json"
_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

CONCEPTS_SYSTEM = (
    "You build the concept map of a course from its textbook passages. A concept is an idea a "
    "student has to understand to answer a quiz question on this material: a data structure, an "
    "interface, an operation, an algorithm, or a property or kind of analysis. Work only from the "
    "passages you are given, and copy quotes exactly."
)

CONCEPTS_TASK = """List the concepts this module introduces: the ideas it defines or explains for the first time in this course. Choose the grain of a quiz question: a whole data structure or algorithm, or an idea a question could test on its own (such as amortized resizing or the heap property). Leave out passing mentions, notation, details of code, and the concepts listed above. Most modules introduce between 4 and 10.

For each concept give: an id made of lowercase words joined by hyphens (for example binary-heap); a short name; a one-sentence summary in plain words; the id of the passage that introduces it; and a quote, one sentence or less, copied exactly, character for character, from that passage, that defines or introduces it."""

PREREQUISITES_SYSTEM = (
    "You map prerequisites in a course's concept map. For one concept, you choose which earlier "
    "concepts its passages rely on, from a list you are given. A link must be visible in the text "
    "itself. Copy quotes exactly."
)

PREREQUISITES_TASK = """Choose the earlier concepts that these passages rely on: someone who did not understand that concept could not follow these passages. Choose only what the text shows, through what it says or the operations it uses; do not add links from general knowledge.

For each give: the earlier concept's id; the kind, "uses" if this concept is built from it, runs on it or calls it, or "assumes" if the text only takes familiarity with it for granted; the id of the passage the quote comes from; and a quote, one sentence or less, copied exactly, character for character, from that passage, that shows the reliance.

Most concepts have between one and four; some have none."""


@dataclass
class Concept:
    id: str
    name: str
    summary: str
    module_id: str
    passage_id: str
    quote: Optional[str]  # the passage's own words, or None if the proposed quote was not found
    position: int  # order of introduction in the course, from 1


@dataclass
class Link:
    source: str  # the later concept, which requires...
    target: str  # ...this earlier one
    kind: str  # "uses" or "assumes"
    passage_id: str
    quote: str  # the passage's own words
    origin: str = "extracted"  # extracted, reviewed or student
    status: str = "active"  # active or rejected


@dataclass
class ConceptMap:
    concepts: List[Concept] = field(default_factory=list)
    links: List[Link] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)  # what code refused, and why


def _passage_block(passage: Passage) -> List[str]:
    return [f'<passage id="{passage.id}" heading="{passage.heading}">', passage.text, "</passage>", ""]


def _concept_line(concept: Concept) -> str:
    return f"- {concept.id}: {concept.name}. {concept.summary}"


def concepts_request(course: Course, module: Module, earlier: List[Concept]) -> model.Request:
    lines = [f"Course: {course.title}", ""]
    if earlier:
        lines.append("Concepts already introduced in earlier modules (do not list these again):")
        lines += [_concept_line(c) for c in earlier]
    else:
        lines.append("This is the first module: no concepts have been introduced yet.")
    lines += ["", f"Module {module.position}: {module.title}. Its passages, in order:", ""]
    for passage in module.passages:
        lines += _passage_block(passage)
    lines.append(CONCEPTS_TASK)
    schema = {
        "type": "object",
        "properties": {"concepts": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "name": {"type": "string"},
                "summary": {"type": "string"},
                "passageId": {"type": "string", "enum": [p.id for p in module.passages]},
                "quote": {"type": "string"},
            },
            "required": ["id", "name", "summary", "passageId", "quote"],
            "additionalProperties": False,
        }}},
        "required": ["concepts"],
        "additionalProperties": False,
    }
    return model.Request("concepts", module.id, CONCEPTS_SYSTEM, "\n".join(lines), schema)


def span(module: Module, concept: Concept, introducing: Dict[str, int]) -> List[Passage]:
    """The passages that teach a concept: its own, then the next ones until another concept is introduced (at most 3)."""
    ids = [p.id for p in module.passages]
    start = ids.index(concept.passage_id)
    out = [module.passages[start]]
    for passage in module.passages[start + 1:start + 3]:
        if introducing.get(passage.id):
            break
        out.append(passage)
    return out


def prerequisites_request(course: Course, concept: Concept, passages: List[Passage],
                          candidates: List[Concept]) -> model.Request:
    lines = [f"Course: {course.title}", "", f"Concept: {concept.name} ({concept.id}). {concept.summary}",
             "", "The passages that teach it:", ""]
    for passage in passages:
        lines += _passage_block(passage)
    lines.append("Concepts introduced earlier in the course (the only ones you may choose):")
    lines += [_concept_line(c) for c in candidates]
    lines += ["", PREREQUISITES_TASK]
    schema = {
        "type": "object",
        "properties": {"prerequisites": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "enum": [c.id for c in candidates]},
                "kind": {"type": "string", "enum": ["uses", "assumes"]},
                "passageId": {"type": "string", "enum": [p.id for p in passages]},
                "quote": {"type": "string"},
            },
            "required": ["id", "kind", "passageId", "quote"],
            "additionalProperties": False,
        }}},
        "required": ["prerequisites"],
        "additionalProperties": False,
    }
    return model.Request("prerequisites", concept.id, PREREQUISITES_SYSTEM, "\n".join(lines), schema)


def build_map(course: Course, client: Optional[Any] = None, root: Path = model.RECORDINGS_DIR,
              workers: int = 4, log=print) -> ConceptMap:
    """Run (with a client) or replay (without one) both steps and apply the checks."""
    result = ConceptMap()
    passages = {p.id: p for p in course.passages()}
    asked: List[str] = []  # requests that had no current recording, so went to the model

    def ask(request: model.Request) -> Dict[str, Any]:
        if client is not None and not model.is_recorded(request, root):
            asked.append(f"{request.job}/{request.key}")
        return model.answer(request, client, root)

    # Step 1, one module at a time: each request lists the concepts introduced before it.
    for module in course.modules:
        request = concepts_request(course, module, list(result.concepts))
        output = ask(request)
        for proposal in output["concepts"]:
            cid = proposal["id"].strip()
            if not _ID.match(cid):
                result.notes.append(f"concept '{cid}' in {module.id}: refused, not a valid id")
                continue
            if any(c.id == cid for c in result.concepts):
                result.notes.append(f"concept '{cid}' in {module.id}: refused, already introduced")
                continue
            passage = passages[proposal["passageId"]]
            quote = find_quote(passage.text, proposal["quote"])
            if quote is None:
                result.notes.append(f"concept '{cid}': its quote is not in {passage.id}, kept without a quote")
            result.concepts.append(Concept(cid, proposal["name"].strip(), proposal["summary"].strip(),
                                           module.id, passage.id, quote, 0))
        log(f"  concepts  {module.id}: {sum(1 for c in result.concepts if c.module_id == module.id)}")

    # Order of introduction: by passage position in the course, then by the model's order.
    order = {p.id: i for i, p in enumerate(course.passages())}
    result.concepts.sort(key=lambda c: order[c.passage_id])  # stable sort keeps the model's order
    for i, concept in enumerate(result.concepts, start=1):
        concept.position = i
    introducing: Dict[str, int] = {}
    for concept in result.concepts:
        introducing[concept.passage_id] = introducing.get(concept.passage_id, 0) + 1
    modules = {m.id: m for m in course.modules}

    # Step 2, one concept at a time, independent of each other, so several run at once.
    # The candidates are the concepts numbered before this one.
    jobs: List[Tuple[Concept, List[Passage], List[Concept], model.Request]] = []
    for concept in result.concepts:
        candidates = result.concepts[:concept.position - 1]
        if not candidates:
            continue
        taught_by = span(modules[concept.module_id], concept, introducing)
        jobs.append((concept, taught_by, candidates, prerequisites_request(course, concept, taught_by, candidates)))

    def run(job):
        return job, ask(job[3])

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        answers = dict((job[0].id, out) for job, out in pool.map(run, jobs))
    total = len(course.modules) + len(jobs)
    log(f"  model answers: {total}, of which {len(asked)} new and {total - len(asked)} replayed from {root}")
    for concept, taught_by, candidates, _ in jobs:
        allowed = {c.id for c in candidates}
        shown = {p.id: p for p in taught_by}
        seen = set()
        for proposal in answers[concept.id]["prerequisites"]:
            target, where = proposal["id"], proposal["passageId"]
            label = f"{concept.id} -> {target}"
            if target not in allowed or where not in shown:
                result.notes.append(f"link {label}: refused, outside the list it was offered")
                continue
            if target in seen:
                continue
            quote = find_quote(shown[where].text, proposal["quote"])
            if quote is None:
                result.notes.append(f"link {label}: refused, its quote is not in {where}")
                continue
            seen.add(target)
            result.links.append(Link(concept.id, target, proposal["kind"], where, quote))
    log(f"  prerequisite links kept: {len(result.links)}; refused or changed by code: {len(result.notes)}")
    apply_review(result)
    return result


def apply_review(result: ConceptMap, path: Path = REVIEW_FILE) -> None:
    """A person's verdicts: a wrong link is kept but rejected, so the walk no longer follows it."""
    if not path.is_file():
        return
    verdicts = {(v["from"], v["to"]): v["verdict"] for v in json.loads(path.read_text(encoding="utf-8"))["links"]}
    for link in result.links:
        verdict = verdicts.get((link.source, link.target))
        if verdict is None:
            continue
        link.origin = "reviewed"
        if verdict == "wrong":
            link.status = "rejected"


def review_sample(links: List[Link], size: int = 40, seed: int = 20261206) -> List[Link]:
    """A reproducible random sample of links for a person to check by hand."""
    ordered = sorted(links, key=lambda l: (l.source, l.target))
    return random.Random(seed).sample(ordered, min(size, len(ordered)))


def as_rows(result: ConceptMap) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Parameters for queries/write_concepts and write_links."""
    concepts = [{"id": c.id, "name": c.name, "summary": c.summary, "passageId": c.passage_id,
                 "quote": c.quote, "position": c.position} for c in result.concepts]
    links = [{"from": l.source, "to": l.target, "kind": l.kind, "origin": l.origin, "status": l.status,
              "quote": l.quote, "passageId": l.passage_id} for l in result.links]
    return concepts, links


def to_json(result: ConceptMap) -> str:
    return json.dumps({"concepts": [asdict(c) for c in result.concepts],
                       "links": [asdict(l) for l in result.links],
                       "notes": result.notes}, indent=2, ensure_ascii=False)

"""From passages to a concept map: the model proposes, code decides what is kept.

Step 1, concepts: for each module in course order, the model lists the concepts the module
introduces, given the concepts introduced before it. Each comes with the passage that introduces
it and a quote from that passage.

Step 2, prerequisites: for each concept, the model chooses which earlier concepts a student must
already understand to follow its passages. It can only choose from the concepts introduced before
this one (a closed list), and must quote the words that show the reliance. Free extraction of
prerequisite links scored badly in the one published benchmark on this subject, which is why the
choice is closed. These REQUIRES links are the only ones the trace back follows.

Step 3, other relations: asked separately, with the same material, the model says how the passages
connect the concept to earlier ones: a part, a kind, an example, a contrast, what it is analysed
with, what follows from it, other connections in the text's own words, or a passing mention. Each
kind is stored in one direction. Kept apart from step 2 because folding the prerequisite question
into a relation type lost right links when tried. Each prerequisite link records what step 3 calls
the same pair; where that is an example, a contrast, a passing mention, an analysis-only need or
the reverse dependency, the link is contested: still in use, and flagged to be checked.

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
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from studymapper import model
from studymapper.ingest import Course, Module, Passage, find_quote

# The checks of a random sample of links, oldest first: links-1 checked the map the first prompt made,
# links-2 the map the stricter prompt made. Each verdict applies to its link while the link is in the map.
REVIEW_DIR = model.REPO_DIR / "data" / "review"
REVIEW_FILES = (REVIEW_DIR / "links-1.json", REVIEW_DIR / "links-2.json")
_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

CONCEPTS_SYSTEM = (
    "You build the concept map of a course from its textbook passages. A concept is an idea a "
    "student has to understand to answer a quiz question on this material: a data structure, an "
    "interface, an operation, an algorithm, or a property or kind of analysis. Work only from the "
    "passages you are given, and copy quotes exactly."
)

CONCEPTS_TASK = """List the concepts this module introduces: the ideas it defines or explains for the first time in this course. Choose the grain of a quiz question: a whole data structure or algorithm, or an idea a question could test on its own (such as amortized resizing or the heap property). Leave out passing mentions, notation, details of code, and the concepts listed above. Most modules introduce between 4 and 10.

For each concept give: an id made of lowercase words joined by hyphens (for example binary-heap); a short name; a one-sentence summary in plain words; the id of the passage that introduces it; and a quote, one sentence or less, copied exactly, character for character, from that passage, that defines or introduces it."""

# The stricter prompt (second version). The first asked which earlier concepts the passages "rely on";
# a check of 40 of its links found 10 wrong, and they failed in the ways the exclusions below name.
# On the same concepts this prompt kept 1 of those 10 and 28 of the 30 right links, while the first
# prompt, asked again, kept 9 of the 10: the errors came from the prompt, not from chance.
PREREQUISITES_SYSTEM = (
    "You map prerequisites in a course's concept map. For one concept, you choose which earlier "
    "concepts a student must already understand to follow its passages, from a list you are given. "
    "A link must be visible in the text itself. Copy quotes exactly."
)

PREREQUISITES_TASK = """Choose the earlier concepts that a student must already understand to follow this concept as these passages present it: this concept is defined in terms of it, is built from it or calls it, or the passages rely on it without explaining it again. If this concept is itself an analysis or a proof, what the argument uses counts.

Leave an earlier concept out when any of these holds:
- it appears only in passing: a comparison, a contrast, one example among others, an aside, a note on history, or a pointer to another chapter, and this concept can be understood without it;
- the dependency runs the other way: it builds on this concept, or a fact about it follows from this concept;
- only something else in these passages needs it, such as an analysis, a proof or a remark, and not this concept as named and summarised;
- the two are related, but neither needs the other.

Choose only what the text shows; do not add links from general knowledge. When in doubt, leave it out. A concept may have none.

For each give: the earlier concept's id; the kind, "uses" if this concept is built from it, runs on it or calls it, or "assumes" if the text only takes familiarity with it for granted; the id of the passage the quote comes from; and a quote, one sentence or less, copied exactly, character for character, from that passage, that shows the reliance."""

RELATIONS_SYSTEM = (
    "You map how the ideas in a course relate. For one concept, you say how its passages connect it "
    "to earlier concepts, from a list you are given, and what kind of connection each is. A "
    "connection must be visible in the text itself. Copy quotes exactly."
)


class Choice(NamedTuple):
    """One kind of connection the model may name, read from this concept to an earlier one."""

    meaning: str
    stored: Optional[str]  # the relationship type kept, or None when a prerequisite link covers it
    forward: bool = True  # stored from this concept to the earlier one, or (False) the other way


# Each kind is kept in one direction only: a part, a kind and an example point to the whole, the
# general idea and the idea illustrated, so no fact is stored twice under two names.
RELATION_CHOICES: Dict[str, Choice] = {
    "builds_on": Choice("this concept is defined in terms of the earlier one, is built from it, calls or "
                        "runs on it, or analyses or proves something about it", None),
    "part_of": Choice("this concept is a part, step or operation of the earlier one", "PART_OF"),
    "kind_of": Choice("this concept is a kind, special case or refinement of the earlier one", "KIND_OF"),
    "generalizes": Choice("the earlier concept is a kind or special case of this one", "KIND_OF", False),
    "example_of": Choice("this concept is an example or instance that illustrates the earlier one", "EXAMPLE_OF"),
    "illustrated_by": Choice("the earlier concept appears in these passages as an example or instance of this one",
                             "EXAMPLE_OF", False),
    "contrasts_with": Choice("the passages compare or contrast the two, or set them side by side as different "
                             "ways to do the same job", "CONTRASTS_WITH"),
    "analysed_with": Choice("the earlier concept is needed only to analyse this one, such as its running time or "
                            "correctness, not to define it or run it", "ANALYSED_WITH"),
    "leads_to": Choice("a fact about the earlier concept follows from this one: the dependency runs from the "
                       "earlier concept to this one", "LEADS_TO"),
    "related": Choice("the passages state some other connection; give the words that state it as the phrase",
                      "RELATED_TO"),
    "mentions": Choice("the passages mention the earlier concept only in passing", "MENTIONS"),
}
# The relationship types between two concepts, besides REQUIRES. MENTIONS runs from a passage instead.
RELATION_TYPES = tuple(sorted({c.stored for c in RELATION_CHOICES.values() if c.stored not in (None, "MENTIONS")}))
# A prerequisite link that step 3 describes as one of these kinds is contested: step 3 says the later concept may be
# understood without the earlier one, or that only its analysis needs it. A contested link stays in use, since a
# missing link would end the trace back without a sign, and is flagged to be checked.
CONTESTING = ("generalizes", "illustrated_by", "contrasts_with", "analysed_with", "leads_to", "mentions")

RELATIONS_TASK = """List how these passages connect this concept to the earlier concepts. Give at most one connection for each earlier concept, the one that matters most, and only connections the text shows; do not add links from general knowledge. Most earlier concepts have no connection, and a concept may have none.

The kinds of connection, read from this concept to the earlier one:
""" + "\n".join(f"- {name}: {choice.meaning}." for name, choice in RELATION_CHOICES.items()) + """

For each give: the earlier concept's id; the kind; the phrase, which for "related" is the words in the quote that state the connection (a few words, such as "computes" or "is equivalent to"), copied exactly, and for every other kind is empty; the id of the passage the quote comes from; and a quote, one sentence or less, copied exactly, character for character, from that passage, that shows the connection."""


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
    typed_as: Optional[str] = None  # what step 3, asked separately, calls the same pair, if anything


@dataclass
class Relation:
    """Another connection between two concepts: a part, a kind, an example, a contrast and so on.
    The map shows these and the study loop can use them; the trace back follows only REQUIRES."""

    source: str
    target: str
    type: str  # one of RELATION_TYPES, in the direction RELATION_CHOICES gives it
    passage_id: str
    quote: str  # the passage's own words
    phrase: Optional[str] = None  # for RELATED_TO, the passage's own linking words


@dataclass
class Mention:
    """A passage names an earlier concept only in passing."""

    passage_id: str
    concept: str
    quote: str  # the passage's own words


@dataclass
class ConceptMap:
    concepts: List[Concept] = field(default_factory=list)
    links: List[Link] = field(default_factory=list)
    relations: List[Relation] = field(default_factory=list)
    mentions: List[Mention] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)  # what code refused, and why


def contested(result: ConceptMap) -> List[Link]:
    """The prerequisite links that step 3 describes as one of the CONTESTING kinds."""
    return [l for l in result.links if l.typed_as in CONTESTING]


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


def _about_concept(course: Course, concept: Concept, passages: List[Passage], candidates: List[Concept],
                   task: str) -> str:
    """The user message of steps 2 and 3: the concept, the passages that teach it, the earlier concepts, the task."""
    lines = [f"Course: {course.title}", "", f"Concept: {concept.name} ({concept.id}). {concept.summary}",
             "", "The passages that teach it:", ""]
    for passage in passages:
        lines += _passage_block(passage)
    lines.append("Concepts introduced earlier in the course (the only ones you may choose):")
    lines += [_concept_line(c) for c in candidates]
    lines += ["", task]
    return "\n".join(lines)


def prerequisites_request(course: Course, concept: Concept, passages: List[Passage],
                          candidates: List[Concept]) -> model.Request:
    user = _about_concept(course, concept, passages, candidates, PREREQUISITES_TASK)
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
    return model.Request("prerequisites", concept.id, PREREQUISITES_SYSTEM, user, schema)


def relations_request(course: Course, concept: Concept, passages: List[Passage],
                      candidates: List[Concept]) -> model.Request:
    user = _about_concept(course, concept, passages, candidates, RELATIONS_TASK)
    schema = {
        "type": "object",
        "properties": {"relations": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "enum": [c.id for c in candidates]},
                "kind": {"type": "string", "enum": list(RELATION_CHOICES)},
                "phrase": {"type": "string"},
                "passageId": {"type": "string", "enum": [p.id for p in passages]},
                "quote": {"type": "string"},
            },
            "required": ["id", "kind", "phrase", "passageId", "quote"],
            "additionalProperties": False,
        }}},
        "required": ["relations"],
        "additionalProperties": False,
    }
    return model.Request("relations", concept.id, RELATIONS_SYSTEM, user, schema)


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

    # Steps 2 and 3, one concept at a time and independent of each other, so several run at once.
    # The candidates are the concepts numbered before this one; both steps are shown the same material.
    jobs: List[Tuple[Concept, List[Passage], List[Concept]]] = []
    for concept in result.concepts:
        candidates = result.concepts[:concept.position - 1]
        if candidates:
            jobs.append((concept, span(modules[concept.module_id], concept, introducing), candidates))
    requests = [make(course, concept, taught_by, candidates)
                for concept, taught_by, candidates in jobs for make in (prerequisites_request, relations_request)]

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        answers = {(r.job, r.key): out for r, out in zip(requests, pool.map(ask, requests))}
    total = len(course.modules) + len(requests)
    log(f"  model answers: {total}, of which {len(asked)} new and {total - len(asked)} replayed from {root}")

    def checked(what: str, concept: Concept, taught_by: List[Passage], candidates: List[Concept],
                proposals: List[Dict[str, Any]]) -> Dict[str, Tuple[Dict[str, Any], str, str]]:
        """What code keeps: an offered id, a shown passage, and per earlier concept the first quote that is found."""
        allowed = {c.id for c in candidates}
        shown = {p.id: p for p in taught_by}
        kept: Dict[str, Tuple[Dict[str, Any], str, str]] = {}
        for proposal in proposals:
            target, where = proposal["id"], proposal["passageId"]
            label = f"{what} {concept.id} -> {target}"
            if target not in allowed or where not in shown:
                result.notes.append(f"{label}: refused, outside the list it was offered")
                continue
            if target in kept:
                continue
            quote = find_quote(shown[where].text, proposal["quote"])
            if quote is None:
                result.notes.append(f"{label}: refused, its quote is not in {where}")
                continue
            kept[target] = (proposal, where, quote)
        return kept

    described: Dict[Tuple[str, str], str] = {}  # what step 3 calls each pair it connects
    for concept, taught_by, candidates in jobs:
        proposals = answers[("prerequisites", concept.id)]["prerequisites"]
        for target, (proposal, where, quote) in checked("link", concept, taught_by, candidates, proposals).items():
            result.links.append(Link(concept.id, target, proposal["kind"], where, quote))
        proposals = [p for p in answers[("relations", concept.id)]["relations"] if p["kind"] in RELATION_CHOICES]
        for target, (proposal, where, quote) in checked("relation", concept, taught_by, candidates, proposals).items():
            kind, choice = proposal["kind"], RELATION_CHOICES[proposal["kind"]]
            phrase = (find_quote(quote, proposal["phrase"]) or "") if kind == "related" else ""
            if kind == "related" and not phrase:
                result.notes.append(f"relation {concept.id} -> {target}: refused, 'related' without words from its quote")
                continue
            described[(concept.id, target)] = kind
            if choice.stored == "MENTIONS":
                result.mentions.append(Mention(where, target, quote))
            elif choice.stored is not None:
                source, other = (concept.id, target) if choice.forward else (target, concept.id)
                result.relations.append(Relation(source, other, choice.stored, where, quote, phrase or None))
    for link in result.links:
        link.typed_as = described.get((link.source, link.target))
    log(f"  prerequisite links kept: {len(result.links)}, of which step 3 contests {len(contested(result))}; "
        f"other relations: {len(result.relations)}; passing mentions: {len(result.mentions)}; "
        f"refused or changed by code: {len(result.notes)}")
    apply_review(result)
    return result


def verdicts(paths=REVIEW_FILES) -> Dict[Tuple[str, str], str]:
    """Every check's verdict per link, a later check's verdict replacing an earlier one."""
    out: Dict[Tuple[str, str], str] = {}
    for path in paths:
        if path.is_file():
            for v in json.loads(path.read_text(encoding="utf-8"))["links"]:
                out[(v["from"], v["to"])] = v["verdict"]
    return out


def apply_review(result: ConceptMap, paths=REVIEW_FILES) -> None:
    """The checks' verdicts: a link judged wrong is kept but rejected, so the walk no longer follows it."""
    found = verdicts(paths)
    for link in result.links:
        verdict = found.get((link.source, link.target))
        if verdict is None:
            continue
        link.origin = "reviewed"
        link.status = "rejected" if verdict == "wrong" else "active"


# The seed of each check's draw, in the order of REVIEW_FILES.
REVIEW_SEEDS = (20261206, 20261207)


def review_sample(links: List[Link], size: int = 40, seed: int = REVIEW_SEEDS[-1]) -> List[Link]:
    """A reproducible random sample of links to check."""
    ordered = sorted(links, key=lambda l: (l.source, l.target))
    return random.Random(seed).sample(ordered, min(size, len(ordered)))


def as_rows(result: ConceptMap) -> Dict[str, List[Dict[str, Any]]]:
    """Parameters for queries/write_concepts, write_links, write_relations and write_mentions."""
    return {
        "concepts": [{"id": c.id, "name": c.name, "summary": c.summary, "passageId": c.passage_id,
                      "quote": c.quote, "position": c.position} for c in result.concepts],
        "links": [{"from": l.source, "to": l.target, "kind": l.kind, "origin": l.origin, "status": l.status,
                   "quote": l.quote, "passageId": l.passage_id, "typedAs": l.typed_as} for l in result.links],
        "relations": [{"from": r.source, "to": r.target, "type": r.type, "quote": r.quote,
                       "passageId": r.passage_id, "phrase": r.phrase} for r in result.relations],
        "mentions": [{"passageId": m.passage_id, "to": m.concept, "quote": m.quote} for m in result.mentions],
    }


def to_json(result: ConceptMap) -> str:
    return json.dumps({"concepts": [asdict(c) for c in result.concepts],
                       "links": [asdict(l) for l in result.links],
                       "relations": [asdict(r) for r in result.relations],
                       "mentions": [asdict(m) for m in result.mentions],
                       "notes": result.notes}, indent=2, ensure_ascii=False)

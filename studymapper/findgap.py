"""Find your own gap: a few questions, chosen from the prerequisite graph, name the earlier idea you are missing.

Pick a concept you find hard: the target. Its reach is the target and every concept it needs within four
prerequisite links in use. Two read queries do the work:

  queries/find_gap_next.cypher    which concept to ask about next: the one whose answer splits what is
                                  still open most evenly, the way `git bisect` picks a commit to test
  queries/find_gap_result.cypher  the failed concepts with no failed concept below them: the likely gap

Every answer is a write to Relate (queries/write_attempts.cypher), and the next question is chosen by
reading it back. Nothing here writes to store/example: answers go into a copy in a temporary folder.

This is a quick check, not an exam. A right answer on a multiple-choice question can be a lucky guess,
and one right answer here rules out everything below it.
"""

from __future__ import annotations

import argparse
import contextlib
import shutil
import statistics
import sys
import tempfile
import textwrap
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator, List, Optional, Set

from studymapper.outputs import EXAMPLE_STORE

# cli.py loads this module to list find-gap in --help. Relate is read when a store is opened and not here, so
# that without the relate-db package every command still says so in a sentence.
if TYPE_CHECKING:
    from studymapper.graph import Graph, Row

REACH_LINKS = 4
CAVEAT = ("A right answer on a multiple-choice question can be a lucky guess, and one right answer here rules out "
          "everything below it. This is a quick check, not an exam.")

CREATE_STUDENT = ("CREATE (:Student {id: $id, name: $name, about: $about, invented: $invented})"
                  "-[:HAD]->(:Session {id: $session, startMs: $startMs})")
OPTIONS = ("MATCH (:Question {id: $question})-[:HAS_OPTION]->(o:Option) "
           "RETURN o.id AS id, o.correct AS correct, o.text AS text ORDER BY o.position")
ACTIVE_LINKS = ("MATCH (a:Concept)-[:REQUIRES {status: 'active'}]->(b:Concept) "
                "RETURN a.id AS later, b.id AS earlier")
CONCEPTS = "MATCH (c:Concept) RETURN c.id AS id, c.name AS name ORDER BY c.position"
STEM = "MATCH (q:Question {id: $question}) RETURN q.stem AS stem"


# The two queries.

def next_rows(graph: Graph, student: str, target: str) -> List[Row]:
    """Every concept that could be asked about next, best first (queries/find_gap_next.cypher)."""
    return graph.run_named("find_gap_next", {"student": student, "target": target})


def next_concept(graph: Graph, student: str, target: str) -> Optional[Row]:
    """The concept to ask about next, with the question to ask, or None when the search is over."""
    rows = next_rows(graph, student, target)
    return rows[0] if rows else None


def result(graph: Graph, student: str, target: str) -> List[Row]:
    """The likely gap so far: usually one row, none before the first wrong answer (queries/find_gap_result.cypher)."""
    return graph.run_named("find_gap_result", {"student": student, "target": target})


def still_possible(graph: Graph, student: str, target: str) -> int:
    """How many concepts the gap can still be, counted as the page counts them (leftOf in web/static/findgap.js):
    the concepts still open, and the ones the answers so far stop at. find_gap_result gives a row for each of
    those and does not count them as open, so a search that has named its gap has one left, not none."""
    rows, found = next_rows(graph, student, target), result(graph, student, target)
    still_open = rows[0]["open"] if rows else found[0]["open"] if found else 0
    return still_open + len(found)


# Writing answers, only ever into a copy.

def _is_example(graph: Graph) -> bool:
    return Path(graph.path).resolve() == EXAMPLE_STORE.resolve()


@contextlib.contextmanager
def scratch_copy(store: "str | Path" = EXAMPLE_STORE) -> Iterator[Graph]:
    """A writable copy of a store in a temporary folder, removed afterwards."""
    from studymapper.graph import Graph

    folder = Path(tempfile.mkdtemp(prefix="studymapper-find-gap-"))
    try:
        shutil.copytree(str(store), str(folder / "store"))
        graph = Graph(folder / "store", read_only=False)
        try:
            yield graph
        finally:
            graph.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class Sitting:
    """One student answering in one writable store. Each answer is one Attempt, a minute after the last."""

    def __init__(self, graph: Graph, student: str, name: str, about: str, invented: bool,
                 start_ms: int = 1_800_000_000_000) -> None:
        if graph.read_only or _is_example(graph):
            raise ValueError("Answers are written to a copy of the store, never to store/example.")
        self.graph, self.student, self.session = graph, student, f"{student}-s01"
        self.start_ms, self.count = start_ms, 0
        graph.run(CREATE_STUDENT, {"id": student, "name": name, "about": about, "invented": invented,
                                   "session": self.session, "startMs": start_ms})

    def options(self, question: str) -> List[Row]:
        return self.graph.run(OPTIONS, {"question": question})

    def answer(self, question: str, option: Row) -> bool:
        """Write the answer; return whether it was right."""
        self.count += 1
        self.graph.write("write_attempts", [{"attempts": [{
            "id": f"{self.student}-a{self.count:03d}", "session": self.session, "question": question,
            "option": option["id"], "correct": bool(option["correct"]),
            "atMs": self.start_ms + 60_000 * self.count}]}])
        return bool(option["correct"])

    def answer_as(self, question: str, right: bool) -> bool:
        """Write the right option, or the first wrong one."""
        return self.answer(question, next(o for o in self.options(question) if bool(o["correct"]) == right))


# The graph as plain Python, for the ideal student only. The search itself never uses this.

def needs(graph: Graph) -> Dict[str, List[str]]:
    """For each concept, the concepts it needs directly, by a prerequisite link in use."""
    out: Dict[str, List[str]] = {}
    for row in graph.run(ACTIVE_LINKS):
        out.setdefault(row["later"], []).append(row["earlier"])
    return out


def reach_of(need: Dict[str, List[str]], target: str, links: int = REACH_LINKS) -> Dict[str, int]:
    """The target and every concept it needs within ``links`` links, each with its fewest links from the target."""
    hops = {target: 0}
    queue = deque([target])
    while queue:
        here = queue.popleft()
        if hops[here] == links:
            continue
        for earlier in need.get(here, []):
            if earlier not in hops:
                hops[earlier] = hops[here] + 1
                queue.append(earlier)
    return hops


def lacking(need: Dict[str, List[str]], reach: Dict[str, int], gap: str) -> Set[str]:
    """The gap and every concept in reach that needs it through concepts in reach."""
    needed_by: Dict[str, List[str]] = {}
    for later in reach:
        for earlier in need.get(later, []):
            if earlier in reach:
                needed_by.setdefault(earlier, []).append(later)
    out = {gap}
    queue = deque([gap])
    while queue:
        for later in needed_by.get(queue.popleft(), []):
            if later not in out:
                out.add(later)
                queue.append(later)
    return out


# The ideal student.

def simulate(graph: Graph, target: str, gap: str, student: Optional[str] = None,
             watch: Optional[Callable[[Graph, str, str, List[Row]], None]] = None) -> Dict[str, Any]:
    """Play a student who lacks exactly ``gap``: wrong on it and on everything in reach that needs it, right elsewhere.

    The answers go into a writable copy of the store in a temporary folder, never store/example. Given a
    read-only store or store/example itself, this makes the copy; given a writable copy, it uses it, so many
    students can share one. ``watch(graph, student, target, rows)`` is called before the first answer and after
    each, with the rows find_gap_next has just returned.
    Returns the questions asked, in order, and the rows find_gap_result gives at the end.
    """
    if graph.read_only or _is_example(graph):
        with scratch_copy(graph.path) as copy:
            return simulate(copy, target, gap, student, watch)
    need = needs(graph)
    reach = reach_of(need, target)
    if gap not in reach:
        raise ValueError(f"{gap} is not within {REACH_LINKS} links of {target}.")
    wrong = lacking(need, reach, gap)
    student = student or f"ideal-{target}-lacks-{gap}"
    sitting = Sitting(graph, student, "An ideal student", f"Invented: lacks exactly {gap}.", invented=True)
    asked: List[Dict[str, Any]] = []
    while True:
        rows = next_rows(graph, student, target)
        if watch:
            watch(graph, student, target, rows)
        if not rows:
            break
        row = rows[0]
        correct = sitting.answer_as(row["question"], row["id"] not in wrong)
        asked.append({"concept": row["id"], "name": row["name"], "question": row["question"], "correct": correct,
                      "below": row["below"], "open": row["open"], "hops": row["hops"]})
    found = result(graph, student, target)
    return {"target": target, "gap": gap, "student": student, "reach": len(reach), "asked": asked,
            "found": [row["id"] for row in found], "result": found}


def table(graph: Graph, targets: Optional[List[str]] = None,
          progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """For every target and every gap in its reach, how many questions an ideal student is asked.

    These are figures for a student who answers exactly as the graph predicts, not for a person.
    """
    if graph.read_only or _is_example(graph):
        with scratch_copy(graph.path) as copy:
            return table(copy, targets, progress)
    need = needs(graph)
    ids = [row["id"] for row in graph.run(CONCEPTS)]
    rows: List[Dict[str, Any]] = []
    for target in targets or ids:
        reach = reach_of(need, target)
        counts: Dict[str, int] = {}
        missed: List[str] = []
        for gap in sorted(reach):
            run = simulate(graph, target, gap)
            counts[gap] = len(run["asked"])
            if run["found"] != [gap]:
                missed.append(gap)
        rows.append({"target": target, "reach": len(reach), "questions": counts, "missed": missed})
        if progress:
            progress(target)
    every = [n for row in rows for n in row["questions"].values()]
    return {"targets": rows, "pairs": len(every), "median": statistics.median(every), "most": max(every),
            "meanReach": sum(row["reach"] for row in rows) / len(rows),
            "missed": sum(len(row["missed"]) for row in rows),
            "overReach": sum(1 for row in rows for n in row["questions"].values() if n > row["reach"])}


def worth_trying(graph: Graph, limit: int = 8) -> List[Dict[str, Any]]:
    """The concepts with the largest reach that have questions: the targets with the most to search."""
    need = needs(graph)
    asked = {row["id"] for row in graph.run("MATCH (:Question)-[:TESTS]->(c:Concept) RETURN DISTINCT c.id AS id")}
    rows = [{"id": row["id"], "name": row["name"], "reach": len(reach_of(need, row["id"]))}
            for row in graph.run(CONCEPTS) if row["id"] in asked]
    rows.sort(key=lambda row: (-row["reach"], row["id"]))
    return rows[:limit]


# The command.

def _names(graph: Graph) -> Dict[str, str]:
    return {row["id"]: row["name"] for row in graph.run(CONCEPTS)}


def _wrap(text: str, indent: str) -> str:
    return textwrap.fill(text, width=100, initial_indent=indent, subsequent_indent=indent)


def _print_found(found: List[Row], names: Dict[str, str], asked: int) -> None:
    if not found:
        print(f"No wrong answer in {asked} question{'' if asked == 1 else 's'}: nothing missing was found "
              f"within {REACH_LINKS} links of the target.")
        return
    for row in found:
        print(f"The likely gap: {row['name']} ({row['id']}), after {asked} question{'' if asked == 1 else 's'}. "
              f"Asking about every concept in reach would take {row['reach']}.")
        if not row["links"]:
            print("  It is the target itself: nothing it needs was answered wrong.")
        for link in row["links"]:
            print(f"  {names.get(link['from'], link['from'])} needs {names.get(link['to'], link['to'])} "
                  f"({link['kind']}, {link['passageId']}). The book's words:")
            print(_wrap('"' + link["quote"] + '"', "    "))
    if len(found) > 1:
        print("More than one: the wrong answers do not lie on one chain.")


def _print_targets(targets: List[Dict[str, Any]]) -> None:
    print("Targets worth trying (the concepts with the most behind them, within four links):")
    for number, row in enumerate(targets, 1):
        print(f"  {number}. {row['name']} ({row['id']}): {row['reach']} concepts in reach")


def _usage() -> None:
    print("This needs a terminal to ask you the questions. Without one, pass:")
    print("  --simulate GAP --target T   the questions an ideal student lacking GAP is asked, and the answer")
    print("  --table                     for every target and gap, how many questions")


def _cmd_simulate(target: str, gap: str) -> int:
    with scratch_copy() as graph:
        names = _names(graph)
        if target not in names or gap not in names:
            print(f"No concept with the id {gap if target in names else target}. Run find-gap with no arguments "
                  "for targets worth trying.")
            return 2
        try:
            run = simulate(graph, target, gap)
        except ValueError as error:
            print(error)
            return 2
    print(f"Target: {names[target]} ({target}), {run['reach']} concepts in reach.")
    print(f"An ideal student who lacks exactly {names[gap]} ({gap}): wrong on it and on everything in reach that "
          "needs it, right elsewhere. Invented, and answering exactly as the graph predicts.")
    for number, step in enumerate(run["asked"], 1):
        print(f"  {number}. {step['name']} ({step['question']}): {'right' if step['correct'] else 'wrong'}. "
              f"{step['open']} open; a right answer rules out {step['below']}.")
    _print_found(run["result"], names, len(run["asked"]))
    print(CAVEAT)
    return 0 if run["found"] == [gap] else 1


def _cmd_table() -> int:
    began = time.perf_counter()
    with scratch_copy() as graph:
        names = _names(graph)
        figures = table(graph, progress=lambda target: print(".", end="", file=sys.stderr, flush=True))
    print(file=sys.stderr)
    print("For each target: concepts in reach, then the fewest, median and most questions over every gap in reach.")
    for row in figures["targets"]:
        counts = sorted(row["questions"].values())
        print(f"  {row['target']}: reach {row['reach']}, questions {counts[0]} / "
              f"{statistics.median(counts):g} / {counts[-1]}")
    print(f"{len(names)} targets, {figures['pairs']} pairs of target and gap, "
          f"{time.perf_counter() - began:.0f} s on this machine.")
    print(f"Questions asked: median {figures['median']:g}, most {figures['most']}.")
    print(f"Concepts in reach, on average: {figures['meanReach']:.1f}.")
    print(f"Searches that did not end on the gap: {figures['missed']}. "
          f"Searches that asked more than every concept in reach: {figures['overReach']}.")
    print("These figures are for a student who answers exactly as the graph predicts, not for a person.")
    print(CAVEAT)
    return 0 if figures["missed"] == 0 and figures["overReach"] == 0 else 1


def _cmd_ask(target: Optional[str]) -> int:
    with scratch_copy() as graph:
        names = _names(graph)
        targets = worth_trying(graph)
        if target is None:
            _print_targets(targets)
        if not sys.stdin.isatty():
            _usage()
            return 2
        if target is None:
            said = input("Which one do you find hard? A number, or a concept id: ").strip()
            target = targets[int(said) - 1]["id"] if said.isdigit() and 0 < int(said) <= len(targets) else said
        if target not in names:
            print(f"No concept with the id {target}.")
            return 2
        print(f"Target: {names[target]}. Your answers go into a copy of the store in a temporary folder.")
        print(CAVEAT)
        sitting = Sitting(graph, "you", "You", "A person at the terminal.", invented=False,
                          start_ms=int(time.time() * 1000))
        while True:
            row = next_concept(graph, sitting.student, target)
            if row is None:
                break
            options = sitting.options(row["question"])
            print()
            # the page's count and the page's words for it: "14 still possible" there is 14 here too
            print(f"Question {sitting.count + 1}, on {row['name']} "
                  f"({still_possible(graph, sitting.student, target)} still possible):")
            print(_wrap(graph.run(STEM, {"question": row["question"]})[0]["stem"], "  "))
            for letter, option in zip("abcdefgh", options):
                print(_wrap(f"{letter}) {option['text']}", "    "))
            letters = "abcdefgh"[:len(options)]
            said = ""
            while said not in tuple(letters):
                said = input(f"Your answer ({'/'.join(letters)}): ").strip().lower()
            print("Right." if sitting.answer(row["question"], options[letters.index(said)]) else "Wrong.")
        print()
        _print_found(result(graph, sitting.student, target), names, sitting.count)
    return 0


def cmd_find_gap(args: argparse.Namespace) -> int:
    if args.table:
        return _cmd_table()
    if args.simulate:
        if not args.target:
            print("--simulate GAP needs --target T: the concept the student finds hard.")
            return 2
        return _cmd_simulate(args.target, args.simulate)
    try:
        return _cmd_ask(args.target)
    except EOFError:
        # Input ended: there was no terminal after all (Windows calls NUL a terminal).
        print()
        _usage()
        return 2


def register(commands: Any) -> None:
    """Add the ``find-gap`` subcommand to the command line's parsers."""
    parser = commands.add_parser(
        "find-gap", help="find your own gap: answer a few questions chosen from the graph (no key)")
    parser.add_argument("--target", metavar="T", help="the concept you find hard (an id; with none, a list is printed)")
    parser.add_argument("--simulate", metavar="GAP",
                        help="print the questions an ideal student lacking GAP is asked, and the answer (needs --target)")
    parser.add_argument("--table", action="store_true",
                        help="for every target and gap, how many questions an ideal student is asked")
    parser.set_defaults(func=cmd_find_gap)

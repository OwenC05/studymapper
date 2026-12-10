"""Check a folder of teaching material and build it with StudyMapper's regular loaders."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from tempfile import TemporaryDirectory


class Entry:
    """A JSON object and its location, carried through every field check."""

    def __init__(self, data, where, problems):
        self.data = data
        self.where = where
        self.problems = problems

    def error(self, message):
        self.problems.append(f"{self.where}: {message}")

    def text(self, field, default=None):
        if field not in self.data and default is not None:
            return default
        value = self.data.get(field)
        if not isinstance(value, str) or not value.strip():
            self.error(f"{field} needs some text")
            return ""
        return value

    def milliseconds(self, field):
        value = self.data.get(field)
        if type(value) is not int or not 0 <= value < 2**63:
            self.error(f"{field} must be a whole number of milliseconds since 1970 that fits a 64-bit integer")
            return 0
        return value

    def items(self, field):
        return entries(self.data.get(field), f"{self.where} {field}", self.problems)


def entries(value, where, problems):
    if not isinstance(value, list):
        problems.append(f"{where}: expected a list")
        return
    for number, data in enumerate(value, 1):
        if not isinstance(data, dict):
            problems.append(f"{where} [item {number}]: expected an object")
            continue
        label = data.get("id")
        if "from" in data or "to" in data:
            label = f"{data.get('from', '?')} -> {data.get('to', '?')}"
        location = f"{where} item {number}" + (f" [{label}]" if label else "")
        yield Entry(data, location, problems)


def cycles(requires):
    """Show every link in a cycle, including cycles that share a link."""
    try:
        TopologicalSorter(requires).prepare()
        return
    except CycleError:
        pass
    # Only an invalid map needs the extra walks. A -> B closes a loop if B can reach A.
    needed_by = defaultdict(list)
    for source, targets in requires.items():
        for target in targets:
            needed_by[target].append(source)
    for source, targets in requires.items():
        toward_source = {source: None}
        pending = [source]
        while pending:
            here = pending.pop()
            for later in needed_by[here]:
                if later not in toward_source:
                    toward_source[later] = here
                    pending.append(later)
        for target in sorted(targets.intersection(toward_source)):
            path = [source, target]
            while path[-1] != source:
                path.append(toward_source[path[-1]])
            yield source, target, path


class CourseFolder:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.problems = []
        self.ids = defaultdict(dict)
        self.passages = {}
        self.course = self.read_course()
        self.map = self.read_map()
        self.questions = self.read_questions()
        self.students = self.read_students()

    def read_json(self, name, default, optional=False):
        path = self.path / name
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            if not optional:
                self.problems.append(f"{name}: file is missing")
        except (OSError, ValueError) as error:
            self.problems.append(f"{name}: cannot read this file ({error})")
        return default

    def rows(self, name, optional=False):
        return entries(self.read_json(name, [], optional), name, self.problems)

    def remember(self, kind, identity, where):
        seen = self.ids[kind]
        if identity in seen:
            self.problems.append(f"{where}: {kind} id {identity} is used twice (first at {seen[identity]})")
        elif identity:
            seen[identity] = where
        return identity

    def identity(self, row, kind):
        return self.remember(kind, row.text("id"), row.where)

    def reference(self, row, field, kind, default=None):
        value = row.text(field, default)
        if value and value not in self.ids[kind]:
            row.error(f"{field} names unknown {kind} {value}")
        return value

    def read_course(self):
        from studymapper.ingest import Course, Module

        data = self.read_json("course.json", {})
        if not isinstance(data, dict):
            self.problems.append("course.json: expected an object")
            data = {}
        spec = Entry(data, f"course.json [{data.get('id', 'course')}]", self.problems)
        course = Course(spec.text("id"), spec.text("title"), spec.text("attribution", ""), [])
        for position, row in enumerate(spec.items("modules"), 1):
            module = Module(self.identity(row, "module"), row.text("title"), position)
            course.modules.append(module)
            files = row.data.get("passages")
            if not isinstance(files, list) or not files:
                row.error("passages needs a list of Markdown files")
                continue
            for index, name in enumerate(files, 1):
                self.read_passage(row, module, name, index)
        if not course.modules:
            spec.error("the course needs at least one module")
        return course

    def read_passage(self, row, module, name, position):
        from studymapper.ingest import Passage

        if not isinstance(name, str) or Path(name).suffix.lower() != ".md":
            row.error(f"passage {position} needs a relative .md filename")
            return
        path = Path(name)
        try:
            if path.is_absolute() or self.path not in (self.path / path).resolve().parents:
                row.error(f"{name} must be inside the course folder")
                return
            lines = (self.path / path).read_text(encoding="utf-8-sig").strip().splitlines()
        except (OSError, ValueError, RuntimeError) as error:
            row.error(f"cannot read passage {name} ({error})")
            return
        pid = self.remember("passage", path.stem, f"{name} [{path.stem}] in {row.where}")
        title = lines[0][2:].strip() if lines and lines[0].startswith("# ") else ""
        body = "\n".join(lines[1:]).strip()
        if not title or not body:
            self.problems.append(f"{name} [{pid}]: use a # heading followed by the passage text")
        passage = Passage(pid, title, body, position, path.as_posix())
        module.passages.append(passage)
        self.passages[pid] = (module.id, passage)

    def citation(self, row, default_passage=None):
        from studymapper.ingest import find_quote

        pid = self.reference(row, "passageId", "passage", default_passage)
        quote = row.text("quote")
        if pid in self.passages and quote:
            span = find_quote(self.passages[pid][1].text, quote)
            if span is None:
                row.error(f"the quote is not in passage {pid}")
            else:
                quote = span
        return pid, quote

    def read_map(self):
        from studymapper.extract import Concept, ConceptMap, Link

        cmap = ConceptMap()
        for position, row in enumerate(self.rows("concepts.json"), 1):
            cid = self.identity(row, "concept")
            pid, quote = self.citation(row)
            module_id = self.passages[pid][0] if pid in self.passages else ""
            cmap.concepts.append(Concept(cid, row.text("name"), row.text("summary"), module_id,
                                         pid, quote, position))
        requires = defaultdict(set)
        for row in self.rows("links.json"):
            source = self.reference(row, "from", "concept")
            target = self.reference(row, "to", "concept")
            kind = row.text("kind")
            if kind not in ("uses", "assumes"):
                row.error("kind must be uses or assumes")
            pid, quote = self.citation(row)
            if source in self.ids["concept"] and target in self.ids["concept"]:
                if target in requires[source]:
                    row.error("this prerequisite link is used twice")
                requires[source].add(target)
            cmap.links.append(Link(source, target, kind, pid, quote, origin="authored"))
        for source, target, path in cycles(requires):
            self.problems.append(f"links.json [{source} -> {target}]: the links form a cycle ({' -> '.join(path)})")
        return cmap

    def read_questions(self):
        from studymapper.questions import Option, Question, QuestionSet

        qset = QuestionSet()
        passages = {c.id: c.passage_id for c in self.map.concepts}
        positions = Counter()
        for row in self.rows("questions.json"):
            qid = self.identity(row, "question")
            concept = self.reference(row, "concept", "concept")
            positions[concept] += 1
            pid, quote = self.citation(row, passages.get(concept, ""))
            options = []
            for pos, choice in enumerate(row.items("options"), 1):
                oid = self.identity(choice, "option")
                correct = choice.data.get("correct", False)
                if type(correct) is not bool:
                    choice.error("correct must be true or false")
                    correct = False
                misconception = None if correct else choice.text("misconception")
                about = None if correct else self.reference(choice, "about", "concept")
                options.append(Option(oid, choice.text("text"), correct, pos, misconception, about))
            if sum(o.correct for o in options) != 1:
                row.error("the question needs exactly one right option (correct set to true)")
            if len(options) < 2:
                row.error("the question needs at least two options")
            qset.questions.append(Question(qid, concept, positions[concept], row.text("stem"), options,
                                           row.text("reason"), pid, quote))
        return qset

    def read_students(self):
        options = {o.id: (q.id, o.correct) for q in self.questions.questions for o in q.options}
        students = []
        for row in self.rows("students.json", optional=True):
            who = {"id": self.identity(row, "student"), "name": row.text("name"), "about": row.text("about", "")}
            sessions, attempts = [], []
            for session in row.items("sessions"):
                sid = self.identity(session, "session")
                start = session.milliseconds("startMs")
                sessions.append({"id": sid, "startMs": start})
                for answer in session.items("answers"):
                    aid = self.identity(answer, "attempt")
                    qid = self.reference(answer, "question", "question")
                    oid = self.reference(answer, "option", "option")
                    question, correct = options.get(oid, (None, False))
                    if question and question != qid:
                        answer.error(f"option {oid} belongs to {question}, not {qid}")
                    at = answer.milliseconds("atMs")
                    if at < start:
                        answer.error("the answer comes before the session starts")
                    attempts.append({"id": aid, "session": sid, "question": qid, "option": oid,
                                     "atMs": at, "correct": correct})
            students.append({"student": who, "sessions": sessions, "attempts": attempts})
        return students


def _stats(title, passages, concepts, links, questions, students, answers):
    numbers = [(passages, "passage"), (concepts, "concept"), (links, "link"), (questions, "question"),
               (students, "student"), (answers, "answer")]
    return f"{title}: " + ", ".join(f"{n} {word}{'' if n == 1 else 's'}" for n, word in numbers) + "."


def cmd_course(args):
    from studymapper import build, ingest
    from studymapper.graph import Graph, SCHEMA_FILE

    folder = CourseFolder(args.directory)
    if folder.problems:
        for problem in folder.problems:
            print(problem, file=sys.stderr)
        return 1
    if args.command == "check-course":
        print(_stats(folder.course.title, len(folder.passages), len(folder.map.concepts), len(folder.map.links),
                     len(folder.questions.questions), len(folder.students),
                     sum(len(s["attempts"]) for s in folder.students)))
        return 0

    out = args.out.resolve()
    example = build.EXAMPLE_STORE.resolve()
    if out == example or example in out.parents:
        print("Refusing to write into store/example. Choose another output folder.", file=sys.stderr)
        return 1
    try:
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            print(f"{args.out}: choose a new or empty output folder.", file=sys.stderr)
            return 1
        out.parent.mkdir(parents=True, exist_ok=True)
        # Publish only a complete, closed store. Concurrent builders cannot overwrite a populated folder.
        with TemporaryDirectory(dir=out.parent) as staging:
            ready = Path(staging) / "store"
            # The codec is fixed on creation. Match the readable graph.json in the shipped store.
            previous = os.environ.get("RELATE_SNAPSHOT_FORMAT")
            os.environ["RELATE_SNAPSHOT_FORMAT"] = "json"
            try:
                graph = Graph(ready, read_only=False)
            finally:
                if previous is None:
                    os.environ.pop("RELATE_SNAPSHOT_FORMAT", None)
                else:
                    os.environ["RELATE_SNAPSHOT_FORMAT"] = previous
            with graph:
                graph.run_script(SCHEMA_FILE.read_text(encoding="utf-8"))
                ingest.load_course(graph, folder.course)
                build.load_map(graph, folder.map)
                build.load_questions(graph, folder.questions)
                for student in folder.students:
                    build.load_student(graph, student)
                counts = graph.run_named("counts")[0]
            if out.is_dir():
                out.rmdir()  # Windows needs the destination absent. This can only remove an empty folder.
            ready.rename(out)
    except OSError as error:
        print(f"{args.out}: could not build the store ({error})", file=sys.stderr)
        return 1
    print(f"Built {args.out.as_posix()}.")
    print(_stats(folder.course.title, counts["passages"], counts["concepts"], counts["activeLinks"],
                 counts["questions"], counts["students"], counts["attempts"]))
    return 0


def cmd_trace(args):
    import textwrap

    from studymapper.benchmark import CLEAR, NEED
    from studymapper.cli import KINDS, _count
    from studymapper.graph import Graph

    def _wrap(text, indent):
        # cli.py's own _wrap now fits 80 columns. This is the one it had when the guide's output was printed,
        # 100 columns wide: docs/your-own-course.md shows what this command prints as it is, and a test compares.
        return textwrap.fill(text, width=100, initial_indent=indent, subsequent_indent=indent)

    if not (args.store / "manifest.json").is_file():
        print(f"{args.store}: no Relate store at this path.", file=sys.stderr)
        return 1
    with Graph(args.store, read_only=True) as graph:
        student = graph.run("MATCH (s:Student {id: $id}) RETURN s.name AS name, s.invented AS invented",
                            {"id": args.student})
        if not student:
            print(f"Unknown student {args.student}.", file=sys.stderr)
            return 1
        who = student[0]["name"]
        answers = graph.run_named("answers", {"student": args.student})
        if args.attempt is None:
            wrong = (a for a in answers if not a["correct"])
            answer = max(wrong, key=lambda a: (a["atMs"], a["attempt"]), default=None)
        else:
            answer = next((a for a in answers if a["attempt"] == args.attempt), None)
        if answer is None:
            if args.attempt is None:
                print(f"{who} has no wrong answer to trace.")
                return 0
            print(f"No attempt {args.attempt} for student {args.student}.", file=sys.stderr)
            return 1
        rows = graph.run_named("trace", {"student": args.student, "attempt": answer["attempt"],
                                         "asOf": answer["atMs"], "excluded": [], "need": NEED, "clear": CLEAR})
    asked = answer["conceptName"]
    result = "right" if answer["correct"] else "wrong"
    if student[0]["invented"]:
        print(f"{who} is an invented student.")
    print(f"{who}'s answer {answer['attempt']} on {asked} was {result}.")
    print(_wrap(answer["stem"], "  "))
    print(_wrap(f"Chose: {answer['chose']}", "  "))
    print()
    top = rows[0] if rows and rows[0]["verdict"] == "suspect" else None
    if not top:
        print(_wrap(f"Following the prerequisite links back from {asked}, no concept has enough of "
                    f"{who}'s answers against it to tell.", ""))
        return 0
    print(_wrap(f"Following the prerequisite links back from {asked}, {who}'s own answers point to: "
                f"{top['name']}", ""))
    distance = (f"{_count(top['hops'], 'link').capitalize()} back." if top["hops"]
                else "It is the question's own concept.")
    print(_wrap(f"{distance} Against it: {_count(top['fails'], 'wrong answer')} to its own questions, and "
                f"{_count(top['hits'], 'wrong answer')} to other questions that "
                f"{'shows' if top['hits'] == 1 else 'show'} a misunderstanding of it. "
                f"For it: {_count(top['passes'], 'right answer')}.", "  "))
    if top["links"]:
        names = {r["id"]: r["name"] for r in rows}
        print("\nThe chain, with the passage's words for each link:")
        for link in top["links"]:
            print(f"  {names[link['from']]} needs {names[link['to']]} ({KINDS.get(link['kind'], link['kind'])})")
            print(_wrap(f"\"{link['quote']}\"", "    "))
            print(f"    Passage: {link['passageId']}")
    return 0


def register(commands):
    check = commands.add_parser("check-course", help="check a hand-written course folder")
    check.add_argument("directory", metavar="DIR", type=Path)
    check.set_defaults(func=cmd_course)
    make = commands.add_parser("build-course", help="build a Relate store from a checked course folder")
    make.add_argument("directory", metavar="DIR", type=Path)
    make.add_argument("--out", required=True, metavar="STORE", type=Path)
    make.set_defaults(func=cmd_course)
    trace = commands.add_parser("trace", help="trace a student's answer in a Relate store")
    trace.add_argument("--store", required=True, type=Path)
    trace.add_argument("--student", required=True, metavar="ID")
    trace.add_argument("--attempt", metavar="ID", help="default: the student's last wrong answer")
    trace.set_defaults(func=cmd_trace)

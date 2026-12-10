"""``python -m studymapper <command>``, run from the root of the clone."""

from __future__ import annotations

import argparse
import difflib
import errno
import os
import re
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, NoReturn, Optional, Tuple

from studymapper import __version__
from studymapper.bundle import register as register_bundle
from studymapper.context import register as register_context
from studymapper.course import register as register_course
from studymapper.desktop import register as register_desktop
from studymapper.findgap import register as register_findgap
from studymapper.mcp import register as register_mcp

REPO_DIR = Path(__file__).resolve().parent.parent
EXAMPLE_STORE = REPO_DIR / "store" / "example"


def _shown(path: Path) -> str:
    """A path as the reader typed it: relative to the current folder when it is inside it."""
    try:
        return os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return str(path)


def _store(path: str) -> Path:
    store = Path(path)
    if not (store / "manifest.json").is_file():
        sys.exit(f"No Relate store at {store}. Run this from the root of the clone, or pass --store.")
    return store


WIDTH = 78  # no printed line is longer, so each fits a terminal 80 columns wide
BOOKS = {"ods": "Open Data Structures", "erickson": "Algorithms"}
KINDS = {"uses": "uses it", "assumes": "assumes it is known"}
WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
# The trace's $need and $clear as the demo passes them, and the page's words for its verdicts
# (web/static/trace.js), in the page's order.
RULE = {"need": 3, "clear": 2}
VERDICTS = [
    ("suspect", "Suspected", "at least {need} more answers against it than for it"),
    ("unclear", "Unclear", "some answers, not enough either way"),
    ("untested", "No answers yet", "nothing {who} answered touches it"),
    ("cleared", "Ruled out", "{clear} or more right answers since anything counted against it"),
]


def _module(title: str, book: str) -> str:
    """'6. Binary Trees' of Open Data Structures as 'Open Data Structures, ch. 6: Binary Trees'."""
    number, _, name = title.partition(". ")
    if not number.isdigit():
        number, name = "", title
    where = BOOKS.get(book, book) + (f", ch. {number}" if number else "")
    return f"{where}: {name.replace(' (selected sections)', '')}"


def _count(n: int, thing: str) -> str:
    return f"{WORDS[n] if n < len(WORDS) else n} {thing}{'' if n == 1 else 's'}"


def _day(ms: int) -> str:
    when = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    return f"{when:%a} {when.day} {when:%b}"


KEPT = "\N{NO-BREAK SPACE}"  # a space that _wrap does not end a line at


def _whole(text: str) -> str:
    """The text with its spaces marked, so that _wrap keeps it on one line."""
    return text.replace(" ", KEPT)


def _wrap(text: str, indent: str = "", then: Optional[str] = None) -> str:
    """The text in lines of at most WIDTH, behind ``indent``; lines after the first behind ``then``.

    A word is never cut, so a command, a path or an address stays whole and can be copied, and a bound
    such as O(E log V) is not split over two lines.
    """
    text = re.sub(r"\bO\([^()]*\)", lambda bound: _whole(bound.group()), text)
    lines = textwrap.fill(text, width=WIDTH, initial_indent=indent, subsequent_indent=indent if then is None else then,
                          break_long_words=False, break_on_hyphens=False)
    return lines.replace(KEPT, " ")


def _tally(row: dict) -> str:
    """'1 for, 9 against', as the page says it: right answers, and wrong ones on it or showing a misunderstanding of it."""
    return f"{row['passes']} for, {row['fails'] + row['hits']} against"


def _python() -> str:
    """How this run was started, for the commands a message tells the reader to run next."""
    under_uv = os.environ.get("UV") or os.environ.get("UV_RUN_RECURSION_DEPTH")  # `uv run` sets both
    return "uv run --locked python" if under_uv else "python"


def cmd_demo(args: argparse.Namespace) -> int:
    import time

    import relate

    from studymapper import student
    from studymapper.graph import QUERY_DIR, Graph

    store = _store(args.store)
    sam = student.settings()
    with Graph(store, read_only=True) as graph:
        counts = graph.run_named("counts")[0]
        modules = graph.run(
            "MATCH (m:Module) "
            "RETURN m.position AS position, m.title AS title, m.book AS book, "
            "COUNT { (m)-[:HAS_PASSAGE]->(:Passage) } AS passages, "
            "COUNT { (m)-[:HAS_PASSAGE]->(:Passage)-[:INTRODUCES]->(:Concept) } AS concepts "
            "ORDER BY position"
        )
        kinds = graph.run("MATCH (:Concept)-[r]->(:Concept) WHERE type(r) <> 'REQUIRES' "
                          "RETURN type(r) AS type, count(*) AS n ORDER BY n DESC, type")
        tally = graph.run("MATCH (:Student {id: $s})-[:HAD]->(se:Session)-[:INCLUDES]->(a:Attempt) "
                          "RETURN count(DISTINCT se) AS sessions, count(a) AS answers", {"s": sam["id"]})
        wrong = graph.run("MATCH (:Student {id: $s})-[:HAD]->()-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question) "
                          "WHERE NOT a.correct RETURN a.id AS id, a.atMs AS atMs, q.stem AS stem "
                          "ORDER BY a.atMs DESC LIMIT 1", {"s": sam["id"]})
        rows, ms, cited, gap = [], 0.0, {}, sam["gap"]
        if wrong:
            started = time.perf_counter()
            rows = graph.run_named("trace", {"student": sam["id"], "attempt": wrong[0]["id"],
                                             "asOf": wrong[0]["atMs"], "excluded": [], **RULE})
            ms = (time.perf_counter() - started) * 1000
            passages = sorted({link["passageId"] for r in rows for link in r["links"]})
            cited = {p["id"]: p for p in graph.run(
                "MATCH (m:Module)-[:HAS_PASSAGE]->(p:Passage) WHERE p.id IN $ids "
                "RETURN p.id AS id, m.book AS book, p.heading AS heading", {"ids": passages})}
            named = graph.run("MATCH (c:Concept {id: $id}) RETURN c.name AS name", {"id": sam["gap"]})
            gap = named[0]["name"] if named else sam["gap"]

    who = sam["name"]
    print(f"StudyMapper {__version__} with Relate {relate.__version__}")
    print(f"Store: {_shown(store)} (opened read-only; no file is changed)")
    print()

    # The diagnosis comes first: it is what the command is run for.
    if not wrong:
        print(_wrap(f"This store holds no wrong answer of {who}'s, so there is nothing to trace."))
    else:
        names = {r["id"]: r["name"] for r in rows}
        start = next((r for r in rows if r["hops"] == 0), None)
        asked = start["name"] if start else "the question's concept"
        top = rows[0] if rows and rows[0]["verdict"] == "suspect" else None
        need, clear = WORDS[RULE["need"]], WORDS[RULE["clear"]]
        print(_wrap(f"{who} is an invented student: a script wrote all {tally[0]['answers']} of {who}'s answers, "
                    f"over {tally[0]['sessions']} sessions. The last answer {who} got wrong, on "
                    f"{_day(wrong[0]['atMs'])}, was to a question on {asked}:"))
        print(_wrap(wrong[0]["stem"], "  "))
        print()
        if not top:
            print(_wrap(f"Following the prerequisite links back from that concept, {who}'s own answers point to "
                        f"no one concept: none has at least {need} more answers against it than for it. "
                        f"The script planted one gap in {who}'s answers: {gap}."))
        else:
            print(_wrap(f"{who}'s own answers point to the question's own concept:" if top["hops"] == 0 else
                        f"{_count(top['hops'], 'link').capitalize()} back along the prerequisite links, "
                        f"{who}'s own answers point to:"))
            print()
            print(_wrap(top["name"], "    "))
            print()
            print(_wrap(f"Suspected: {top['passes']} answer{'' if top['passes'] == 1 else 's'} for it, "
                        f"{top['fails'] + top['hits']} against.", "  "))
            print(_wrap(f"Against it: {_count(top['fails'], 'wrong answer')} to its own questions, and "
                        f"{_count(top['hits'], 'wrong answer')} to other questions that "
                        f"{'shows' if top['hits'] == 1 else 'show'} a misunderstanding of it. "
                        f"For it: {_count(top['passes'], 'right answer')}.", "  "))
            print(_wrap(f"It is the gap the script planted in {who}'s answers. The trace is not told which concept "
                        "that is." if top["id"] == sam["gap"] else
                        f"The script planted a different gap in {who}'s answers: {gap}.", "  "))
            if top["links"]:
                print()
                print("The chain, with the book's words for each link:")
                for link in top["links"]:
                    print(_wrap(f"{names.get(link['from'], link['from'])} needs {names.get(link['to'], link['to'])} "
                                f"({KINDS.get(link['kind'], link['kind'])})", "  ", "      "))
                    print(_wrap(f"\"{link['quote']}\"", "    "))
                    p = cited.get(link["passageId"])
                    print(_wrap(f"{BOOKS.get(p['book'], p['book'])}, {p['heading']}" if p else link["passageId"], "    "))
        if rows:
            # Every concept the walk reached, under the page's four verdict words.
            reach = max(r["hops"] for r in rows)
            print()
            print(_wrap(f"The trace reached {_count(len(rows), 'concept')}, up to {_count(reach, 'link')} back. "
                        "Its verdict on each:"))
            for verdict, word, means in VERDICTS:
                found = [r for r in rows if r["verdict"] == verdict]
                print(_wrap(f"{len(found):>4}  {word}: {means.format(need=need, clear=clear, who=who)}", "", "        "))
                if verdict == "suspect" and found:
                    print(_wrap(", ".join(_whole(f"{r['name']} ({_tally(r)})") for r in found), "        "))
        print()
        print(_wrap(f"One read query, {_shown(QUERY_DIR / 'trace.cypher').replace(os.sep, '/')}, worked this out in "
                    f"{ms:.0f} ms, with no model."))
    print()

    books = len({m["book"] for m in modules})
    print(_wrap(f"The course: {counts['modules']} modules of {_count(books, 'open textbook')}, "
                f"cut into {counts['passages']} passages", "", "  "))
    names = [_module(m["title"], m["book"]) for m in modules]
    width = max((len(n) for n in names), default=0)
    for name, m in zip(names, modules):
        print(f"  {name.ljust(width)}  {m['passages']:>2} passages, {m['concepts']:>2} concepts")
    print()
    print("The map:")
    print(f"  {counts['concepts']} concepts")
    print(f"  {counts['activeLinks']} prerequisite links in use, {counts['rejectedLinks']} rejected")
    if kinds:
        print(_wrap(f"{counts['relations']} other relations: "
                    + ", ".join(_whole(f"{k['n']} {k['type'].lower().replace('_', ' ')}") for k in kinds), "  ", "    "))
        print(f"  {counts['mentions']} passing mentions")
    print(f"  {counts['questions']} questions, each with the passage it was written from")
    print()

    print("Next:")
    for command, what in (
            ("serve", "the page on this computer: this trace drawn, with its evidence and query"),
            ("benchmark", "how often the trace finds a gap that a script planted"),
            ("--help", "every command, with an example of each")):
        print(f"  {_python()} -m studymapper {command}")
        print(_wrap(what, "      "))
    return 0


def cmd_build_example(args: argparse.Namespace) -> int:
    from studymapper.build import build_example, replace_example

    out = Path(args.out)
    counts = build_example(out)
    print(_wrap(f"Built {_shown(out)}: {counts['modules']} modules, {counts['passages']} passages, "
                f"{counts['concepts']} concepts, {counts['activeLinks']} prerequisite links in use", "", "  "))
    if args.replace:
        replace_example(out)
        print(_wrap(f"Replaced {_shown(EXAMPLE_STORE)} with it."))
    return 0


def _port(text: str) -> int:
    """``--port``'s value: a number a socket can listen on. 0 asks the system for any free port."""
    try:
        port = int(text)
    except ValueError:
        port = -1
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"{text!r} is not a port: give a whole number from 1 to 65535")
    return port


def _port_taken(port: int) -> bool:
    """Whether another program on this computer already has the port. Asked on Windows only.

    http.server binds with SO_REUSEADDR. On Windows that option lets a second server take a port that a
    first one is listening on, with no error, so a second `serve` printed its address and waited while
    the browser went on reaching the first. A socket that asks for the address for itself alone is
    refused there, which is the answer wanted. Elsewhere the server's own bind fails with "address
    already in use", and this check would also refuse a port a stopped server has only just let go.
    """
    if os.name != "nt" or port == 0:
        return False
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def cmd_serve(args: argparse.Namespace) -> int:
    from studymapper.web.server import serve

    store = _store(args.store)
    taken = _wrap(f"Port {args.port} is already in use on this computer, perhaps by another `serve`. Stop that one "
                  f"with Ctrl+C, or pass another port, such as --port {args.port + 1 if args.port < 65535 else 8765}.")
    if _port_taken(args.port):
        sys.exit(taken)
    try:
        serve(store, port=args.port, open_browser=not args.no_open,
              store_label=_shown(store).replace(os.sep, "/"))
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            sys.exit(taken)
        sys.exit(_wrap(f"Could not listen on port {args.port} ({error}). Pass --port with another number."))
    return 0


def cmd_build_site(args: argparse.Namespace) -> int:
    from studymapper.export import build_site

    store = _store(args.store)
    wasm = Path(args.wasm)
    if not (wasm / "relate_bg.wasm").is_file():
        sys.exit(_wrap(f"No Relate browser build in {wasm}. Get the package with npm, then pass its folder:")
                 + "\n  npm install --prefix work/browser-deps @relate/relate-wasm@1.5.0"
                 f"\n  {_python()} -m studymapper build-site --wasm work/browser-deps/node_modules/@relate/relate-wasm")
    out = build_site(store, wasm, Path(args.out))
    print(_wrap(f"Built the page in {_shown(out)}. It is static: serve that folder and open it in a browser, "
                "for example with"))
    print(f"  python -m http.server -d {_shown(out)}")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    from studymapper import extract, model
    from studymapper.build import SOURCES_DIR, WORK_DIR
    from studymapper.ingest import read_course

    course = read_course(SOURCES_DIR)
    try:
        client = model.make_client()
    except model.ModelError as error:
        sys.exit(str(error))
    import anthropic  # importable once make_client has succeeded

    print(_wrap(f"Concepts, prerequisites and other relations for {course.title}, with {model.configured_model()}:"))
    try:
        cmap = extract.build_map(course, client=client, workers=args.workers)
    except anthropic.AuthenticationError:
        sys.exit("The API did not accept the credentials. Sign in with `ant auth login`, "
                 "or put ANTHROPIC_API_KEY in .env (see .env.example).")
    except model.ModelError as error:
        sys.exit(f"Stopped: {error}. The answers recorded so far are kept; run the command again to go on.")
    WORK_DIR.mkdir(exist_ok=True)
    (WORK_DIR / "concept-map.json").write_text(extract.to_json(cmap) + "\n", encoding="utf-8")
    print(_wrap(f"{len(cmap.concepts)} concepts and {len(cmap.links)} prerequisite links kept, with "
                f"{len(cmap.relations)} other relations and {len(cmap.mentions)} passing mentions."))
    for note in cmap.notes:
        print(_wrap(note, "  ", "    "))
    flagged = extract.contested(cmap)
    if flagged:
        print(_wrap(f"{len(flagged)} prerequisite links that step 3 contests (kept in use, to be checked):"))
        for link in flagged:
            print(_wrap(f"{link.source} -> {link.target}: {link.typed_as}", "  ", "    "))
    print(_wrap(f"All of it: {_shown(WORK_DIR / 'concept-map.json')}. To put it in the store:"))
    print(f"  {_python()} -m studymapper build-example --replace")
    return 0


def cmd_review_sample(args: argparse.Namespace) -> int:
    from studymapper import extract
    from studymapper.build import SOURCES_DIR
    from studymapper.ingest import read_course

    cmap = extract.build_map(read_course(SOURCES_DIR), client=None, log=lambda *_: None)
    names = {c.id: c.name for c in cmap.concepts}
    sample = extract.review_sample(cmap.links, args.size, args.seed)
    print(_wrap(f"{len(sample)} of the {len(cmap.links)} prerequisite links, drawn at random with seed {args.seed} "
                "(the same draw each time)."))
    print(_wrap("For each, is it right that the first concept needs the second, as the quote shows?"))
    pad = " " * (len(str(len(sample))) + 2)
    for number, link in enumerate(sample, start=1):
        print()
        print(_wrap(f"{number:>{len(pad) - 2}}. {names[link.source]} needs {names[link.target]} ({link.kind})", "", pad))
        print(_wrap(f"\"{link.quote}\" ({link.passage_id})", pad))
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    from studymapper import benchmark

    # Nothing is printed while it runs, and a silent minute looks like a command that has hung.
    print(_wrap("Making the invented students and tracing each one. This takes a minute or two; the figures are "
                "printed when it is done."), file=sys.stderr, flush=True)
    results = benchmark.run(Path(args.work))
    for line in benchmark.report(results).splitlines():  # the report's own lines run to 250 columns
        indent = line[:len(line) - len(line.lstrip())]
        print(_wrap(line.strip(), indent, indent + "    "))
    print()
    text = benchmark.to_json(results)
    if args.write:
        benchmark.RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(benchmark.RESULTS_FILE, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        print(_wrap(f"Wrote {_shown(benchmark.RESULTS_FILE)}."))
        return 0
    kept = benchmark.RESULTS_FILE.read_text(encoding="utf-8") if benchmark.RESULTS_FILE.is_file() else None
    if kept == text:
        print(_wrap(f"This run gives exactly the figures in {_shown(benchmark.RESULTS_FILE)}."))
        return 0
    # The second sentence used to be printed only where there was no file: it was joined to that half alone.
    print(_wrap((f"This run differs from {_shown(benchmark.RESULTS_FILE)}" if kept is not None else
                 f"There is no {_shown(benchmark.RESULTS_FILE)} yet")
                + ". Run again with --write to put these figures there."))
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    # Passages hold mathematical symbols; print them even where the console's default encoding cannot.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and (stream.encoding or "").lower() not in ("utf-8", "utf8"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    # Through a pipe or into a file, Python keeps what is printed until there is a block of it. Then `serve`
    # showed no address until it was stopped. Each line now goes out as it is printed.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)

    try:
        code = _run(list(sys.argv[1:] if argv is None else argv))
        sys.stdout.flush()
        return code
    except OSError as error:
        if not _reader_left(error):
            raise
        # `... | head -n 3` has read what it wanted and gone. Nothing is wrong, and there is nobody to tell:
        # send the rest nowhere, so that Python's own last flush does not complain either.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
        return 1


def _reader_left(error: OSError) -> bool:
    """Whether the error is that whatever read this command's output has stopped reading."""
    if isinstance(error, BrokenPipeError):
        return True
    if os.name == "nt" and error.errno == errno.EINVAL:  # what Windows gives for a write to a closed pipe
        try:
            sys.stdout.flush()  # still fails if standard output is the pipe that closed
        except OSError:
            return True
    return False


def _run(given: List[str]) -> int:
    """Run the command the arguments name."""
    if given and given[0] == "help":  # `help` and `help serve`, for --help and `serve --help`
        given = given[1:] + ["--help"]
    parser, names = _parser()
    if not given:  # the bare command: show what there is to run
        parser.print_help(sys.stderr)
        return 2
    word = next((a for a in given if not a.startswith("-")), None)
    if word is not None and word not in names:
        near = difflib.get_close_matches(word, names, n=1, cutoff=0.8)  # `demos`, not a far guess
        parser.error(f"there is no command {word!r}." + (f" Did you mean {near[0]}?" if near else "")
                     + f" The commands are {', '.join(names[:-1])} and {names[-1]}.")
    args, unknown = parser.parse_known_args(given)
    if unknown:  # refused by the command's own parser, so that the usage and the help it points to are that command's
        args.parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    try:
        return args.func(args)
    except KeyboardInterrupt:  # Ctrl+C, for one in the minute or two the benchmark takes: a choice, not a fault
        print("\nStopped.", file=sys.stderr)
        return 130
    except SystemExit as stop:
        if isinstance(stop.code, str):  # a reason to stop, from this file or another module: in lines that fit
            stop.code = "\n".join(line if line.startswith(" ") else _wrap(line) for line in stop.code.split("\n"))
        raise
    except ModuleNotFoundError as error:
        if error.name != "relate":
            raise
        sys.exit(_wrap("StudyMapper needs the relate-db package, and this Python does not have it. From the root of "
                       "the clone, run the command through uv, which installs it, or install it yourself first:")
                 + f"\n  uv run --locked {PROG} {' '.join(given)}\n  pip install -r requirements.txt")
    except Exception as error:
        relate = sys.modules.get("relate")
        if relate is None or not isinstance(error, relate.Error):
            raise
        sys.exit(_wrap(f"Relate stopped this command: {error}"))


def _count_given(text: str) -> int:
    """The value of an option that says how many: a whole number, 1 or more."""
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a count: give a whole number, 1 or more")
    return number


PROG = "python -m studymapper"
ABOUT = ("StudyMapper maps what a student has shown they understand, then relates each wrong answer to the "
         "earlier idea they're missing. The course is a Relate graph of concepts and prerequisites, committed "
         "in store/example.")


class _Help(argparse.RawDescriptionHelpFormatter):
    """Help in lines of at most WIDTH whatever the terminal's width, with examples left as they are written."""

    def __init__(self, prog: str, **more: Any) -> None:
        super().__init__(prog, width=WIDTH, **more)


class _Parser(argparse.ArgumentParser):
    """argparse, with an error that fits the terminal and says where the help is."""

    def error(self, message: str) -> "NoReturn":
        self.print_usage(sys.stderr)
        self.exit(2, _wrap(f"{self.prog}: error: {message}") + "\nFor what it does and its options:\n"
                  f"  {_python()}{self.prog[len('python'):]} --help\n")


class _Commands:
    """What a command is added through, by this file and by a module's ``register(commands)``.

    It has argparse's ``add_parser``. A command added through it is accepted by name, listed in --help with
    the line it gave as ``help``, laid out in lines of at most WIDTH, and refused in this file's words, with
    its own usage, when its arguments are wrong.
    """

    def __init__(self, subparsers: Any) -> None:
        self._subparsers = subparsers
        self.listed: List[Tuple[str, str]] = []  # each command's name and its one line, in the order added

    def add_parser(self, name: str, **options: Any) -> argparse.ArgumentParser:
        summary = options.get("help") or ""
        self.listed.append((name, summary))
        options.setdefault("formatter_class", _Help)
        if summary:  # a command that gives no description says at least its one line in its own help
            options.setdefault("description", _wrap(summary[0].upper() + summary[1:].rstrip(".") + "."))
        sub = self._subparsers.add_parser(name, **options)
        sub.set_defaults(parser=sub)  # the parser to refuse a mistyped option with: see _run
        return sub


def _examples(*commands: str) -> str:
    """A help page's last part: commands to copy, each whole on its own line however long it is."""
    return ("example:" if len(commands) == 1 else "examples:") + "".join(f"\n  {command}" for command in commands)


def _parser() -> Tuple[argparse.ArgumentParser, List[str]]:
    """The parser, and the commands' names in the order the help lists them: what a reader runs first, first."""
    run = f"{_python()} -m studymapper"
    parser = _Parser(prog=PROG, usage="%(prog)s [-h] [--version] <command> ...", formatter_class=_Help)
    parser.add_argument("--version", action="version", version=f"StudyMapper {__version__}")
    # The commands are listed in the description below, one line each, so argparse's own list is left out.
    subparsers = parser.add_subparsers(dest="command", metavar="<command>", prog=PROG, help=argparse.SUPPRESS)
    subparsers.required = True
    commands = _Commands(subparsers)

    def command(name: str, summary: str, about: str, examples: List[str], func: Any) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=summary, description=_wrap(about), epilog=_examples(*examples))
        sub.set_defaults(func=func)
        return sub

    demo = command(
        "demo", "print the trace of Sam's last wrong answer, back to the gap",
        "Prints where the last wrong answer of Sam, an invented student, traces back to: the concept Sam's own "
        "answers point to, the chain of prerequisite links to it in the book's words, and the verdict on every "
        "concept the trace reached. Then what the store holds. The store is opened read-only, and no key, "
        "account or network is needed.",
        [f"{run} demo"], cmd_demo)
    demo.add_argument("--store", metavar="FOLDER", default=str(EXAMPLE_STORE),
                      help="a Relate store folder (default: store/example)")

    page = command(
        "serve", "open the page on this computer, with the store read-only",
        "Serves the page at http://127.0.0.1:8765 and opens it in your browser: the trace drawn with its "
        "evidence, the map, and a Cypher console. Relate answers every query from inside this Python process, "
        "with the store open read-only. Ctrl+C stops it. No key, account or network is needed.",
        [f"{run} serve", f"{run} serve --port 8766 --no-open"], cmd_serve)
    page.add_argument("--store", metavar="FOLDER", default=str(EXAMPLE_STORE),
                      help="a Relate store folder (default: store/example)")
    page.add_argument("--port", metavar="NUMBER", type=_port, default=8765, help="the port on 127.0.0.1 (default: 8765)")
    page.add_argument("--no-open", action="store_true", help="do not open a browser")

    bench = command(
        "benchmark", "how often the trace finds a planted gap (a minute or two)",
        "Makes the invented students again, each with one gap planted, and prints how often the trace names "
        "that gap, beside methods that read no prerequisite link. Without --write it then checks that the run "
        "gives exactly the figures in data/benchmark/results.json, and exits with 1 if it does not. It takes a "
        "minute or two and prints when it is done. No key or network is needed.",
        [f"{run} benchmark"], cmd_benchmark)
    bench.add_argument("--work", metavar="FOLDER", default=str(REPO_DIR / "work" / "benchmark"),
                       help="where to build the copies of the store the students go into (default: work/benchmark)")
    bench.add_argument("--write", action="store_true", help="write the figures to data/benchmark/results.json "
                       "(without it, check that a full run gives the figures already there)")

    # The commands that live in their own modules add themselves here, and --help lists them at this place.
    # Another module's commands take one import at the top of this file and one call below.
    register_context(commands)
    register_course(commands)
    register_findgap(commands)
    register_mcp(commands)
    register_bundle(commands)
    register_desktop(commands)

    build = command(
        "build-example", "rebuild the example store from data/, into work/example",
        "Builds the store again, in work/example, from the course text in data/sources/ and the model answers "
        "recorded in data/recordings/. No model is called and no key is needed. With --replace the new store "
        "then takes the place of store/example.",
        [f"{run} build-example"], cmd_build_example)
    build.add_argument("--out", metavar="FOLDER", default=str(REPO_DIR / "work" / "example"),
                       help="where to build (default: work/example)")
    build.add_argument("--replace", action="store_true", help="then put the new store in place as store/example")

    site = command(
        "build-site", "build the static page that runs Relate in the browser tab",
        "Puts the page together in work/site as static files, with the store exported as write statements and "
        "Relate's browser build (WebAssembly) to replay and query them in the tab. This is the page GitHub "
        "Pages publishes. It needs the @relate/relate-wasm package, which npm fetches.",
        ["npm install --prefix work/browser-deps @relate/relate-wasm@1.5.0",
         f"{run} build-site --wasm work/browser-deps/node_modules/@relate/relate-wasm"], cmd_build_site)
    site.add_argument("--wasm", metavar="FOLDER", required=True, help="the folder of the @relate/relate-wasm package")
    site.add_argument("--store", metavar="FOLDER", default=str(EXAMPLE_STORE),
                      help="the store to export (default: store/example)")
    site.add_argument("--out", metavar="FOLDER", default=str(REPO_DIR / "work" / "site"),
                      help="where to put it (default: work/site)")

    live = command(
        "extract", "ask the model for the map again (needs a sign-in or key)",
        "Asks the Anthropic API for the example's concepts, prerequisite links and other relations, and writes "
        "them to work/concept-map.json. Answers already recorded in data/recordings/ are replayed; only a "
        "missing or out-of-date one is asked for. It is the one command that calls a model: it needs Python "
        "3.10 or later with the Anthropic SDK, and `ant auth login` or a key in .env (see .env.example).",
        ["uv run --locked --group live python -m studymapper extract"] if run.startswith("uv ") else
        ["pip install -r requirements-live.txt", f"{run} extract"], cmd_extract)
    live.add_argument("--workers", metavar="N", type=_count_given, default=4, help="requests sent at once (default: 4)")

    review = command(
        "review-sample", "print a random sample of prerequisite links to check by hand",
        "Prints a random sample of the map's prerequisite links, each with the quote it was drawn from and the "
        "passage that holds it, to judge by hand: is it right that the first concept needs the second? The same "
        "seed draws the same sample.",
        [f"{run} review-sample --size 80 --seed 20261207"], cmd_review_sample)
    review.add_argument("--size", metavar="N", type=_count_given, default=40, help="how many links (default: 40)")
    review.add_argument("--seed", metavar="N", type=int, default=20261207,
                        help="the draw (default: 20261207, the second check; the first used 20261206)")

    pad = max(len(name) for name, _ in commands.listed)
    parser.description = "\n".join(
        [_wrap(ABOUT), "", "commands:",
         # a line a module gave that is too long for the column goes on under its own first word
         *(_wrap(summary, f"  {name:<{pad}}  ", " " * (pad + 4)) if summary else f"  {name}"
           for name, summary in commands.listed), "",
         _wrap("Only extract needs a key, an account or the network.")])
    parser.epilog = _examples(f"{run} demo", f"{run} serve", f"{run} serve --help")
    return parser, [name for name, _ in commands.listed]

"""``python -m studymapper <command>``, run from the root of the clone."""

from __future__ import annotations

import argparse
import os
import re
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from studymapper import __version__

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


KEPT = " "  # a space that _wrap does not end a line at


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
    print(f"Built {_shown(out)}: {counts['modules']} modules, {counts['passages']} passages, "
          f"{counts['concepts']} concepts, {counts['activeLinks']} prerequisite links in use")
    if args.replace:
        replace_example(out)
        print(f"Replaced {_shown(EXAMPLE_STORE)} with it.")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from studymapper.web.server import serve

    store = _store(args.store)
    try:
        serve(store, port=args.port, open_browser=not args.no_open,
              store_label=_shown(store).replace(os.sep, "/"))
    except OSError as error:
        sys.exit(f"Could not listen on port {args.port} ({error}). Pass --port with another number.")
    return 0


def cmd_build_site(args: argparse.Namespace) -> int:
    from studymapper.export import build_site

    store = _store(args.store)
    wasm = Path(args.wasm)
    if not (wasm / "relate_bg.wasm").is_file():
        sys.exit(f"No Relate browser build in {wasm}. Get it with `npm install @relate/relate-wasm@1.5.0` "
                 "and pass node_modules/@relate/relate-wasm.")
    out = build_site(store, wasm, Path(args.out))
    print(f"Built the page in {_shown(out)}. It is static: serve that folder, for example with "
          f"`python -m http.server -d {_shown(out)}`, and open it in a browser.")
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

    print(f"Concepts, prerequisites and other relations for {course.title}, with {model.configured_model()}:")
    try:
        cmap = extract.build_map(course, client=client, workers=args.workers)
    except anthropic.AuthenticationError:
        sys.exit("The API did not accept the credentials. Sign in with `ant auth login`, "
                 "or put ANTHROPIC_API_KEY in .env (see .env.example).")
    except model.ModelError as error:
        sys.exit(f"Stopped: {error}. The answers recorded so far are kept; run the command again to go on.")
    WORK_DIR.mkdir(exist_ok=True)
    (WORK_DIR / "concept-map.json").write_text(extract.to_json(cmap) + "\n", encoding="utf-8")
    print(f"{len(cmap.concepts)} concepts and {len(cmap.links)} prerequisite links kept, with "
          f"{len(cmap.relations)} other relations and {len(cmap.mentions)} passing mentions.")
    for note in cmap.notes:
        print(f"  {note}")
    flagged = extract.contested(cmap)
    if flagged:
        print(f"{len(flagged)} prerequisite links that step 3 contests (kept in use, to be checked):")
        for link in flagged:
            print(f"  {link.source} -> {link.target}: {link.typed_as}")
    print(f"All of it: {_shown(WORK_DIR / 'concept-map.json')}. "
          "To put it in the store: python -m studymapper build-example --replace")
    return 0


def cmd_review_sample(args: argparse.Namespace) -> int:
    from studymapper import extract
    from studymapper.build import SOURCES_DIR
    from studymapper.ingest import read_course

    cmap = extract.build_map(read_course(SOURCES_DIR), client=None, log=lambda *_: None)
    names = {c.id: c.name for c in cmap.concepts}
    sample = extract.review_sample(cmap.links, args.size, args.seed)
    print(f"{len(sample)} of the {len(cmap.links)} prerequisite links, drawn at random with seed {args.seed} "
          "(the same draw each time).")
    print("For each, is it right that the first concept needs the second, as the quote shows?")
    for number, link in enumerate(sample, start=1):
        print()
        print(f"{number:>2}. {names[link.source]} needs {names[link.target]} ({link.kind})")
        print(f"    \"{link.quote}\" ({link.passage_id})")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    from studymapper import benchmark

    results = benchmark.run(Path(args.work))
    print(benchmark.report(results))
    print()
    text = benchmark.to_json(results)
    if args.write:
        benchmark.RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(benchmark.RESULTS_FILE, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        print(f"Wrote {_shown(benchmark.RESULTS_FILE)}.")
        return 0
    kept = benchmark.RESULTS_FILE.read_text(encoding="utf-8") if benchmark.RESULTS_FILE.is_file() else None
    if kept == text:
        print(f"This run gives exactly the figures in {_shown(benchmark.RESULTS_FILE)}.")
        return 0
    print(f"This run differs from {_shown(benchmark.RESULTS_FILE)}"
          if kept is not None else f"There is no {_shown(benchmark.RESULTS_FILE)} yet"
          ". Run again with --write to put these figures there.")
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    # Passages hold mathematical symbols; print them even where the console's default encoding cannot.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and (stream.encoding or "").lower() not in ("utf-8", "utf8"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="python -m studymapper",
        description="StudyMapper: a course as a Relate graph of concepts and prerequisites.",
    )
    parser.add_argument("--version", action="version", version=f"StudyMapper {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="<command>")
    commands.required = True

    demo = commands.add_parser("demo", help="print what the example store holds (no key, read-only)")
    demo.add_argument("--store", default=str(EXAMPLE_STORE), help="a Relate store folder (default: store/example)")
    demo.set_defaults(func=cmd_demo)

    build = commands.add_parser("build-example", help="rebuild the example store from data/ (no key)")
    build.add_argument("--out", default=str(REPO_DIR / "work" / "example"), help="where to build (default: work/example)")
    build.add_argument("--replace", action="store_true", help="then put the new store in place as store/example")
    build.set_defaults(func=cmd_build_example)

    page = commands.add_parser("serve", help="open the page on this computer, with the store read-only (no key)")
    page.add_argument("--store", default=str(EXAMPLE_STORE), help="a Relate store folder (default: store/example)")
    page.add_argument("--port", type=int, default=8765, help="the port on 127.0.0.1 (default: 8765)")
    page.add_argument("--no-open", action="store_true", help="do not open a browser")
    page.set_defaults(func=cmd_serve)

    site = commands.add_parser("build-site", help="put the page together as static files, with Relate's browser build")
    site.add_argument("--wasm", required=True, help="the folder of the @relate/relate-wasm package")
    site.add_argument("--store", default=str(EXAMPLE_STORE), help="the store to export (default: store/example)")
    site.add_argument("--out", default=str(REPO_DIR / "work" / "site"), help="where to put it (default: work/site)")
    site.set_defaults(func=cmd_build_site)

    live = commands.add_parser(
        "extract", help="ask the model for the example's concepts, prerequisites and other relations (needs a sign-in or key)")
    live.add_argument("--workers", type=int, default=4, help="requests sent at once (default: 4)")
    live.set_defaults(func=cmd_extract)

    review = commands.add_parser("review-sample", help="print a random sample of prerequisite links to check by hand")
    review.add_argument("--size", type=int, default=40, help="how many links (default: 40)")
    review.add_argument("--seed", type=int, default=20261207,
                        help="the draw (default: 20261207, the second check; the first used 20261206)")
    review.set_defaults(func=cmd_review_sample)

    bench = commands.add_parser(
        "benchmark", help="how often the trace finds a planted gap, against two methods that do not use the links (no key)")
    bench.add_argument("--work", default=str(REPO_DIR / "work" / "benchmark"),
                       help="where to build the copies of the store the students go into (default: work/benchmark)")
    bench.add_argument("--write", action="store_true", help="write the figures to data/benchmark/results.json "
                       "(without it, check that a full run gives the figures already there)")
    bench.set_defaults(func=cmd_benchmark)

    args = parser.parse_args(argv)
    return args.func(args)

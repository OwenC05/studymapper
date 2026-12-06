"""``python -m studymapper <command>``, run from the root of the clone."""

from __future__ import annotations

import argparse
import os
import sys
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


def cmd_demo(args: argparse.Namespace) -> int:
    import relate

    from studymapper.graph import Graph

    store = _store(args.store)
    with Graph(store, read_only=True) as graph:
        counts = graph.run_named("counts")[0]
        modules = graph.run(
            "MATCH (m:Module) "
            "RETURN m.position AS position, m.title AS title, "
            "COUNT { (m)-[:HAS_PASSAGE]->(:Passage) } AS passages, "
            "COUNT { (m)-[:HAS_PASSAGE]->(:Passage)-[:INTRODUCES]->(:Concept) } AS concepts "
            "ORDER BY position"
        )
        kinds = graph.run("MATCH (:Concept)-[r]->(:Concept) WHERE type(r) <> 'REQUIRES' "
                          "RETURN type(r) AS type, count(*) AS n ORDER BY n DESC, type")
    print(f"StudyMapper {__version__} with Relate {relate.__version__}")
    print(f"Store: {_shown(store)} (opened read-only; no file is changed)")
    print()
    print(f"  {counts['modules']} modules, {counts['passages']} passages")
    print(f"  {counts['concepts']} concepts")
    print(f"  {counts['activeLinks']} prerequisite links in use, {counts['rejectedLinks']} rejected")
    if kinds:
        print(f"  {counts['relations']} other relations: "
              + ", ".join(f"{k['n']} {k['type'].lower().replace('_', ' ')}" for k in kinds))
        print(f"  {counts['mentions']} passing mentions")
    print()
    for m in modules:
        print(f"  {m['position']:>2}. {m['title']}: {m['passages']} passages, {m['concepts']} concepts")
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

    live = commands.add_parser(
        "extract", help="ask the model for the example's concepts, prerequisites and other relations (needs a sign-in or key)")
    live.add_argument("--workers", type=int, default=4, help="requests sent at once (default: 4)")
    live.set_defaults(func=cmd_extract)

    review = commands.add_parser("review-sample", help="print a random sample of prerequisite links to check by hand")
    review.add_argument("--size", type=int, default=40, help="how many links (default: 40)")
    review.add_argument("--seed", type=int, default=20261207,
                        help="the draw (default: 20261207, the second check; the first used 20261206)")
    review.set_defaults(func=cmd_review_sample)

    args = parser.parse_args(argv)
    return args.func(args)

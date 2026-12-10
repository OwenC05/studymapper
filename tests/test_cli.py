"""What the commands print in a terminal: `python -m studymapper ...`, on the committed store, offline."""

import contextlib
import io
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from studymapper import benchmark, build, cli, export, student
from studymapper.build import EXAMPLE_STORE
from studymapper.graph import Graph
from studymapper.model import REPO_DIR
from studymapper.web import server
from studymapper.web.server import STATIC_DIR

SAM = student.settings()


def said(*argv, uv=True):
    """What a command prints on each stream and the code it exits with, as a shell would see them.

    ``uv`` says whether it is run as `uv run` runs it, with the variables uv sets.
    """
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ):
        for name in ("UV", "UV_RUN_RECURSION_DEPTH"):
            os.environ.pop(name, None)
        if uv:
            os.environ["UV"] = "uv"
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(argv))
            except SystemExit as stopped:  # Python prints a message given to sys.exit, and exits with 1
                code = stopped.code
                if isinstance(code, str):
                    err.write(code + "\n")
                    code = 1
    return out.getvalue(), err.getvalue(), code


def run(*argv, uv=True):
    """What a command prints, and what it returns."""
    out, _, code = said(*argv, uv=uv)
    return out, code


def too_wide(text):
    """The lines longer than the commands allow themselves, apart from a command to copy, which is kept whole."""
    return [line for line in text.splitlines()
            if len(line) > cli.WIDTH and not re.match(r"  (uv|python|npm|pip) ", line)]


def sams_trace():
    """The trace's rows for Sam's last wrong answer, asked of the store directly."""
    with Graph(EXAMPLE_STORE, read_only=True) as graph:
        last = graph.run("MATCH (:Student {id: $s})-[:HAD]->()-[:INCLUDES]->(a:Attempt {correct: false}) "
                         "RETURN a.id AS id, a.atMs AS atMs ORDER BY a.atMs DESC LIMIT 1", {"s": SAM["id"]})[0]
        return graph.run_named("trace", {"student": SAM["id"], "attempt": last["id"], "asOf": last["atMs"],
                                         "excluded": [], **cli.RULE})


class DemoTest(unittest.TestCase):
    """`demo` is the first command the README gives, so it is the first thing a reader sees run."""

    @classmethod
    def setUpClass(cls):
        cls.text, cls.code = run("demo")
        cls.lines = cls.text.splitlines()
        cls.rows = sams_trace()

    def test_it_ends_well_and_every_line_fits_80_columns(self):
        self.assertEqual(self.code, 0)
        self.assertEqual([line for line in self.lines if len(line) > cli.WIDTH], [])
        self.assertLess(cli.WIDTH, 80)

    def test_the_diagnosis_is_read_before_the_course_and_the_map(self):
        top = self.rows[0]
        self.assertEqual(top["id"], SAM["gap"])
        named = self.lines.index(f"    {top['name']}")
        self.assertLess(named, 15)  # on the first screen, under the question it starts from
        self.assertLess(named, next(n for n, line in enumerate(self.lines) if line.startswith("The course:")))
        self.assertLess(named, self.lines.index("The map:"))

    def test_it_counts_the_answers_for_and_against_as_the_trace_does(self):
        top = self.rows[0]
        self.assertEqual((top["passes"], top["fails"], top["hits"]), (1, 2, 7))
        self.assertIn("  Suspected: 1 answer for it, 9 against.", self.lines)
        text = " ".join(self.text.split())
        self.assertIn("Against it: two wrong answers to its own questions, and seven wrong answers to other "
                      "questions that show a misunderstanding of it. For it: one right answer.", text)

    def test_it_gives_every_verdict_in_the_pages_words_with_how_many_concepts_have_it(self):
        self.assertIn(f"The trace reached {len(self.rows)} concepts, up to four links back.", self.text)
        for verdict, word, _ in cli.VERDICTS:
            with self.subTest(verdict=verdict):
                count = sum(1 for r in self.rows if r["verdict"] == verdict)
                self.assertTrue(any(re.match(rf" *{count}  {word}: ", line) for line in self.lines), word)
        self.assertEqual({r["verdict"] for r in self.rows} - {v for v, _, _ in cli.VERDICTS}, set())
        suspects = [r for r in self.rows if r["verdict"] == "suspect"]
        self.assertGreater(len(suspects), 1)
        for r in suspects:
            self.assertIn(f"{r['name']} ({r['passes']} for, {r['fails'] + r['hits']} against)", self.text)

    def test_its_verdict_words_and_what_they_mean_are_the_pages(self):
        page = (STATIC_DIR / "trace.js").read_text(encoding="utf-8")
        self.assertEqual([word for _, word, _ in cli.VERDICTS], ["Suspected", "Unclear", "No answers yet", "Ruled out"])
        for _, word, means in cli.VERDICTS:
            with self.subTest(word=word):
                self.assertIn(f'"{word}"', page)
                # the part of the sentence the page does not fill in from its own NEED, CLEAR or student
                fixed = max(re.split(r"\{\w+\}", means), key=len).strip()
                self.assertIn(fixed, page)

    def test_it_shows_the_chain_with_the_books_words_and_where_they_are_from(self):
        text = " ".join(self.text.split())
        names = {r["id"]: r["name"] for r in self.rows}
        links = self.rows[0]["links"]
        self.assertEqual(len(links), 2)
        for link in links:
            self.assertIn(f"{names[link['from']]} needs {names[link['to']]} (uses it) \"{link['quote']}\"", text)
        self.assertIn("Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree", text)
        # a bound is not broken over two lines
        self.assertTrue(any("O(E log V)" in line for line in self.lines))

    def test_it_names_the_query_file_it_ran_and_the_time_it_took(self):
        said = re.search(r"One read query, (\S+), worked this out in (\d+) ms, with no model\.",
                         " ".join(self.text.split()))
        self.assertTrue(said, self.text)
        self.assertTrue((REPO_DIR / said.group(1)).is_file(), said.group(1))
        self.assertEqual(said.group(1), "studymapper/queries/trace.cypher")

    def test_it_says_sam_is_invented_and_that_no_file_is_changed(self):
        text = " ".join(self.text.split())
        self.assertIn("Sam is an invented student: a script wrote all 257 of Sam's answers, over 10 sessions.", text)
        self.assertIn("(opened read-only; no file is changed)", self.lines[1])

    def test_it_ends_with_what_to_run_next_as_this_run_was_started(self):
        tail = self.lines[self.lines.index("Next:"):]
        self.assertEqual(tail[1], "  uv run --locked python -m studymapper serve")
        self.assertIn("  uv run --locked python -m studymapper --help", tail)
        plain, _ = run("demo", uv=False)  # the README's pip path: no uv to run
        self.assertIn("\n  python -m studymapper serve\n", plain)
        self.assertNotIn("uv run", plain)

    def test_with_no_suspect_it_says_so_and_names_no_concept(self):
        asked = Graph.run_named

        def nothing_suspected(graph, name, params=None):
            rows = asked(graph, name, params)
            return [{**r, "verdict": "unclear"} for r in rows] if name == "trace" else rows

        with mock.patch.object(Graph, "run_named", nothing_suspected):
            text, code = run("demo")
        self.assertEqual(code, 0)
        said = " ".join(text.split())
        self.assertIn("Sam's own answers point to no one concept: none has at least three more answers against it "
                      "than for it. The script planted one gap in Sam's answers: Heap property.", said)
        self.assertNotIn("Suspected:", text.split("Its verdict on each:")[0])
        self.assertIn("   0  Suspected: ", text)
        self.assertEqual([line for line in text.splitlines() if len(line) > cli.WIDTH], [])


def documented_commands():
    """Every `python -m studymapper ...` the README and the docs give, as the words after it."""
    found = []
    for path in [REPO_DIR / "README.md", *sorted((REPO_DIR / "docs").glob("*.md"))]:
        for rest in re.findall(r"python -m studymapper ([^`\n]+)", path.read_text(encoding="utf-8")):
            found.append((path.name, shlex.split(rest)))
    return found


OWN = ["demo", "serve", "benchmark", "build-example", "build-site", "extract", "review-sample"]  # cli.py's own


class RegisteredCommandsTest(unittest.TestCase):
    """The commands that live in their own modules and add themselves with ``register(commands)``."""

    FROM_MODULES = {"context": "print a cited tutor pack for a wrong answer, without sending it to a model",
                    "check-course": "check a hand-written course folder",
                    "build-course": "build a Relate store from a checked course folder",
                    "trace": "trace a student's answer in a Relate store",
                    "find-gap": "find your own gap: answer a few questions chosen from the graph (no key)",
                    "mcp": "serve the graph to your own assistant over MCP: it asks, Relate remembers (no key)",
                    "rehearse": "play a scripted chat through the MCP server, to see what the tools do (no model)",
                    "bundle": "build the one-step installer for Claude Desktop",
                    "desktop": "show how to connect this clone to Claude Desktop"}

    def test_they_are_listed_in_the_help_with_the_line_each_gave(self):
        out, err, code = said("--help")
        self.assertEqual((code, err), (0, ""))
        names = cli._parser()[1]
        self.assertEqual(sorted(names), sorted(OWN + list(self.FROM_MODULES)))
        self.assertEqual(names[:3], ["demo", "serve", "benchmark"])  # the README's first commands still come first
        listing = " ".join(out.split("commands:\n")[1].split("\n\n")[0].split())
        for name, line in self.FROM_MODULES.items():
            self.assertIn(f"{name} {line}", listing)
        self.assertEqual(too_wide(out), [])

    def test_each_has_help_that_says_what_it_does_in_lines_that_fit(self):
        for name, line in self.FROM_MODULES.items():
            with self.subTest(command=name):
                out, err, code = said(name, "--help")
                self.assertEqual((code, err), (0, ""))
                self.assertRegex(out, rf"^usage: python -m studymapper {name} \[-h\](?: |\n)")
                self.assertIn(line[0].upper() + line[1:] + ".", " ".join(out.split()))
                self.assertEqual(too_wide(out), [])

    def test_wrong_arguments_get_the_commands_own_usage_and_never_a_traceback(self):
        # check-course, build-course and trace need arguments; context needs none, so its option is what is wrong.
        for name in self.FROM_MODULES:
            with self.subTest(command=name):
                out, err, code = said(name, "--no-such-option")
                self.assertEqual((out, code), ("", 2))
                self.assertRegex(err, rf"^usage: python -m studymapper {name} \[-h\](?: |\n)")
                self.assertTrue(err.endswith(f"\n  uv run --locked python -m studymapper {name} --help\n"), err)
                self.assertEqual(too_wide(err), [])
        self.assertIn("context: error: unrecognized arguments: --no-such-option", said("context", "--no-such-option")[1])

    def test_another_module_needs_one_call_to_register(self):
        """What another module's register does, in place of the last of the three calls cli.py makes."""
        def register(commands):
            parser = commands.add_parser("find-gap", help="find your own gap: answer a few questions (no key)")
            parser.add_argument("--target", metavar="T")
            parser.set_defaults(func=lambda args: print(f"target {args.target}") or 0)

        with mock.patch.object(cli, "register_findgap", register):  # in place of the find-gap that ships
            names = cli._parser()[1]
            self.assertEqual(names[names.index("trace") + 1], "find-gap")  # listed where it was registered
            self.assertIn("\n  find-gap       find your own gap: answer a few questions (no key)\n", said("--help")[0])
            self.assertEqual(said("find-gap", "--target", "heap"), ("target heap\n", "", 0))
            self.assertIn("\n\nFind your own gap: answer a few questions (no key).\n\n", said("find-gap", "--help")[0])
            out, err, code = said("find-gap", "--targte", "heap")
            self.assertEqual((out, code), ("", 2))
            self.assertTrue(err.startswith("usage: python -m studymapper find-gap [-h] [--target T]\n"), err)
            self.assertIn("unrecognized arguments: --targte heap", err)
            # the find-gap that ships is not there now: its own options are refused
            self.assertIn("unrecognized arguments: --table", said("find-gap", "--table")[1])


class HelpTest(unittest.TestCase):
    """`--help` says in a line what each command does, and each command's own help gives an example to copy."""

    @classmethod
    def setUpClass(cls):
        cls.names = cli._parser()[1]

    def test_the_help_says_in_one_line_what_each_command_does(self):
        out, err, code = said("--help")
        self.assertEqual((code, err), (0, ""))
        listed = re.findall(r"^  ([a-z-]+)  +(\S.*)$", out.split("commands:\n")[1].split("\n\n")[0], re.M)
        self.assertEqual([name for name, _ in listed], self.names)
        self.assertEqual(self.names[:2], ["demo", "serve"])  # what a reader runs first comes first
        self.assertTrue(all(len(summary) > 20 for _, summary in listed), listed)
        self.assertIn("uv run --locked python -m studymapper demo", out)
        self.assertEqual(too_wide(out), [])
        # the README's pitch, word for word
        self.assertIn("maps what a student has shown they understand, then relates each wrong answer to the earlier "
                      "idea they're missing", " ".join(out.split()))

    def test_each_commands_help_says_what_it_does_and_gives_an_example_that_parses(self):
        parser = cli._parser()[0]
        for name in OWN:
            with self.subTest(command=name):
                out, err, code = said(name, "--help")
                self.assertEqual((code, err), (0, ""))
                usage, about, *_ = out.split("\n\n")
                self.assertTrue(usage.startswith(f"usage: python -m studymapper {name} "), usage)
                self.assertGreater(len(about.split()), 20, about)
                self.assertEqual(too_wide(out), [])
                examples = re.findall(r"^  (?:uv run .*?)?python -m studymapper (.+)$",
                                      re.split(r"\nexamples?:\n", out)[-1], re.M)
                self.assertTrue(examples and all(words.split()[0] == name for words in examples), out)
                for words in examples:
                    with contextlib.redirect_stderr(io.StringIO()) as refused:
                        parser.parse_args(shlex.split(words))  # exits, with a message, if an example is wrong
                    self.assertEqual(refused.getvalue(), "")

    def test_an_example_is_written_as_the_run_was_started(self):
        self.assertIn("  uv run --locked python -m studymapper serve --port 8766 --no-open", said("serve", "--help")[0])
        plain = said("serve", "--help", uv=False)[0]
        self.assertIn("\n  python -m studymapper serve --port 8766 --no-open", plain)
        self.assertNotIn("uv run", plain)
        # the live path needs its own packages, by the README's command or by pip
        self.assertIn("  uv run --locked --group live python -m studymapper extract", said("extract", "--help")[0])
        self.assertIn("  pip install -r requirements-live.txt\n  python -m studymapper extract",
                      said("extract", "--help", uv=False)[0])
        self.assertTrue((REPO_DIR / "requirements-live.txt").is_file())

    def test_every_command_the_readme_and_the_docs_give_still_parses(self):
        parser = cli._parser()[0]
        given = documented_commands()
        self.assertGreater(len(given), 8)
        self.assertTrue({"demo", "serve", "benchmark", "build-example", "build-site", "extract", "review-sample"}
                        <= {words[0] for _, words in given})
        for where, words in given:
            with self.subTest(file=where, command=" ".join(words)):
                with contextlib.redirect_stderr(io.StringIO()) as refused:
                    args = parser.parse_args(words)
                self.assertEqual(refused.getvalue(), "")
                self.assertTrue(callable(args.func))

    def test_with_no_command_it_shows_the_commands_and_exits_with_2(self):
        out, err, code = said()
        self.assertEqual((out, code), ("", 2))
        self.assertEqual(err, said("--help")[0])

    def test_help_as_a_word_is_the_help(self):
        self.assertEqual(said("help"), said("--help"))
        self.assertEqual(said("help", "serve"), said("serve", "--help"))

    def test_a_command_that_does_not_exist_gets_the_ones_that_do(self):
        out, err, code = said("launch")
        self.assertEqual((out, code), ("", 2))
        self.assertIn(f"there is no command 'launch'. The commands are {', '.join(self.names[:-1])} and "
                      f"{self.names[-1]}.", " ".join(err.split()))
        self.assertTrue(set(OWN) < set(self.names))
        self.assertTrue(err.endswith("\n  uv run --locked python -m studymapper --help\n"), err)
        self.assertEqual(too_wide(err), [])
        self.assertIn("there is no command 'demos'. Did you mean demo?", said("demos")[1])
        self.assertNotIn("Traceback", err)

    def test_a_missing_or_wrong_argument_points_at_the_commands_own_help(self):
        # An option that does not exist used to get the usage and the help of the whole program, not the command's.
        for argv, about in ((["build-site"], "--wasm"), (["demo", "--verbose"], "unrecognized arguments: --verbose"),
                            (["serve", "--noopen", "-p", "8766"], "unrecognized arguments: --noopen -p 8766"),
                            (["serve", "--port", "http"], "--port")):
            with self.subTest(argv=argv):
                out, err, code = said(*argv)
                self.assertEqual((out, code), ("", 2))
                self.assertIn(about, err)
                self.assertTrue(err.startswith(f"usage: python -m studymapper {argv[0]} [-h] "), err)
                self.assertTrue(err.endswith(f"\n  uv run --locked python -m studymapper {argv[0]} --help\n"), err)
                self.assertEqual(too_wide(err), [])
        self.assertTrue(said("build-site")[1].endswith("  uv run --locked python -m studymapper build-site --help\n"))
        self.assertTrue(said("build-site", uv=False)[1].endswith("\n  python -m studymapper build-site --help\n"))


class SentenceNotTracebackTest(unittest.TestCase):
    """Four ways a command used to end in a traceback, and the sentence each ends in now."""

    def test_ctrl_c_ends_a_command_with_one_word_and_130(self):
        with mock.patch.object(cli, "cmd_benchmark", side_effect=KeyboardInterrupt):
            self.assertEqual(said("benchmark"), ("", "\nStopped.\n", 130))

    def test_a_python_without_relate_db_is_told_how_to_get_it(self):
        with mock.patch.dict(sys.modules, {"relate": None}):  # `import relate` now fails as it does when not installed
            out, err, code = said("demo", "--store", str(EXAMPLE_STORE))
        self.assertEqual((out, code), ("", 1))
        self.assertIn("StudyMapper needs the relate-db package, and this Python does not have it.", " ".join(err.split()))
        self.assertIn(f"\n  uv run --locked python -m studymapper demo --store {EXAMPLE_STORE}\n"
                      "  pip install -r requirements.txt\n", err)
        self.assertNotIn("Traceback", err)

    def test_the_same_from_a_shell_with_a_python_that_has_no_packages(self):
        done = subprocess.run([sys.executable, "-S", "-m", "studymapper", "demo"], cwd=str(REPO_DIR),
                              capture_output=True, timeout=120)  # -S: no site-packages, so no relate-db
        err = done.stderr.decode("utf-8")
        self.assertEqual((done.returncode, done.stdout), (1, b""), err)
        self.assertTrue(err.startswith("StudyMapper needs the relate-db package"), err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(too_wide(err), [])

    def test_a_store_relate_will_not_open_is_reported_in_relates_words(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "manifest.json").write_text("", encoding="utf-8")  # enough to look like a store
            out, err, code = said("demo", "--store", folder)
        self.assertEqual((out, code), ("", 1))
        self.assertTrue(err.startswith("Relate stopped this command: "), err)
        self.assertNotIn("Traceback", err)

    def test_a_count_below_one_is_refused_by_name(self):
        for argv in (["review-sample", "--size", "-1"], ["review-sample", "--size", "0"],
                     ["review-sample", "--size", "many"], ["extract", "--workers", "0"]):
            with self.subTest(argv=argv):
                out, err, code = said(*argv)
                self.assertEqual((out, code), ("", 2))
                self.assertIn(f"argument {argv[1]}: '{argv[2]}' is not a count: give a whole number, 1 or more",
                              " ".join(err.split()))
                self.assertNotIn("Traceback", err)

    def test_any_other_fault_is_still_raised(self):
        with mock.patch.object(cli, "cmd_demo", side_effect=ValueError("a fault in the code")):
            with self.assertRaises(ValueError):
                said("demo")
        with mock.patch.object(cli, "cmd_demo", side_effect=ModuleNotFoundError("No module named 'x'", name="x")):
            with self.assertRaises(ModuleNotFoundError):
                said("demo")


class FitsTheTerminalTest(unittest.TestCase):
    """What the other commands print, in lines that fit 80 columns. A command to copy is kept whole."""

    def test_a_missing_store_is_said_in_lines_that_fit(self):
        for command in (["demo"], ["serve", "--no-open"], ["build-site", "--wasm", "nowhere"]):
            with self.subTest(command=command[0]):
                out, err, code = said(*command, "--store", "nowhere")
                self.assertEqual((out, code), ("", 1))
                self.assertEqual(" ".join(err.split()),
                                 "No Relate store at nowhere. Run this from the root of the clone, or pass --store.")
                self.assertEqual(too_wide(err), [])

    def test_a_refusal_from_another_module_fits_too(self):
        out, err, code = said("build-example", "--out", str(REPO_DIR / "README.md"))
        self.assertEqual((out, code), ("", 1))
        self.assertIn("Refusing to overwrite", err)
        self.assertIn("build into a new folder or one under work/.", " ".join(err.split()))
        self.assertTrue(all(len(line) <= cli.WIDTH or " " not in line for line in err.splitlines()), err)

    def test_build_site_without_the_browser_build_gives_the_two_commands_that_get_it(self):
        out, err, code = said("build-site", "--wasm", "nowhere")
        self.assertEqual((out, code), ("", 1))
        self.assertTrue(err.startswith("No Relate browser build in nowhere. Get the package with npm"), err)
        self.assertTrue(err.endswith(
            "\n  npm install --prefix work/browser-deps @relate/relate-wasm@1.5.0\n  uv run --locked python -m "
            "studymapper build-site --wasm work/browser-deps/node_modules/@relate/relate-wasm\n"), err)
        self.assertEqual(too_wide(err), [])
        # the two lines of docs/commands.md ("Building the page"), word for word, where the README sends a reader
        commands = (REPO_DIR / "docs" / "commands.md").read_text(encoding="utf-8")
        building = commands.split("\n## Building the page\n", 1)[1]
        for line in err.splitlines()[-2:]:
            self.assertIn("\n" + line.strip() + "\n", building)
        self.assertIn("(docs/commands.md)", (REPO_DIR / "README.md").read_text(encoding="utf-8"))

    def test_build_site_and_build_example_say_what_they_built(self):
        with tempfile.TemporaryDirectory() as wasm:
            Path(wasm, "relate_bg.wasm").write_bytes(b"")
            with mock.patch.object(export, "build_site", return_value=REPO_DIR / "work" / "site"):
                out, err, code = said("build-site", "--wasm", wasm)
        self.assertEqual((err, code), ("", 0))
        where = os.path.relpath(REPO_DIR / "work" / "site")
        self.assertIn(f"Built the page in {where}. It is static:", " ".join(out.split()))
        self.assertTrue(out.endswith(f"\n  python -m http.server -d {where}\n"), out)
        self.assertEqual(too_wide(out), [])
        counts = {"modules": 9, "passages": 73, "concepts": 117, "activeLinks": 366}
        with mock.patch.object(build, "build_example", return_value=counts):
            out, err, code = said("build-example")
        self.assertEqual((err, code), ("", 0))
        self.assertIn("9 modules, 73 passages, 117 concepts, 366 prerequisite links in use", " ".join(out.split()))
        self.assertEqual(too_wide(out), [])

    def test_review_sample_wraps_every_link_and_quote(self):
        out, err, code = said("review-sample", "--size", "9999")  # more than there are: every link in use or not
        self.assertEqual((err, code), ("", 0))
        self.assertEqual([line for line in out.splitlines() if len(line) > cli.WIDTH], [])
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            links = graph.run("MATCH (a:Concept)-[r:REQUIRES]->(b:Concept) "
                              "RETURN a.name AS a, b.name AS b, r.kind AS kind, r.quote AS quote, r.passageId AS passage")
        text = " ".join(out.split())
        self.assertIn(f"{len(links)} of the {len(links)} prerequisite links, drawn at random with seed 20261207", text)
        for link in links:
            said_so = f". {link['a']} needs {link['b']} ({link['kind']}) \"{link['quote']}\" ({link['passage']})"
            self.assertIn(" ".join(said_so.split()), text)
        self.assertIn(f"\n{len(links)}. ", out)
        self.assertIn("\n  1. ", out)


class BenchmarkOutputTest(unittest.TestCase):
    """What `benchmark` prints around its figures. The run itself, which tests/test_benchmark.py makes once,
    is replaced here by the figures already committed."""

    @classmethod
    def setUpClass(cls):
        cls.kept = benchmark.committed()

    def run_with(self, results, *more):
        with mock.patch.object(benchmark, "run", return_value=results):
            return said("benchmark", *more)

    def test_it_says_first_that_it_takes_a_minute_or_two(self):
        started = []

        def run(work):
            started.append(sys.stderr.getvalue())  # what had been said when the long part began
            return self.kept

        with mock.patch.object(benchmark, "run", side_effect=run):
            out, err, code = said("benchmark")
        self.assertEqual(code, 0)
        self.assertEqual(started, [err])
        self.assertIn("This takes a minute or two; the figures are printed when it is done.", " ".join(err.split()))
        self.assertEqual(too_wide(err), [])

    def test_the_report_is_the_benchmarks_own_in_lines_that_fit(self):
        out, _, code = self.run_with(self.kept)
        self.assertEqual(code, 0)
        self.assertEqual([line for line in out.splitlines() if len(line) > cli.WIDTH], [])
        report = benchmark.report(self.kept)
        self.assertGreater(max(len(line) for line in report.splitlines()), 200)
        self.assertTrue(" ".join(out.split()).startswith(" ".join(report.split())))
        # a line keeps its place under the line it belongs to
        self.assertIn("\nThe trace names the planted gap first for ", out)
        self.assertIn("\n  (a) the concept with the most wrong answers: ", out)
        self.assertTrue(out.endswith(
            f"\nThis run gives exactly the figures in {os.path.relpath(benchmark.RESULTS_FILE)}.\n"), out[-200:])

    def test_a_run_that_differs_exits_with_1_and_says_what_to_do(self):
        other = json.loads(json.dumps(self.kept))
        other["trace"]["found"]["count"] -= 1
        out, _, code = self.run_with(other)
        self.assertEqual(code, 1)
        self.assertTrue(" ".join(out.split()).endswith(
            f"This run differs from {os.path.relpath(benchmark.RESULTS_FILE)}. "
            "Run again with --write to put these figures there."), out[-300:])


class PipedOutputTest(unittest.TestCase):
    """The commands with their output going into a pipe, as `... | head`, a file or another program takes it."""

    def start(self, *argv):
        env = {name: value for name, value in os.environ.items() if name != "PYTHONUNBUFFERED"}
        child = subprocess.Popen([sys.executable, "-m", "studymapper", *argv], cwd=str(REPO_DIR), env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(lambda: (child.kill(), child.wait(timeout=30), child.stdout.close(), child.stderr.close()))
        return child

    def test_a_reader_that_has_gone_gets_no_complaint(self):
        """`demo | head -n 3` ended in "Exception ignored ... OSError" (BrokenPipeError off Windows), exit 120."""
        child = self.start("demo")
        child.stdout.close()  # gone before the first line is printed
        err = child.stderr.read().decode("utf-8")
        self.assertEqual((err, child.wait(timeout=180)), ("", 1))

    def test_serve_gives_its_address_at_once_through_a_pipe(self):
        """It used to sit in Python's buffer until the server was stopped."""
        child = self.start("serve", "--no-open", "--port", "0")
        watch = threading.Timer(180, child.kill)  # so that a line that never comes fails the test, and does not hang it
        watch.start()
        try:
            first = child.stdout.readline().decode("utf-8")
        finally:
            watch.cancel()
        self.assertRegex(first, r"^StudyMapper is on http://127\.0\.0\.1:\d+/\s*$")


class ServePortTest(unittest.TestCase):
    """`serve` on a port it cannot have says so in a sentence, with a way on. No test here waits on a server:
    serve_forever is stopped at once, as Ctrl+C would stop it."""

    def serve(self, port):
        with mock.patch.object(ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt):
            return said("serve", "--no-open", "--port", str(port))

    def refused(self, port, out, err, code):
        self.assertEqual((out, code), ("", 1), err)
        self.assertIn(f"Port {port} is already in use on this computer, perhaps by another `serve`.",
                      " ".join(err.split()))
        self.assertRegex(err, r"such as --port \d+\.")
        self.assertNotIn("Traceback", err)
        self.assertEqual(too_wide(err), [])

    def test_a_second_serve_on_the_port_of_a_first_is_refused(self):
        """On Windows the second used to start, print its address and wait, while the browser reached the first."""
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            first = server.make_server(graph, 0, "store/example")
            try:
                port = first.server_address[1]
                self.refused(port, *self.serve(port))
            finally:
                first.server_close()

    def test_a_port_another_program_listens_on_is_refused(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other:
            other.bind(("127.0.0.1", 0))
            other.listen(1)
            port = other.getsockname()[1]
            self.refused(port, *self.serve(port))

    def test_a_free_port_is_served_and_ctrl_c_ends_it_with_0(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        out, err, code = self.serve(port)
        self.assertEqual((err, code), ("", 0))
        self.assertIn(f"StudyMapper is on http://127.0.0.1:{port}/", out)

    def test_a_number_no_port_can_have_is_refused_before_anything_starts(self):
        for value in ("99999", "65536", "-1", "http", "80.5"):
            with self.subTest(port=value):
                out, err, code = said("serve", "--no-open", "--port", value)
                self.assertEqual((out, code), ("", 2))
                self.assertIn(f"argument --port: '{value}' is not a port: give a whole number from 1 to 65535",
                              " ".join(err.split()))
                self.assertNotIn("Traceback", err)

    def test_another_reason_not_to_listen_is_given_with_the_systems_words(self):
        with mock.patch.object(server, "serve", side_effect=PermissionError(13, "Permission denied")):
            out, err, code = said("serve", "--no-open", "--port", "80")
        self.assertEqual((out, code), ("", 1))
        self.assertEqual(" ".join(err.split()),
                         "Could not listen on port 80 ([Errno 13] Permission denied). Pass --port with another number.")
        self.assertEqual(too_wide(err), [])


if __name__ == "__main__":
    unittest.main()

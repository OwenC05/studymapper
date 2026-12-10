"""A teacher's source folder, the resulting Relate store and the commands printed in the guide."""

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from studymapper.benchmark import CLEAR, NEED
from studymapper.build import EXAMPLE_STORE, REPO_DIR
from studymapper.cli import main
from studymapper.graph import Graph, SCHEMA_FILE
from tests.test_store import fingerprint


FRACTIONS = REPO_DIR / "examples" / "fractions"
GUIDE = REPO_DIR / "docs" / "your-own-course.md"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def command(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = main([str(a) for a in args])
    return status, out.getvalue(), err.getvalue()


def make_errors(folder, which):
    filename = {"duplicate": "concepts", "target": "links", "quote": "links", "cycle": "links",
                "right": "questions", "about": "questions"}[which] + ".json"
    path = folder / filename
    rows = read(path)
    if which == "duplicate":
        rows.append(rows[0].copy())
        words = [rows[0]["id"], "used twice"]
    elif which == "target":
        rows[0]["to"] = "missing-target"
        words = [rows[0]["from"], "unknown concept missing-target"]
    elif which == "quote":
        rows[1]["quote"] = "This sentence is absent."
        words = [rows[1]["from"], rows[1]["passageId"], "quote is not in passage"]
    elif which == "cycle":
        link = rows[-1]
        rows.append(dict(link, **{"from": link["to"], "to": link["from"]}))
        words = [link["from"], link["to"], "cycle"]
    elif which == "right":
        next(o for o in rows[0]["options"] if not o.get("correct"))["correct"] = True
        words = [rows[0]["id"], "exactly one right option"]
    else:
        wrong = next(o for o in rows[-1]["options"] if not o.get("correct"))
        wrong["about"] = "missing-idea"
        words = [rows[-1]["id"], wrong["id"], "unknown concept missing-idea"]
    path.write_text(json.dumps(rows), encoding="utf-8")
    return [filename, *words]


class OwnCourseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = fingerprint(EXAMPLE_STORE)
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.store = Path(scratch.name) / "built"
        status, output, errors = command("build-course", FRACTIONS, "--out", cls.store)
        if status:
            raise AssertionError(errors or output)

    @classmethod
    def tearDownClass(cls):
        if fingerprint(EXAMPLE_STORE) != cls.before:
            raise AssertionError("The course commands changed the shipped store")

    def test_check_and_build_match_the_source_files_and_use_the_shipped_schema(self):
        status, output, errors = command("check-course", FRACTIONS)
        self.assertEqual((status, errors), (0, ""))
        manifest = read(FRACTIONS / "course.json")
        concepts = read(FRACTIONS / "concepts.json")
        links = read(FRACTIONS / "links.json")
        questions = read(FRACTIONS / "questions.json")
        students = read(FRACTIONS / "students.json")
        passages = [p for m in manifest["modules"] for p in m["passages"]]
        attempts = [a for person in students for session in person["sessions"] for a in session["answers"]]
        self.assertIn(manifest["title"], output)
        self.assertEqual(Counter(q["concept"] for q in questions), {c["id"]: 2 for c in concepts})
        self.assertTrue(9 <= len(concepts) <= 12)
        self.assertEqual({Path(p).stem for p in passages}, {c["passageId"] for c in concepts})
        for passage in passages:
            body = (FRACTIONS / passage).read_text(encoding="utf-8").split("\n", 1)[1]
            self.assertIn(len(re.findall(r"[.!?](?:\s|$)", body)), range(3, 7), passage)
        self.assertTrue((self.store / "graph.json").is_file())
        with Graph(self.store) as graph:
            self.assertEqual(graph.run_named("counts")[0], {
                "courses": 1, "modules": len(manifest["modules"]), "passages": len(passages),
                "concepts": len(concepts), "activeLinks": len(links), "rejectedLinks": 0,
                "relations": 0, "mentions": 0, "questions": len(questions),
                "students": len(students), "attempts": len(attempts)})
            self.assertEqual({r["name"] for r in graph.run_named("constraints")},
                             set(re.findall(r"^CREATE CONSTRAINT (\w+)", SCHEMA_FILE.read_text(encoding="utf-8"), re.M)))
            labels = {r["label"]: r["count"] for r in graph.run_named("labels")}
            options = [o for q in questions for o in q["options"]]
            self.assertEqual(labels["Session"], sum(len(s["sessions"]) for s in students))
            self.assertEqual(labels["Option"], len(options))
            self.assertEqual(labels["Misconception"], sum(not o.get("correct") for o in options))
            for q in questions:
                row = graph.run_named("question", {"question": q["id"]})[0]
                self.assertEqual([(o["id"], o["correct"], o["about"]) for o in row["options"]],
                                 [(o["id"], o.get("correct", False), o.get("about")) for o in q["options"]])

    def test_trace_names_the_missing_idea_first_and_uses_only_answers_so_far(self):
        with Graph(self.store) as graph:
            answers = graph.run_named("answers", {"student": "mina"})
            self.assertTrue(answers[0]["correct"])
            wrong = next(a for a in answers if not a["correct"])
            rows = graph.run_named("trace", {"student": "mina", "attempt": wrong["attempt"], "asOf": wrong["atMs"],
                                             "excluded": [], "need": NEED, "clear": CLEAR})
        self.assertEqual((rows[0]["id"], rows[0]["verdict"]), ("equivalent-fractions", "suspect"))
        self.assertEqual(rows[0]["chain"], ["unlike-sums", "common-denominators", "equivalent-fractions"])
        self.assertTrue(all(link["origin"] == "authored" for link in rows[0]["links"]))
        trace = ("trace", "--store", self.store, "--student", "mina")
        status, output, errors = command(*trace)
        self.assertEqual((status, errors), (0, ""))
        self.assertIn(wrong["attempt"], output)
        self.assertIn(rows[0]["name"], output)
        self.assertEqual(command(*trace, "--attempt", wrong["attempt"])[1], output)
        status, output, errors = command(*trace, "--attempt", "mina-a3")
        self.assertEqual((status, errors), (0, ""))
        self.assertIn("no concept has enough", output)
        self.assertEqual(command(*trace, "--attempt", "unknown")[0], 1)
        self.assertEqual(command("trace", "--store", self.store, "--student", "unknown")[0], 1)

    def test_cycles_that_share_an_edge_report_every_link_involved(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch) / "course"
            shutil.copytree(FRACTIONS, folder)
            link = read(folder / "links.json")[0]
            a, b, c, d, e = [row["id"] for row in read(folder / "concepts.json")[:5]]
            pairs = [(a, b), (b, c), (c, a), (b, d), (d, a), (e, a)]
            links = [dict(link, **{"from": source, "to": target}) for source, target in pairs]
            (folder / "links.json").write_text(json.dumps(links), encoding="utf-8")
            status, _, errors = command("check-course", folder)
            self.assertEqual(status, 1)
            for source, target in pairs[:-1]:
                self.assertIn(f"links.json [{source} -> {target}]: the links form a cycle", errors)
            self.assertNotIn(f"[{e} -> {a}]", errors)

    def test_students_cannot_trace_each_others_attempts(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch) / "course"
            shutil.copytree(FRACTIONS, folder)
            students = read(folder / "students.json")
            students.append({"id": "jo", "name": "Jo", "sessions": []})
            (folder / "students.json").write_text(json.dumps(students), encoding="utf-8")
            out = Path(scratch) / "store"
            self.assertEqual(command("build-course", folder, "--out", out)[0], 0)
            trace = ("trace", "--store", out, "--student", "jo")
            self.assertEqual(command(*trace), (0, "Jo has no wrong answer to trace.\n", ""))
            status, _, errors = command(*trace, "--attempt", "mina-a7")
            self.assertEqual(status, 1)
            self.assertIn("No attempt mina-a7 for student jo", errors)

    def test_six_broken_folders_and_all_six_problems_in_one_run(self):
        with tempfile.TemporaryDirectory() as scratch:
            together = Path(scratch) / "together"
            shutil.copytree(FRACTIONS, together)
            messages = []
            for fault in ("duplicate", "target", "quote", "cycle", "right", "about"):
                with self.subTest(fault=fault):
                    folder = Path(scratch) / fault
                    shutil.copytree(FRACTIONS, folder)
                    words = make_errors(folder, fault)
                    status, _, errors = command("check-course", folder)
                    self.assertEqual(status, 1)
                    self.assertTrue(any(all(w in line for w in words) for line in errors.splitlines()), errors)
                    messages.append(make_errors(together, fault))
            status, _, errors = command("check-course", together)
            self.assertEqual(status, 1)
            for words in messages:
                self.assertTrue(any(all(w in line for w in words) for line in errors.splitlines()), errors)
            refused = Path(scratch) / "refused"
            self.assertEqual(command("build-course", together, "--out", refused)[0], 1)
            self.assertFalse(refused.exists())

    def test_shipped_store_and_existing_output_are_protected(self):
        for output in (EXAMPLE_STORE, EXAMPLE_STORE / "nested"):
            status, _, errors = command("build-course", FRACTIONS, "--out", output)
            self.assertEqual(status, 1)
            self.assertIn("Refusing to write into store/example", errors)
        with tempfile.TemporaryDirectory() as scratch:
            keep = Path(scratch) / "keep"
            keep.write_text("Already here.", encoding="utf-8")
            self.assertEqual(command("build-course", FRACTIONS, "--out", scratch)[0], 1)
            self.assertEqual(keep.read_text(encoding="utf-8"), "Already here.")

    def test_optional_students_and_original_spelling_of_a_quote(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch) / "course"
            shutil.copytree(FRACTIONS, folder, ignore=shutil.ignore_patterns("students.json"))
            links = read(folder / "links.json")
            original = links[0]["quote"]
            links[0]["quote"] = original.replace(" ", "   ")
            (folder / "links.json").write_text(json.dumps(links), encoding="utf-8")
            out = Path(scratch) / "empty"
            out.mkdir()
            self.assertEqual(command("build-course", folder, "--out", out)[0], 0)
            with Graph(out) as graph:
                self.assertEqual(graph.run_named("counts")[0]["students"], 0)
                stored = graph.run("MATCH (c:Concept {id: $id})-[r:REQUIRES]->() RETURN r.quote AS quote",
                                   {"id": links[0]["from"]})
                self.assertIn({"quote": original}, stored)

    def test_an_answer_must_choose_an_option_from_its_question(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch) / "course"
            shutil.copytree(FRACTIONS, folder)
            students = read(folder / "students.json")
            answers = students[0]["sessions"][0]["answers"]
            answers[0]["option"] = answers[1]["option"]
            (folder / "students.json").write_text(json.dumps(students), encoding="utf-8")
            status, _, errors = command("check-course", folder)
            self.assertEqual(status, 1)
            for word in ("students.json", answers[0]["id"], answers[0]["question"], answers[0]["option"], "belongs to"):
                self.assertIn(word, errors)

    def test_the_guide_prints_the_actual_three_command_outputs(self):
        pairs = re.findall(r"```sh\n(.*?)\n```\n\n```text\n(.*?)\n```", GUIDE.read_text(encoding="utf-8"), re.S)
        self.assertEqual(len(pairs), 3)
        with tempfile.TemporaryDirectory() as scratch:
            shutil.copytree(FRACTIONS, Path(scratch) / "examples" / "fractions")
            env = dict(os.environ, PYTHONPATH=str(REPO_DIR))
            for (line, expected), name in zip(pairs, ("check-course", "build-course", "trace")):
                with self.subTest(name=name):
                    argv = shlex.split(line)
                    self.assertEqual(argv[:7], ["uv", "run", "--locked", "python", "-m", "studymapper", name])
                    run = subprocess.run([sys.executable, *argv[4:]], cwd=scratch, env=env, capture_output=True,
                                         text=True, encoding="utf-8")
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(run.stderr, "")
                    self.assertEqual(run.stdout, expected + "\n")


if __name__ == "__main__":
    unittest.main()

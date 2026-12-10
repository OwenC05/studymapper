"""What the README promises a reader who pastes from it, checked offline.

The MCP section, CI and tools/check_mcp.py stay in step: CI runs the README's install steps word for
word, and both pin the release that uv.lock pins for relate-db. No block meant to be pasted holds a
comment (a stock Mac's zsh does not take one), every studymapper command runs through uv, the queries
under "Ask the store yourself" give the rows printed under them, two of the limits the README states are
true of the store, and the links lead somewhere.
"""

import json
import re
import textwrap
import unittest

from studymapper import benchmark
from studymapper.build import EXAMPLE_STORE
from studymapper.graph import Graph, query_text
from studymapper.model import REPO_DIR

README = REPO_DIR / "README.md"
CI = REPO_DIR / ".github" / "workflows" / "ci.yml"
LOCK = REPO_DIR / "uv.lock"
SECTION = "## Ask it from a coding agent (MCP)"
ASK = "## Ask the store yourself"


def read(path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def documents():
    return [README, *sorted((REPO_DIR / "docs").glob("*.md"))]


def section_text(heading=SECTION) -> str:
    return read(README).split(heading, 1)[1].split("\n## ", 1)[0]


def install_block() -> str:
    """The first sh block of the README's MCP section: the pinned install steps."""
    return re.search(r"```sh\n(.*?)\n```", section_text(), re.S).group(1)


def sh_blocks(text: str):
    return re.findall(r"```sh\n(.*?)\n[ \t]*```", text, re.S)


def anchor(heading: str) -> str:
    """The anchor GitHub gives a heading."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def sams_last_wrong_answer(graph: Graph):
    return graph.run("MATCH (:Student {id: 'sam'})-[:HAD]->()-[:INCLUDES]->(a:Attempt {correct: false}) "
                     "RETURN a.id AS id, a.atMs AS atMs ORDER BY a.atMs DESC LIMIT 1")[0]


class McpDocsTest(unittest.TestCase):
    def test_the_readme_has_the_section_after_setup_and_before_the_data(self):
        readme = read(README)
        self.assertLess(readme.index("## Setup and run"), readme.index(SECTION))
        self.assertLess(readme.index(SECTION), readme.index("## Where the data lives"))

    def test_ci_runs_the_readmes_install_steps_word_for_word(self):
        self.assertIn(textwrap.indent(install_block(), " " * 10), read(CI))

    def test_the_install_steps_pin_the_release_uv_lock_pins_for_relate_db(self):
        version = re.search(r'name = "relate-db"\s+version = "([^"]+)"', read(LOCK)).group(1)
        block = install_block()
        self.assertIn(f"/releases/download/v{version}", block)
        self.assertIn(f"# relate-release-version: v{version}", block)
        self.assertIn(f"Install `relate` {version}", section_text())

    def test_every_serve_command_in_the_section_is_read_only(self):
        section = section_text()
        self.assertIn("serve --mcp stdio --database store/example --read-only", section)
        for command in re.findall(r"^.*serve --mcp stdio.*$", section, re.M):
            self.assertIn("--read-only", command)

    def test_the_third_question_gives_the_answer_and_the_time_to_pass(self):
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            last = sams_last_wrong_answer(graph)
        self.assertIn(f"`attempt` `{last['id']}`", section_text())
        self.assertIn(f"`asOf` `{last['atMs']}`", section_text())
        self.assertIn(f"`need` `{benchmark.NEED}` and `clear` `{benchmark.CLEAR}`", section_text())  # as the demo runs it


class PasteTest(unittest.TestCase):
    def test_setup_starts_within_the_first_forty_lines(self):
        self.assertLess(read(README).split("\n").index("## Setup and run"), 40)

    def test_no_block_to_paste_holds_a_comment(self):
        # zsh, as a Mac ships it, reads a pasted `# ...` as arguments. A # inside quotes is fine.
        for path in documents():
            for block in sh_blocks(read(path)):
                for line in block.split("\n"):
                    with self.subTest(file=path.name, line=line.strip()[:60]):
                        self.assertNotIn("#", re.sub(r"'[^']*'|\"[^\"]*\"", "", line))

    def test_every_studymapper_command_runs_through_uv(self):
        for path in documents():
            text = read(path)
            for block in sh_blocks(text):
                if "pip install -r requirements.txt" in block:  # the fallback, inside its own environment
                    text = text.replace(block, "")
            for found in re.finditer(r"python3? -m studymapper", text):
                with self.subTest(file=path.name, at=text[found.start():found.end() + 20]):
                    self.assertRegex(text[:found.start()], r"uv run --locked (--group live )?$")

    def test_the_queries_to_paste_give_the_rows_printed_under_them(self):
        section = section_text(ASK)
        shown = re.findall(r"```sh\n(.*?)\n```.*?```json\n(.*?)\n```", section, re.S)
        self.assertEqual(len(shown), 3)
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            for command, output in shown:
                with self.subTest(command=command[:80]):
                    self.assertIn("--read-only", command)
                    heredoc = re.search(r"<<'CYPHER'\n(.*)\nCYPHER", command, re.S)
                    cypher = heredoc.group(1) if heredoc else query_text(
                        re.search(r"< studymapper/queries/(\w+)\.cypher", command).group(1))
                    params = {}
                    for name, value in re.findall(r"--param '?(\w+)=([^'\s]*)'?", command):
                        params[name] = json.loads(value) if re.match(r"[\d\[{]", value) else value
                    rows = graph.run(cypher, params)
                    printed = [json.loads(line) for line in output.split("\n")]
                    self.assertEqual(rows[:len(printed)], printed)
                    if "head -n 1" in command:
                        self.assertIn(f"It returns the {len(rows)} concepts it reaches", section)
                        last = sams_last_wrong_answer(graph)
                        self.assertEqual((params["attempt"], params["asOf"]), (last["id"], last["atMs"]))
                        self.assertEqual((params["need"], params["clear"]), (benchmark.NEED, benchmark.CLEAR))
                        self.assertEqual(printed[0]["verdict"], "suspect")  # "The first row is the diagnosis"
                        # the sentence under the row: answers against it, for it, its score and `since`
                        row = printed[0]
                        self.assertIn(f"Sam has {row['fails'] + row['hits']} answers against the heap property and "
                                      f"{row['passes']} for it, so its score is {row['score']}", section)
                        self.assertEqual((row["id"], row["since"]), ("heap-property", 0))  # "no right answer since"
                    else:
                        self.assertEqual(len(rows), len(printed))

    def test_the_pattern_shown_is_the_traces_own(self):
        pattern = re.search(r"```cypher\n(.*?)\n```", section_text(ASK), re.S).group(1)
        self.assertIn(" ".join(pattern.split()), " ".join(query_text("trace").split()))

    def test_the_trace_from_a_right_answer_to_the_same_question_names_the_same_concept(self):
        # Limitations: "The diagnosis rests on the whole record, not on the answer it starts from".
        limits = section_text("## Limitations")
        other = re.search(r"The diagnosis rests on the whole record, not on the answer it starts from: the trace from "
                          r"`(sam-a\d+)`, a right answer to the same question, also names the heap property\.", limits).group(1)
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            last = sams_last_wrong_answer(graph)
            asked = {row["id"]: row for row in graph.run(
                "MATCH (a:Attempt)-[:ANSWERS]->(q:Question) WHERE a.id IN $ids "
                "RETURN a.id AS id, a.correct AS correct, a.atMs AS atMs, q.id AS question", {"ids": [other, last["id"]]})}
            self.assertTrue(asked[other]["correct"])
            self.assertEqual(asked[other]["question"], asked[last["id"]]["question"])

            def trace(attempt, as_of):
                return graph.run(query_text("trace"), {"student": "sam", "attempt": attempt, "asOf": as_of,
                                                       "excluded": [], "need": benchmark.NEED, "clear": benchmark.CLEAR})

            from_the_wrong_answer = trace(last["id"], last["atMs"])
            self.assertEqual(from_the_wrong_answer[0]["id"], "heap-property")
            self.assertEqual(trace(other, last["atMs"]), from_the_wrong_answer)  # the same record: the same rows
            first = trace(other, asked[other]["atMs"])[0]  # and on the record as it stood at the right answer
            self.assertEqual((first["id"], first["verdict"]), ("heap-property", "suspect"))

    def test_each_concept_has_three_questions_and_a_round_of_the_study_loop_takes_two(self):
        # Limitations: "from the second round it asks questions the student has already worked through".
        self.assertIn("Each concept has three questions and a round of the study loop asks two, so from the second "
                      "round it asks questions the student has already worked through.", section_text("## Limitations"))
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            counts = graph.run("MATCH (c:Concept) WITH c, COUNT { (:Question)-[:TESTS]->(c) } AS questions "
                               "RETURN DISTINCT questions")
        self.assertEqual(counts, [{"questions": 3}])
        # The page takes questions 2n and 2n + 1 of the concept's in round n, going round to the first again.
        study = read(REPO_DIR / "studymapper" / "web" / "static" / "study.js")
        self.assertIn("S.questions[(2 * S.round + (step === 0 ? 0 : 1)) % S.questions.length]", study)

    def test_the_links_between_the_documents_lead_somewhere(self):
        for path in documents():
            for target in re.findall(r"\]\(([^)\s]+)\)", read(path)):
                if target.startswith("http"):
                    continue
                with self.subTest(file=path.name, link=target):
                    name, _, fragment = target.partition("#")
                    there = (path.parent / name) if name else path
                    self.assertTrue(there.exists())
                    if fragment:
                        headings = re.findall(r"^#{1,6} (.*)$", read(there), re.M)
                        self.assertIn(fragment, [anchor(h) for h in headings])


if __name__ == "__main__":
    unittest.main()

"""docs/graph-model.md says what the store, the schema and the code say, and no more.

The model diagram names every label and relationship type of store/example, each arrow pointing as the
store's does, and nothing else but what the page's study loop writes, which it draws dashed. Both diagrams
keep to five kinds of line, the plain Mermaid that GitHub draws. The counts are the named queries' own rows,
the rules are statements of schema.cypher, the refused write gets the error printed under it, each of the
eight queries gives the rows printed under it, and each figure in the remarks is counted here.
"""

import functools
import inspect
import json
import re
import unittest

import relate

from studymapper import benchmark, build, cli, export, extract, model, student
from studymapper.build import EXAMPLE_STORE, SOURCES_DIR
from studymapper.export import export_store, replay
from studymapper.graph import QUERY_DIR, SCHEMA_FILE, Graph, query_text, split_statements
from studymapper.model import RECORDINGS_DIR, REPO_DIR
from studymapper.web import server
from tests.test_mcp_docs import SECTION, read, sams_last_wrong_answer, sh_blocks
from tests.test_page import page_statement
from tests.test_store import fingerprint

DOC = REPO_DIR / "docs" / "graph-model.md"
README = REPO_DIR / "README.md"
WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]

# The five kinds of line a diagram may have.
HEADER = re.compile(r"^flowchart (TB|LR)$")
NODE = re.compile(r'^(\w+)(?:\["([^"]+)"\]|\[\("([^"]+)"\)\])$')
EDGE = re.compile(r'^(\w+) (-->|-\.->)\|"([^"]+)"\| (\w+)$')
CLASSDEF = re.compile(r"^classDef (\w+) [a-z\-]+: [\w ]+$")
CLASS = re.compile(r"^class ([\w,]+) (\w+)$")
TYPE = re.compile(r"\b[A-Z][A-Z_]{2,}\b")  # a relationship type in an arrow's words
SHOWN = re.compile(r"\{([^}]*)\}")  # the properties shown on a node or an arrow


def part(heading: str) -> str:
    """The page under one of its second-level headings."""
    return read(DOC).split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


def fenced(kind: str, text: str):
    return re.findall(rf"```{kind}\n(.*?)\n```", text, re.S)


def diagram(source: str):
    """A Mermaid flowchart as its nodes, its arrows (from, dashed, words, to) and its classes."""
    lines = [line.strip() for line in source.split("\n") if line.strip()]
    assert HEADER.match(lines[0]), lines[0]
    nodes, arrows, classes = {}, [], {}
    for line in lines[1:]:
        node, arrow, style, members = NODE.match(line), EDGE.match(line), CLASSDEF.match(line), CLASS.match(line)
        if node:
            nodes[node[1]] = (node[2] or node[3]).replace("<br/>", " ")
        elif arrow:
            assert arrow[1] in nodes and arrow[4] in nodes, f"an arrow to a node not declared above it: {line}"
            arrows.append((arrow[1], arrow[2] == "-.->", arrow[3].replace("<br/>", " "), arrow[4]))
        elif style:
            classes[style[1]] = set()
        elif members:
            classes[members[2]] |= set(members[1].split(","))
        else:
            raise AssertionError(f"not one of the five kinds of line: {line}")
    return nodes, arrows, classes


def heredoc(command: str) -> str:
    """The Cypher a pasted command sends to Relate's command line."""
    assert command.startswith("work/relate-cli/relate query -d store/example --read-only --mode jsonl"), command
    return re.search(r"<<'CYPHER'\n(.*)\nCYPHER$", command, re.S).group(1)


def word(n: int) -> str:
    return WORDS[n]


@functools.lru_cache(maxsize=None)
def a_visit():
    """What a tab's copy of the store holds after one round of the study loop: its labels with their counts,
    its kinds of relationship, and its rules. The copy is the export, replayed as the page replays it, and
    the writes are study.js's own four statements."""
    conn = replay(export_store(EXAMPLE_STORE))

    def rows(cypher, params=None):
        return [row.to_dict() for row in conn.execute(cypher, params).fetchall()]

    try:
        asked = rows("MATCH (c:Concept)-[:HAS_POINT]->(:Point {position: 1}) "
                     "MATCH (c)<-[:TESTS]-(q:Question)-[:HAS_OPTION]->(o:Option) RETURN c.id AS concept, "
                     "q.id AS question, o.id AS option, o.correct AS correct ORDER BY question, option LIMIT 1")[0]
        rows(page_statement("WRITE_SESSION"), {"student": student.settings()["id"], "session": "visit", "startMs": 1})
        rows(page_statement("WRITE_ATTEMPT"), {"session": "visit", "id": "visit-1", "atMs": 2, "question": asked["question"],
                                               "option": asked["option"], "correct": asked["correct"]})
        rows(page_statement("WRITE_EXPLANATION"), {"session": "visit", "concept": asked["concept"], "id": "visit-2",
                                                   "atMs": 3, "text": "In my own words."})
        rows(page_statement("WRITE_COVERS"), {"id": "visit-2", "covered": [1]})
        return ({r["label"]: r["count"] for r in rows(query_text("labels"))},
                {(r["from"], r["type"], r["to"]) for r in rows(query_text("types"))},
                rows("SHOW CONSTRAINTS YIELD name, labelsOrTypes RETURN name, labelsOrTypes"))
    finally:
        conn.close()


class ModelDiagramTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.legend = part("The model")
        cls.nodes, cls.arrows, cls.classes = diagram(fenced("mermaid", cls.legend)[0])
        cls.drawn = [(a, dashed, kind, b) for a, dashed, words, b in cls.arrows for kind in TYPE.findall(words)]
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            cls.labels = {r["label"]: r["count"] for r in graph.run_named("labels")}
            cls.triples = {(r["from"], r["type"], r["to"]) for r in graph.run_named("types")}
            cls.link_keys = set(graph.run("MATCH ()-[r:REQUIRES]->() UNWIND keys(r) AS k "
                                          "RETURN collect(DISTINCT k) AS ks")[0]["ks"])
            cls.attempt_keys = set(graph.run("MATCH (a:Attempt) UNWIND keys(a) AS k "
                                             "RETURN collect(DISTINCT k) AS ks")[0]["ks"])
        cls.visit_labels, cls.visit_triples, _ = a_visit()

    def test_it_names_every_label_of_the_store_and_only_what_the_page_writes_besides(self):
        only_the_pages = set(self.visit_labels) - set(self.labels)
        self.assertTrue(only_the_pages)
        self.assertEqual(set(self.nodes), set(self.labels) | only_the_pages)
        for name, words in self.nodes.items():
            self.assertEqual(words.split(" ")[0], name)

    def test_each_solid_arrow_is_a_kind_of_relationship_in_the_store_pointing_as_it_does(self):
        solid = [(a, kind, b) for a, dashed, kind, b in self.drawn if not dashed]
        self.assertEqual(len(solid), len(set(solid)))
        self.assertEqual(set(solid), self.triples)

    def test_each_dashed_arrow_is_what_the_study_loop_writes_and_the_store_does_not_hold(self):
        dashed = [(a, kind, b) for a, is_dashed, kind, b in self.drawn if is_dashed]
        self.assertEqual(len(dashed), len(set(dashed)))
        self.assertTrue(dashed)
        self.assertEqual(set(dashed), self.visit_triples - self.triples)

    def test_the_marks_say_which_labels_the_page_writes(self):
        self.assertEqual(set(self.classes), {"page", "both"})
        self.assertEqual(self.classes["page"], set(self.visit_labels) - set(self.labels))
        grown = {label for label, count in self.labels.items() if self.visit_labels[label] > count}
        self.assertEqual(self.classes["both"], grown)
        self.assertEqual(grown, {"Session", "Attempt"})  # "a Session and Attempts of its own"
        self.assertIn("Solid lines appear in `store/example`. Dashed lines show explanations. "
                      "Thick outlines mark example labels the page also writes.", self.legend)
        styles = dict(re.findall(r"classDef (\w+) (.*)", fenced("mermaid", self.legend)[0]))
        self.assertIn("stroke-dasharray", styles["page"])
        self.assertIn("stroke-width", styles["both"])

    def test_the_properties_shown_are_the_ones_that_carry_the_idea_and_the_store_has_them(self):
        on_arrows = {TYPE.findall(words)[0]: SHOWN.findall(words) for _, _, words, _ in self.arrows if SHOWN.search(words)}
        self.assertEqual(on_arrows, {"REQUIRES": ["quote, passageId, origin, status, kind"]})
        self.assertTrue(any("REQUIRES {quote" in words for _, _, words, _ in self.arrows))  # they are REQUIRES's
        on_nodes = {name: SHOWN.findall(words) for name, words in self.nodes.items() if SHOWN.search(words)}
        self.assertEqual(on_nodes, {"Attempt": ["atMs, correct"]})
        link, attempt = on_arrows["REQUIRES"][0].split(", "), on_nodes["Attempt"][0].split(", ")
        self.assertLessEqual(set(link), self.link_keys)
        self.assertLessEqual(set(attempt), self.attempt_keys)
        for name in link:  # and the query that writes a link sets each
            self.assertIn(f"{name}: l.{name}", query_text("write_links"))
        for name in attempt:
            self.assertIn(f"{name}: a.{name}", query_text("write_attempts"))

    def test_the_readmes_patterns_are_the_stores_and_what_it_leaves_out_is_what_it_says(self):
        # The README shows the main patterns as text, one chain a line; this page draws them all.
        uses = read(README).split("\n## How it uses Relate\n", 1)[1].split("\n## ", 1)[0]
        shown = set()
        for line in fenced("text", uses)[0].split("\n"):
            labels = re.findall(r"\((\w+)\)", line)
            kinds = re.findall(r"-\[:(\w+)[^\]]*\]->", line)
            with self.subTest(line=line):
                self.assertEqual(len(labels), len(kinds) + 1)
                self.assertLessEqual(set(zip(labels, kinds, labels[1:])), self.triples)
            shown |= set(zip(labels, kinds, labels[1:]))
        left_out = {kind for _, kind, _ in self.triples - shown}
        self.assertEqual(left_out, {"MENTIONS", "HAS_POINT", *extract.RELATION_TYPES})
        self.assertIn(f"{word(len(extract.RELATION_TYPES)).capitalize()} further relation types between concepts are "
                      "written by one query through Relate's dynamic types (`CREATE (a)-[:$(r.type) {...}]->(b)`).", uses)
        on_the_link = re.search(r"-\[:REQUIRES \{([^}]*)\}\]->", fenced("text", uses)[0]).group(1).split(", ")
        self.assertLessEqual(set(on_the_link), self.link_keys)
        self.assertEqual(sorted(on_the_link), sorted(SHOWN.findall(
            next(words for _, _, words, _ in self.arrows if "REQUIRES {" in words))[0].split(", ")))
        self.assertIn("(docs/graph-model.md)", uses)

    def test_the_write_queries_and_the_schema_name_the_same_labels_and_types_as_the_store(self):
        writes = "\n".join(path.read_text(encoding="utf-8") for path in sorted(QUERY_DIR.glob("write_*.cypher")))
        self.assertIn("-[:$(r.type) ", writes)  # the seven other relations take their type from the row
        self.assertEqual(set(re.findall(r"\[\w*:([A-Z_]+)", writes)) | set(extract.RELATION_TYPES),
                         {kind for _, kind, _ in self.triples})
        self.assertEqual(set(re.findall(r"\(\w*:([A-Z][a-z]+)", writes)), set(self.labels))
        keyed = re.findall(r"FOR \(n:(\w+)\) REQUIRE n\.id IS NODE KEY", SCHEMA_FILE.read_text(encoding="utf-8"))
        self.assertEqual(sorted(keyed), sorted(self.labels))

    def test_the_words_under_it_are_true_of_the_store(self):
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            links = graph.run("MATCH ()-[r:REQUIRES]->() RETURN DISTINCT r.kind AS kind, r.origin AS origin, "
                              "r.status AS status")
            questions = graph.run(
                "MATCH (q:Question) RETURN DISTINCT COUNT { (q)-[:TESTS]->() } AS tested, "
                "COUNT { (q)-[:HAS_OPTION]->() } AS options, "
                "COUNT { (q)-[:HAS_OPTION]->(:Option {correct: false}) } AS wrong, "
                "COUNT { (q)-[:HAS_OPTION]->(:Option {correct: false})-[:SHOWS]->()-[:ABOUT]->() } AS shown")
            elsewhere = graph.run(
                "MATCH (q:Question)-[:TESTS]->(c:Concept), (q)-[:HAS_OPTION]->()-[:SHOWS]->()-[:ABOUT]->(about:Concept) "
                "WHERE about <> c AND NOT EXISTS { (c)-[:REQUIRES]->(about) } RETURN count(*) AS n")[0]["n"]
        self.assertIn("`kind` is `uses` or `assumes`", self.legend)
        self.assertEqual({link["kind"] for link in links}, {"uses", "assumes"})
        # `extracted` is unchecked; `reviewed` is judged right where it is active, and wrong where it is rejected
        self.assertEqual({(link["origin"], link["status"]) for link in links},
                         {("extracted", "active"), ("reviewed", "active"), ("reviewed", "rejected")})
        self.assertEqual(set(extract.verdicts().values()), {"right", "wrong"})
        self.assertIn("`extracted` is unchecked, and `reviewed` with `status: 'active'` is judged right in a check by "
                      "Claude models, not by a person. A link judged wrong stays, with `status: 'rejected'`", self.legend)
        self.assertIn("A Question TESTS one Concept and HAS_OPTION four Options. Each wrong Option SHOWS a "
                      "Misconception that is ABOUT one Concept: the one tested, or one it requires.", self.legend)
        self.assertEqual(len(questions), 1)
        self.assertEqual((questions[0]["tested"], questions[0]["options"]), (1, 4))
        self.assertEqual(questions[0]["shown"], questions[0]["wrong"])
        self.assertEqual(elsewhere, 0)
        self.assertIn(f"{word(len(extract.RELATION_TYPES)).capitalize()} more types between concepts carry a quote too",
                      self.legend)


class CountsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = part("What it holds")
        cls.rows = [(name, int(count.replace(",", ""))) for name, count in
                    re.findall(r"^\| (.+?) \| ([\d,]+) \|$", cls.text, re.M)]
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            cls.labels = graph.run_named("labels")
            cls.types = graph.run_named("types")
            cls.counts = graph.run_named("counts")[0]
            cls.origins = {r["origin"]: r["n"] for r in
                           graph.run("MATCH ()-[r:REQUIRES]->() RETURN r.origin AS origin, count(*) AS n")}

    def test_the_first_table_is_labels_cyphers_rows_in_its_order(self):
        shown = [row for row in self.rows if not row[0].startswith("`")]
        self.assertEqual(shown, [(r["label"], r["count"]) for r in self.labels])

    def test_the_second_table_is_types_cyphers_rows_in_its_order(self):
        shown = [row for row in self.rows if row[0].startswith("`")]
        self.assertEqual(shown, [(f"`(:{r['from']})-[:{r['type']}]->(:{r['to']})`", r["count"]) for r in self.types])
        self.assertEqual(len(shown) + len(self.labels), len(self.rows))

    def test_the_totals_and_the_links_add_up(self):
        nodes, relationships = sum(r["count"] for r in self.labels), sum(r["count"] for r in self.types)
        self.assertIn(f"`store/example` holds {nodes:,} nodes and {relationships:,} relationships.", self.text)
        active, rejected = self.counts["activeLinks"], self.counts["rejectedLinks"]
        self.assertEqual(sum(self.origins.values()), active + rejected)
        self.assertIn(f"Of the {active + rejected} REQUIRES links, {active} are active and {rejected} rejected; "
                      f"{self.origins['reviewed']} have been checked and {self.origins['extracted']} have not.", self.text)


class RulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = part("The rules")
        cls.schema = [statement + ";" for statement in split_statements(SCHEMA_FILE.read_text(encoding="utf-8"))]
        with Graph(EXAMPLE_STORE, read_only=True) as graph:
            cls.constraints = [r["name"] for r in graph.run("SHOW CONSTRAINTS YIELD name RETURN name")]
            cls.indexes = {r["name"] for r in graph.run("SHOW INDEXES YIELD name RETURN name")}
            cls.labels = [r["label"] for r in graph.run_named("labels")]

    def test_each_statement_shown_is_the_schemas_and_the_others_are_the_same_rule_for_each(self):
        block = fenced("cypher", self.text)[0]
        lines = block.split("\n")
        shown = [line for line in lines if line.startswith("CREATE ")]
        self.assertEqual([line for line in lines if line and line not in shown and not line.startswith("// ")], [])
        self.assertEqual(len(shown), len(set(shown)))
        for statement in shown:
            self.assertIn(statement, self.schema)
        # What the block leaves out is what its comments say the file repeats: the id of each other label,
        # and the quote and the passage of each other relation between concepts.
        each = {f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS NODE KEY;"
                for label in self.labels}
        for kind in extract.RELATION_TYPES:
            for name, held in (("quote", "quote"), ("passage", "passageId")):
                each.add(f"CREATE CONSTRAINT {kind.lower()}_{name} IF NOT EXISTS FOR ()-[r:{kind}]-() "
                         f"REQUIRE r.{held} IS NOT NULL;")
        self.assertLessEqual(each, set(self.schema))
        self.assertEqual(set(self.schema) - set(shown), each - set(shown))
        self.assertIn(f": one of these for each of the {word(len(self.labels))} labels.\n", block)
        self.assertIn(f": this pair for each of the {word(len(extract.RELATION_TYPES))} types.\n", block)
        self.assertIn('Where a comment below says "each", the file repeats the statement for the others.', self.text)

    def test_the_numbers_of_rules_and_indexes_are_the_stores(self):
        indexes = re.findall(r"^CREATE (?:FULLTEXT )?INDEX (\w+)", "\n".join(self.schema), re.M)
        self.assertEqual(len(self.schema), len(self.constraints) + len(indexes))
        self.assertLessEqual(set(indexes), self.indexes)
        self.assertIn(f"Relate keeps {len(self.constraints)} constraints and {len(indexes)} indexes on the store",
                      self.text)

    def test_the_refused_write_gets_the_error_printed_and_the_store_stays_as_it_was(self):
        write = heredoc(sh_blocks(self.text)[0])
        printed = fenced("text", self.text)[0]
        # The command line prints the message, and a JSON line that carries the same one.
        self.assertIn("A link with no quote is refused, with this message (and the same as JSON):", self.text)
        self.assertNotIn("quote", write)
        with_a_quote = write.replace("{kind:", "{quote: 'q', kind:")
        self.assertNotEqual(with_a_quote, write)
        before = fingerprint(EXAMPLE_STORE)
        with Graph(EXAMPLE_STORE, read_only=True) as graph:  # as the pasted command opens it
            self.assertEqual(len(graph.run(write.split("\nCREATE ")[0] + "\nRETURN a.id, b.id")), 1)  # so CREATE runs
            with self.assertRaises(relate.IntegrityError) as refused:
                graph.run(write)
            self.assertEqual(str(refused.exception), printed)
            with self.assertRaises(relate.OperationalError) as read_only:
                graph.run(with_a_quote)
            self.assertIn("WriteOnReadOnlyAccessDatabase", str(read_only.exception))
        self.assertIn("The store is open read-only here, and the rule still answers first. Given a quote, the same "
                      "write is refused with `WriteOnReadOnlyAccessDatabase`, so neither changes a file.", self.text)
        self.assertEqual(fingerprint(EXAMPLE_STORE), before)

    def test_the_tabs_copy_carries_the_same_rules_and_none_covers_an_explanation(self):
        labels, _, rules = a_visit()  # where the page's own Session and Attempt were written under them
        self.assertEqual(sorted(r["name"] for r in rules), sorted(self.constraints))
        self.assertIn("Explanation", labels)
        self.assertNotIn("Explanation", {name for r in rules for name in r["labelsOrTypes"]})
        self.assertIn("The tab's copy carries the same rules, so the page's own Sessions and Attempts meet them. "
                      "No rule covers an Explanation.", self.text)

    def test_the_rules_stop_at_properties_as_the_readme_says(self):
        # Limitations: no graph type says which labels a link may join or which values a status may take.
        readme = read(README)
        limits = readme.split("\n## Limitations\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("The rules stop at properties: Relate would accept a link from a Passage to a Student, or one "
                      "with `status: 'maybe'`, and no rule covers the `Explanation` nodes the page writes.", limits)
        self.assertIn("Constraints refuse a node of the map or the record without an id, a link, relation or key point "
                      "without its quote or passage, and an attempt without a whole-number time.", readme)
        self.assertNotIn("GRAPH TYPE", SCHEMA_FILE.read_text(encoding="utf-8").upper())
        conn = replay(export_store(EXAMPLE_STORE))  # a copy in memory, as the page's tab has

        def write(cypher):
            return [row.to_dict() for row in conn.execute(cypher).fetchall()]

        try:
            self.assertEqual(write(
                "MATCH (p:Passage) WITH p ORDER BY p.id LIMIT 1 MATCH (s:Student) WITH p, s LIMIT 1 "
                "CREATE (p)-[r:REQUIRES {quote: 'q', passageId: 'x', kind: 'uses', status: 'active'}]->(s) "
                "RETURN labels(p) AS a, labels(s) AS b"), [{"a": ["Passage"], "b": ["Student"]}])
            self.assertEqual(write(
                "MATCH (a:Concept {id: 'binary-heap'}) MATCH (b:Concept {id: 'priority-queue'}) "
                "CREATE (a)-[r:REQUIRES {quote: 'q', passageId: 'ods-10.1', kind: 'uses', status: 'maybe'}]->(b) "
                "RETURN r.status AS status"), [{"status": "maybe"}])
            self.assertEqual(write("CREATE (e:Explanation {text: 'no id'}) RETURN e.id AS id"), [{"id": None}])
            for label in self.labels:  # "a node of the map or the record": every label the store holds
                with self.subTest(label=label), self.assertRaises(relate.IntegrityError):
                    write(f"CREATE (:{label} {{name: 'no id'}})")
        finally:
            conn.close()


class PiecesDiagramTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = part("How the pieces fit")
        cls.nodes, cls.arrows, cls.classes = diagram(fenced("mermaid", cls.text)[0])

    def test_each_path_named_is_there_and_is_the_one_the_code_uses(self):
        named = re.findall(r"\b(?:data|store)/[\w./-]+", " ".join(self.nodes.values()))
        self.assertEqual(named, ["data/sources", "data/recordings", "store/example"])
        self.assertEqual([REPO_DIR / path for path in named], [SOURCES_DIR, RECORDINGS_DIR, EXAMPLE_STORE])
        for path in named:
            self.assertTrue((REPO_DIR / path).is_dir(), path)

    def test_each_arrow_is_a_command_and_the_code_does_what_it_draws(self):
        commands = set(cli._parser()[1])  # the command line's commands, as its help lists them
        mcp = read(README).split(SECTION, 1)[1].split("\n## ", 1)[0]
        # For each arrow, the line of the code, or of the README's MCP section, that makes it true.
        evidence = {
            ("sources", "extract", "recordings"): (cli.cmd_extract, "read_course(SOURCES_DIR)"),
            ("sources", "build-example", "store"): (build.build_example, "read_course(SOURCES_DIR)"),
            ("recordings", "build-example", "store"): (build.build_example, 'RECORDINGS_DIR / "concepts"'),
            ("store", "build-site", "site"): (export.build_site, '"relate_bg.wasm"'),
            ("store", "serve", "local"): (server.serve, "Graph(store, read_only=True)"),
            ("store", "relate serve --mcp stdio", "mcp"): (None, "relate serve --mcp stdio --database store/example --read-only"),
            ("store", "benchmark", "bench"): (benchmark.Shards.add, "shutil.copytree(EXAMPLE_STORE, folder)"),
        }
        self.assertEqual({(a, words, b) for a, _, words, b in self.arrows}, set(evidence))
        self.assertFalse(any(dashed for _, dashed, _, _ in self.arrows))
        for (_, command, _), (where, line) in evidence.items():
            with self.subTest(command=command):
                if where is None:
                    self.assertIn(line, mcp)
                else:
                    self.assertIn(command, commands)
                    self.assertIn(line, inspect.getsource(where))
        # `extract` keeps each answer under data/recordings, and `serve` listens on this computer only
        self.assertEqual(inspect.signature(model.call).parameters["root"].default, RECORDINGS_DIR)
        self.assertIn('Server(("127.0.0.1", port)', inspect.getsource(server.make_server))

    def test_the_figures_under_it_are_counted(self):
        recorded = sum(1 for _ in RECORDINGS_DIR.glob("*/*.json"))
        self.assertIn(f"`build-example` replays its {recorded} recorded answers offline", self.text)
        steps = export_store(EXAMPLE_STORE)["steps"]
        self.assertIn(f"`build-site` exports the store as {len(steps)} write statements", self.text)
        # The README and docs/commands.md give the same figure where they give one, however they word the rest.
        commands = read(REPO_DIR / "docs" / "commands.md")
        self.assertIn(f"`build-site` exports the store as {len(steps)} write statements that the tab replays", commands)
        for figure in re.findall(r"(\d+) write statements", read(README) + commands):
            self.assertEqual(int(figure), len(steps))
        self.assertEqual(json.loads((EXAMPLE_STORE / "manifest.json").read_text(encoding="utf-8"))["codec"], "json")


class EightQuestionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = part("Eight questions to ask the graph")
        cls.shown = re.findall(r"\*\*(\d)\. ([^*]+)\*\*[^\n]*\n\n```sh\n(.*?)\n```\n\n```json\n(.*?)\n```\n\n([^\n]+)\n",
                               cls.text + "\n", re.S)
        cls.graph = Graph(EXAMPLE_STORE, read_only=True)
        cls.addClassCleanup(cls.graph.close)
        cls.rows, cls.params = {}, {}
        for number, _, command, _, _ in cls.shown:
            params = {}
            for name, value in re.findall(r"--param '?(\w+)=([^'\s]*)'?", command):
                params[name] = json.loads(value) if re.match(r"[\d\[{]", value) else value
            cls.rows[int(number)] = cls.graph.run(heredoc(command), params)
            cls.params[int(number)] = params
        cls.last = sams_last_wrong_answer(cls.graph)
        cls.trace = cls.graph.run_named("trace", {"student": "sam", "attempt": cls.last["id"], "asOf": cls.last["atMs"],
                                                  "excluded": [], "need": benchmark.NEED, "clear": benchmark.CLEAR})

    def remark(self, number: int) -> str:
        return self.shown[number - 1][4]

    def test_there_are_eight_and_each_block_is_one_command_with_one_query(self):
        self.assertEqual([int(number) for number, *_ in self.shown], list(range(1, 9)))
        self.assertEqual(len(sh_blocks(self.text)), 8)
        self.assertEqual(len(fenced("json", self.text)), 8)
        for _, question, command, _, _ in self.shown:
            with self.subTest(question=question):
                self.assertTrue(question.endswith("?"))
                self.assertEqual(command.count("<<'CYPHER'"), 1)

    def test_each_query_gives_the_rows_printed_under_it_the_first_five_where_there_are_more(self):
        self.assertIn("Under each are the rows it prints, the first five where there are more.", self.text)
        for number, question, _, output, _ in self.shown:
            with self.subTest(question=question):
                printed = [json.loads(line) for line in output.split("\n")]
                rows = self.rows[int(number)]
                self.assertEqual(len(printed), min(5, len(rows)))
                self.assertEqual(rows[:len(printed)], printed)
                # as Relate's command line prints a row: one object a line, its columns in the query's order
                self.assertEqual(output.split("\n"), [json.dumps(row, ensure_ascii=False, separators=(",", ":"))
                                                      for row in rows[:len(printed)]])

    def test_the_tabs_copy_of_the_store_gives_the_same_rows(self):
        # "The Cypher alone gives the same rows in the page's console": here on the export, replayed in Python as
        # the page replays it. CI's browser check holds Relate's browser build to the Python client's rows.
        self.assertIn("The Cypher alone gives the same rows in the page's console (parameters for the sixth: "
                      f"`{json.dumps(self.params[6])}`).", self.text)
        conn = replay(export_store(EXAMPLE_STORE))
        self.addCleanup(conn.close)
        for number, question, command, _, _ in self.shown:
            with self.subTest(question=question):
                rows = conn.execute(heredoc(command), self.params[int(number)] or None).fetchall()
                self.assertEqual([row.to_dict() for row in rows], self.rows[int(number)])

    def test_1_the_chain_is_the_traces_and_the_trace_reaches_as_many_concepts_as_said(self):
        self.assertIn(f"(:Attempt {{id: '{self.last['id']}'}})", self.shown[0][2])  # Sam's last wrong answer
        first = self.trace[0]
        self.assertEqual((first["id"], first["verdict"]), ("heap-property", "suspect"))
        self.assertEqual(len(self.rows[1]), 1)
        self.assertEqual(self.rows[1][0]["passages"], [link["passageId"] for link in first["links"]])
        names = {row["id"]: row["name"] for row in self.trace}
        self.assertEqual(self.rows[1][0]["chain"], [names[concept] for concept in first["chain"]])
        self.assertIn("{0,4}(candidate:Concept)", query_text("trace"))
        self.assertEqual(self.remark(1), "[`trace.cypher`](../studymapper/queries/trace.cypher) works out which concept "
                                         f"to walk to: it walks to all {len(self.trace)} concepts within four links and "
                                         "scores each against Sam's answers.")

    def test_2_the_concepts_it_unlocks_are_the_ones_the_traces_downstream_reads(self):
        forward = "((u:Concept)<-[:REQUIRES {status: 'active'}]-(d:Concept)"
        self.assertIn(f"MATCH (candidate){forward}", query_text("trace"))
        self.assertIn("){1,2}(later:Concept)", query_text("trace"))
        needing = self.graph.run(f"MATCH (:Concept {{id: 'heap-property'}}){forward}){{1,2}}(later:Concept) "
                                 "RETURN DISTINCT later.name AS name")
        rows = self.rows[2]
        self.assertEqual(sorted(row["unlocks"] for row in rows), sorted(row["name"] for row in needing))
        self.assertEqual(self.remark(2), f"{word(len(rows)).capitalize()} concepts in all. The trace's `downstream` "
                                         f"counts Sam's answers on these {word(len(rows))}.")

    def test_3_the_figures_beside_the_concept_most_others_rest_on(self):
        straight = self.graph.run("MATCH (c:Concept) RETURN count(c) AS concepts, "
                                  "max(COUNT { (c)<-[:REQUIRES {status: 'active'}]-(:Concept) }) AS most")[0]
        most = self.rows[3][0]["restOnIt"]
        self.assertEqual(self.remark(3), f"No concept has more than {straight['most']} links straight into it. Followed "
                                         f"all the way, {most} of the other {straight['concepts'] - 1} concepts rest on "
                                         "the first.")
        self.assertGreater(most, straight["most"])

    def test_4_the_quote_is_in_the_passage_the_link_names(self):
        row = self.rows[4][0]
        found = self.graph.run("MATCH (:Concept {id: 'binary-heap'})-[r:REQUIRES]->(:Concept {id: 'heap-property'}) "
                               "MATCH (p:Passage {id: r.passageId}) RETURN p.heading AS heading, p.text AS text")[0]
        self.assertEqual(row["passage"], found["heading"])
        self.assertIn(row["quote"], found["text"])
        self.assertEqual(self.remark(4), "The link holds its passage's id, because a relationship cannot point at a node.")

    def test_5_the_wrong_options_and_the_concepts_are_counted(self):
        rows = self.rows[5]
        options = sum(row["wrongOptions"] for row in rows)
        self.assertEqual(self.remark(5), f"{word(options).capitalize()} wrong options, on questions about "
                                         f"{word(len(rows))} other concepts. Choosing one counts against the heap property.")
        self.assertNotIn("Heap property", [row["questionOn"] for row in rows])

    def test_6_the_record_is_the_one_the_trace_counts_at_the_time_of_the_last_wrong_answer(self):
        self.assertEqual(self.params[6], {"asOf": self.last["atMs"]})
        self.assertIn("Here `asOf` is the time of Sam's last wrong answer.", self.text)
        rows, first = self.rows[6], self.trace[0]
        wrong = [row for row in rows if not row["correct"]]
        elsewhere = [row for row in rows if row["questionOn"] != first["name"]]
        self.assertEqual((len(wrong), len(rows) - len(wrong)), (first["fails"] + first["hits"], first["passes"]))
        self.assertEqual(len(elsewhere), first["hits"])
        self.assertEqual(self.remark(6), f"{word(len(rows)).capitalize()} answers: {word(len(wrong))} against it and "
                                         f"{word(len(rows) - len(wrong))} for, {word(len(elsewhere))} of the "
                                         f"{word(len(rows))} to questions on other concepts. A smaller `asOf` gives the "
                                         "record as it stood then.")
        third = self.graph.run("MATCH (a:Attempt {id: $id}) RETURN a.atMs AS atMs", {"id": rows[2]["answer"]})[0]["atMs"]
        self.assertEqual(self.graph.run(heredoc(self.shown[5][2]), {"asOf": third}), rows[:3])

    def test_7_the_index_finds_as_many_passages_as_said_and_each_row_is_as_far_back_as_the_trace_says(self):
        found = self.graph.run("CALL db.index.fulltext.queryNodes('passage_text', 'priority queue') YIELD node, score "
                               "RETURN count(*) AS passages")[0]["passages"]
        self.assertEqual(self.remark(7), f"The index finds {found} passages by their words; the path keeps what lies "
                                         "within four links behind the question.")
        reached = {row["name"]: row["hops"] for row in self.trace}
        for row in self.rows[7]:
            self.assertEqual(row["linksBack"], reached[row["introduces"]])

    def test_8_no_check_has_looked_at_either_link_of_the_chain(self):
        chain = self.trace[0]["links"]
        self.assertEqual(len(chain), 2)
        self.assertEqual(len(self.rows[8]), len(chain))
        self.assertEqual({link["origin"] for link in chain}, {"extracted"})
        self.assertFalse({(link["from"], link["to"]) for link in chain} & set(extract.verdicts()))
        self.assertEqual(self.remark(8), "Both: no check, by a model or a person, has looked at either link.")


class WordsTest(unittest.TestCase):
    def test_the_page_keeps_to_the_projects_words(self):
        text = read(DOC)
        self.assertNotIn("agent", text.lower())
        self.assertNotIn("sentence", text.lower())
        self.assertIn("`quote`, a quote from the book", text)
        self.assertIn("judged right in a check by Claude models, not by a person", text)

    def test_it_is_short(self):
        # "Under about 900 words, plus code": the words outside the code blocks and the two tables of counts.
        prose = re.sub(r"```.*?```", "", read(DOC), flags=re.S)
        prose = "\n".join(line for line in prose.split("\n") if not line.startswith("|"))
        self.assertLess(len(prose.split()), 900)

    def test_it_has_the_parts_a_link_can_name(self):
        text = read(DOC)
        self.assertTrue(text.startswith("# The graph's model\n"))
        self.assertEqual(re.findall(r"^## (.*)$", text, re.M),
                         ["The model", "What it holds", "The rules", "How the pieces fit", "Eight questions to ask the graph"])


if __name__ == "__main__":
    unittest.main()

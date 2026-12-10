"""Find your own gap: the two queries against the rule read straight into Python, on every target and gap."""

import contextlib
import io
import statistics
import sys
import unittest

from studymapper import cli, findgap
from studymapper.build import EXAMPLE_STORE
from studymapper.graph import Graph

LINKS = ("MATCH (a:Concept)-[r:REQUIRES {status: 'active'}]->(b:Concept) "
         "RETURN a.id AS later, b.id AS earlier, r.kind AS kind, r.origin AS origin, r.quote AS quote, "
         "r.passageId AS passageId")
QUESTIONS = "MATCH (q:Question)-[:TESTS]->(c:Concept) RETURN q.id AS question, c.id AS concept"
NAMES = "MATCH (c:Concept) RETURN c.id AS id, c.name AS name"
ANSWERS = ("MATCH (:Student {id: $student})-[:HAD]->(:Session)-[:INCLUDES]->(a:Attempt)-[:ANSWERS]->(q:Question)"
           "-[:TESTS]->(c:Concept) RETURN a.id AS id, a.atMs AS atMs, a.correct AS correct, q.id AS question, "
           "c.id AS concept")


class Rule:
    """The rule as the contract words it, in plain Python. It shares nothing with the Cypher."""

    def __init__(self, graph):
        self.needs, self.link = {}, {}
        for row in graph.run(LINKS):
            self.needs.setdefault(row["later"], []).append(row["earlier"])
            self.link[(row["later"], row["earlier"])] = {
                "from": row["later"], "to": row["earlier"], "kind": row["kind"], "origin": row["origin"],
                "quote": row["quote"], "passageId": row["passageId"]}
        self.questions = {}
        for row in graph.run(QUESTIONS):
            self.questions.setdefault(row["concept"], []).append(row["question"])
        self.names = {row["id"]: row["name"] for row in graph.run(NAMES)}

    def reach(self, target):
        """The target and what it needs within four links: each concept with its fewest links."""
        hops, edge = {target: 0}, [target]
        for step in (1, 2, 3, 4):
            found = []
            for concept in edge:
                for earlier in self.needs.get(concept, ()):
                    if earlier not in hops:
                        hops[earlier] = step
                        found.append(earlier)
            edge = found
        return hops

    def below(self, concept, reach):
        """The concept and every concept in reach it needs, never stepping outside the reach."""
        seen, todo = {concept}, [concept]
        while todo:
            for earlier in self.needs.get(todo.pop(), ()):
                if earlier in reach and earlier not in seen:
                    seen.add(earlier)
                    todo.append(earlier)
        return seen

    def chain(self, target, gap, hops):
        """One shortest chain from the target: where two are equally short, the first by the ids joined with '>'."""
        chains, todo = [], [[target]]
        while todo:
            path = todo.pop()
            if path[-1] == gap:
                chains.append(path)
                continue
            for earlier in self.needs.get(path[-1], ()):
                if hops.get(earlier) == len(path):
                    todo.append(path + [earlier])
        return min(chains, key=lambda path: "".join(c + ">" for c in path))

    def read(self, answers, target):
        """What both queries should return for these answers."""
        hops = self.reach(target)
        below = {c: self.below(c, hops) for c in hops}
        latest = {}
        for answer in sorted(answers, key=lambda a: (a["atMs"], a["id"])):
            if answer["concept"] in hops:
                latest[answer["concept"]] = answer["correct"]
        shown = set()
        for concept, right in latest.items():
            if right:
                shown |= below[concept]
        failed = {concept for concept, right in latest.items() if not right}
        lowest = {f for f in failed if not (below[f] - {f}) & failed}
        still_open = {c for c in hops if c not in shown and c not in failed
                      and (not failed or any(c in below[f] for f in lowest))}
        answered = {a["question"] for a in answers}
        ask = []
        for concept in still_open:
            left = sorted(q for q in self.questions.get(concept, ()) if q not in answered)
            if left:
                ask.append({"id": concept, "name": self.names[concept], "below": len(below[concept] & still_open),
                            "open": len(still_open), "hops": hops[concept], "question": left[0]})
        ask.sort(key=lambda row: (abs(2 * row["below"] - row["open"]), row["hops"], row["id"]))
        gaps = []
        for concept in lowest:
            chain = self.chain(target, concept, hops)
            gaps.append({"id": concept, "name": self.names[concept], "chain": chain,
                         "links": [self.link[pair] for pair in zip(chain, chain[1:])],
                         "asked": sum(1 for a in answers if a["concept"] in hops),
                         "reach": len(hops), "open": len(still_open)})
        gaps.sort(key=lambda row: (-len(row["chain"]), row["id"]))
        return ask, gaps


class FindGapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.copy = contextlib.ExitStack()
        cls.graph = cls.copy.enter_context(findgap.scratch_copy())
        cls.rule = Rule(cls.graph)

    @classmethod
    def tearDownClass(cls):
        cls.copy.close()

    def agree(self, graph, student, target, rows):
        """Both queries give exactly what the rule gives for the answers now in the store."""
        ask, gaps = self.rule.read(graph.run(ANSWERS, {"student": student}), target)
        self.assertEqual(rows, ask, f"find_gap_next for {student}")
        self.assertEqual(findgap.result(graph, student, target), gaps, f"find_gap_result for {student}")

    def test_every_search_ends_on_the_gap_and_python_agrees_at_every_step(self):
        counts, sizes, steps = [], [], 0
        for target in sorted(self.rule.names):
            reach = self.rule.reach(target)
            sizes.append(len(reach))
            for gap in sorted(reach):
                run = findgap.simulate(self.graph, target, gap, watch=self.agree)
                self.assertEqual(run["found"], [gap], f"target {target}, gap {gap}")
                self.assertLessEqual(len(run["asked"]), len(reach), f"target {target}, gap {gap}")
                self.assertEqual(len({step["concept"] for step in run["asked"]}), len(run["asked"]))
                counts.append(len(run["asked"]))
                steps += len(run["asked"]) + 1
        print(f"\nfind-gap, an ideal student on every target and gap: {len(sizes)} targets, {len(counts)} pairs, "
              f"both queries checked against plain Python {steps} times; questions asked: median "
              f"{statistics.median(counts):g}, most {max(counts)}; concepts in reach: mean "
              f"{sum(sizes) / len(sizes):.1f}, most {max(sizes)}.", file=sys.stderr)

    def test_sam_whose_wrong_answers_are_not_on_one_chain(self):
        for target in ("dijkstra-running-time", "tarjan-scc", "heap-property"):
            self.agree(self.graph, "sam", target, findgap.next_rows(self.graph, "sam", target))
        self.assertGreater(len(findgap.result(self.graph, "sam", "dijkstra-running-time")), 1)

    def test_a_student_or_a_target_that_is_not_there_gives_no_rows(self):
        self.assertEqual(findgap.next_rows(self.graph, "nobody", "tarjan-scc"), [])
        self.assertEqual(findgap.result(self.graph, "sam", "no-such-concept"), [])
        self.assertIsNone(findgap.next_concept(self.graph, "nobody", "tarjan-scc"))

    def test_the_example_store_is_never_written(self):
        with Graph(EXAMPLE_STORE, read_only=True) as example:
            with self.assertRaises(ValueError):
                findgap.Sitting(example, "x", "X", "", invented=True)
            before = example.run("MATCH (s:Student) RETURN count(s) AS n")[0]["n"]
            run = findgap.simulate(example, "binary-heap", "heap-property")
            self.assertEqual(run["found"], ["heap-property"])
            self.assertEqual(example.run("MATCH (s:Student) RETURN count(s) AS n")[0]["n"], before)
        with Graph(EXAMPLE_STORE, read_only=True) as again:
            self.assertEqual(again.run("MATCH (s:Student) RETURN count(s) AS n")[0]["n"], before)

    def run_cli(self, *argv, stdin=""):
        out, kept = io.StringIO(), sys.stdin
        sys.stdin = io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out):
                code = cli.main(["find-gap", *argv])
        finally:
            sys.stdin = kept
        return code, out.getvalue()

    def test_the_command_simulates_and_says_what_the_figures_are(self):
        code, said = self.run_cli("--simulate", "heap-property", "--target", "binary-heap")
        self.assertEqual(code, 0)
        self.assertIn("The likely gap: " + self.rule.names["heap-property"], said)
        self.assertIn("lucky guess", said)
        self.assertIn("not an exam", said)
        self.assertEqual(self.run_cli("--simulate", "heap-property")[0], 2)
        self.assertEqual(self.run_cli("--simulate", "tarjan-scc", "--target", "binary-heap")[0], 2)

    def test_the_command_does_not_wait_when_there_is_no_terminal(self):
        code, said = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("Targets worth trying", said)
        self.assertIn("--simulate GAP --target T", said)
        self.assertEqual(self.run_cli("--target", "binary-heap")[0], 2)


if __name__ == "__main__":
    unittest.main()

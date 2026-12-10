"""Compare the complete trace with a plain Python reading of the rule."""

import json
import random
import unittest
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import zip_longest
from pprint import pformat

from studymapper.extract import Link
from studymapper.graph import query_text
from tests.oracle_support import Answer, Fixture, question, random_course, stored_course, trace_parameters


SEED = 86123
VERDICTS = ("suspect", "unclear", "untested", "cleared")


def trace_oracle(course, params):
    student = [a for a in course.answers if a.student == params["student"]]
    start = next(a.question.concept for a in student if a.id == params["attempt"])
    requirements = defaultdict(dict)
    for link in course.links:
        if link.status == "active" and f"{link.source}>{link.target}" not in params["excluded"]:
            requirements[link.source][link.target] = link

    # Enumerate short paths by length. Within a length the joined ids choose the winner.
    paths = [[start]]
    chains = {}
    for hops in range(5):
        for path in sorted(paths, key=">".join):
            chains.setdefault(path[-1], path)
        if hops < 4:
            paths = [path + [target] for path in paths for target in requirements[path[-1]]]

    # Credit each answer to its own concept, then to any other concept its wrong option names.
    passed = defaultdict(list)
    against = defaultdict(list)
    downstream = Counter()
    for answer in student:
        if answer.time > params["asOf"]:
            continue
        tested = answer.question.concept
        if answer.option.correct:
            passed[tested].append(answer.time)
        else:
            against[tested].append(("fail", answer.time))
            about = answer.option.about
            if about is not None and about != tested:
                against[about].append(("hit", answer.time))

        # Send this answer back one or two steps, once per destination even across a diamond.
        direct = set(requirements[tested])
        destinations = direct.union(*(requirements[c] for c in direct))
        for cid in destinations:
            downstream[cid] += -1 if answer.option.correct else 1

    rows = []
    for cid, chain in chains.items():
        passes = len(passed[cid])
        fails = sum(kind == "fail" for kind, _ in against[cid])
        hits = len(against[cid]) - fails
        latest = max((time for _, time in against[cid]), default=None)
        since = sum(latest is None or time > latest for time in passed[cid])
        score = fails + hits - passes
        if passes + fails + hits == 0:
            verdict = "untested"
        elif since >= params["clear"]:
            verdict = "cleared"
        elif score >= params["need"]:
            verdict = "suspect"
        else:
            verdict = "unclear"
        evidence = []
        for source, target in zip(chain, chain[1:]):
            link = requirements[source][target]
            evidence.append({"from": source, "to": target, "kind": link.kind, "origin": link.origin,
                             "quote": link.quote, "passageId": link.passage_id})
        rows.append({"id": cid, "name": course.names[cid], "hops": len(chain) - 1, "chain": chain,
                     "links": evidence, "passes": passes, "fails": fails, "hits": hits, "since": since,
                     "score": score, "downstream": downstream[cid], "verdict": verdict})
    return sorted(rows, key=lambda r: (VERDICTS.index(r["verdict"]), -(2 * r["score"] + r["downstream"]),
                                       -r["hops"], r["id"]))


def difference(graph, course, params):
    expected = trace_oracle(course, params)
    columns, actual = graph.run_table(query_text("trace"), params)
    if columns != list(expected[0]):
        return "columns", list(expected[0]), columns
    for index, (wanted, got) in enumerate(zip_longest(expected, actual)):
        # JSON keeps integer, boolean and floating-point results distinct. Map key order is immaterial.
        if json.dumps(wanted, sort_keys=True) != json.dumps(got, sort_keys=True):
            return f"row {index + 1}", wanted, got
    return None


def reduce_list(items, still_fails):
    """Drop big chunks first, then check every individual deletion."""
    size = len(items)
    while size:
        i = 0
        while i < len(items):
            trial = items[:i] + items[i + size:]
            if still_fails(trial):
                items = trial
            else:
                i += size
        size //= 2
    return items


def failure_report(course, params, original, label):
    """Keep the first differing pair of concept ids and the fields on which they disagree."""
    original_course, original_params = course, params

    def signature(diff):
        if diff is None or diff[0] == "columns":
            return diff
        _, wanted, got = diff
        ids = (wanted and wanted["id"], got and got.get("id"))
        if ids[0] != ids[1]:
            return ids
        fields = {k for k in wanted if json.dumps(wanted[k], sort_keys=True) != json.dumps(got[k], sort_keys=True)}
        return ids, fields

    def replay(data, arguments):
        with stored_course(data) as graph:
            return difference(graph, data, arguments)

    def persists(data, arguments):
        return signature(replay(data, arguments)) == signature(original)

    # Most discrepancies need only one student. Keep other students if their presence matters.
    only_student = replace(course, answers=[a for a in course.answers if a.student == params["student"]])
    if persists(only_student, params):
        course = only_student

    while True:
        before = len(course.links), len(course.answers), len(params["excluded"])
        links = reduce_list(course.links, lambda kept: persists(replace(course, links=kept), params))
        course = replace(course, links=links)

        def with_answers(kept):
            ids = {a.id for a in kept} | {params["attempt"]}
            return replace(course, answers=[a for a in course.answers if a.id in ids])

        others = [a for a in course.answers if a.id != params["attempt"]]
        kept = reduce_list(others, lambda subset: persists(with_answers(subset), params))
        course = with_answers(kept)
        excluded = reduce_list(params["excluded"], lambda cuts: persists(course, dict(params, excluded=cuts)))
        params = dict(params, excluded=excluded)
        if before == (len(course.links), len(course.answers), len(excluded)):
            break

    question_ids = {a.question.id for a in course.answers}
    questions = [q for q in course.questions if q.id in question_ids]
    concepts = {cid for link in course.links for cid in (link.source, link.target)}
    for q in questions:
        concepts.add(q.concept)
        concepts.update(o.about for o in q.options if o.about is not None)
    compact = replace(course, questions=questions, names={c: n for c, n in course.names.items() if c in concepts})
    if persists(compact, params):
        course = compact

    final = replay(course, params)
    if signature(final) != signature(original):
        course, params, final = original_course, original_params, original
    place, wanted, got = final
    case = {
        "concepts": course.names,
        "links": [vars(link) for link in course.links],
        "answers": [{"id": a.id, "student": a.student, "session": a.session, "atMs": a.time,
                     "question": a.question.id, "tests": a.question.concept, "option": a.option.id,
                     "correct": a.option.correct, "about": a.option.about} for a in course.answers],
        "parameters": params, "first difference": place, "Python": wanted, "Relate": got,
    }
    return label + "\n" + pformat(case, sort_dicts=False, width=105)


class TraceOracleTest(unittest.TestCase):
    def test_seeded_courses(self):
        rng = random.Random(SEED)
        comparisons = 0
        smallest = None
        for index in range(12):
            course = random_course(rng)
            with stored_course(course) as graph:
                for params in trace_parameters(rng, course):
                    diff = difference(graph, course, params)
                    comparisons += 1
                    if diff:
                        size = len(course.links) + sum(a.student == params["student"] for a in course.answers)
                        if smallest is None or size < smallest[0]:
                            smallest = size, course, params, diff, f"Seed {SEED}, course {index}"
        self.assertEqual(comparisons, 300)
        if smallest:
            self.fail(failure_report(*smallest[1:]))

    def test_equal_shortest_chains_use_joined_concept_ids(self):
        names = {cid: cid.title() for cid in ("start", "heap", "heap-order", "gap")}
        links = [Link(source, target, "uses", f"p-{source}", f"{source} needs {target}.")
                 for source, target in [("start", "heap"), ("heap", "gap"),
                                        ("start", "heap-order"), ("heap-order", "gap")]]
        q = question("start", 1, ["start"] * 3, 0)
        course = Fixture(names, links, [q], [Answer("miss", "s", "lesson", q, q.options[1], 1)])
        params = {"student": "s", "attempt": "miss", "asOf": 1, "excluded": [], "need": 1, "clear": 1}
        # The '-' in 'heap-order>' sorts before the '>' in 'heap>'.
        gap = next(r for r in trace_oracle(course, params) if r["id"] == "gap")
        self.assertEqual(gap["chain"], ["start", "heap-order", "gap"])
        with stored_course(course) as graph:
            diff = difference(graph, course, params)
        if diff:
            self.fail(failure_report(course, params, diff, "Two chains with a shared id prefix"))

    def test_right_at_time_zero_with_no_evidence_against(self):
        gap = question("gap", 1, ["gap"] * 3, 0)
        start = question("start", 1, ["start"] * 3, 0)
        course = Fixture(
            {"gap": "Gap", "start": "Start"},
            [Link("start", "gap", "uses", "p-start", "Start needs Gap.")], [gap, start],
            [Answer("pass", "s", "lesson", gap, gap.options[0], 0),
             Answer("miss", "s", "lesson", start, start.options[1], 1)])
        params = {"student": "s", "attempt": "miss", "asOf": 1, "excluded": [], "need": 1, "clear": 1}
        with stored_course(course) as graph:
            diff = difference(graph, course, params)
        if diff:
            self.fail(failure_report(course, params, diff, "First right answer at epoch zero"))

    def test_right_at_time_zero_after_a_mistake_before_epoch(self):
        q = question("gap", 1, ["gap"] * 3, 0)
        course = Fixture({"gap": "Gap"}, [], [q], [
            Answer("miss", "s", "lesson", q, q.options[1], -1),
            Answer("pass", "s", "lesson", q, q.options[0], 0)])
        params = {"student": "s", "attempt": "miss", "asOf": 0, "excluded": [], "need": 1, "clear": 1}
        with stored_course(course) as graph:
            diff = difference(graph, course, params)
        if diff:
            self.fail(failure_report(course, params, diff, "A right answer one millisecond after a mistake"))


if __name__ == "__main__":
    unittest.main()

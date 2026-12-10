"""Exercise the independent checker against graph.json and hand-written host replies."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import check_studymapper_mcp as check


QUESTION = """Question id: heap-property-q1
On: Heap property (heap-property)
A BinaryHeap stores the array [2, 5, 3, 9, 6, 8, 4]. After add(1) restores the heap property, what does the array look like?
A) [2, 5, 3, 1, 6, 8, 4, 9]
B) [1, 2, 5, 3, 9, 6, 8, 4]
C) [1, 2, 3, 4, 5, 6, 8, 9]
D) [1, 2, 3, 5, 6, 8, 4, 9]
Ask this word for word. Call answer with the same target."""

FEEDBACK = """Recorded: wrong
Attempt id: checker-a006
Right answer: D) [1, 2, 3, 5, 6, 8, 4, 9]
Why: The 1 is placed at index 7. It then swaps with its parent at index 3 (value 9), then with index 1 (value 5), then with index 0 (value 2), and stops at the root.
The book: “We do this by repeatedly swapping x with its parent until x is no longer smaller than its parent.” (Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree)
Misunderstanding: Believes the new element is compared with its parent and swapped only once, not repeatedly. (about Heap property)"""

DIAGNOSIS = """Search over.
Likely gap: Heap property (heap-property)
Questions asked: 6. Concepts in reach: 31.
Dijkstra running time with a binary heap needs BinaryHeap (uses it). Not yet checked.
“if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time.” (Algorithms, 8.6 Best-First: Dijkstra’s Algorithm (part 2))
BinaryHeap needs Heap property (uses it). Not yet checked.
“At this point, all that remains is to ensure that we maintain the heap property.” (ods-10.1)
Read next: ods-10.1 (ods, 10.1 BinaryHeap: An Implicit Binary Tree)"""


class CheckerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = check.Snapshot(check.EXAMPLE)
        cls.search = check.Search(cls.snapshot)

    def test_search_agrees_with_the_committed_courses_find_gap_simulation(self):
        self.assertEqual(self.search.reach[check.GAP], 2)
        self.assertEqual(len(self.search.reach), 31)
        history = []
        while True:
            qid = self.search.next_id(history)
            if qid is None:
                break
            cid = self.snapshot.tests[qid]
            _, chosen = self.snapshot.option(qid, check.GAP not in self.search.below[cid])
            history.append((qid, chosen))
            self.assertLessEqual(len(history), len(self.search.reach))
        self.assertEqual([(q, o['correct']) for q, o in history], [
            ('binary-heap-q1', False), ('array-resize-q1', True), ('breadth-first-traversal-q1', True),
            ('priority-queue-q1', True), ('eytzinger-method-q1', True), ('heap-property-q1', False)])

    def test_reach_limit_and_induced_subgraph_handle_cycles_and_detours(self):
        edges = {'a': ['b'], 'b': ['c', 'a'], 'c': ['d'], 'd': ['e'], 'e': ['f']}
        self.assertEqual(check.distances('a', edges, limit=4), dict(a=0, b=1, c=2, d=3, e=4))
        self.assertEqual(check.distances('a', edges, allowed={'a', 'b', 'd', 'e'}), dict(a=0, b=1))

    def test_question_and_feedback_match_the_graph_not_the_reported_verdict(self):
        qid = check.question(self.snapshot, QUESTION)
        _, wrong = self.snapshot.option(qid, False)
        for altered in [QUESTION.replace('A) [2,', 'A) [1,'), QUESTION.replace('On: Heap', 'On: False'),
                        QUESTION + '\nRight answer: D']:
            with self.subTest(altered=altered), self.assertRaises(check.Failure):
                check.question(self.snapshot, altered)
        check.feedback(self.snapshot, FEEDBACK, qid, wrong, 'checker-a006')
        for altered in [FEEDBACK.replace('wrong', 'right'), FEEDBACK.replace('D)', 'C)'),
                        FEEDBACK.replace('swapped only once', 'swapped endlessly'), FEEDBACK.replace('10.1 ', '10.2 ')]:
            with self.subTest(altered=altered), self.assertRaises(check.Failure):
                check.feedback(self.snapshot, altered, qid, wrong, 'checker-a006')

    def test_gap_requires_a_connected_active_chain_and_its_actual_sources(self):
        check.check_gap(self.snapshot, self.search, DIAGNOSIS, 6)
        for altered in [DIAGNOSIS.replace('BinaryHeap needs', 'Priority Queue needs'),
                        DIAGNOSIS.replace('maintain the heap property', 'always sort the array'),
                        DIAGNOSIS.replace('(ods-10.1)', '(ods-1.2)'), DIAGNOSIS.replace('Not yet checked.', 'Checked.')]:
            with self.subTest(altered=altered), self.assertRaises(check.Failure):
                check.check_gap(self.snapshot, self.search, altered, 6)
        self.assertEqual(check.continuation(FEEDBACK + '\n\n' + DIAGNOSIS), DIAGNOSIS)

    def test_transport_checks_the_bytes_before_decoding(self):
        good = b'{"jsonrpc":"2.0","id":1,"result":{}}\n'
        self.assertEqual(check.decode_reply(good)['id'], 1)
        for bad in [good.rstrip(), good.replace(b'\n', b'\r\n'), good.replace(b'2.0', b'\xff'),
                    good.replace(b'{}', b'NaN'), b'{}\n', b'a log line\n']:
            with self.subTest(bad=bad), self.assertRaises(check.Failure):
                check.decode_reply(bad)

    def test_rpc_errors_cannot_pass_for_tool_refusals(self):
        reply = {'error': {'code': -32602, 'message': 'unknown tool'}}
        check.rpc_error(reply, -32602)
        with self.assertRaises(check.Failure):
            check.tool_text(reply, True)
        block = {'type': 'text', 'text': 'Choose a known concept.'}
        self.assertEqual(check.tool_text({'result': {'content': [block], 'isError': True}}, True), block['text'])
        for result in [{'isError': 1, 'content': [block]}, {'content': [block, block]},
                       {'structuredContent': {}, 'content': [block]}]:
            with self.subTest(result=result), self.assertRaises(check.Failure):
                check.tool_text({'result': result}, False)

    def test_cypher_rows_and_the_number_printed_must_agree(self):
        good = 'Relate ran read.cypher in 2 ms\n{"concept": "heap-property"}\nRows: 1'
        self.assertEqual(check.parse_rows(good), [{'concept': 'heap-property'}])
        for bad in [good.replace('Rows: 1', 'Rows: 0'), good.replace('{"concept": "heap-property"}', '[1]'),
                    good.replace('Rows: 1', 'explanation\nRows: 1')]:
            with self.subTest(bad=bad), self.assertRaises(check.Failure):
                check.parse_rows(bad)


if __name__ == '__main__':
    unittest.main()

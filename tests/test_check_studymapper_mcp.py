"""Exercise the independent checker against graph.json and hand-written host replies."""

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest import mock

from tools import check_studymapper_mcp as check


QUESTION = """Question id: heap-property-q1 (for tools only)
On: Heap property (heap-property)
A BinaryHeap stores the array [2, 5, 3, 9, 6, 8, 4]. After add(1) restores the heap property, what does the array look like?
A) [2, 5, 3, 1, 6, 8, 4, 9]
B) [1, 2, 5, 3, 9, 6, 8, 4]
C) [1, 2, 3, 4, 5, 6, 8, 9]
D) [1, 2, 3, 5, 6, 8, 4, 9]
Ask this word for word. Call answer with the same target."""

FEEDBACK = """Recorded: wrong
Attempt id: checker-a006 (for tools only)
Right answer: D) [1, 2, 3, 5, 6, 8, 4, 9]
Why: The 1 is placed at index 7. It then swaps with its parent at index 3 (value 9), then with index 1 (value 5), then with index 0 (value 2), and stops at the root.
The book: “We do this by repeatedly swapping x with its parent until x is no longer smaller than its parent.” (Open Data Structures, 10.1 BinaryHeap: An Implicit Binary Tree)
Misunderstanding: Believes the new element is compared with its parent and swapped only once, not repeatedly. (about Heap property)"""

DIAGNOSIS = """Search over.
Likely gap: Heap property (heap-property)
Questions asked: 6. Concepts in reach: 31.
Dijkstra running time with a binary heap needs BinaryHeap (uses it). A model drew this link from the book; the link check's sample did not include it.
“if we implement the underlying priority queue using a standard binary heap, which supports each operation in O(log V) time, Dijkstra runs in O(E log V) time.” (Algorithms, 8.6 Best-First: Dijkstra’s Algorithm (part 2))
BinaryHeap needs Heap property (uses it). A model drew this link from the book; the link check's sample did not include it.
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
        failed = {self.snapshot.tests[q] for q, o in history if not o['correct']}
        for expected in [check.GAP, 'binary-heap']:
            self.assertEqual(self.search.lowest(failed), [expected])
            qid = min(set(self.snapshot.on[expected]) - {q for q, _ in history})
            history.append((qid, self.snapshot.option(qid, True)[1]))
            failed.remove(expected)
            if failed:
                self.assertIsNone(self.search.next_id(history))
        self.assertEqual(self.search.lowest(failed), [])
        self.assertEqual(self.search.next_id(history), 'best-first-search-q1')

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
                        DIAGNOSIS.replace('(ods-10.1)', '(ods-1.2)'), DIAGNOSIS.replace(check.UNCHECKED_LINK, 'Checked')]:
            with self.subTest(altered=altered), self.assertRaises(check.Failure):
                check.check_gap(self.snapshot, self.search, altered, 6)
        self.assertEqual(check.continuation(FEEDBACK + '\n\n' + DIAGNOSIS), DIAGNOSIS)

    def test_fresh_and_cleared_searches_have_different_verdicts(self):
        fresh = 'Likely gap: none yet\nQuestions asked: 0. Concepts in reach: 31.'
        cleared = ('Likely gap: none left\nQuestions asked: 8. Concepts in reach: 31.\n'
                   'Every concept you missed has since been answered correctly.')
        check.check_gap(self.snapshot, self.search, fresh, 0)
        check.check_gap(self.snapshot, self.search, cleared, 8, None)
        for altered in (cleared.replace('none left', 'none yet'), cleared.splitlines()[:2]):
            with self.subTest(altered=altered), self.assertRaises(check.Failure):
                check.check_gap(self.snapshot, self.search, altered if isinstance(altered, str) else '\n'.join(altered), 8, None)

    def test_recalled_search_must_appear_before_general_progress(self):
        rows = [{'target': check.TARGET, 'atMs': 1796904000000}, {'target': None, 'atMs': 1796904008000}]
        good = ('Relate ran progress.cypher in 3 ms.\nSearches\n'
                'dijkstra-running-time, 2026-12-10, no gap left, latest answer on this topic: right.\n'
                '2 answers across 1 session.\nLast five answers\ndijkstra-running-time-q1 right')
        check.search_in_progress(good, self.snapshot, rows, None, True)
        for altered in (good.replace('no gap left', 'likely gap: Heap property'), good.replace('2026-12-10', '2023-06-18'),
                        good.replace('Searches\n', '2 answers across 1 session.\n'), good.replace('topic: right', 'topic: wrong')):
            with self.subTest(altered=altered), self.assertRaises(check.Failure):
                check.search_in_progress(altered, self.snapshot, rows, None, True)

    def test_each_search_uses_its_own_verdict_and_the_course_evidence(self):
        def summary(target, verdict):
            return f'Search: {self.snapshot.concepts[target]["name"]} ({target}), today: {verdict}; latest answer right.'

        qid = min(self.snapshot.on[check.TARGET])
        history = [(qid, self.snapshot.option(qid, False)[1])]
        targets = [check.TARGET, check.GAP]
        diagnosis = f'{self.snapshot.concepts[check.TARGET]["name"]} ({check.TARGET})'
        lines = [summary(check.TARGET, 'likely gap: ' + diagnosis), summary(check.GAP, 'no gap yet')]
        host = mock.Mock()

        def calls(tool, args=None):
            if tool == 'progress':
                return 'Relate ran a query in 1 ms.\n' + '\n'.join(lines)
            return 'Likely gap: ' + (diagnosis if args['target'] == check.TARGET else 'none yet')

        host.tool.side_effect = calls
        check.check_search_verdicts(host, self.snapshot, history, targets)
        self.assertEqual([call.args[1]['target'] for call in host.tool.call_args_list if call.args[0] == 'gap'], sorted(targets))
        lines[1] = summary(check.GAP, 'no gap left')
        with self.assertRaisesRegex(check.Failure, 'progress for heap-property'):
            check.check_search_verdicts(host, self.snapshot, history, targets)
        # Even matching tools must agree with the independently known choice.
        history = [(qid, self.snapshot.option(qid, True)[1])]
        with self.assertRaisesRegex(check.Failure, 'gap for dijkstra-running-time'):
            check.check_search_verdicts(host, self.snapshot, history, targets)

    def test_a_gap_named_on_another_search_line_is_not_its_target(self):
        progress = ('receipt\nSearch: dijkstra-running-time, today: likely gap: Heap property (heap-property); latest answer wrong.\n'
                    'Search: heap-property, today: no gap left; latest answer right.')
        _, words = check.leading_search(progress, self.snapshot, check.GAP, 2)
        self.assertEqual(check.verdict_values(self.snapshot, words), {'none left'})
        self.assertEqual(check.verdict_values(self.snapshot, 'likely gap: BinaryHeap and Heap property (heap-property)'),
                         {'binary-heap', 'heap-property'})
        with self.assertRaises(check.Failure):
            check.verdict_values(self.snapshot, 'likely gap: BinaryHeap and imaginary science')

    def test_tool_descriptions_accept_varied_openings_and_reject_bare_labels(self):
        for text in ['When a learner returns, recall their earlier work.', 'Search for concepts.',
                     'Trace a sticking point to its source.', 'Already chose an option? Record it.']:
            with self.subTest(text=text):
                check.check_description({'name': 'progress', 'description': text})
        for text in ['', '  ', 'Progress', 'A list of concepts.', 'A course concept lookup. Use it when the learner is stuck.', 'Student progress report']:
            with self.subTest(text=text), self.assertRaises(check.Failure):
                check.check_description({'name': 'progress', 'description': text})
        check.check_description({'name': 'find_concept', 'description': 'Locate a topic the learner mentioned in StudyMapper.'})
        with self.assertRaisesRegex(check.Failure, 'StudyMapper'):
            check.check_description({'name': 'find_concept', 'description': 'Locate a topic the learner mentioned.'})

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
        self.assertEqual(check.parse_rows(good + ' of 3: the rest are not shown'), [{'concept': 'heap-property'}])
        for bad in [good.replace('Rows: 1', 'Rows: 0'), good.replace('{"concept": "heap-property"}', '[1]'),
                    good.replace('Rows: 1', 'explanation\nRows: 1'), good + ' of 0', good + ' from nowhere']:
            with self.subTest(bad=bad), self.assertRaises(check.Failure):
                check.parse_rows(bad)

    def test_write_receipts_and_the_explicit_read_prefix(self):
        queries = check.ROOT / 'studymapper' / 'queries'
        for text in ['Relate wrote your answer (write_attempts.cypher), then ran question.cypher, in 12 ms.',
                     'Relate ran write_attempts.cypher and question.cypher in 12 ms.']:
            check.check_receipt('answer', text, queries)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'nested').mkdir()
            (root / 'nested' / 'actual.cypher').write_text('RETURN 1', encoding='utf-8')
            check.check_receipt('question_on', 'Relate ran nested/actual.cypher in 3 ms.', root)
            with self.assertRaises(check.Failure):
                check.check_receipt('question_on', 'Relate ran wrong/actual.cypher in 3 ms.', root)
        for text in ['Relate wrote question.cypher in 2 ms.', 'Relate ran question.cypher.',
                     'Relate ran nonexistent.cypher in 0 ms.', 'Relate ran something in 2 ms.']:
            with self.subTest(text=text), self.assertRaises(check.Failure):
                check.check_receipt('question_on', text, queries)

    def test_raw_cypher_acknowledges_the_supplied_read_without_a_filename(self):
        queries = check.ROOT / 'studymapper' / 'queries'
        for receipt in ['Relate ran your statement on a read-only handle in 2 ms.',
                        'Relate ran the supplied query read only in 0.5 ms.']:
            check.check_receipt('cypher', receipt, queries)
        for receipt in ['Relate ran the supplied query in 1 ms.', 'Relate ran a read-only metadata query in 1 ms.',
                        'Relate ran your statement read-only.', 'Relate ran your query read-only using question.cypher in 2 ms.']:
            with self.subTest(receipt=receipt), self.assertRaises(check.Failure):
                check.check_receipt('cypher', receipt, queries)

    def test_unexpected_replies_before_ping_and_after_eof_are_both_observed(self):
        # A fixed tape on real OS pipes. It sends an illegal notification reply and a trailing log.
        tape = ("import sys\n"
                "sys.stdin.buffer.readline()\n"
                "sys.stdout.buffer.write(b'{\"jsonrpc\":\"2.0\",\"id\":null,\"result\":{}}\\n')\n"
                "sys.stdin.buffer.readline()\n"
                "sys.stdout.buffer.write(b'{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{}}\\n')\n"
                "sys.stdout.buffer.flush()\n"
                "sys.stdin.buffer.read()\n"
                "sys.stdout.buffer.write(b'late log\\n')\n")
        with tempfile.TemporaryDirectory() as tmp:
            host = check.Host([sys.executable, '-I', '-c', tape], Path(tmp))
            try:
                with self.assertRaisesRegex(check.Failure, 'before the ping'):
                    host.notify_then_ping()
            finally:
                code, _ = host.close()
            self.assertEqual(code, 0)
            self.assertTrue(any('unexpected reply id' in e for e in host.wire_errors))
            self.assertTrue(any('late log' in e for e in host.wire_errors))

    def test_desktop_starts_the_peer_before_waiting_for_the_first_initialize_reply(self):
        events = []

        @contextmanager
        def start(report, title, python, arguments, version):
            events.append(('start', title))
            host = mock.Mock(started_at=100 if len(events) == 1 else 110)
            host.proc.poll.return_value = None
            yield host, 1

        class ReachedHandshake(Exception):
            pass

        def wait_for_reply(report, title, host, request_id, version, snapshot):
            events.append(('wait', title))
            raise ReachedHandshake

        with mock.patch.object(check.shutil, 'copytree'), mock.patch.object(check.time, 'monotonic', return_value=103), \
             mock.patch.object(check.time, 'sleep') as delay, mock.patch.object(check, 'start_session', start), \
             mock.patch.object(check, 'finish_handshake', wait_for_reply), redirect_stdout(io.StringIO()):
            with self.assertRaises(ReachedHandshake):
                check.competing_chats(check.Report(), sys.executable, Path('unused'), self.snapshot)
        delay.assert_called_once_with(7)
        self.assertEqual(events, [('start', 'first Desktop process'), ('start', 'second Desktop process'), ('wait', 'first Desktop process')])

    def test_real_lf_is_distinct_from_newlines_inside_a_text_block(self):
        reply = {'result': {'content': [{'type': 'text', 'text': 'Line one\r\nLine two'}]}}
        self.assertEqual(check.tool_text(reply, False), 'Line one\nLine two')

    def test_start_failure_has_one_line_exit_two_and_removes_the_scratch_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = str(Path(tmp) / 'no-such-python-executable')
            result = subprocess.run([sys.executable, '-I', str(check.ROOT / 'tools/check_studymapper_mcp.py'), '--python', exe],
                                    capture_output=True, timeout=20, env=dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp))
            self.assertEqual(result.returncode, 2)
            self.assertEqual(len((result.stdout + result.stderr).splitlines()), 1)
            self.assertIn(b'Cannot start', result.stdout)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_a_guard_that_only_understands_relative_paths_is_never_tried_on_the_real_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp)
            copy = clone / 'store' / 'example'
            copy.mkdir(parents=True)
            def relative_only(python, cwd, path, one_sentence):
                if path.is_absolute():
                    raise check.Failure('would open the absolute path for writing')
            report = check.Report()
            with mock.patch.object(check, 'reject_store', side_effect=relative_only) as start, redirect_stdout(io.StringIO()):
                check.protected_store(report, sys.executable, clone)
            self.assertEqual(report.failures, 1)
            self.assertEqual([call.args[1:3] for call in start.call_args_list],
                             [(clone, Path('store') / 'example'), (clone, copy.resolve())])

    def test_explanation_reports_which_points_were_missed(self):
        points = {1: ({'text': 'A parent comes first.'}, {}), 2: ({'text': 'Use the root.'}, {}),
                  3: ({'text': 'Compare the keys.'}, {})}
        text = 'receipt\nCovered:\nPoint 1: A parent comes first.\nPoint 3: Compare the keys.\nNot covered:\nPoint 2: Use the root.'
        check.explanation_points(text, points, [1, 3])
        with self.assertRaises(check.Failure):
            check.explanation_points(text.replace('Not covered:', 'Covered:'), points, [1, 3])

    def test_rejected_first_explanation_cannot_leave_an_empty_session_or_explanation(self):
        fresh = {'concepts': 117, 'total': 258, 'attempts': 0, 'sessions': 0, 'explanations': 1}
        host = mock.Mock()
        host.rows.return_value = [fresh]
        check.rejected_first_actions(host, self.snapshot)
        for field in ('sessions', 'explanations'):
            with self.subTest(field=field), self.assertRaisesRegex(check.Failure, 'after rejected record_explanation'):
                host.rows.side_effect = [[fresh], [fresh], [dict(fresh, **{field: fresh[field] + 1})]]
                check.rejected_first_actions(host, self.snapshot)

    def test_progress_must_describe_each_recent_answer_with_its_own_result(self):
        one, two = 'binary-heap-q1', 'array-resize-q1'
        history = [(one, self.snapshot.option(one, False)[1]), (two, self.snapshot.option(two, True)[1])]
        text = '2 answers across 1 session\nLast five answers\narray-resize-q1: right\nbinary-heap-q1\nwrong'
        check.recent_answers(text, self.snapshot, history)
        self.assertTrue(check.count_in_prose(text, 2, 'answer'))
        self.assertFalse(check.count_in_prose(text, 3, 'answer'))
        with self.assertRaises(check.Failure):
            check.recent_answers(text.replace('wrong', 'right'), self.snapshot, history)

    @unittest.skipUnless(importlib.util.find_spec('relate'), 'needs the locked embedded Relate dependency')
    def test_a_different_course_catches_hard_coded_initialize_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / 'fractions'
            subprocess.run([sys.executable, '-m', 'studymapper', 'build-course', 'examples/fractions', '--out', str(store)],
                           check=True, capture_output=True, timeout=check.TIMEOUT, **check.child_options(check.ROOT))
            small = check.Snapshot(store)
        def info(snapshot):
            return {'protocolVersion': check.PROTOCOL,
                    'capabilities': {'tools': {'listChanged': False}, 'prompts': {'listChanged': False}, 'resources': {}},
                    'serverInfo': {'name': 'studymapper', 'title': 'StudyMapper', 'version': '0.1.0'},
                    'instructions': f'{len(snapshot.concepts)} concepts and {len(snapshot.questions)} multiple-choice questions. '
                                    'At the start of a chat, call progress. Then return to next_question with the same target. '
                                    + ' '.join(check.SCHEMAS)}
        check.handshake(info(small), check.PROTOCOL, small)
        with self.assertRaises(check.Failure):
            check.handshake(info(self.snapshot), check.PROTOCOL, small)

    @unittest.skipUnless(importlib.util.find_spec('relate'), 'needs the locked embedded Relate dependency')
    def test_fixing_the_two_misses_matches_the_existing_graph_queries(self):
        from studymapper.graph import Graph

        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / 'store'
            shutil.copytree(check.EXAMPLE, store)
            with Graph(store, read_only=False) as graph:
                graph.run_named('write_student', {'student': {'id': check.STUDENT, 'name': 'Check', 'about': 'Invented.'},
                                                  'sessions': [{'id': 'checker-s01', 'startMs': 1}]})
                history = []
                def answer(qid, right):
                    option = self.snapshot.option(qid, right)[1]
                    history.append((qid, option))
                    graph.run_named('write_attempts', {'attempts': [{'id': f'checker-a{len(history):03d}', 'session': 'checker-s01',
                                                                     'atMs': len(history) + 1, 'question': qid, 'option': option['id'], 'correct': right}]})
                params = {'student': check.STUDENT, 'target': check.TARGET}
                while (qid := self.search.next_id(history)):
                    answer(qid, check.GAP not in self.search.below[self.snapshot.tests[qid]])
                for cid in (check.GAP, 'binary-heap'):
                    self.assertEqual([r['id'] for r in graph.run_named('find_gap_result', params)], [cid])
                    qid = min(set(self.snapshot.on[cid]) - {q for q, _ in history})
                    answer(qid, True)
                    rows = graph.run_named('find_gap_next', params)
                    self.assertEqual(rows[0]['question'] if rows else None, self.search.next_id(history))
                self.assertEqual(graph.run_named('find_gap_result', params), [])

    @unittest.skipUnless(importlib.util.find_spec('relate'), 'needs the locked embedded Relate dependency')
    def test_inspection_queries_select_only_the_intended_student_and_edges(self):
        from studymapper.graph import Graph

        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / 'store'
            shutil.copytree(check.EXAMPLE, store)
            with Graph(store, read_only=False) as graph:
                params = {'student': check.STUDENT}
                before = graph.run(check.COUNTS, params)[0]
                self.assertEqual((before['sessions'], before['attempts'], before['total']), (0, 0, len(self.snapshot.labels['Attempt'])))
                graph.run_named('write_student', {'student': {'id': check.STUDENT, 'name': 'Check', 'about': 'A fixture.'},
                                                  'sessions': [{'id': 'checker-s01', 'startMs': 123}]})
                graph.run_named('write_attempts', {'attempts': [{'id': 'checker-a001', 'session': 'checker-s01', 'atMs': 124,
                                                                 'question': 'heap-property-q1', 'option': 'heap-property-q1-a', 'correct': False}]})
                graph.run("MATCH (s:Session {id: 'checker-s01'}), (c:Concept {id: 'heap-property'}) "
                          "CREATE (s)-[:WROTE]->(:Explanation {id: 'checker-e001', atMs: 125, markedBy: 'assistant', "
                          "text: 'A fixture.'})-[:EXPLAINS]->(c)")
                graph.run("MATCH (e:Explanation {id: 'checker-e001'}), (p:Point {id: 'heap-property-p2'}) CREATE (e)-[:COVERS]->(p)")
                self.assertEqual(graph.run(check.COUNTS, params), [dict(before, sessions=1, attempts=1, total=before['total'] + 1, explanations=1)])
                self.assertEqual(graph.run(check.ATTEMPT_TARGET, dict(params, id='checker-a001')), [{'target': None}])
                graph.run("MATCH (a:Attempt {id: 'checker-a001'}) SET a.target = $target", {'target': check.TARGET})
                self.assertEqual(graph.run(check.ATTEMPT_TARGET, dict(params, id='checker-a001')), [{'target': check.TARGET}])
                self.assertEqual(graph.run(check.HISTORY, params), [{'id': 'checker-a001', 'session': 'checker-s01', 'atMs': 124, 'target': check.TARGET,
                                                                     'correct': False, 'question': 'heap-property-q1', 'option': 'heap-property-q1-a'}])
                self.assertEqual(graph.run(check.SESSIONS, params), [{'id': 'checker-s01', 'startMs': 123}])
                self.assertEqual(graph.run(check.EXPLANATIONS, params), [{'id': 'checker-e001', 'session': 'checker-s01', 'atMs': 125,
                                                                          'text': 'A fixture.', 'markedBy': 'assistant', 'concept': 'heap-property',
                                                                          'labels': ['Concept']}])
                self.assertEqual(graph.run(check.COVERED, {'id': 'checker-e001'}), [{'id': 'heap-property-p2', 'position': 2, 'labels': ['Point']}])
                graph.run("MATCH (e:Explanation {id: 'checker-e001'}), (c:Concept {id: 'heap-property'}) CREATE (e)-[:COVERS]->(c)")
                self.assertEqual({r['id'] for r in graph.run(check.COVERED, {'id': 'checker-e001'})}, {'heap-property-p2', 'heap-property'})
                self.assertEqual(graph.run(check.PROFILE, params)[0]['invented'], True)
                self.assertTrue(graph.run('SHOW INDEXES YIELD name RETURN name ORDER BY name'))


if __name__ == '__main__':
    unittest.main()

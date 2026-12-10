"""`serve` itself: the server it builds. tests/test_page.py checks what that server answers."""

import contextlib
import io
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from studymapper.build import EXAMPLE_STORE
from studymapper.web import server


class ServeTest(unittest.TestCase):
    def test_serve_listens_with_a_queue_long_enough_for_a_browsers_burst_of_connections(self):
        """http.server's own queue is 5. Past it Windows refuses connections, and when a script was one of
        them the page stayed on "Relate is starting" for good."""
        built = []

        def stop_at_once(self, *args, **kwargs):  # in place of serve_forever: keep the server, then Ctrl+C
            built.append(self)
            raise KeyboardInterrupt

        with mock.patch.object(ThreadingHTTPServer, "serve_forever", stop_at_once), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            server.serve(EXAMPLE_STORE, port=0, open_browser=False)

        self.assertEqual(len(built), 1)
        self.assertIsInstance(built[0], server.Server)
        self.assertEqual(built[0].request_queue_size, 128)
        self.assertIn("StudyMapper is on http://127.0.0.1:", printed.getvalue())


if __name__ == "__main__":
    unittest.main()

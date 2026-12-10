"""tools/review.py runs on the oldest Python the project supports (3.9), where Path.write_text takes no newline."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReviewTool(unittest.TestCase):
    def test_recall_packet_writes_its_file(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "packet.md"
            done = subprocess.run(
                [sys.executable, "-I", str(ROOT / "tools" / "review.py"), "recall-packet", str(out), "--size", "1"],
                cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            written = out.read_bytes()
            self.assertTrue(written.startswith(b"# Recall packet: 1 concepts"), written[:80])
            self.assertNotIn(b"\r", written)  # the same bytes on Windows as anywhere else


if __name__ == "__main__":
    unittest.main()

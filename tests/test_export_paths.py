"""A build never writes into a store, into a folder inside one, or into a folder that holds one. Each refused
build leaves every file of the store byte for byte as it was."""

import contextlib
import hashlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from studymapper.build import EXAMPLE_STORE, build_example
from studymapper.export import build_site


def hashes(folder):
    """Every file under a folder, by its path in it, with the SHA-256 of its bytes."""
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


class OutputFolders(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.store = self.scratch / "judge-store"
        shutil.copytree(EXAMPLE_STORE, self.store)
        # Stand-ins for Relate's browser build: build_site only copies these files.
        self.wasm = self.scratch / "wasm"
        self.wasm.mkdir()
        for name in ("relate.js", "relate_bg.wasm", "trap.js", "README.md"):
            (self.wasm / name).write_bytes(b"")
        (self.wasm / "package.json").write_text(json.dumps({"version": "1.5.0"}), encoding="utf-8")

    def refused(self, build, *stores):
        before = [hashes(store) for store in stores]
        self.assertTrue(all(before), "a store with no files in it proves nothing")
        said = io.StringIO()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(said):
            build()
        self.assertEqual(stop.exception.code, 2)
        self.assertEqual(said.getvalue().count("\n"), 1, said.getvalue())
        self.assertTrue(said.getvalue().startswith("Refusing to build into "), said.getvalue())
        self.assertEqual([hashes(store) for store in stores], before)

    def test_the_output_is_the_store(self):
        self.refused(lambda: build_site(self.store, self.wasm, self.store), self.store)

    def test_the_output_is_the_store_spelled_another_way(self):
        self.refused(lambda: build_site(self.store, self.wasm, self.store / "preview" / ".."), self.store)

    def test_the_output_is_inside_the_store(self):
        self.refused(lambda: build_site(self.store, self.wasm, self.store / "preview"), self.store)
        self.assertFalse((self.store / "preview").exists())

    def test_the_store_is_inside_the_output(self):
        self.refused(lambda: build_site(self.store, self.wasm, self.scratch), self.store)

    def test_the_output_is_inside_the_committed_store(self):
        self.refused(lambda: build_site(self.store, self.wasm, EXAMPLE_STORE / "preview"), self.store, EXAMPLE_STORE)
        self.assertFalse((EXAMPLE_STORE / "preview").exists())

    def test_build_example_has_the_same_guard(self):
        for out in (EXAMPLE_STORE, EXAMPLE_STORE / "preview", EXAMPLE_STORE.parent):
            with self.subTest(out=out):
                self.refused(lambda: build_example(out), EXAMPLE_STORE)
        self.assertFalse((EXAMPLE_STORE / "preview").exists())

    def test_a_normal_build_still_works(self):
        before = hashes(self.store)
        out = build_site(self.store, self.wasm, self.scratch / "site")
        self.assertEqual(out, self.scratch / "site")
        self.assertTrue((out / "index.html").is_file())
        self.assertTrue(json.loads((out / "data" / "store.json").read_text(encoding="utf-8"))["steps"])
        self.assertEqual(json.loads((out / "config.json").read_text(encoding="utf-8"))["relate"], "1.5.0")
        self.assertEqual(hashes(self.store), before)


if __name__ == "__main__":
    unittest.main()

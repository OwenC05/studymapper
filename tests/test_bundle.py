"""Check the downloadable extension with a local Python runtime and real MCP pipes."""

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
import venv
from importlib.metadata import distribution
from pathlib import Path, PurePosixPath
from unittest.mock import patch
from zipfile import ZipFile

from studymapper import __version__
from studymapper.bundle import DEFAULT_BUNDLE, ROOT
from studymapper.mcp import TOOLS
from studymapper.rehearse import Client


def offline_uv_environment(scratch):
    """Give uv the suite's installed Relate package, so a pip checkout with an empty uv cache also works offline."""
    prefix = scratch / "host python"
    venv.EnvBuilder(with_pip=False).create(prefix)
    packages = Path(sysconfig.get_path("platlib", vars={"base": str(prefix), "platbase": str(prefix)}))
    relate = distribution("relate-db")
    for name in {file.parts[0] for file in relate.files if file.parts[0] != ".."}:
        source = Path(relate.locate_file(name))
        if source.is_dir():
            shutil.copytree(source, packages / name)
        else:
            shutil.copyfile(source, packages / name)
    return {"UV_OFFLINE": "1", "UV_CACHE_DIR": str(scratch / "uv cache"), "UV_PYTHON": sys.executable,
            "UV_PROJECT_ENVIRONMENT": str(prefix), "PYTHONPATH": ""}


class BundleTest(unittest.TestCase):
    def test_manifest_and_archive_contents(self):
        with ZipFile(DEFAULT_BUNDLE) as archive:
            names = archive.namelist()
            self.assertEqual(names, sorted(set(names)))
            self.assertEqual({info.date_time for info in archive.infolist()}, {(1980, 1, 1, 0, 0, 0)})
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual((manifest["manifest_version"], manifest["name"], manifest["display_name"],
                              manifest["version"]), ("0.4", "studymapper", "StudyMapper", __version__))
            self.assertEqual(manifest["author"], {"name": "OwenC05", "url": "https://github.com/OwenC05"})
            self.assertEqual(manifest["repository"], {"type": "git", "url": "https://github.com/OwenC05/studymapper"})
            self.assertEqual(manifest["homepage"], "https://owenc05.github.io/studymapper/")
            self.assertEqual(manifest["license"], "MIT")
            self.assertTrue(manifest["description"].strip())
            self.assertEqual(len(manifest["description"].splitlines()), 1)
            self.assertEqual(set(manifest["compatibility"]["platforms"]), {"darwin", "linux", "win32"})
            self.assertEqual(manifest["tools"], [{"name": t["name"], "description": t["description"]} for t in TOOLS])
            server = manifest["server"]
            self.assertEqual(server["type"], "uv")
            self.assertEqual(server["mcp_config"]["command"], "uv")
            self.assertIn(server["entry_point"], names)
            choice = manifest["user_config"]["answers_dir"]
            self.assertEqual((choice["type"], choice["title"], choice["default"]),
                             ("directory", "Where StudyMapper keeps your answers", "${HOME}/StudyMapper"))

            roots = {PurePosixPath(name).parts[0] for name in names}
            project_files = {"LICENSE", "ATTRIBUTION.md", "pyproject.toml", "uv.lock"}
            self.assertEqual(roots, project_files | {"manifest.json", server["entry_point"], "studymapper", "store"})
            banned = {"web", "__pycache__", "work", "notes", ".venv", "venv", "node_modules"}
            self.assertFalse([name for name in names if banned.intersection(PurePosixPath(name).parts)
                              or name.endswith((".pyc", ".pyo"))])
            example = {p.relative_to(ROOT).as_posix() for p in (ROOT / "store" / "example").rglob("*") if p.is_file()}
            self.assertEqual({name for name in names if name.startswith("store/")}, example)
            for name in sorted(example | project_files):
                self.assertEqual(archive.read(name), (ROOT / name).read_bytes(), name)

    def test_fresh_cli_build_matches_the_committed_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "new folder" / "StudyMapper.mcpb"
            result = subprocess.run([sys.executable, "-m", "studymapper", "bundle", "--out", str(out)],
                                    cwd=ROOT, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(out.read_bytes() == DEFAULT_BUNDLE.read_bytes(),
                            "Rebuild dist/StudyMapper.mcpb with python -m studymapper bundle.")

    def test_extracted_extension_answers_over_stdio_and_uses_the_chosen_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp).resolve()
            extension, chosen = scratch / "installed extension", scratch / "Student's study records"
            with ZipFile(DEFAULT_BUNDLE) as archive:
                archive.extractall(extension)
            manifest = json.loads((extension / "manifest.json").read_text(encoding="utf-8"))
            server = manifest["server"]
            config = server["mcp_config"]
            env = {k: v.replace("${user_config.answers_dir}", str(chosen)) for k, v in config["env"].items()}
            uv = shutil.which(config["command"])
            if uv:
                command = [uv] + [s.replace("${__dirname}", str(extension)) for s in config["args"]]
                env.update(offline_uv_environment(scratch))
            else:  # CI also tests a pip install without uv. Exercise the same entry point there.
                command = [sys.executable, str(extension / server["entry_point"])]
                env["PYTHONPATH"] = ""
            with patch.dict(os.environ, env):
                client = Client(command, cwd=scratch)
            try:
                hello = client.initialize()["result"]
                self.assertEqual(hello["serverInfo"]["name"], "studymapper")
                tools = client.request("tools/list")["result"]["tools"]
                self.assertEqual([{"name": t["name"], "description": t["description"]} for t in tools],
                                 manifest["tools"])
                failed, found = client.call("find_concept", {"words": "dijkstra running time"})
                self.assertFalse(failed, found)
                self.assertIn("Dijkstra running time with a binary heap (dijkstra-running-time)", found)
            finally:
                self.assertEqual(client.close(), 0, client.stderr)
            self.assertTrue((chosen / "my-store" / "manifest.json").is_file())
            self.assertFalse((extension / "work").exists())

    def test_default_folder_stays_under_home_if_the_host_passes_the_literal_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            extension = scratch / "extension"
            with ZipFile(DEFAULT_BUNDLE) as archive:
                archive.extractall(extension)
                manifest = json.loads(archive.read("manifest.json"))
            home = scratch / "home"
            env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), PYTHONPATH="",
                       STUDYMAPPER_ANSWERS_DIR=manifest["user_config"]["answers_dir"]["default"])
            result = subprocess.run([sys.executable, str(extension / manifest["server"]["entry_point"])],
                                    cwd=scratch, env=env, input=b"", capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((home / "StudyMapper" / "my-store" / "manifest.json").is_file())
            self.assertFalse((scratch / "${HOME}").exists())

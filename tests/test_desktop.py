"""Check the settings students see and the command Claude Desktop would launch."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studymapper import cli, desktop
from studymapper.rehearse import Client
from tests.test_bundle import offline_uv_environment


def printed_entry(output):
    return json.loads(output[output.index("\n{") + 1:])["studymapper"]


class DesktopTest(unittest.TestCase):
    def test_prints_a_valid_entry_for_this_clone_and_preserves_existing_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            settings = scratch / "Claude-Data" / "claude_pzs8sxrjxfjjc" / "claude_desktop_config.json"
            settings.parent.mkdir(parents=True)
            original = b'{"preferences": {"theme": "system"}, "mcpServers": {"other": {}}}\n'
            settings.write_bytes(original)
            before = sorted(scratch.rglob("*"))
            executable = scratch / "Program Files" / "uv.exe"
            output = io.StringIO()
            with patch.dict(os.environ, {"LOCALAPPDATA": str(scratch)}), patch.object(sys, "platform", "win32"), \
                    patch.object(shutil, "which", return_value=str(executable)), contextlib.redirect_stdout(output):
                self.assertEqual(cli.main(["desktop"]), 0)
            guide = output.getvalue()
            self.assertIn(str(settings), guide)
            self.assertIn("Settings > Desktop app > Extensions > Edit config", guide)
            self.assertIn("inside mcpServers", guide)
            self.assertIn("quit Claude Desktop fully", guide)
            self.assertIn("tray icon", guide)
            self.assertNotIn("StudyMapper.mcpb", guide)
            self.assertEqual(printed_entry(guide), {
                "command": str(executable),
                "args": ["run", "--locked", "--directory", str(desktop.ROOT), "python", "-m", "studymapper", "mcp"],
            })
            self.assertEqual(sorted(scratch.rglob("*")), before)
            self.assertEqual(settings.read_bytes(), original)

    def test_settings_path_on_other_windows_installations_and_macos(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            filename = "claude_desktop_config.json"
            with patch.dict(os.environ, {"LOCALAPPDATA": str(scratch), "APPDATA": str(scratch / "Roaming")}), \
                    patch.object(sys, "platform", "win32"):
                self.assertEqual(desktop.settings_path(), scratch / "Roaming" / "Claude" / filename)
                existing = scratch / "Claude-Data" / "another-package" / filename
                existing.parent.mkdir(parents=True)
                existing.touch()
                self.assertEqual(desktop.settings_path(), existing)
            with patch.object(sys, "platform", "darwin"), patch.object(Path, "home", return_value=scratch):
                self.assertEqual(desktop.settings_path(),
                                 scratch / "Library" / "Application Support" / "Claude" / filename)

    def test_a_clone_without_uv_points_to_the_bundle(self):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(shutil, "which", return_value=None), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["desktop"]), 1)
        self.assertIn("StudyMapper.mcpb", out.getvalue())
        self.assertIn("needs uv", err.getvalue())

    @unittest.skipUnless(shutil.which("uv") or shutil.which(os.environ.get("UV", "")), "the clone command needs uv")
    def test_exact_printed_command_starts_from_another_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            elsewhere = Path(tmp).resolve()
            clone = elsewhere / "clone with spaces"
            shutil.copytree(desktop.ROOT / "studymapper", clone / "studymapper",
                            ignore=shutil.ignore_patterns("__pycache__", "web"))
            shutil.copytree(desktop.ROOT / "store" / "example", clone / "store" / "example")
            for name in ("pyproject.toml", "uv.lock"):
                shutil.copyfile(desktop.ROOT / name, clone / name)
            env = offline_uv_environment(elsewhere)
            result = subprocess.run([sys.executable, "-B", "-m", "studymapper", "desktop"], cwd=clone,
                                    env=dict(os.environ, **env), capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            entry = printed_entry(result.stdout.decode("utf-8"))
            self.assertEqual(entry["args"], ["run", "--locked", "--directory", str(clone), "python", "-m",
                                             "studymapper", "mcp"])
            self.assertTrue(Path(entry["command"]).is_absolute())
            self.assertFalse((clone / "work").exists())
            with patch.dict(os.environ, env):
                client = Client([entry["command"], *entry["args"]], cwd=elsewhere)
            try:
                self.assertEqual(client.initialize()["result"]["serverInfo"]["name"], "studymapper")
            finally:
                self.assertEqual(client.close(), 0, client.stderr)
            self.assertTrue((clone / "work" / "my-store" / "manifest.json").is_file())
            self.assertFalse((elsewhere / "work").exists())

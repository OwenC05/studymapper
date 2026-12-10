"""Print the settings for using this checkout from Claude Desktop."""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from studymapper.bundle import DEFAULT_BUNDLE, ROOT


def settings_path() -> Path:
    filename = "claude_desktop_config.json"
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            data = Path(local) / "Claude-Data"
            store_file = data / "claude_pzs8sxrjxfjjc" / filename
            if store_file.is_file():
                return store_file
            for existing in sorted(data.glob("*/" + filename)):
                if existing.is_file():
                    return existing
        roaming = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
        return Path(roaming) / "Claude" / filename
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / filename
    config_home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config_home) / "Claude" / filename


def cmd_desktop(_args: argparse.Namespace) -> int:
    print("To use this clone, open Settings > Desktop app > Extensions > Edit config in Claude Desktop")
    print("(Settings > Developer > Edit Config in older versions).")
    print(f"Look for this settings file on your computer.\n  {settings_path()}")
    uv = shutil.which("uv") or shutil.which(os.environ.get("UV", ""))
    if not uv:
        print("The clone setup needs uv. Install uv and run this command again.", file=sys.stderr)
        print(f"\nOr try the one-file extension; on Windows its install never finished in our tests.\n  {DEFAULT_BUNDLE}")
        return 1

    print("Add the studymapper entry below inside mcpServers. Create the mcpServers")
    print("object if needed. Keep your other settings and servers.")
    print("Save the file, quit Claude Desktop fully, then open it again.")
    if sys.platform == "win32":
        print("On Windows, right-click the Claude tray icon and choose Quit.")
    entry = {"command": os.path.abspath(uv),
             "args": ["run", "--locked", "--directory", str(ROOT), "python", "-m", "studymapper", "mcp"]}
    print()
    print(json.dumps({"studymapper": entry}, indent=2))
    return 0


def register(commands: Any) -> None:
    from studymapper.cli import _examples, _python

    parser = commands.add_parser("desktop", help="show how to connect this clone to Claude Desktop",
                                 epilog=_examples(f"{_python()} -m studymapper desktop"))
    parser.set_defaults(func=cmd_desktop)

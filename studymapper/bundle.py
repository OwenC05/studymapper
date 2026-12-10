"""Build the Claude Desktop extension from this checkout."""

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any
from zipfile import ZipFile, ZipInfo

from studymapper import __version__
from studymapper.mcp import TOOLS
from studymapper.outputs import EXAMPLE_STORE, checked_output


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BUNDLE = ROOT / "dist" / "StudyMapper.mcpb"
EXCLUDED_DIRS = {"web", "__pycache__", ".venv", "work", "notes"}


def build_bundle(out: Path) -> Path:
    out = checked_output(out)
    template = ROOT / "bundle"
    manifest = json.loads((template / "manifest.json").read_text(encoding="utf-8"))
    manifest["version"] = __version__
    manifest["tools"] = [{"name": tool["name"], "description": tool["description"]} for tool in TOOLS]

    project_files = ("pyproject.toml", "uv.lock", "LICENSE", "ATTRIBUTION.md")
    contents = {name: (ROOT / name).read_bytes() for name in project_files}
    contents["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    contents["server.py"] = (template / "server.py").read_bytes()
    for source in (ROOT / "studymapper").rglob("*"):
        name = source.relative_to(ROOT)
        if (EXCLUDED_DIRS.isdisjoint(name.parts) and source.suffix in {".py", ".cypher", ".html"}
                and source.is_file()):
            contents[name.as_posix()] = source.read_bytes()
    for source in EXAMPLE_STORE.rglob("*"):
        if source.is_file():
            contents[source.relative_to(ROOT).as_posix()] = source.read_bytes()

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=out.parent, delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        with ZipFile(staged, "w") as archive:
            for name in sorted(contents):
                # Stored entries keep identical bytes across Python and zlib versions.
                entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, contents[name])
        staged.replace(out)
    finally:
        staged.unlink(missing_ok=True)
    return out


def cmd_bundle(args: argparse.Namespace) -> int:
    path = build_bundle(args.out)
    print(f"Open {path} in Claude Desktop to install StudyMapper.")
    return 0


def register(commands: Any) -> None:
    from studymapper.cli import _examples, _python

    parser = commands.add_parser("bundle", help="build the one-step installer for Claude Desktop",
                                 epilog=_examples(f"{_python()} -m studymapper bundle"))
    parser.add_argument("--out", type=Path, default=DEFAULT_BUNDLE, metavar="FILE",
                        help="where to write the bundle (default: dist/StudyMapper.mcpb)")
    parser.set_defaults(func=cmd_bundle)

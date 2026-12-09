"""The README's MCP section, CI and tools/check_mcp.py stay in step: CI runs the README's install steps
word for word, and both pin the release that uv.lock pins for relate-db."""

import re
import textwrap
import unittest

from studymapper.model import REPO_DIR

README = REPO_DIR / "README.md"
CI = REPO_DIR / ".github" / "workflows" / "ci.yml"
LOCK = REPO_DIR / "uv.lock"
SECTION = "## Ask it from a coding agent (MCP)"


def read(path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def section_text() -> str:
    return read(README).split(SECTION, 1)[1].split("\n## ", 1)[0]


def install_block() -> str:
    """The first sh block of the README's MCP section: the pinned install steps."""
    return re.search(r"```sh\n(.*?)\n```", section_text(), re.S).group(1)


class McpDocsTest(unittest.TestCase):
    def test_the_readme_has_the_section_after_setup_and_before_the_data(self):
        readme = read(README)
        self.assertLess(readme.index("## Setup and run"), readme.index(SECTION))
        self.assertLess(readme.index(SECTION), readme.index("## Where the data lives"))

    def test_ci_runs_the_readmes_install_steps_word_for_word(self):
        self.assertIn(textwrap.indent(install_block(), " " * 10), read(CI))

    def test_the_install_steps_pin_the_release_uv_lock_pins_for_relate_db(self):
        version = re.search(r'name = "relate-db"\s+version = "([^"]+)"', read(LOCK)).group(1)
        block = install_block()
        self.assertIn(f"/releases/download/v{version}", block)
        self.assertIn(f"# relate-release-version: v{version}", block)
        self.assertIn(f"Install `relate` {version}", section_text())

    def test_every_serve_command_in_the_section_is_read_only(self):
        section = section_text()
        self.assertIn("serve --mcp stdio --database store/example --read-only", section)
        for command in re.findall(r"^.*serve --mcp stdio.*$", section, re.M):
            self.assertIn("--read-only", command)
        for args in re.findall(r'"args": \[(.*?)\]', section):
            self.assertIn('"--read-only"', args)


if __name__ == "__main__":
    unittest.main()

"""The page's links into the README and the docs go to a file that is there and, where they name a section, to a
heading that is there. A browser says nothing when an anchor is wrong: it opens the top of the file."""

import re
import unittest
from pathlib import Path

from studymapper.web.server import STATIC_DIR

ROOT = Path(__file__).resolve().parents[1]
# The repository's address, then a Markdown file in it or nothing (the front page shows the README), then a section.
LINK = re.compile(r"https://github\.com/OwenC05/studymapper(?:/blob/main/(README\.md|docs/[\w./-]+\.md))?(?:#([\w-]+))?")


def anchors(markdown):
    """The anchors GitHub gives a file's headings: lower case, punctuation dropped, spaces to hyphens, and a
    number on a repeat."""
    seen, found, fenced = {}, set(), False
    for line in markdown.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"#{1,6}\s+(.*)", line)
        if heading:
            words = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading[1]).strip().lower()
            slug = re.sub(r"[^\w\- ]", "", words).replace(" ", "-")
            repeat = seen.get(slug, 0)
            seen[slug] = repeat + 1
            found.add(f"{slug}-{repeat}" if repeat else slug)
    return found


class PageLinks(unittest.TestCase):
    def test_anchors_are_made_as_github_makes_them(self):
        text = "# Ask it (MCP)\n```sh\n# not a heading\n```\n## Sam's [record](x.md): 9, 1\n## Ask it (MCP)\n"
        self.assertEqual(anchors(text), {"ask-it-mcp", "sams-record-9-1", "ask-it-mcp-1"})

    def test_links_into_the_readme_and_docs_land(self):
        sections = 0
        for page in sorted([*STATIC_DIR.glob("*.html"), *STATIC_DIR.glob("*.js")]):
            for link in LINK.finditer(page.read_text(encoding="utf-8")):
                path, anchor = link[1] or ("README.md" if link[2] else None), link[2]
                if path is None:
                    continue  # the repository itself
                with self.subTest(page=page.name, link=link[0]):
                    self.assertTrue((ROOT / path).is_file(), f"{path} is not there")
                    if anchor:
                        sections += 1
                        self.assertIn(anchor, anchors((ROOT / path).read_text(encoding="utf-8")))
        self.assertGreater(sections, 0, "no link to a section was found, so nothing was checked")


if __name__ == "__main__":
    unittest.main()

"""The page's links into the repository go to the main branch, to a file that is there and, where they name a
section, to a heading that is there. A browser says nothing when an anchor is wrong: it opens the top of the file."""

import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from studymapper.web.server import STATIC_DIR

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/OwenC05/studymapper"
# Every address that starts with the repository's, whole: up to the quote, bracket or space that ends it.
LINK = re.compile(re.escape(REPOSITORY) + r"""[^\s"'`<>()\[\]{}\\]*""")
# What may follow the repository's address without naming a file: nothing (the front page shows the README),
# the clone address, and the issues page.
OTHER_PAGES = {"": "README.md", "/": "README.md", ".git": None, "/issues": None}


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


def in_repository(root, path):
    """True when ``path`` names a file under ``root``, spelled as it is on disk: GitHub's paths are case
    sensitive even where the disk the test runs on is not."""
    here = root
    for part in path.split("/"):
        if part in ("", ".", "..") or not here.is_dir() or part not in {p.name for p in here.iterdir()}:
            return False
        here = here / part
    return here.is_file()


def problem(url, root=ROOT):
    """Why a link that starts with the repository's address does not land, or None when it does."""
    parts = urlsplit(url)
    rest = parts.path[len(urlsplit(REPOSITORY).path):]
    if rest in OTHER_PAGES:
        path = OTHER_PAGES[rest]
    else:
        file_link = re.fullmatch(r"/blob/([^/]+)/(.+)", rest)
        if not file_link:
            return f"{rest} is not /blob/main/ and a file, nor a page this check knows"
        if file_link[1] != "main":
            return f"the branch is {file_link[1]}, not main"
        path = unquote(file_link[2])
        if not in_repository(root, path):
            return f"{path} is not a file in the repository"
    if parts.query:
        return f"?{parts.query} is not checked, so it is not allowed"
    if parts.fragment:
        if path is None or not path.endswith(".md"):
            return f"#{parts.fragment} is on a page that has no headings to check"
        if parts.fragment not in anchors((root / path).read_text(encoding="utf-8")):
            return f"#{parts.fragment} is not a heading of {path}"
    return None


class PageLinks(unittest.TestCase):
    def test_anchors_are_made_as_github_makes_them(self):
        text = "# Ask it (MCP)\n```sh\n# not a heading\n```\n## Sam's [record](x.md): 9, 1\n## Ask it (MCP)\n"
        self.assertEqual(anchors(text), {"ask-it-mcp", "sams-record-9-1", "ask-it-mcp-1"})

    def test_a_link_that_lands_is_passed(self):
        for rest in ("", ".git", "/issues", "/blob/main/README.md", "/blob/main/LICENSE",
                     "/blob/main/docs/benchmark.md#how-the-rule-was-chosen"):
            with self.subTest(link=rest):
                self.assertIsNone(problem(REPOSITORY + rest))

    def test_a_broken_link_is_caught(self):
        broken = {
            "/blob/missing-branch/docs/no-such-file.md#no-heading": "the branch is missing-branch",
            "/blob/missing-branch/docs/benchmark.md#how-the-rule-was-chosen": "the branch is missing-branch",
            "/blob/main/docs/no-such-file.md": "not a file in the repository",
            "/blob/main/docs/Benchmark.md": "not a file in the repository",
            "/blob/main/docs/../README.md": "not a file in the repository",
            "/blob/main/docs": "not a file in the repository",
            "/blob/main/docs/benchmark.md#no-heading": "not a heading of docs/benchmark.md",
            "#no-heading": "not a heading of README.md",
            "/blob/main/LICENSE#no-heading": "no headings to check",
            "/tree/main/docs": "nor a page this check knows",
            "-elsewhere": "nor a page this check knows",
        }
        for rest, why in broken.items():
            with self.subTest(link=rest):
                self.assertIn(why, problem(REPOSITORY + rest) or "passed")

    def test_links_into_the_readme_and_docs_land(self):
        files = sections = 0
        for page in sorted([*STATIC_DIR.glob("*.html"), *STATIC_DIR.glob("*.js")]):
            for found in LINK.finditer(page.read_text(encoding="utf-8")):
                link = found[0].rstrip(".,;:!?")  # a full stop after an address in a sentence is not part of it
                files += "/blob/" in link
                sections += "#" in link
                with self.subTest(page=page.name, link=link):
                    self.assertIsNone(problem(link))
        self.assertGreater(files, 0, "no link to a file was found, so nothing was checked")
        self.assertGreater(sections, 0, "no link to a section was found, so nothing was checked")


if __name__ == "__main__":
    unittest.main()

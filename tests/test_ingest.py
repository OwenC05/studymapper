"""Cutting material into passages, and finding a quote in a passage."""

import unittest

from studymapper.build import SOURCES_DIR
from studymapper.ingest import cut_module, find_quote, read_course

SAMPLE = """# 9. Sample Chapter

Text before the first heading is not a passage.

## 9.1 First Section
<!-- passage sample-9.1 https://example.org/9_1.html -->

A “heap” is a tree.

```
# a comment inside code, not a heading
```

## 9.2 Second Section

The second   passage
spans two lines.
"""


class CutModuleTest(unittest.TestCase):
    def test_title_and_passages(self):
        title, passages = cut_module(SAMPLE, "sample", "https://example.org/9.html")
        self.assertEqual(title, "9. Sample Chapter")
        self.assertEqual([p.id for p in passages], ["sample-9.1", "sample-02"])
        self.assertEqual([p.position for p in passages], [1, 2])
        self.assertEqual(passages[0].locator, "https://example.org/9_1.html")
        self.assertEqual(passages[1].locator, "https://example.org/9.html#2")
        self.assertIn("# a comment inside code", passages[0].text)
        self.assertNotIn("<!--", passages[0].text)

    def test_empty_passage_is_refused(self):
        with self.assertRaises(ValueError):
            cut_module("# T\n\n## Empty\n\n## Next\n\ntext", "m")


class FindQuoteTest(unittest.TestCase):
    def test_whitespace_and_quote_marks_may_differ(self):
        text = "A “heap” is a\n tree — complete."
        self.assertEqual(find_quote(text, 'A "heap" is a tree - complete.'), text)

    def test_words_may_not(self):
        self.assertIsNone(find_quote("A heap is a tree.", "A heap is a list."))
        self.assertIsNone(find_quote("A heap is a tree.", ""))


class ExampleSourcesTest(unittest.TestCase):
    def test_the_example_course_reads(self):
        course = read_course(SOURCES_DIR)
        self.assertGreaterEqual(len(course.modules), 1)
        for module in course.modules:
            self.assertTrue(module.passages, module.id)
            self.assertTrue(module.licence, module.id)
            for passage in module.passages:
                self.assertTrue(passage.locator.startswith("https://"), passage.id)


if __name__ == "__main__":
    unittest.main()

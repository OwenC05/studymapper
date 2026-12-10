"""The study view an MCP Apps host shows in the chat (studymapper/assistant_ui/study.html), checked offline.

The file parses as HTML, holds its one script and its style inline, and loads nothing from anywhere: no src or
href, no @import or url(), no fetch, XMLHttpRequest, WebSocket or other way out. It speaks only the methods of
the MCP Apps specification (2026-01-26) that its task lists, and each of them. The labelled lines it reads are
still what the server writes. tools/check_mcp_app.cjs runs it in a real browser.
"""

import re
import unittest
from html.parser import HTMLParser

from studymapper.model import REPO_DIR

VIEW = REPO_DIR / "studymapper" / "assistant_ui" / "study.html"
SERVER = REPO_DIR / "studymapper" / "mcp.py"

# The methods the view may name: what it sends, and what it handles from the host.
SENDS = {"ui/initialize", "ui/notifications/initialized", "ui/notifications/size-changed", "ui/message"}
HANDLES = {"ui/notifications/tool-input", "ui/notifications/tool-result", "ui/notifications/tool-cancelled",
           "ui/notifications/host-context-changed", "ui/resource-teardown", "ping"}
# Ways a page can reach the network or load something; none may appear in the view.
WAYS_OUT = ["fetch", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "importScripts", "Worker",
            "@import", "url(", "window.open", "location.href", "<link", "<img", "<iframe", "<object", "<embed",
            "<form", "<base", "<audio", "<video", "<source", "srcdoc", "srcset"]
# The labelled lines the view reads as they are, each in the view and still written by the server.
LABELS = ["Question id: ", "On: ", "Recorded: ", "Right answer: ", "Why: ", "The book: ", "Misunderstanding: ",
          "Search over.", "Likely gap: ", "none yet", "none left", "Questions asked: ", "Concepts in reach: ",
          "Read next: ", " needs ", "Search: ", "Answers: ", "Shown: ", "Ready next: ", "Last answers:",
          "No answers from ", "Judged right", "likely gap: "]
# Words the view's patterns match without naming them one by one, still written by the server.
PHRASES = ["uses it", "assumes it is known", "A model drew this link from the book; the link check's sample did not include it",
           "Judged right in a check by Claude models, not by a person", "Latest answer wrong: ",
           "Wrong before, right since: ", "Relate ran"]


VOID = {"meta", "br", "hr", "input", "img", "link", "source", "wbr"}  # elements with no end tag


def read(path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


class Parts(HTMLParser):
    """Every start tag with its attributes, and the text inside each script and style."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.open = []
        self.inside = {"script": [], "style": []}
        self.doctype = None

    def handle_decl(self, decl):
        self.doctype = decl

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if self.open and self.open[-1] == tag:
            self.open.pop()
        elif tag in self.open:
            raise AssertionError(f"</{tag}> closes over {self.open[self.open.index(tag) + 1:]}")

    def handle_data(self, data):
        if self.open and self.open[-1] in self.inside:
            self.inside[self.open[-1]].append(data)


class TestStudyView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read(VIEW)
        cls.parts = Parts()
        cls.parts.feed(cls.html)
        cls.parts.close()
        cls.script = "".join(cls.parts.inside["script"])
        cls.style = "".join(cls.parts.inside["style"])

    def test_parses_as_one_html_document(self):
        self.assertTrue(self.html.startswith("<!DOCTYPE html>"))
        self.assertEqual(self.parts.doctype, "DOCTYPE html")
        self.assertEqual(self.parts.open, [], "every element is closed")
        names = [tag for tag, _ in self.parts.tags]
        for tag in ("html", "head", "body", "main"):
            self.assertEqual(names.count(tag), 1, tag)
        self.assertIn(("meta", {"charset": "utf-8"}), self.parts.tags)

    def test_script_and_style_are_inline(self):
        scripts = [attrs for tag, attrs in self.parts.tags if tag == "script"]
        styles = [attrs for tag, attrs in self.parts.tags if tag == "style"]
        self.assertEqual(scripts, [{}], "one script, with no src or type")
        self.assertEqual(styles, [{}], "one style element")
        self.assertGreater(len(self.script), 2000)
        self.assertGreater(len(self.style), 2000)
        self.assertIn('"use strict";', self.script)

    def test_loads_nothing_from_anywhere(self):
        for tag, attrs in self.parts.tags:
            for name in ("src", "href", "action", "formaction", "poster", "data", "background"):
                self.assertNotIn(name, attrs, f"<{tag} {name}=...>")
        self.assertIsNone(re.search(r"\b(?:https?|wss?|ftp):|//[a-z0-9.-]+\.[a-z]{2,}/", self.html, re.I),
                          "no address of another origin")
        for way in WAYS_OUT:
            self.assertNotIn(way, self.html, way)
        self.assertNotIn("innerHTML", self.script, "the card is built from text nodes, never parsed HTML")
        self.assertNotIn("eval(", self.script)
        self.assertNotIn("new Function", self.script)
        self.assertNotIn("setAttribute(\"style\"", self.script, "no inline style a strict policy would block")

    def test_speaks_only_the_methods_of_its_task(self):
        named = set(re.findall(r'"((?:ui/[a-z/-]+)|ping)"', self.script))
        self.assertEqual(named, SENDS | HANDLES)
        self.assertNotIn("tools/call", self.script, "the view never calls a tool: the student's assistant does")
        self.assertIn('protocolVersion: PROTOCOL', self.script)
        self.assertIn('var PROTOCOL = "2026-01-26";', self.script)
        self.assertIn("appCapabilities:", self.script)
        self.assertIn('role: "user", content: [{ type: "text", text: text }]', self.script)
        self.assertIn('if (m.method === "ui/resource-teardown" || m.method === "ping") reply(m.id, {});', self.script)

    def test_takes_the_host_look_with_fallbacks(self):
        for name in ("--color-background-primary", "--color-text-primary", "--color-text-secondary",
                     "--color-border-primary", "--font-sans", "--border-radius-md"):
            self.assertRegex(self.style, re.escape(f"var({name}, ") + r"\S", name)
        self.assertIn(':root[data-theme="dark"]', self.style)
        self.assertIn("prefers-color-scheme: dark", self.style)
        self.assertIn("prefers-reduced-motion: reduce", self.style)
        self.assertIn(":focus-visible", self.style)
        self.assertIn('aria-live="polite"', self.html)

    def test_reads_lines_the_server_still_writes(self):
        server = read(SERVER)
        for label in LABELS:
            self.assertIn(label, self.script, f"the view reads {label!r}")
            self.assertIn(label, server, f"the server no longer writes {label!r}")
        for phrase in PHRASES:
            self.assertIn(phrase, server, f"the server no longer writes {phrase!r}")
        self.assertIn('/^Relate /.test(line)', self.script, "each part of a result starts with a line \"Relate ...\"")

    def test_the_two_sentences_it_sends(self):
        self.assertIn('"Teach me " + name + " from the book, then let me explain it back."', self.script)
        self.assertIn('"Type " + letter + " in the chat."', self.script)

    def test_never_says_a_message_was_sent(self):
        """A host answers ui/message with {} whether it sent the message, put it in the student's message box
        (Claude Desktop does, under a warning: seen 10 December 2026, when the card said "Sent A to the chat."),
        or dropped it. So no status claims the chat got it, and the one after {} holds in all three cases."""
        self.assertIsNone(re.search(r'"(?:Sent|Sending|Asked) ', self.script), "no status says it was sent or asked")
        self.assertNotIn("to teach", self.script)
        then = re.search(r'request\("ui/message", .*?\.then\(function \(result\) \{(.*?)\}\)\.catch', self.script, re.S)
        if then is None:
            self.fail("the view reads the host's answer to ui/message")
        self.assertIn('say("sent ask", given);', then.group(1), "after {} it says what to do, not what happened")
        letter = ('"If " + letter + " is in your message box, send it to answer. '
                  'If it is not there or in the chat, type " + letter + "."')
        teach = '"If your request is in your message box, send it. If it is not there or in the chat, type: " + ask'
        for given in (letter, teach):
            self.assertIn(given, self.script)
        self.assertIn('"No word from the chat yet. " + given', self.script)

    def test_a_press_counts_only_when_the_student_meant_it(self):
        """"Asked the chat to teach Heap property." showed in a real chat with no message anywhere (10 December
        2026). The view's part of every way a button is pressed without the student meaning it: a mouse press on a
        button that came under a still pointer (the card drawn, the chat scrolling on while Claude replies) sends
        nothing and takes no focus, so a later Enter cannot press it; a letter key chooses only while one of the
        question's buttons has the focus; the view never moves the focus itself."""
        self.assertIn("if (aimed(b, event)) choose(o.letter, b, buttons, status);", self.script)
        self.assertIn("if (!aimed(teach, event)) return;", self.script)
        self.assertEqual(self.script.count("sendToChat("), 3, "defined once, called only from the two buttons")
        self.assertIn('if (event.pointerType === "mouse") movedOver = buttonAt(event.target);', self.script)
        self.assertIn("aimed: b === movedOver", self.script)
        self.assertIn("if (press && !press.aimed) event.preventDefault();", self.script)
        self.assertIn("if (!event || event.detail === 0 || !p) return true;", self.script)
        self.assertIn('if (!focused || !focused.classList || !focused.classList.contains("option")) return;',
                      self.script)
        self.assertNotIn("activeQuestion", self.script, "no question kept after its card is gone")
        self.assertEqual(self.script.count(".click()"), 1, "only a letter key presses a button for the student")
        self.assertNotIn(".focus(", self.script)
        self.assertNotIn("autofocus", self.html)


if __name__ == "__main__":
    unittest.main()

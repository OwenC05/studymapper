"""Rebuild data/sources/ from the two textbooks' published files.

Run from the root of the clone:

    UV_PROJECT_ENVIRONMENT=work/.venv-sources uv run --locked --group sources python -I tools/fetch_sources.py

Downloads are kept in work/sources-cache/ (git-ignored) and reused, so a second run
makes no network request and writes byte-identical files.

* Open Data Structures (in pseudocode), by Pat Morin: the LaTeX2HTML pages under
  https://opendatastructures.org/ods-python/. Each formula is taken from the LaTeX the
  converter left in the page (the full source in a comment, else the image's alt text)
  and written as plain text. The pseudocode listings are images whose alt text is cut
  short, so they are left out.
* Algorithms, by Jeff Erickson: the chapter PDFs under
  https://jeffe.cs.illinois.edu/teaching/algorithms/book/. The PDFs' ToUnicode maps send
  old-style digits, ligatures and some symbols to U+FFFF or U+0000, so those characters
  are decoded from their glyph names (or, for the TeX math fonts, from TeX's encoding
  tables), and lines are rebuilt from glyph baselines so that symbols stay in place.

The output format is read by studymapper's ingest: data/sources/course.json lists the
modules in order; each module file has one "# " title, and every "## " heading is a
passage, followed on the next line by "<!-- passage <id> <locator> -->".
"""

from __future__ import annotations

import html
import json
import math
import re
import sys
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "work" / "sources-cache"
OUT = ROOT / "data" / "sources"
USER_AGENT = "textbook-fetcher/1.0 (Python urllib)"

ODS_BASE = "https://opendatastructures.org/ods-python/"
ERICKSON_BASE = "https://jeffe.cs.illinois.edu/teaching/algorithms/book/"

BOOKS = {
    "ods": {
        "title": "Open Data Structures (in pseudocode)",
        "author": "Pat Morin",
        "edition": "Edition 0.1Gβ",
        "url": ODS_BASE,
        "licence": "CC BY 2.5 CA",
        "licenceUrl": "https://creativecommons.org/licenses/by/2.5/ca/",
    },
    "erickson": {
        "title": "Algorithms",
        "author": "Jeff Erickson",
        "edition": "1st edition, June 2019",
        "url": "https://jeffe.cs.illinois.edu/teaching/algorithms/",
        "licence": "CC BY 4.0",
        "licenceUrl": "https://creativecommons.org/licenses/by/4.0/",
    },
}

# Morin asks that a derived work say it contains text from opendatastructures.org, and
# Erickson asks for a link back to his page; each module file's first lines do both.
ATTRIBUTION_LINE = {
    "ods": "From *Open Data Structures (in pseudocode)* by Pat Morin (https://opendatastructures.org/ods-python/), "
    "CC BY 2.5 CA. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.",
    "erickson": "From *Algorithms* by Jeff Erickson (https://jeffe.cs.illinois.edu/teaching/algorithms/), "
    "CC BY 4.0. Converted to plain text for StudyMapper; ATTRIBUTION.md lists the changes.",
}

# Which parts of each chapter make up a module. For ODS, "sections" maps a section
# number to "all" (its own text and every subsection) or to the list of subsections
# wanted (the section's own text is then left out).
MODULES = [
    {"id": "ods-01", "book": "ods", "chapter": 1, "file": "ods/01-introduction.md",
     "title": "1. Introduction (selected sections)", "intro": False,
     "sections": {"1.2": "all", "1.3": ["1.3.1", "1.3.3"], "1.5": "all"}},
    {"id": "ods-02", "book": "ods", "chapter": 2, "file": "ods/02-array-based-lists.md",
     "intro": True, "sections": {"2.1": "all", "2.2": "all", "2.3": "all", "2.4": "all"}},
    {"id": "ods-03", "book": "ods", "chapter": 3, "file": "ods/03-linked-lists.md",
     "intro": True, "sections": {"3.1": "all", "3.2": "all"}},
    {"id": "ods-06", "book": "ods", "chapter": 6, "file": "ods/06-binary-trees.md",
     "intro": True, "sections": {"6.1": "all", "6.2": "all"}},
    {"id": "ods-10", "book": "ods", "chapter": 10, "file": "ods/10-heaps.md",
     "intro": True, "sections": {"10.1": "all", "10.2": "all"}},
    {"id": "ods-12", "book": "ods", "chapter": 12, "file": "ods/12-graphs.md",
     "intro": True, "sections": {"12.1": "all", "12.2": "all", "12.3": "all"}},
    {"id": "erickson-05", "book": "erickson", "chapter": 5, "file": "erickson/05-basic-graph-algorithms.md",
     "title": "5. Basic Graph Algorithms", "pdf": "05-graphs.pdf", "skip": []},
    {"id": "erickson-06", "book": "erickson", "chapter": 6, "file": "erickson/06-depth-first-search.md",
     "title": "6. Depth-First Search", "pdf": "06-dfs.pdf", "skip": ["6.4"]},
    {"id": "erickson-08", "book": "erickson", "chapter": 8, "file": "erickson/08-shortest-paths.md",
     "title": "8. Shortest Paths", "pdf": "08-sssp.pdf", "skip": []},
]

MAX_ERICKSON_WORDS = 1200

# Formulas the converters cannot lay out, written out by hand from the published page:
# (module, text as converted, text as written). Paragraphs are joined by a blank line.
MANUAL_FIXES = [
    ("ods-10",  # the alt text of this cell is cut short, and the page keeps no other copy
     "E[W] =1 + 1/2 log(mathi......_1+1) + 1/2 log(n_2+1)",
     "E[W]=1 + 1/2 log(n_1+1) + 1/2 log(n_2+1)"),
    ("erickson-05",  # a case analysis with a nested minimum, set as a two-level brace
     "i if j = 0\n\nEdit(i, j) = j if i = 0 Edit(i − 1, j) + 1 min Edit(i, j − 1) + 1 otherwise"
     "\n\nEdit(i − 1, j − 1) + [A[i] ≠ B[j]]",
     "Edit(i, j) = i if j = 0; j if i = 0; "
     "min{Edit(i − 1, j) + 1, Edit(i, j − 1) + 1, Edit(i − 1, j − 1) + [A[i] ≠ B[j]]} otherwise"),
    ("erickson-08",  # Bellman's equation: a case analysis with a two-row minimum
     "0 if i = 0 and v = s ∞ if i = 0 and v ≠ s\n\ndist_{≤i}(v) =\n\n"
     "min{ dist_{≤i−1}(v) } otherwise m_{u→}in_v (dist_{≤i−1}(u) + w(u→v))",
     "dist_{≤i}(v) = 0 if i = 0 and v = s; ∞ if i = 0 and v ≠ s; "
     "min{dist_{≤i−1}(v), min_{u→v} (dist_{≤i−1}(u) + w(u→v))} otherwise"),
    ("erickson-05",  # the set-builder bar is drawn twice
     "{A→B || u→v ∈ E for some u ∈ A and v ∈ B}",
     "{A→B | u→v ∈ E for some u ∈ A and v ∈ B}"),
]
LIGATURES = {0xFB00: "ff", 0xFB01: "fi", 0xFB02: "fl", 0xFB03: "ffi", 0xFB04: "ffl", 0xFB05: "st", 0xFB06: "st"}

WARNINGS: Counter = Counter()


# --------------------------------------------------------------------------- shared

@dataclass
class Passage:
    pid: str
    heading: str
    locator: str
    paragraphs: List[str] = field(default_factory=list)

    def words(self) -> int:
        return sum(len(p.split()) for p in self.paragraphs)


@dataclass
class Module:
    mid: str
    position: int
    title: str
    book: str
    file: str
    url: str
    passages: List[Passage]


def fetch(url: str, dest: Path) -> bytes:
    """The bytes at url, downloaded once into the cache."""
    if dest.exists():
        return dest.read_bytes()
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=180) as response:
        data = response.read()
    part = dest.with_name(dest.name + ".part")
    part.write_bytes(data)
    part.replace(dest)
    return data


def tidy_spaces(text: str) -> str:
    text = text.replace("\u00a0", " ").translate(LIGATURES)
    text = re.sub(r"[ \t\r\n]+", " ", text)
    return text.strip()


def heading_number(text: str) -> Tuple[str, str]:
    """('12.1', 'AdjacencyMatrix: ...') from '12.1 AdjacencyMatrix: ...' or '12. Graphs'."""
    m = re.match(r"^\W*?(\d+(?:\.\d+)*)\.?\s+(.*)$", text)
    if not m:
        return "", text
    return m.group(1), m.group(2).strip()


# --------------------------------------------------------------------------- LaTeX

TEX_SYMBOLS = {
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "in": "∈", "notin": "∉",
    "ni": "∋", "gets": "←", "leftarrow": "←", "rightarrow": "→", "to": "→", "Leftarrow": "⇐",
    "Rightarrow": "⇒", "Leftrightarrow": "⇔", "iff": "⇔", "implies": "⇒", "leftrightarrow": "↔",
    "mapsto": "↦", "uparrow": "↑", "downarrow": "↓", "infty": "∞", "lceil": "⌈", "rceil": "⌉",
    "lfloor": "⌊", "rfloor": "⌋", "langle": "⟨", "rangle": "⟩", "times": "×", "cdot": "·",
    "cdots": "...", "ldots": "...", "dots": "...", "vdots": "⋮", "ddots": "⋱", "pm": "±",
    "mp": "∓", "approx": "≈", "sim": "~", "simeq": "≃", "equiv": "≡", "cong": "≅",
    "subseteq": "⊆", "subset": "⊂", "supseteq": "⊇", "supset": "⊃", "cup": "∪", "cap": "∩",
    "bigcup": "∪", "bigcap": "∩", "setminus": "∖", "emptyset": "∅", "varnothing": "∅",
    "forall": "∀", "exists": "∃", "neg": "¬", "lnot": "¬", "wedge": "∧", "land": "∧", "vee": "∨",
    "lor": "∨", "oplus": "⊕", "otimes": "⊗", "circ": "∘", "bullet": "•", "star": "⋆",
    "ast": "*", "dagger": "†", "ddagger": "‡", "sum": "Σ", "prod": "Π", "int": "∫",
    "partial": "∂", "nabla": "∇", "ll": "≪", "gg": "≫", "prec": "≺", "succ": "≻", "mid": "|",
    "vert": "|", "lvert": "|", "rvert": "|", "Vert": "‖", "lVert": "‖", "rVert": "‖",
    "prime": "′", "propto": "∝", "perp": "⊥", "top": "⊤", "bot": "⊥", "aleph": "ℵ", "ell": "ℓ",
    "imath": "ı", "jmath": "ȷ", "Re": "ℜ", "Im": "ℑ", "wp": "℘", "hbar": "ħ", "triangle": "△",
    "angle": "∠", "S": "§", "P": "¶", "colon": ":", "div": "÷", "backslash": "\\", "surd": "√",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "varpi": "ϖ", "rho": "ρ",
    "varrho": "ϱ", "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "φ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ",
    "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ",
    "Psi": "Ψ", "Omega": "Ω",
}
TEX_WORD_OPERATORS = {
    "log", "lg", "ln", "exp", "max", "min", "sup", "inf", "lim", "limsup", "liminf", "sin", "cos",
    "tan", "deg", "det", "gcd", "Pr", "arg", "dim", "ker", "argmax", "argmin", "mod", "bmod",
}
TEX_WRAPPERS = {
    "ensuremath", "mathit", "mathrm", "mathtt", "mathbf", "mathsf", "mathcal", "mathbb",
    "mathnormal", "mathfrak", "mathscr", "textit", "textrm", "texttt", "textbf", "textsf", "textsl",
    "textsc", "textup", "textnormal", "text", "mbox", "hbox", "emph", "operatorname",
    "boldsymbol", "mathop", "underline", "overline", "widehat", "widetilde", "hat", "tilde",
    "bar", "vec", "dot", "ddot", "check", "acute", "grave", "breve", "mathring", "pmb", "bm",
    "mathbin", "mathrel", "mathord", "textmd", "mathclap", "llap", "rlap", "smash",
}
TEX_IGNORED = {
    "left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "biggl",
    "biggr", "Biggl", "Biggr", "bigm", "Bigm", "displaystyle", "textstyle", "scriptstyle",
    "scriptscriptstyle", "limits", "nolimits", "nonumber", "notag", "noindent", "relax",
    "protect", "mathstrut", "strut", "allowbreak", "nobreak", "hfill", "hfil", "centering",
    "ignorespaces", "par", "sffamily", "rmfamily", "ttfamily", "itshape", "bfseries", "normalsize",
    "small", "footnotesize", "scriptsize", "tiny", "large", "Large", "displaybreak", "linebreak",
    "newline", "vfill", "medskip", "smallskip", "bigskip",
}
TEX_SPACES = {"quad": " ", "qquad": " ", "enspace": " ", "thinspace": " ", "medspace": " ",
              "thickspace": " ", "negthinspace": "", ",": " ", ";": " ", ":": " ", "!": "", " ": " "}
TEX_ONE_ARG_DROPPED = {"label", "hspace", "vspace", "phantom", "hphantom", "vphantom",
                       "includegraphics", "index", "ref", "eqref", "cite", "pageref", "footnote", "color"}
TEX_IGNORED_EXTRA = {"qedhere", "qed"}
TEX_ESCAPES = {"{": "{", "}": "}", "_": "_", "%": "%", "#": "#", "&": "&", "$": "$",
               "|": "‖", "-": "", "/": "", "'": "'", "`": "`"}

UNKNOWN_TEX: Counter = Counter()


class TexReader:
    """A small reader for the LaTeX that LaTeX2HTML keeps in its pages."""

    def __init__(self, source: str, envs: Optional[List[str]] = None) -> None:
        self.s = source
        self.i = 0
        self.envs = envs if envs is not None else []

    def peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ""

    def skip_spaces(self) -> None:
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n":
            self.i += 1

    def read_group_raw(self) -> str:
        """The raw text of a {...} group at the cursor (cursor on '{')."""
        depth, start = 0, self.i
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == "\\":
                self.i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    self.i += 1
                    return self.s[start + 1:self.i - 1]
            self.i += 1
        return self.s[start + 1:]

    def read_argument(self) -> str:
        """Render the next argument: a {group}, a command, or one character."""
        self.skip_spaces()
        c = self.peek()
        if c == "{":
            return render_tex(self.read_group_raw(), self.envs)
        if c == "\\":
            return self.read_command()
        self.i += 1
        return c

    def read_command(self) -> str:
        m = re.compile(r"\\([A-Za-z]+\*?|.)").match(self.s, self.i)
        if not m:
            self.i += 1
            return ""
        self.i = m.end()
        name = m.group(1).rstrip("*") if m.group(1)[0].isalpha() else m.group(1)
        if name in TEX_ESCAPES:
            return TEX_ESCAPES[name]
        if name in TEX_SPACES:
            return TEX_SPACES[name]
        if name == "\\":
            return " " if self.envs and self.envs[-1].startswith(("array", "tabular")) else "\n"
        if name in TEX_SYMBOLS:
            return TEX_SYMBOLS[name]
        if name in TEX_WORD_OPERATORS:
            return " " + ("mod" if name == "bmod" else name) + " "
        if name == "pmod":
            return " (mod " + self.read_argument() + ")"
        if name in TEX_WRAPPERS:
            return self.read_argument()
        if name in TEX_IGNORED_EXTRA:
            return ""
        if name in ("underbrace", "overbrace"):
            body = self.read_argument()
            self.skip_spaces()
            if self.peek() in "_^":
                self.i += 1
                self.read_argument()
            return body
        if name in TEX_IGNORED:
            if name in ("left", "right", "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr") and self.peek() == ".":
                self.i += 1
            return ""
        if name in TEX_ONE_ARG_DROPPED:
            self.skip_spaces()
            if self.peek() == "{":
                self.read_group_raw()
            return ""
        if name in ("begin", "end"):
            self.skip_spaces()
            env = self.read_group_raw() if self.peek() == "{" else ""
            if name == "begin":
                self.envs.append(env)
            elif self.envs:
                self.envs.pop()
            if name == "begin" and env.startswith(("array", "tabular")):
                self.skip_spaces()
                if self.peek() == "{":
                    self.read_group_raw()
            return "\n" if env.startswith(("eqnarray", "align", "gather", "split", "cases")) and name == "end" else ""
        if name in ("frac", "dfrac", "tfrac"):
            top, bottom = self.read_argument().strip(), self.read_argument().strip()
            wrap = lambda x: x if re.fullmatch(r"[\w.′]+", x) else "(" + x + ")"
            return wrap(top) + "/" + wrap(bottom)
        if name == "binom":
            return "(" + self.read_argument().strip() + " choose " + self.read_argument().strip() + ")"
        if name == "sqrt":
            self.skip_spaces()
            if self.peek() == "[":
                end = self.s.find("]", self.i)
                self.i = end + 1 if end > 0 else self.i
            arg = self.read_argument().strip()
            return "√" + (arg if re.fullmatch(r"\w+", arg) else "(" + arg + ")")
        if name == "not":
            nxt = self.read_argument()
            return {"=": "≠", "∈": "∉", "<": "≮", ">": "≯", "≤": "≰", "≥": "≱"}.get(nxt.strip(), "¬" + nxt)
        if name in ("stackrel", "overset", "underset"):
            self.read_argument()
            return self.read_argument()
        UNKNOWN_TEX[name] += 1
        return name


def render_tex(source: str, envs: Optional[List[str]] = None) -> str:
    reader = TexReader(source, envs)
    out: List[str] = []
    while reader.i < len(reader.s):
        c = reader.peek()
        if c == "\\":
            out.append(reader.read_command())
        elif c == "{":
            out.append(render_tex(reader.read_group_raw(), reader.envs))
        elif c == "}":
            reader.i += 1
        elif c in "^_":
            reader.i += 1
            arg = reader.read_argument().strip()
            out.append(c + (arg if len(arg) <= 1 else "{" + arg + "}"))
        elif c == "~":
            reader.i += 1
            out.append(" ")
        elif c == "&":
            reader.i += 1
            out.append(" ")
        elif c == "$":
            reader.i += 1
        elif c == "%":
            end = reader.s.find("\n", reader.i)
            reader.i = len(reader.s) if end < 0 else end
        else:
            reader.i += 1
            out.append(" " if c in "\r\n\t" else c)  # TeX reads a line end as a space
    return "".join(out)


TEX_RELATIONS = "=≤≥≠∈∉∋←→⇐⇒⇔↦⊆⊂⊇⊃<>×·≈≡"


def tex_to_text(source: str) -> str:
    """Plain text for one formula: 'G=(V,E)', 'v_{i-1}', 'O(n log n)'. The rows of a
    multi-row display are joined with '; '."""
    text = render_tex(source.strip().strip("$"))
    rows = []
    for row in text.split("\n"):
        row = re.sub(r"[ \t\r]+", " ", row)
        row = re.sub(r" ?([%s]) ?" % TEX_RELATIONS, r"\1", row)
        row = re.sub(r"\b(%s) (?=[(_^])" % "|".join(sorted(TEX_WORD_OPERATORS)), r"\1", row)
        row = re.sub(r" ([,.;:!?)\]}])", r"\1", row)
        row = re.sub(r"([(\[{]) ", r"\1", row)
        row = row.strip()
        if row:
            rows.append(row)
    return "; ".join(rows)


# --------------------------------------------------------------------------- ODS

PLACEHOLDER = "\ue000{}\ue001"


class OdsPage:
    """One LaTeX2HTML page, turned into a list of ('h', level, number, title, anchor)
    and ('p', text) items."""

    def __init__(self, raw: bytes, url: str) -> None:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        self.url = url
        self.child_links = self._child_links(text)
        self.items = self._items(text)

    @staticmethod
    def _child_links(text: str) -> Dict[str, str]:
        block = re.search(r"<!--Table of Child-Links-->(.*?)<!--End of Table of Child-Links-->", text, re.S)
        links: Dict[str, str] = {}
        if block:
            for href, label in re.findall(r'<A[^>]*HREF="([^"#]+)(?:#[^"]*)?"[^>]*>(.*?)</A>', block.group(1), re.S | re.I):
                label = tidy_spaces(html.unescape(re.sub(r"<[^>]+>", "", label)))
                number, _ = heading_number(label)
                if number and number not in links:
                    links[number] = href
        return links

    def _items(self, text: str) -> List[tuple]:
        start = text.find("<!--End of Navigation Panel-->")
        end = text.rfind('<DIV CLASS="navigation">')
        body = text[start + len("<!--End of Navigation Panel-->"): end if end > start else len(text)]
        body = re.sub(r"<!--Table of Child-Links-->.*?<!--End of Table of Child-Links-->", "", body, flags=re.S)
        body = re.split(r"<BR>\s*<HR>\s*<H4>Footnotes</H4>", body, maxsplit=1, flags=re.I)[0]
        body = re.sub(r"<A[^>]*>\s*<SUP>.*?</SUP>\s*</A>", "", body, flags=re.S | re.I)  # footnote markers

        maths: List[Tuple[str, bool]] = []

        def keep(tex: str, display: bool) -> str:
            maths.append((tex, display))
            return PLACEHOLDER.format(len(maths) - 1)

        def from_comment(m: "re.Match[str]") -> str:
            render = m.group("render")
            display = not render.upper().startswith("<SPAN")
            return keep(m.group("tex"), display)

        body = re.sub(
            r"<!-- MATH\s*(?P<tex>.*?)\s*-->\s*(?:</P>\s*)?"
            r"(?P<render><SPAN CLASS=\"MATH\">.*?</SPAN>|<DIV[^>]*CLASS=\"mathdisplay\"[^>]*>.*?</DIV>"
            r"|<TABLE[^>]*CLASS=\"equation[^\"]*\"[^>]*>.*?</TABLE>)",
            from_comment, body, flags=re.S | re.I)

        def from_alt(m: "re.Match[str]", display: bool) -> str:
            alt = html.unescape(m.group("alt"))
            if "..." in alt and "\\ldots" not in alt and "\\dots" not in alt:
                WARNINGS["ODS formula whose alt text is cut short (kept as it is)"] += 1
            return keep(alt, display)

        body = re.sub(r"<IMG\b[^>]*?ALT=\"\\begin\{leftbar\}.*?\">", "", body, flags=re.S | re.I)  # pseudocode
        body = re.sub(r"<SPAN CLASS=\"MATH\">\s*<IMG\b[^>]*?ALT=\"(?P<alt>[^\"]*)\"[^>]*>\s*</SPAN>",
                      lambda m: from_alt(m, False), body, flags=re.S | re.I)
        body = re.sub(r"<DIV[^>]*CLASS=\"mathdisplay\"[^>]*>\s*<IMG\b[^>]*?ALT=\"(?P<alt>[^\"]*)\"[^>]*>\s*</DIV>",
                      lambda m: from_alt(m, True), body, flags=re.S | re.I)
        body = re.sub(r"<TD[^>]*CLASS=\"eqno\"[^>]*>(.*?)</TD>", r" \1", body, flags=re.S | re.I)

        # Figures: keep the caption, drop the picture.
        body = re.sub(r"<TABLE[^>]*>\s*<CAPTION[^>]*>(.*?)</CAPTION>.*?</TABLE>", r"<P>\1<P>", body, flags=re.S | re.I)
        body = re.sub(r"<IMG\b[^>]*>", "", body, flags=re.S | re.I)

        def heading(m: "re.Match[str]") -> str:
            inner = m.group(2)
            anchor = re.search(r'NAME="(SECTION\d+)"', inner)
            title = tidy_spaces(html.unescape(re.sub(r"<[^>]+>", "", inner)))
            return "\n\n\ue010{}\ue011{}\ue011{}\ue012\n\n".format(m.group(1), anchor.group(1) if anchor else "", title)

        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
        body = re.sub(r"\s+", " ", body)  # line ends in the HTML source are spaces, not breaks
        body = re.sub(r"<H([1-4])[^>]*>(.*?)</H\1>", heading, body, flags=re.S | re.I)
        body = re.sub(r"<LI[^>]*>", "\n\n- ", body, flags=re.I)
        body = re.sub(r"</?(P|BR|DIV|UL|OL|DL|DT|TABLE|TR|BLOCKQUOTE|HR|CENTER|CAPTION|ADDRESS)\b[^>]*>", "\n\n", body, flags=re.I)
        body = re.sub(r"<(TD|DD)\b[^>]*>", " ", body, flags=re.I)
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
        body = re.sub(r"<[^>]+>", "", body)
        body = html.unescape(body)

        def restore(m: "re.Match[str]") -> str:
            tex, display = maths[int(m.group(1))]
            text = tex_to_text(tex)
            return "\n\n" + text + "\n\n" if display else text

        body = re.sub("\ue000(\\d+)\ue001", restore, body)

        items: List[tuple] = []
        for chunk in re.split(r"\n\s*\n", body):
            chunk = chunk.strip()
            if not chunk:
                continue
            h = re.fullmatch("\ue010(\\d)\ue011([^\ue011]*)\ue011([^\ue012]*)\ue012", chunk)
            if h:
                number, title = heading_number(h.group(3))
                items.append(("h", int(h.group(1)), number, title, h.group(2)))
                continue
            text = tidy_spaces(chunk)
            text = re.sub(r"\b(Theorem|Lemma|Corollary|Figure|Table|Exercise|Equation|Property|Section|Chapter)\s+(\d+)\.\.(\d+)",
                          r"\1 \2.\3", text)
            text = re.sub(r"\s+([,.;:])(\s|$)", r"\1\2", text)
            if text and not re.fullmatch(r"[-\s]*", text):
                items.append(("p", text))
        return items


def ods_module(spec: dict, position: int) -> Module:
    cache = CACHE / "ods"
    contents = OdsPage(fetch(ODS_BASE + "Contents.html", cache / "Contents.html"), ODS_BASE + "Contents.html")
    chapter_number = str(spec["chapter"])
    chapter_file = None
    raw_contents = (cache / "Contents.html").read_bytes().decode("latin-1")
    for href, label in re.findall(r'<A[^>]*HREF="([^"#]+\.html)"[^>]*>(.*?)</A>', raw_contents, re.S | re.I):
        label = tidy_spaces(html.unescape(re.sub(r"<[^>]+>", "", label)))
        if re.match(r"^%s\.\s" % re.escape(chapter_number), label):
            chapter_file = href
            break
    if chapter_file is None:
        raise SystemExit(f"ODS chapter {chapter_number} not found in Contents.html")
    del contents
    chapter_url = ODS_BASE + chapter_file
    chapter = OdsPage(fetch(chapter_url, cache / chapter_file), chapter_url)
    chapter_heading = next(item for item in chapter.items if item[0] == "h")
    title = spec.get("title") or f"{chapter_heading[2]}. {chapter_heading[3]}"
    passages: List[Passage] = []

    if spec.get("intro"):
        intro = Passage(f"ods-{chapter_number}", f"{chapter_number} {chapter_heading[3]} (chapter introduction)", chapter_url)
        intro.paragraphs = [item[1] for item in chapter.items if item[0] == "p"]
        passages.append(intro)

    for section, wanted in spec["sections"].items():
        page_file = chapter.child_links.get(section)
        if page_file is None:
            raise SystemExit(f"ODS section {section} not linked from {chapter_file}")
        page_url = ODS_BASE + page_file
        page = OdsPage(fetch(page_url, cache / page_file), page_url)
        current: Optional[Passage] = None
        include = False
        for item in page.items:
            if item[0] == "h":
                _, level, number, heading_title, anchor = item
                if level == 1:
                    current = Passage(f"ods-{number}", f"{number} {heading_title}", page_url)
                    include = wanted == "all"
                elif level == 2:
                    current = Passage(f"ods-{number}", f"{number} {heading_title}",
                                      page_url + (f"#{anchor}" if anchor else ""))
                    include = wanted == "all" or number in wanted
                else:  # a lower heading stays inside the passage as a paragraph
                    if current is not None and include:
                        current.paragraphs.append(f"{number} {heading_title}".strip())
                    continue
                if include:
                    passages.append(current)
            elif current is not None and include:
                current.paragraphs.append(item[1])
        found = {p.pid for p in passages}
        if wanted != "all":
            for sub in wanted:
                if f"ods-{sub}" not in found:
                    raise SystemExit(f"ODS subsection {sub} not found on {page_file}")
    passages = [p for p in passages if p.paragraphs]
    return Module(spec["id"], position, title, "ods", spec["file"], chapter_url, passages)


# --------------------------------------------------------------------------- Erickson

GLYPH_NAMES = {
    "shortrightarrow": "→", "shortleftarrow": "←", "leadsto": "⇝", "squigarrowright": "⇝",
    "rightsquigarrow": "⇝", "longrightarrow": "⟶", "longleftarrow": "⟵", "mapsto": "↦",
    "summationdisplay": "Σ", "summationtext": "Σ", "productdisplay": "Π", "producttext": "Π",
    "integraldisplay": "∫", "integraltext": "∫", "uniondisplay": "∪", "intersectiondisplay": "∩",
    "angbracketleft": "⟨", "angbracketright": "⟩", "floorleft": "⌊", "floorright": "⌋",
    "ceilingleft": "⌈", "ceilingright": "⌉", "negationslash": "\ue036", "owner": "∋",
    "asteriskmath": "∗", "diamondmath": "⋄", "lessmuch": "≪", "greatermuch": "≫",
    "precedes": "≺", "follows": "≻", "unionsq": "⊔", "intersectionsq": "⊓", "coproduct": "⨿",
    "turnstileleft": "⊢", "turnstileright": "⊣", "latticetop": "⊤", "bardbl": "‖",
    "arrowbothv": "↕", "arrowdblbothv": "⇕", "wreathproduct": "≀", "openbullet": "∘",
    "equivasymptotic": "≍", "similarequal": "≃", "precedesequal": "⪯", "followsequal": "⪰",
    "mapstochar": "", "triangleinv": "▽", "Rfractur": "ℜ", "Ifractur": "ℑ", "dotlessj": "ȷ",
    "epsilon1": "ε", "theta1": "ϑ", "pi1": "ϖ", "rho1": "ϱ", "sigma1": "ς", "phi1": "φ",
    "squiggleright": "⇝", "squiggleleft": "⇜", "lscript": "ℓ", "prime": "′", "square": "□",
    "star": "⋆", "maltesecross": "✠", "barex": "|",
}

OMS = ["−", "·", "×", "∗", "÷", "⋄", "±", "∓", "⊕", "⊖", "⊗", "⊘", "⊙", "◯", "∘", "•",
       "≍", "≡", "⊆", "⊇", "≤", "≥", "⪯", "⪰", "∼", "≈", "⊂", "⊃", "≪", "≫", "≺", "≻",
       "←", "→", "↑", "↓", "↔", "↗", "↘", "≃", "⇐", "⇒", "⇑", "⇓", "⇔", "↖", "↙", "∝",
       "′", "∞", "∈", "∋", "△", "▽", "\ue036", "", "∀", "∃", "¬", "∅", "ℜ", "ℑ", "⊤", "⊥",
       "ℵ"] + [chr(c) for c in range(ord("A"), ord("Z") + 1)] + [
       "∪", "∩", "⊎", "∧", "∨", "⊢", "⊣", "⌊", "⌋", "⌈", "⌉", "{", "}", "⟨", "⟩", "|", "‖",
       "↕", "⇕", "\\", "≀", "√", "⨿", "∇", "∫", "⊔", "⊓", "⊑", "⊒", "§", "†", "‡", "¶",
       "♣", "♢", "♡", "♠"]
OML_SPECIAL = {i: c for i, c in enumerate(
    "ΓΔΘΛΞΠΣΥΦΨΩαβγδϵζηθικλμνξπρστυϕχψωεϑϖϱςφ↼↽⇀⇁")}
OML_SPECIAL.update({0x3A: ".", 0x3B: ",", 0x3C: "<", 0x3D: "/", 0x3E: ">", 0x3F: "⋆", 0x40: "∂",
                    0x5B: "♭", 0x5C: "♮", 0x5D: "♯", 0x60: "ℓ", 0x7B: "ı", 0x7C: "ȷ", 0x7D: "℘"})
OT1_SPECIAL = {i: c for i, c in enumerate("ΓΔΘΛΞΠΣΥΦΨΩ")}
OT1_SPECIAL.update({0x0B: "ff", 0x0C: "fi", 0x0D: "fl", 0x0E: "ffi", 0x0F: "ffl", 0x10: "ı", 0x11: "ȷ",
                    0x19: "ß", 0x1A: "æ", 0x1B: "œ", 0x1C: "ø", 0x1D: "Æ", 0x1E: "Œ", 0x1F: "Ø",
                    0x7B: "–", 0x7C: "—"})
OMX_SPECIAL = {0x00: "(", 0x01: ")", 0x02: "[", 0x03: "]", 0x04: "⌊", 0x05: "⌋", 0x06: "⌈", 0x07: "⌉",
               0x08: "{", 0x09: "}", 0x0A: "⟨", 0x0B: "⟩", 0x0C: "|", 0x0D: "‖", 0x0E: "/", 0x0F: "\\",
               0x10: "(", 0x11: ")", 0x12: "(", 0x13: ")", 0x14: "[", 0x15: "]", 0x16: "⌊", 0x17: "⌋",
               0x18: "⌈", 0x19: "⌉", 0x1A: "{", 0x1B: "}", 0x1C: "⟨", 0x1D: "⟩", 0x1E: "/", 0x1F: "\\",
               0x20: "(", 0x21: ")", 0x22: "[", 0x23: "]", 0x24: "⌊", 0x25: "⌋", 0x26: "⌈", 0x27: "⌉",
               0x28: "{", 0x29: "}", 0x2A: "⟨", 0x2B: "⟩", 0x2C: "/", 0x2D: "\\", 0x2E: "/", 0x2F: "\\",
               0x50: "Σ", 0x51: "Π", 0x52: "∫", 0x53: "∪", 0x54: "∩", 0x56: "∧", 0x57: "∨",
               0x58: "Σ", 0x59: "Π", 0x5A: "∫", 0x5B: "∪", 0x5C: "∩", 0x5E: "∧", 0x5F: "∨",
               0x70: "√", 0x71: "√", 0x72: "√", 0x73: "√", 0x74: "√"}
UNKNOWN_GLYPHS: Counter = Counter()


def font_kind(basefont: str, has_differences: bool) -> str:
    name = basefont.split("+")[-1]
    if "Dingbat" in name:
        return "drop"  # the hearts and other marks beside optional sections
    if has_differences or not name.startswith("MathDesign"):
        return ""
    if "MathItalic" in name:
        return "oml"
    if "SymbolA" in name or "SymbolB" in name:
        return ""
    if "-Symbol-" in name:
        return "oms"
    if "Extension" in name:
        return "omx"
    if "-OT1-" in name:
        return "ot1"
    return ""


def glyph_text(name: str) -> Optional[str]:
    from pdfminer.encodingdb import name2unicode

    base = re.sub(r"(?<=[a-z])(bigg|Bigg|big|Big)\d*$", "", name.split(".")[0])
    if base in GLYPH_NAMES:
        return GLYPH_NAMES[base]
    if re.fullmatch(r"a\d+", base):
        return ""
    try:
        return name2unicode(base)
    except Exception:
        UNKNOWN_GLYPHS[name] += 1
        return None


def patch_pdfminer() -> None:
    """Decode characters from glyph names where the PDFs' ToUnicode maps are wrong."""
    from pdfminer import pdffont
    from pdfminer.pdftypes import resolve1
    from pdfminer.psparser import PSLiteral

    if getattr(pdffont.PDFSimpleFont, "_studymapper_patched", False):
        return
    original_init = pdffont.PDFSimpleFont.__init__
    original_to_unichr = pdffont.PDFSimpleFont.to_unichr

    def __init__(self, descriptor, widths, spec):  # type: ignore[no-untyped-def]
        original_init(self, descriptor, widths, spec)
        differences: Dict[int, str] = {}
        encoding = resolve1(spec.get("Encoding")) if hasattr(spec, "get") else None
        if isinstance(encoding, dict):
            code = 0
            for entry in resolve1(encoding.get("Differences", [])) or []:
                entry = resolve1(entry)
                if isinstance(entry, int):
                    code = entry
                elif isinstance(entry, PSLiteral):
                    differences[code] = entry.name if isinstance(entry.name, str) else entry.name.decode("latin-1")
                    code += 1
        self._sm_differences = differences

    def to_unichr(self, cid):  # type: ignore[no-untyped-def]
        text = decode(self, cid)
        # Pieces of tall braces and brackets (Adobe's private-use codes) carry no text.
        return "" if text and "" <= text[0] <= "" else text

    def decode(self, cid):  # type: ignore[no-untyped-def]
        differences = getattr(self, "_sm_differences", {})
        basefont = str(getattr(self, "basefont", "") or getattr(self, "fontname", ""))
        kind = font_kind(basefont, bool(differences))
        if kind == "drop":
            return ""
        name = differences.get(cid)
        if name is not None:
            text = glyph_text(name)
            if text is not None:
                return text
        if kind == "oms" and cid in (0x7B, 0x7D):
            return "{" if cid == 0x7B else "}"  # these fonts put the set braces at the ASCII codes
        if kind == "oms" and cid < len(OMS):
            return OMS[cid]
        if kind == "oml" and cid in OML_SPECIAL:
            return OML_SPECIAL[cid]
        if kind == "ot1" and cid in OT1_SPECIAL:
            return OT1_SPECIAL[cid]
        if kind == "omx" and cid in OMX_SPECIAL:
            return OMX_SPECIAL[cid]
        try:
            text = original_to_unichr(self, cid)
        except pdffont.PDFUnicodeNotDefined:
            text = None
        if text in (None, "\uffff", "\x00", ""):
            fallback = self.cid2unicode.get(cid)
            if fallback not in (None, "\uffff", "\x00", ""):
                return fallback
            UNKNOWN_GLYPHS[f"{basefont.split('+')[-1]} code {cid}"] += 1
            return ""
        return text

    pdffont.PDFSimpleFont.__init__ = __init__
    pdffont.PDFSimpleFont.to_unichr = to_unichr
    pdffont.PDFSimpleFont._studymapper_patched = True


@dataclass
class Glyph:
    text: str
    x0: float
    x1: float
    base: float
    size: float
    font: str


@dataclass
class Line:
    page: int
    glyphs: List[Glyph]
    base: float = 0.0
    size: float = 0.0
    font: str = ""
    x0: float = 0.0
    x1: float = 0.0
    text: str = ""
    kind: str = ""


def page_glyphs(layout) -> List[Glyph]:  # type: ignore[no-untyped-def]
    from pdfminer.layout import LTChar

    glyphs: List[Glyph] = []

    def walk(obj) -> None:  # type: ignore[no-untyped-def]
        if isinstance(obj, LTChar):
            text = obj.get_text()
            if text and not text.startswith("(cid:") and text not in ("\x00", "\uffff"):
                glyphs.append(Glyph(text, obj.x0, obj.x1, obj.matrix[5], obj.size,
                                    obj.fontname.split("+")[-1]))
            return
        if hasattr(obj, "__iter__"):
            for child in obj:
                walk(child)

    walk(layout)
    return glyphs


BIG_OPERATORS = set("ΣΠ∫∪∩∑∏⋃⋂⨿")
MATH_FONTS = ("CharterBT", "MathDesign", "stmary")


def build_lines(page_no: int, glyphs: List[Glyph]) -> List[Line]:
    """Group glyphs into lines by baseline, so raised and lowered symbols join their line.

    Glyphs from the TeX extension font (tall delimiters, big operators) hang below their
    baseline, so they join the nearest line below them afterwards; the small limits under
    or over a big operator then join the operator's line, written after the operator."""
    tall = [g for g in glyphs if "Extension" in g.font]
    lines: List[Line] = []
    current: List[Glyph] = []
    lo = hi = 0.0
    for g in sorted((g for g in glyphs if "Extension" not in g.font), key=lambda g: (-g.base, g.x0)):
        g_lo, g_hi = g.base, g.base + 0.5 * g.size
        if current and g_hi >= lo and g_lo <= hi:
            current.append(g)
            lo, hi = min(lo, g_lo), max(hi, g_hi)
            continue
        if current:
            lines.append(Line(page_no, current))
        current, lo, hi = [g], g_lo, g_hi
    if current:
        lines.append(Line(page_no, current))
    for line in lines:
        finish_line(line)
    changed = set()
    sizes = Counter(round(g.size, 1) for g in glyphs if g.text.strip())
    page_size = sizes.most_common(1)[0][0] if sizes else 0.0
    mains = [l for l in lines if l.size >= 0.85 * page_size]
    for line in lines:
        if line.size >= 0.85 * page_size or not all(g.font.startswith(MATH_FONTS) for g in line.glyphs):
            continue
        near = [m for m in mains if abs(m.base - line.base) < 0.9 * m.size
                and m.x0 - 5 <= line.x0 and line.x1 <= m.x1 + 5]
        if near:
            target = min(near, key=lambda m: abs(m.base - line.base))
            target.glyphs.extend(line.glyphs)
            line.glyphs = []
            changed.add(id(target))
    for g in tall:
        below = [l for l in lines if l.glyphs and 0.5 < g.base - l.base < 2.5 * g.size
                 and l.x0 - 30 <= g.x0 <= l.x1 + 30]
        if below:
            target = min(below, key=lambda l: g.base - l.base)
            target.glyphs.append(g)
            changed.add(id(target))
            if g.text in BIG_OPERATORS:
                attach_limits(target, g, lines, changed)
        else:
            lines.append(Line(page_no, [g]))
            changed.add(id(lines[-1]))
    lines = [l for l in lines if l.glyphs]
    for line in lines:
        if id(line) in changed:
            finish_line(line)
    lines.sort(key=lambda l: -l.base)
    return lines


def attach_limits(main: Line, op: Glyph, lines: List[Line], changed: set) -> None:
    """Move the small lines just under or over a big operator into the operator's line."""
    for line in lines:
        if line is main or not line.glyphs or line.size >= 0.85 * main.size:
            continue
        if not (op.x0 - 8 <= line.x0 and line.x1 <= op.x1 + 8):
            continue
        under = 0.2 * main.size < main.base - line.base < 1.8 * main.size
        over = main.base + 0.5 * main.size < line.base < op.base + 1.5 * main.size
        if not (under or over):
            continue
        start = op.x1 + (0.01 if under else 0.5)
        for i, g in enumerate(sorted(line.glyphs, key=lambda g: g.x0)):
            g.x0, g.x1 = start + 0.001 * i, start + 0.001 * i + 0.0005
            main.glyphs.append(g)
        line.glyphs = []
        changed.add(id(main))


ACCENTS = {"˙": "\u0307", "¨": "\u0308", "´": "\u0301", "`": "\u0300", "ˆ": "\u0302", "˜": "\u0303",
           "¯": "\u0304", "˘": "\u0306", "ˇ": "\u030c", "˚": "\u030a", "¸": "\u0327", "˛": "\u0328"}
LIGATURE_GLYPHS = set("ﬀﬁﬂﬃﬄ")


def tidy_glyphs(glyphs: List[Glyph]) -> List[Glyph]:
    """Put each accent on the letter it sits over, and a hyphen drawn inside a ligature before it."""
    import unicodedata

    def over(accent: Glyph, letter: Glyph) -> bool:
        centre = (accent.x0 + accent.x1) / 2
        return letter.text[:1].isalpha() and letter.x0 - 0.5 <= centre <= letter.x1 + 0.5

    ordered = sorted(glyphs, key=lambda g: g.x0)
    result: List[Glyph] = []
    for i, g in enumerate(ordered):
        if g.text in ACCENTS:
            mark = ACCENTS[g.text]
            if result and over(g, result[-1]):
                result[-1].text = unicodedata.normalize("NFC", result[-1].text + mark)
                continue
            if i + 1 < len(ordered) and over(g, ordered[i + 1]):
                nxt = ordered[i + 1]
                nxt.text = unicodedata.normalize("NFC", nxt.text[0] + mark) + nxt.text[1:]
                continue
        result.append(g)
    for i in range(len(result) - 1):
        a, b = result[i], result[i + 1]
        if a.text in LIGATURE_GLYPHS and b.text == "-" and b.x0 < a.x1 - 1:
            result[i], result[i + 1] = b, a
    return result


def finish_line(line: Line) -> None:
    glyphs = tidy_glyphs(line.glyphs)
    line.glyphs = glyphs
    sizes = Counter(round(g.size, 1) for g in glyphs if g.text.strip())
    bases = Counter(round(g.base, 0) for g in glyphs if g.text.strip())
    fonts = Counter(g.font for g in glyphs if g.text.strip())
    line.size = sizes.most_common(1)[0][0] if sizes else 0.0
    line.base = bases.most_common(1)[0][0] if bases else 0.0
    line.font = fonts.most_common(1)[0][0] if fonts else ""
    line.x0 = min(g.x0 for g in glyphs)
    line.x1 = max(g.x1 for g in glyphs)
    parts: List[str] = []
    previous: Optional[Glyph] = None
    script = ""  # "^" or "_" while inside a raised or lowered run
    for g in glyphs:
        offset = g.base - line.base
        small = g.size < 0.85 * line.size
        mark = ""
        if small and offset > 0.2 * line.size:
            mark = "^"
        elif small and offset < -0.1 * line.size:
            mark = "_"
        if mark == "^" and g.font.startswith(("XCharter", "Roboto")) and g.text.isdigit():
            continue  # a footnote mark
        if script and mark != script:
            parts.append("}")
        if previous is not None:
            gap = g.x0 - previous.x1
            if gap > 0.15 * max(g.size, previous.size) and g.text != " " and parts and not parts[-1].endswith(" "):
                parts.append(" ")
        if mark and mark != script:
            parts.append(mark + "{")
        script = mark
        parts.append(g.text)
        previous = g
    if script:
        parts.append("}")
    text = "".join(parts)
    text = re.sub(r"\s+\}", "}", text)
    text = re.sub(r"([\^_])\{\s+", r"\1{", text)
    text = re.sub(r"\(\^\{?([^{}\s]+?)\}?\s*_\{?([^{}\s]+?)\}?\)", r"(\1 choose \2)", text)  # a binomial
    text = re.sub(r"\^\{?(′+)\}?", r"\1", text)  # primes
    text = re.sub(r"([\^_])\{([^{}\s])\}", r"\1\2", text)
    text = re.sub("\ue036\\s*=|=\\s*\ue036", "≠", text)
    text = re.sub("\ue036\\s*∈|∈\\s*\ue036", "∉", text)
    text = text.replace("\ue036", "/")
    text = re.sub(r"·\s?·\s?·", "...", text)  # \cdots
    text = re.sub(r"\.\s\.\s\.", "...", text)  # \dots
    text = text.translate({0x3008: "⟨", 0x3009: "⟩", 0x2329: "⟨", 0x232A: "⟩"})
    text = re.sub(r",(?=[A-Za-z])", ", ", text)
    text = re.sub(r"[ \t]+", " ", text.translate(LIGATURES))
    text = re.sub(r" ([,;:!?)\]]|\.(?!\.))", r"\1", text)
    text = re.sub(r"([(\[]) ", r"\1", text)
    line.text = text.strip()


@dataclass
class Block:
    kind: str  # heading, subheading, para, code, caption
    page: int
    text: str = ""
    lines: List[Line] = field(default_factory=list)
    display: bool = False


def erickson_lines(pdf_path: Path) -> Tuple[List[Line], float, float]:
    from pdfminer.converter import PDFPageAggregator
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdfpage import PDFPage

    patch_pdfminer()
    manager = PDFResourceManager(caching=True)
    device = PDFPageAggregator(manager, laparams=None)
    interpreter = PDFPageInterpreter(manager, device)
    lines: List[Line] = []
    height = 0.0
    with open(pdf_path, "rb") as handle:
        for page_no, page in enumerate(PDFPage.get_pages(handle), start=1):
            interpreter.process_page(page)
            layout = device.get_result()
            height = layout.height
            lines.extend(build_lines(page_no, page_glyphs(layout)))
    body_sizes = Counter(l.size for l in lines if l.font.startswith("XCharter") and len(l.text) > 40)
    body_size = body_sizes.most_common(1)[0][0]
    return lines, body_size, height


def classify(lines: List[Line], body_size: float, height: float) -> None:
    caption_until = None  # (page, base) of the last caption line, so its continuation is kept
    for line in lines:
        font, size, text = line.font, line.size, line.text
        commented = ("⟨⟨" in text or "⟩⟩" in text) and 0.8 * body_size <= size < 0.97 * body_size
        if not text:
            line.kind = "drop"
        elif line.base > height - 50 or line.base < 45:
            line.kind = "drop"  # running head or page number
        elif font.startswith("Roboto-Bold") and size >= 20:
            line.kind = "chapter"
        elif font.startswith("Roboto-Bold") and size >= 0.95 * body_size * 1.15:
            line.kind = "heading"
        elif font.startswith("Roboto-Bold") and size >= 0.9 * body_size:
            line.kind = "subheading"
        elif commented:
            line.kind = "code"  # pseudocode with a comment, which is set in Roboto
        elif text.startswith("Figure ") and font.startswith("Roboto") or (
                font.startswith("Roboto-Bold") and re.match(r"Figure \d", text)):
            line.kind = "caption"
        elif font.startswith("Roboto-Light") and caption_until and caption_until[0] == line.page \
                and 0 < caption_until[1] - line.base < 2.2 * size:
            line.kind = "caption"
        elif font.startswith("Roboto") or size < 0.8 * body_size:
            line.kind = "drop"  # epigraphs, figure labels
        elif size < 0.88 * body_size:
            line.kind = "drop"  # footnotes
        elif size < 0.96 * body_size:
            line.kind = "code"
        else:
            line.kind = "body"
        if line.kind == "caption":
            caption_until = (line.page, line.base)
        elif line.kind not in ("drop",):
            caption_until = None


LIST_MARK = re.compile(r"^(•|–|\d+\.|\([a-z0-9]{1,4}\))\s")


def ends_sentence(block: Block) -> bool:
    return re.search(r"[.:?!][”’)\]]*$", block.lines[-1].text) is not None


def erickson_blocks(lines: List[Line], body_size: float) -> List[Block]:
    """Turn classified lines into headings, paragraphs, list items, code blocks and captions.

    A paragraph goes on at the next line that is not indented (list items: at the next line
    indented past the item's mark), on the same page or the next. A paragraph that a figure
    interrupts, mid-sentence, takes back the lines after the figure; the figure's caption
    then follows the whole paragraph."""
    blocks: List[Block] = []
    margins: Dict[int, float] = {}
    for page in {l.page for l in lines}:
        xs = Counter(round(l.x0) for l in lines if l.page == page and l.kind == "body")
        if xs:
            margins[page] = float(xs.most_common(1)[0][0])

    def indent_of(line: Line) -> float:
        return line.x0 - margins.get(line.page, line.x0)

    spacing = body_size * 1.29
    previous: Optional[Line] = None
    open_para: Optional[Block] = None
    for line in lines:
        if line.kind in ("drop", "chapter"):
            continue
        last = blocks[-1] if blocks else None
        if line.kind in ("heading", "subheading"):
            if last and last.kind == line.kind and previous is not None and previous.kind == line.kind \
                    and previous.page == line.page and previous.base - line.base < 2.2 * line.size:
                last.text += " " + line.text
            else:
                blocks.append(Block(line.kind, line.page, line.text))
            open_para = None
        elif line.kind == "caption":
            if last and last.kind == "caption" and previous is not None and previous.kind == "caption" \
                    and not re.match(r"Figure \d", line.text):
                last.lines.append(line)
            else:
                blocks.append(Block("caption", line.page, lines=[line]))
        elif line.kind == "code":
            if last and last.kind == "code" and previous is not None and previous.kind == "code" \
                    and previous.page == line.page and previous.base - line.base < 2.5 * line.size:
                last.lines.append(line)
            else:
                blocks.append(Block("code", line.page, lines=[line]))
        else:
            indent = indent_of(line)
            item = LIST_MARK.match(line.text) is not None and indent > 3
            target = None
            if not item and open_para is not None and previous is not None:
                first_indent = indent_of(open_para.lines[0])
                is_item = open_para.kind == "item"
                is_display = not is_item and first_indent > 20  # a centred formula
                if last is open_para and previous.kind == "body":
                    near = previous.page != line.page or previous.base - line.base < 1.2 * spacing
                    if is_display:
                        fits = indent > 20
                    else:
                        fits = indent > first_indent + 3 if is_item else indent < 8
                    if near and fits:
                        target = open_para
                elif last is not open_para and indent < 3 and not ends_sentence(open_para):
                    after = blocks[blocks.index(open_para) + 1:]
                    if after and all(b.kind in ("caption", "code") for b in after):
                        target = open_para
            if target is None:
                open_para = Block("item" if item else "para", line.page, lines=[line])
                open_para.display = not item and indent > 20
                blocks.append(open_para)
            else:
                target.lines.append(line)
        previous = line
    return blocks


HYPHENATED: set = set()


def join_lines(texts: List[str]) -> str:
    out = ""
    for text in texts:
        if not out:
            out = text
            continue
        m = re.search(r"([A-Za-z]+)-$", out)
        n = re.match(r"([A-Za-z]+)", text)
        if m and n and text[0].islower():
            word = (m.group(1) + "-" + n.group(1)).lower()
            out = out + text if word in HYPHENATED else out[:-1] + text
        elif out.endswith("-") and text[:1].isalnum():
            out = out + text
        else:
            out = out + " " + text
    return out


def display_text(block: Block) -> str:
    """A centred formula of several rows, one line of text. When one row starts left of all
    the others (the left-hand side of a case analysis), that part is written first."""
    lines = block.lines
    if len(lines) > 1:
        first = min(lines, key=lambda l: l.x0)
        others = min(l.x0 for l in lines if l is not first)
        if first.x0 < others - 10:
            lhs = [g for g in first.glyphs if g.x1 <= others + 1]
            rest = [g for g in first.glyphs if g.x1 > others + 1]
            if lhs and rest:
                left, right = Line(first.page, lhs), Line(first.page, rest)
                finish_line(left)
                finish_line(right)
                return left.text + " " + " ".join(right.text if l is first else l.text for l in lines)
    return join_lines([l.text for l in lines])


def split_columns(block: Block) -> List[Block]:
    """Pseudocode set side by side, one block per column. A column boundary is a vertical
    strip that no piece of code crosses (comments, which may hang in the margin, aside)."""
    comment_marks = ("⟨", "\u3008", "\u2329")
    segments: List[Tuple[int, List[Glyph]]] = []
    for index, line in enumerate(block.lines):
        run: List[Glyph] = []
        for g in sorted(line.glyphs, key=lambda g: g.x0):
            if run and g.x0 - max(r.x1 for r in run) > 10:
                segments.append((index, run))
                run = []
            run.append(g)
        if run:
            segments.append((index, run))

    def is_comment(run: List[Glyph]) -> bool:
        return "".join(g.text for g in run).lstrip().startswith(comment_marks)

    spans = sorted((min(g.x0 for g in run), max(g.x1 for g in run)) for _, run in segments if not is_comment(run))
    gutters: List[float] = []
    reach: Optional[float] = None
    for x0, x1 in spans:
        if reach is not None and x0 - reach >= 6:
            gutters.append((reach + x0) / 2)
        reach = x1 if reach is None else max(reach, x1)
    if not gutters:
        return [block]
    columns: List[Dict[int, List[Glyph]]] = [dict() for _ in range(len(gutters) + 1)]
    for index, run in segments:
        column = sum(1 for gutter in gutters if min(g.x0 for g in run) > gutter)
        columns[column].setdefault(index, []).extend(run)
    result = []
    for column in columns:
        lines = []
        for index in sorted(column):
            line = Line(block.lines[index].page, column[index])
            finish_line(line)
            lines.append(line)
        if lines:
            result.append(Block("code", block.page, lines=lines))
    return result


def render_code(block: Block) -> str:
    """A fenced block, four spaces per level. The book indents a function's body by one em
    under its header and each deeper level by two more ems."""
    rows: List[List] = []  # [x0, text, x1, size]
    for line in block.lines:
        if rows and line.text.startswith("⟨⟨") and line.x0 > rows[-1][2] + 5:
            rows[-1][1] += "  " + line.text  # a comment set beside the line above
            rows[-1][2] = line.x1
            continue
        rows.append([line.x0, line.text, line.x1, line.size or 9.6])
    base = min(r[0] for r in rows)
    listings: List[List[str]] = [[]]
    for x0, text, _, size in rows:
        if re.match(r"^[A-Z][\w]*\(.*\):$", text):
            base = x0  # a function header: its body is measured from here
            if listings[-1]:
                listings.append([])  # each function gets its own listing
        dx = x0 - base
        level = 0 if dx < 0.5 * size else 1 + max(0, round((dx - size) / (2 * size)))
        listings[-1].append("    " * level + text)
    return "\n\n".join("```\n" + "\n".join(out) + "\n```" for out in listings)


def erickson_module(spec: dict, position: int) -> Tuple[Module, List[Block]]:
    url = ERICKSON_BASE + spec["pdf"]
    pdf_path = CACHE / "erickson" / spec["pdf"]
    fetch(url, pdf_path)
    lines, body_size, height = erickson_lines(pdf_path)
    classify(lines, body_size, height)
    blocks = erickson_blocks(lines, body_size)
    return Module(spec["id"], position, spec["title"], "erickson", spec["file"], url, []), blocks


def erickson_passages(module: Module, spec: dict, blocks: List[Block]) -> None:
    chapter = str(spec["chapter"])
    passages: List[Passage] = []
    current = Passage(f"erickson-{chapter}", f"{chapter} {module.title.split('. ', 1)[-1]} (chapter introduction)",
                      f"{module.url}#page=1")
    pages: List[int] = []
    include = True
    finished = False

    def close() -> None:
        if include and current.paragraphs:
            passages.extend(split_passage(current, pages))

    for block in blocks:
        if block.kind == "heading":
            text = re.sub(r"^[^\w]+", "", block.text).strip()
            if re.match(r"^Exercises\b", text):
                close()
                finished = True
                break
            number, title = heading_number(text)
            if not re.fullmatch(rf"{chapter}\.\d+", number):
                WARNINGS[f"Erickson heading not understood: {text!r}"] += 1
                continue
            close()
            current = Passage(f"erickson-{number}", f"{number} {title}", f"{module.url}#page={block.page}")
            pages = []
            include = number not in spec["skip"]
            continue
        if block.kind == "subheading":
            texts = [re.sub(r"^[^\w]+", "", block.text)]
        elif block.kind == "code":
            texts = [render_code(column) for column in split_columns(block)]
        elif block.kind == "caption":
            texts = [join_lines([l.text for l in block.lines])]
        elif block.display:
            texts = [display_text(block)]
        else:
            texts = [join_lines([l.text for l in block.lines])]
        for paragraph in texts:
            paragraph = paragraph.strip()
            if paragraph:
                current.paragraphs.append(paragraph)
                pages.append(block.page)
    if not finished:
        close()
        WARNINGS[f"{module.mid}: no Exercises heading found"] += 1
    module.passages = passages


def split_passage(passage: Passage, pages: List[int]) -> List[Passage]:
    words = [len(p.split()) for p in passage.paragraphs]
    total = sum(words)
    if total <= MAX_ERICKSON_WORDS:
        return [passage]
    parts = math.ceil(total / MAX_ERICKSON_WORDS)
    target = total / parts
    result: List[Passage] = []
    start, running = 0, 0
    for index, count in enumerate(words):
        running += count
        if len(result) < parts - 1 and running >= target * (len(result) + 1) and index + 1 < len(words):
            result.append(_part(passage, pages, start, index + 1, len(result) + 1))
            start = index + 1
    result.append(_part(passage, pages, start, len(words), len(result) + 1))
    return result


def _part(passage: Passage, pages: List[int], start: int, end: int, number: int) -> Passage:
    pid = passage.pid if number == 1 else f"{passage.pid}-{number}"
    heading = passage.heading if number == 1 else f"{passage.heading} (part {number})"
    locator = passage.locator.split("#")[0] + f"#page={pages[start]}"
    return Passage(pid, heading, locator, passage.paragraphs[start:end])


# --------------------------------------------------------------------------- output

def write_module(module: Module) -> None:
    lines = [f"# {module.title}", "", ATTRIBUTION_LINE[module.book], ""]
    for passage in module.passages:
        lines += [f"## {passage.heading}", f"<!-- passage {passage.pid} {passage.locator} -->", ""]
        for paragraph in passage.paragraphs:
            for row in paragraph.split("\n"):
                if row.startswith("#") and not paragraph.startswith("```"):
                    WARNINGS[f"{passage.pid}: a paragraph starts with '#'"] += 1
            lines += [paragraph, ""]
    path = OUT / module.file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8", newline="\n")


def apply_manual_fixes(modules: List[Module]) -> None:
    by_id = {m.mid: m for m in modules}
    for mid, before, after in MANUAL_FIXES:
        done = False
        for passage in by_id[mid].passages:
            text = "\n\n".join(passage.paragraphs)
            if before in text:
                passage.paragraphs = text.replace(before, after).split("\n\n")
                done = True
        if not done:
            WARNINGS[f"{mid}: manual fix not applied (the source changed?): {before[:40]!r}"] += 1


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    import logging

    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    modules: List[Module] = []
    pending: List[Tuple[Module, dict, List[Block]]] = []
    for position, spec in enumerate(MODULES, start=1):
        if spec["book"] == "ods":
            modules.append(ods_module(spec, position))
        else:
            module, blocks = erickson_module(spec, position)
            modules.append(module)
            pending.append((module, spec, blocks))

    # Hyphens at line ends: keep the hyphen when the same hyphenated word appears
    # inside a line anywhere in the course, else join the two halves.
    corpus = [p for m in modules for passage in m.passages for p in passage.paragraphs]
    corpus += [l.text for _, _, blocks in pending for b in blocks for l in b.lines]
    for text in corpus:
        for word in re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)+", text):
            parts = word.lower().split("-")
            for i in range(len(parts) - 1):
                HYPHENATED.add(parts[i] + "-" + parts[i + 1])
    for module, spec, blocks in pending:
        erickson_passages(module, spec, blocks)
    apply_manual_fixes(modules)

    OUT.mkdir(parents=True, exist_ok=True)
    course = {
        "id": "graphs",
        "title": "Graphs and the data structures under them",
        "books": BOOKS,
        "modules": [{"id": m.mid, "position": m.position, "title": m.title, "book": m.book,
                     "file": m.file, "url": m.url} for m in modules],
    }
    (OUT / "course.json").write_text(json.dumps(course, indent=2, ensure_ascii=False) + "\n",
                                     encoding="utf-8", newline="\n")
    for module in modules:
        write_module(module)

    seen: Dict[str, str] = {}
    for module in modules:
        for passage in module.passages:
            if passage.pid in seen:
                WARNINGS[f"duplicate passage id {passage.pid}"] += 1
            seen[passage.pid] = module.mid

    print(f"{'module':<13} {'passages':>8} {'words':>7}  title")
    total_passages = total_words = 0
    for module in modules:
        words = sum(p.words() for p in module.passages)
        total_passages += len(module.passages)
        total_words += words
        print(f"{module.mid:<13} {len(module.passages):>8} {words:>7}  {module.title}")
    print(f"{'total':<13} {total_passages:>8} {total_words:>7}")
    for message, count in sorted(WARNINGS.items()):
        print(f"warning: {message} (x{count})")
    if UNKNOWN_TEX:
        print("TeX commands kept as their names:", dict(UNKNOWN_TEX.most_common(20)))
    if UNKNOWN_GLYPHS:
        print("glyphs with no text:", dict(UNKNOWN_GLYPHS.most_common(20)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

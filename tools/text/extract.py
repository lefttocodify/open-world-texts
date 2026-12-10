"""Text extraction, version 1: how the markup of a page becomes text.

The specification is README.md, beside this file. A page is read into a tree
of elements, by read_xml or read_html, and extract turns a tree, or the part
of it that holds one provision, into paragraphs of text. Nothing in a page is
ever run or evaluated: the readers only build the tree, and an XML document
type declaration is refused outright.
"""

from __future__ import annotations

import html
import re
import string
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NoReturn
from xml.parsers import expat

VERSION = 1

BLOCK = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "body",
        "caption",
        "center",
        "dd",
        "details",
        "dialog",
        "dir",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hgroup",
        "hr",
        "html",
        "legend",
        "li",
        "main",
        "menu",
        "nav",
        "ol",
        "p",
        "pre",
        "search",
        "section",
        "summary",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    }
)
"""Elements that end the paragraph before them and the one they hold."""

SKIPPED = frozenset({"head", "noscript", "script", "style", "template"})
"""Elements whose content is never text."""

LOST = frozenset(
    {
        "applet",
        "audio",
        "canvas",
        "embed",
        "frame",
        "iframe",
        "img",
        "math",
        "object",
        "svg",
        "video",
    }
)
"""Elements whose content cannot be written as text: meeting one is a loss."""

CELLS = frozenset({"td", "th"})
ASCII_WHITE_SPACE = "\t\n\f\r "
ASCII_WHITE_SPACE_RE = re.compile("[\t\n\f\r ]+")
ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


class ExtractionError(ValueError):
    """A page that cannot be read into a tree of elements."""


@dataclass
class Element:
    """One element of a page: its tag, its attributes and its content in order."""

    tag: str
    attributes: dict[str, str] = field(default_factory=dict)
    children: list[Element | str] = field(default_factory=list)

    @property
    def name(self) -> str:
        """The name the rules use: the tag after its last colon, with ASCII letters lowercased."""
        return self.tag.rpartition(":")[2].translate(ASCII_LOWER)

    def elements(self, tag: str | None = None) -> list[Element]:
        """Return the child elements, or those with exactly one tag, in order."""
        return [
            child
            for child in self.children
            if isinstance(child, Element) and (tag is None or child.tag == tag)
        ]

    def first(self, tag: str) -> Element | None:
        """Return the first child element with exactly a tag, or None."""
        return next(iter(self.elements(tag)), None)

    def text(self) -> str:
        """Return every piece of text inside the element, joined, exactly as read."""
        return "".join(child if isinstance(child, str) else child.text() for child in self.children)

    def descendants(self) -> Iterator[Element]:
        """Yield every element inside this one, in document order."""
        for child in self.children:
            if isinstance(child, Element):
                yield child
                yield from child.descendants()


def _append_text(parent: Element, text: str) -> None:
    """Add text to an element, joining it to text that ends the element's content."""
    if not text:
        return
    if parent.children and isinstance(parent.children[-1], str):
        parent.children[-1] += text
    else:
        parent.children.append(text)


# XML.


def read_xml(data: bytes) -> Element:
    """Read an XML document into a tree and return its document element.

    Comments and processing instructions are left out, and CDATA sections are
    text. A document with a document type declaration is refused, so that no
    entity is ever defined; only the five predefined entities and character
    references are replaced.

    Raises:
        ExtractionError: the bytes are not well-formed XML, or declare a
            document type.
    """
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.buffer_text = True
    stack: list[Element] = []
    found: list[Element] = []

    def start(tag: str, attributes: dict[str, str]) -> None:
        element = Element(tag, dict(attributes))
        if stack:
            stack[-1].children.append(element)
        else:
            found.append(element)
        stack.append(element)

    def end(_tag: str) -> None:
        stack.pop()

    def characters(text: str) -> None:
        if stack:
            _append_text(stack[-1], text)

    def refuse(*_arguments: object) -> NoReturn:
        message = "the document declares a document type, which extraction refuses"
        raise ExtractionError(message)

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = characters
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    try:
        parser.Parse(data, True)
    except expat.ExpatError as error:
        message = f"the document is not well-formed XML: {error}"
        raise ExtractionError(message) from error
    return found[0]


# HTML.

VOID = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    }
)
"""HTML elements that never have content."""

RAW_TEXT = frozenset({"iframe", "noembed", "noframes", "noscript", "script", "style", "xmp"})
"""HTML elements whose content is text up to their end tag, read as it is."""

ESCAPABLE_RAW_TEXT = frozenset({"textarea", "title"})
"""HTML elements whose content is text up to their end tag, with references replaced."""

SCOPE = frozenset(
    {"applet", "caption", "html", "marquee", "object", "table", "td", "template", "th"}
)
CLOSES_P = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "center",
        "dd",
        "details",
        "dialog",
        "dir",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hgroup",
        "hr",
        "li",
        "listing",
        "main",
        "menu",
        "nav",
        "ol",
        "p",
        "plaintext",
        "pre",
        "search",
        "section",
        "summary",
        "table",
        "ul",
        "xmp",
    }
)
"""Start tags that close an open p element first."""

SECTIONS = frozenset({"tbody", "tfoot", "thead"})
IMPLIED: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "li": (frozenset({"li"}), SCOPE | {"menu", "ol", "ul"}),
    "dd": (frozenset({"dd", "dt"}), SCOPE | {"dl"}),
    "dt": (frozenset({"dd", "dt"}), SCOPE | {"dl"}),
    "tr": (frozenset({"tr"}), SECTIONS | {"table"}),
    "td": (CELLS, frozenset({"table", "tr"})),
    "th": (CELLS, frozenset({"table", "tr"})),
    "tbody": (SECTIONS, frozenset({"table"})),
    "tfoot": (SECTIONS, frozenset({"table"})),
    "thead": (SECTIONS, frozenset({"table"})),
}
"""For a start tag: the open elements it closes first, and those that stop the search."""


@dataclass(frozen=True)
class _Tag:
    """A start or end tag read from HTML."""

    name: str
    attributes: dict[str, str]
    end: bool


def _is_letter(text: str, index: int) -> bool:
    return index < len(text) and text[index] in string.ascii_letters


def _skip(text: str, index: int, characters: str) -> int:
    while index < len(text) and text[index] in characters:
        index += 1
    return index


def _until(text: str, index: int, stops: str) -> int:
    while index < len(text) and text[index] not in stops:
        index += 1
    return index


def _read_tag(text: str, index: int, end: bool) -> tuple[_Tag | None, int]:
    """Read a tag whose name starts at index; return it and the index after it.

    A tag that the text ends inside is None, with the index at the end.
    """
    after = _until(text, index + 1, ASCII_WHITE_SPACE + "/>")
    name = text[index:after].translate(ASCII_LOWER)
    attributes: dict[str, str] = {}
    index = after
    while True:
        index = _skip(text, index, ASCII_WHITE_SPACE + "/")
        if index >= len(text):
            return None, len(text)
        if text[index] == ">":
            return _Tag(name, attributes, end), index + 1
        after = _until(text, index + 1, ASCII_WHITE_SPACE + "/>=")
        attribute = text[index:after].translate(ASCII_LOWER)
        index = _skip(text, after, ASCII_WHITE_SPACE)
        value = ""
        if index < len(text) and text[index] == "=":
            index = _skip(text, index + 1, ASCII_WHITE_SPACE)
            if index < len(text) and text[index] in "\"'":
                closing = text.find(text[index], index + 1)
                if closing == -1:
                    return None, len(text)
                value = text[index + 1 : closing]
                index = closing + 1
            else:
                after = _until(text, index, ASCII_WHITE_SPACE + ">")
                value = text[index:after]
                index = after
        attributes.setdefault(attribute, html.unescape(value))


def _content_end(text: str, index: int, name: str) -> int:
    """Return where the content of a raw text element ends: at its end tag, or the text's end."""
    pattern = re.compile("</" + re.escape(name) + "(?=[\t\n\f\r />])", re.IGNORECASE | re.ASCII)
    match = pattern.search(text, index)
    return len(text) if match is None else match.start()


def _tokens(text: str) -> Iterator[_Tag | str]:
    """Split HTML into tags and text, with references in text replaced; comments are left out."""
    index = 0
    while index < len(text):
        opening = text.find("<", index)
        if opening == -1:
            yield html.unescape(text[index:])
            return
        if opening > index:
            yield html.unescape(text[index:opening])
        index = opening
        end = text.startswith("</", index)
        if text.startswith("<!--", index):
            closing = text.find("-->", index + 2)
            index = len(text) if closing == -1 else closing + 3
        elif end and index + 2 == len(text):
            yield "</"
            return
        elif text.startswith(("<!", "<?"), index) or (end and not _is_letter(text, index + 2)):
            closing = text.find(">", index + 2)
            index = len(text) if closing == -1 else closing + 1
        elif end or _is_letter(text, index + 1):
            tag, index = _read_tag(text, index + (2 if end else 1), end)
            if tag is None:
                return
            yield tag
            if end:
                continue
            if tag.name == "plaintext":
                yield text[index:]
                return
            if tag.name in RAW_TEXT or tag.name in ESCAPABLE_RAW_TEXT:
                closing = _content_end(text, index, tag.name)
                content = text[index:closing]
                yield html.unescape(content) if tag.name in ESCAPABLE_RAW_TEXT else content
                index = closing
        else:
            yield "<"
            index += 1


class _HtmlTree:
    """Builds a tree from HTML tokens, with the implied end tags README.md lists."""

    def __init__(self) -> None:
        self.root = Element("")
        self.stack = [self.root]

    def _close(self, wanted: frozenset[str], stops: frozenset[str]) -> None:
        for depth in range(len(self.stack) - 1, 0, -1):
            name = self.stack[depth].name
            if name in wanted:
                del self.stack[depth:]
                return
            if name in stops:
                return

    def start(self, tag: _Tag) -> None:
        element = Element(tag.name, tag.attributes)
        name = element.name
        if name in CLOSES_P:
            self._close(frozenset({"p"}), SCOPE)
        if name in IMPLIED:
            self._close(*IMPLIED[name])
        self.stack[-1].children.append(element)
        if name not in VOID:
            self.stack.append(element)

    def end(self, tag: _Tag) -> None:
        name = Element(tag.name).name
        if name == "br":
            self.start(_Tag("br", {}, end=False))
            return
        for depth in range(len(self.stack) - 1, 0, -1):
            if self.stack[depth].name == name:
                del self.stack[depth:]
                return


def read_html(text: str) -> Element:
    """Read an HTML page, already decoded, into a tree under a nameless root element."""
    tree = _HtmlTree()
    for token in _tokens(text):
        if isinstance(token, str):
            _append_text(tree.stack[-1], token)
        elif token.end:
            tree.end(token)
        else:
            tree.start(token)
    return tree.root


# From a tree to text.


@dataclass(frozen=True)
class Extraction:
    """The text of a tree, and what in it could not be written as text."""

    text: str
    """The paragraphs, joined by one empty line."""
    losses: tuple[str, ...]
    """The names of what could not be written as text, in the order met."""


def _collapse(pieces: list[str | None]) -> str:
    """Join a paragraph's pieces, None being a line break, with white space collapsed."""
    lines: list[str] = []
    current: list[str] = []
    for piece in [*pieces, None]:
        if piece is None:
            line = ASCII_WHITE_SPACE_RE.sub(" ", "".join(current)).strip(" ")
            if line:
                lines.append(line)
            current = []
        else:
            current.append(piece)
    return "\n".join(lines)


def _verbatim(pieces: list[str | None]) -> str:
    """Join a preformatted paragraph's pieces as they are, without blank lines at either end."""
    text = "".join("\n" if piece is None else piece for piece in pieces)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start, stop = 0, len(lines)
    while start < stop and not lines[start].strip(ASCII_WHITE_SPACE):
        start += 1
    while stop > start and not lines[stop - 1].strip(ASCII_WHITE_SPACE):
        stop -= 1
    return "\n".join(lines[start:stop])


def _inside(element: Element, kinds: frozenset[str], stops: frozenset[str]) -> Iterator[Element]:
    """Yield the elements of some kinds inside an element, without looking inside them or stops."""
    for child in element.elements():
        if child.name in kinds:
            yield child
        elif child.name not in stops:
            yield from _inside(child, kinds, stops)


class _Flattener:
    """Walks a tree in document order and gathers its paragraphs."""

    def __init__(self) -> None:
        self.paragraphs: list[str] = []
        self.pieces: list[str | None] = []
        self.losses: list[str] = []
        self.verbatim = False

    def end_paragraph(self) -> None:
        text = _verbatim(self.pieces) if self.verbatim else _collapse(self.pieces)
        self.pieces = []
        if text:
            self.paragraphs.append(text)

    def walk(self, node: Element | str) -> None:
        if isinstance(node, str):
            self.pieces.append(node)
            return
        name = node.name
        if name in SKIPPED:
            return
        if name in LOST:
            self.losses.append(name)
            return
        if name == "br":
            self.pieces.append(None)
            return
        if name == "table":
            self.end_paragraph()
            self.table(node)
            return
        block = name in BLOCK
        if block:
            self.end_paragraph()
        outer = self.verbatim
        self.verbatim = outer or name == "pre"
        for child in node.children:
            self.walk(child)
        if block:
            self.end_paragraph()
        self.verbatim = outer

    def inline(self, node: Element) -> str:
        """Return the text of an element on one line, with every boundary inside it a space."""
        pieces: list[str] = []
        self._gather(node, pieces)
        return ASCII_WHITE_SPACE_RE.sub(" ", "".join(pieces)).strip(" ")

    def _gather(self, node: Element, pieces: list[str]) -> None:
        for child in node.children:
            if isinstance(child, str):
                pieces.append(child)
            elif child.name in LOST:
                self.losses.append(child.name)
            elif child.name not in SKIPPED:
                spaced = child.name in BLOCK or child.name == "br"
                pieces.append(" " if spaced else "")
                self._gather(child, pieces)
                pieces.append(" " if spaced else "")

    def table(self, node: Element) -> None:
        used: set[int] = set()
        for caption in _inside(node, frozenset({"caption"}), CELLS | {"table", "tr"}):
            used.add(id(caption))
            text = self.inline(caption)
            if text:
                self.paragraphs.append(text)
        lines: list[str] = []
        for row in _inside(node, frozenset({"tr"}), CELLS | {"caption", "table"}):
            cells = list(_inside(row, CELLS, frozenset({"caption", "table", "tr"})))
            used.update(id(cell) for cell in cells)
            texts = [self.inline(cell) for cell in cells]
            if any(texts):
                lines.append("\t".join(texts))
        if lines:
            self.paragraphs.append("\n".join(lines))
        self._stray(node, used)

    def _stray(self, node: Element, used: set[int]) -> None:
        """Count as lost the text of a table that is in none of its captions and cells."""
        for child in node.children:
            if isinstance(child, str):
                if child.strip(ASCII_WHITE_SPACE):
                    self.losses.append("table")
            elif child.name in LOST:
                self.losses.append(child.name)
            elif id(child) not in used and child.name not in SKIPPED:
                self._stray(child, used)


def extract(root: Element) -> Extraction:
    """Return the text of an element and of everything inside it, as paragraphs."""
    flattener = _Flattener()
    flattener.walk(root)
    flattener.end_paragraph()
    return Extraction("\n\n".join(flattener.paragraphs), tuple(flattener.losses))


def extract_xml(data: bytes) -> Extraction:
    """Read an XML document and return the text of its document element.

    Raises:
        ExtractionError: the document cannot be read.
    """
    return extract(read_xml(data))


def extract_html(text: str) -> Extraction:
    """Read an HTML page, already decoded, and return its text."""
    return extract(read_html(text))

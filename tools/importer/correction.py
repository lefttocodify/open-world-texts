"""Spain's gazette: the wording that a correction of errors gives an article.

A correction of errors prints no whole article. It names a place, and says
«donde dice …; debe decir …»: the words printed there, and those that take
their place. This module reads a correction's item, and puts its changes into
the articles of the norm as the gazette first printed them, and changes
nothing else.

It decides nothing. An article whose correction says anything but «donde
dice …; debe decir …», or whose words are not found exactly once in the place
the correction names, gets no wording, and the result says why. README.md
gives the rules in words.
"""

from __future__ import annotations

import itertools
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text"))

import adapter
import boe
import boe_ids
import boe_item
import layout
import normalise

BREAK = "\n\n"
"""What stands between two paragraphs of a stored text."""
DASHES = "".join(map(chr, (0x2012, 0x2013, 0x2014, 0x2D)))
"""The dashes the agency writes after a number: figure, en and em dash, and the hyphen."""
ARTICLE_RE = re.compile(rf"(?:En el )?[Aa]rt[ií]culo (?P<number>[^.«»{DASHES}]+)\.[{DASHES}]\s*")
"""How a paragraph of a correction names an article, as in En el artículo siete, a full
stop, a dash, and Dos."""
CHANGE_RE = re.compile(
    r"(?P<place>[^«»]*?),? donde dice: «(?P<old>[^«»]+)»; debe decir: «(?P<new>[^«»]+)»[.:]?"
)
DOTS_RE = re.compile(r"^\s*(?:\.[.,]\.|…)\s*|\s*(?:\.[.,]\.|…)\s*$")
"""The dots of omission at an end of a quoted passage, which are the gazette's and no part of
the text. The agency's transcription has «.,.» for some of them, where the page prints dots."""
LINE_RE = re.compile(r"(?:[a-z]+ y )?[a-z]+ lineas?")
"""A line of the printed column, as in segunda y tercera líneas: a hint, which is not read."""
PARAGRAPH_RE = re.compile(r"(?P<ordinal>[a-z]+) parrafo")
SHORT = {"primer": "primero", "tercer": "tercero"}
"""An ordinal as it stands before párrafo, and the one the numbers in words give."""
LETTER_RE = re.compile(r"(?P<letter>ll|[a-zñ])\)")
SECTION_RE = re.compile(r"(?P<number>[^\W\d_]+)\. ")
"""How a section of an article starts, as in Uno. Serán Vocales…"""
ITEM_RE = re.compile(rf"(?P<ordinal>[^\W\d_]+)\.[{DASHES}]")
"""How an item of a section starts, as in Primero.—Cinco Magistrados…"""


@dataclass(frozen=True)
class Place:
    """Where in an article a change is, as the correction names it."""

    section: int | None = None
    """Dos. is 2; None for the whole article."""
    item: int | None = None
    """Primero. in a section is 1."""
    letter: str | None = None
    """e) in a section is e."""
    paragraph: int | None = None
    """Segundo párrafo of a section is 2, its opening paragraph being the first."""


@dataclass(frozen=True)
class Change:
    """One thing a correction says of an article."""

    words: str
    """The correction's own words."""
    place: Place | None
    """None where the place cannot be read."""
    old: str | None = None
    """What the article says, without the dots; None where the words are not «donde dice …»."""
    new: str | None = None


@dataclass(frozen=True)
class Edit:
    """A change found in an article's text: what is taken out, from where, and what is put in."""

    start: int
    end: int
    new: str


@dataclass(frozen=True)
class Corrected:
    """What a correction makes of one article."""

    provision: str
    title: str | None
    """The article's heading, without its label."""
    status: str
    """The status of its wording, as the cut of the norm's item gives it."""
    first: str
    """The text as the gazette first printed it."""
    text: str | None
    """The text with every change put in, or None where the words do not settle it."""
    changes: tuple[Change, ...]
    problems: tuple[str, ...]
    """Why the words do not settle the text, one for each change that does not; empty when
    they do."""


@dataclass(frozen=True)
class Reading:
    """What a correction of errors makes of a norm."""

    norm: str
    """The correction's identifier."""
    day: str
    """The day the gazette published it, from which the corrected wordings are held."""
    articles: tuple[Corrected, ...]
    ends: Mapping[str, adapter.Version] = field(default_factory=dict)
    """The marker of each article's first later change, by provision."""
    ends_why: Mapping[str, str] = field(default_factory=dict)
    """The remark on that change, by provision."""


def _dots(passage: str) -> str:
    """Return a quoted passage without the dots of omission and the spaces at its ends."""
    return DOTS_RE.sub("", passage).strip()


def _place(words: str, before: Place) -> Place | None:
    """Read the place a change names, after the place of the change before it in the article.

    A place that names a line only is in the place before it. None when a word
    of it is not known.
    """
    place = before
    folded = re.sub(r"\) ", "), ", boe_ids.fold(words))
    for part in (each.strip() for each in re.split(r"[.,]", folded)):
        if not part or LINE_RE.fullmatch(part):
            continue
        letter, paragraph = LETTER_RE.fullmatch(part), PARAGRAPH_RE.fullmatch(part)
        ordinal = re.fullmatch(boe_ids.ORDINAL, part) is not None
        number = paragraph["ordinal"] if paragraph else part
        value = boe_ids.word_value(SHORT.get(number, number))
        if letter:
            place = Place(place.section, place.item, letter["letter"])
        elif value is None:
            return None
        elif paragraph:
            place = Place(place.section, place.item, place.letter, value)
        elif ordinal:
            place = Place(place.section, value)
        else:
            place = Place(value)
    return place


def read(data: bytes) -> tuple[str, str, dict[str, list[Change]]]:
    """Read a correction's item: its identifier, its day, and what it says of each article.

    Articles are given by their level, such as articulo-7, in the item's order.

    Raises:
        boe_item.CutError: the page is no item, gives no day of publication,
            or has a paragraph after its first that is in no article.
    """
    item = boe_item._item(data)
    norm = boe._field(item.metadata, "identificador") or ""
    day = boe._day(boe._field(item.metadata, "fecha_publicacion"))
    if day is None:
        message = f"{norm}: the item gives no day of publication"
        raise boe_item.CutError(message)
    found: dict[str, list[Change]] = {}
    level, place = None, Place()
    paragraphs = item.text.elements() if item.text is not None else []
    for words in filter(None, map(boe_item._text_of, paragraphs)):
        rest = words
        if named := ARTICLE_RE.match(words):
            levels = boe_ids.numbers(f"Artículo {named['number']}")
            level = levels[0] if len(levels) == 1 else None
            place, rest = Place(), words[named.end() :]
        if level is None:
            if found or named:
                message = f"{norm}: no article can be read for «{words}»"
                raise boe_item.CutError(message)
            continue
        change = CHANGE_RE.fullmatch(rest)
        if change is None:
            found.setdefault(level, []).append(Change(words, None))
            continue
        where = _place(change["place"], place)
        place = where or place
        found.setdefault(level, []).append(
            Change(words, where, _dots(change["old"]), _dots(change["new"]))
        )
    return norm, day, found


def _scope(text: str, place: Place) -> tuple[int, int] | None:
    """Return where a place starts and ends in an article's text, or None when it is not there.

    A section runs from its number to the next section's, an item and a letter
    to the next of their kind or the section's end.
    """
    spans: list[tuple[int, int]] = []
    start = 0
    for paragraph in text.split(BREAK):
        spans.append((start, start + len(paragraph)))
        start += len(paragraph) + len(BREAK)

    def within(starts: list[int], wanted: int) -> list[tuple[int, int]]:
        """Return the paragraphs from a start, by its place in the list, up to the next."""
        after = starts[wanted + 1] if wanted + 1 < len(starts) else len(spans)
        return spans[starts[wanted] : after]

    if place.section is not None:
        starts: list[int] = []
        for index, (begin, end) in enumerate(spans):
            opened = SECTION_RE.match(text[begin:end])
            if opened and boe_ids.word_value(boe_ids.fold(opened["number"])) == len(starts) + 1:
                starts.append(index)
        if place.section > len(starts):
            return None
        spans = within(starts, place.section - 1)
    for wanted, pattern in ((place.item, ITEM_RE), (place.letter, LETTER_RE)):
        if wanted is None:
            continue
        labels = [(i, pattern.match(text[b:e])) for i, (b, e) in enumerate(spans)]
        opens = [
            (i, boe_ids.word_value(boe_ids.fold(m[1])) if pattern is ITEM_RE else m[1])
            for i, m in labels
            if m
        ]
        hits = [n for n, (_, label) in enumerate(opens) if label == wanted]
        if len(hits) != 1:
            return None
        spans = within([i for i, _ in opens], hits[0])
    if place.paragraph is not None:
        if not 0 < place.paragraph <= len(spans):
            return None
        spans = [spans[place.paragraph - 1]]
    return spans[0][0], spans[-1][1]


def _edit(text: str, change: Change) -> Edit | str:
    """Find a change in an article's text, or say why its words do not settle the text."""
    if change.old is None or change.new is None:
        return f"the correction says «{change.words}», which is not «donde dice …; debe decir …»"
    scope = _scope(text, change.place) if change.place is not None else None
    if scope is None:
        return f"the place that «{change.words}» names is not found in the article"
    count = text.count(change.old, *scope)
    if not change.old or count != 1:
        return f"«{change.old}» is found {count} times in the place the correction names, not once"
    if change.old.endswith(".") != change.new.endswith("."):
        return (
            f"only one of «{change.old}» and «{change.new}» ends with a full stop, "
            "and the correction does not say whether the article keeps its own"
        )
    start = text.index(change.old, *scope)
    return Edit(start, start + len(change.old), change.new)


def apply(text: str, changes: list[Change]) -> tuple[str | None, tuple[str, ...]]:
    """Put a correction's changes into an article's text, each found in the text as printed.

    Returns:
        The new text, or None, and each reason why the words do not settle it.
    """
    edits: list[Edit] = []
    problems: list[str] = []
    for change in changes:
        edit = _edit(text, change)
        if isinstance(edit, str):
            problems.append(edit)
        else:
            edits.append(edit)
    edits.sort(key=lambda each: each.start)
    if any(later.start < earlier.end for earlier, later in itertools.pairwise(edits)):
        problems.append("two changes of the correction reach the same words")
    if problems:
        return None, tuple(problems)
    for edit in reversed(edits):
        text = text[: edit.start] + edit.new + text[edit.end :]
    if normalise.normalise(text) != text:
        return None, ("the text with the changes is not in the stored form",)
    return text, ()


def correct(
    data: bytes, correction: bytes, retrieved: str, related: Mapping[str, bytes] | None = None
) -> Reading:
    """Give each article that a correction names its wording with the changes put in.

    Args:
        data: the norm's item, as fetched.
        correction: the correction's item, as fetched.
        retrieved: the day the norm's item was fetched, YYYY-MM-DD.
        related: the records of other norms that the cut of the norm's item
            reads, by norm, for the first later change of each article.

    Raises:
        boe_item.CutError: a page is no item, the norm's record does not list
            the correction, or it names an article the norm does not have.
    """
    norm, day, named = read(correction)
    first = boe_item.uncorrected(data, retrieved, related)
    if norm not in first.corrections:
        message = f"the record of {first.cut.norm.norm} lists no correction {norm}"
        raise boe_item.CutError(message)
    wordings = {
        version.provision.rsplit("/", 1)[-1]: version
        for version in reversed(first.cut.versions)
        if version.status != layout.NOT_HELD
    }
    articles: list[Corrected] = []
    for level, changes in named.items():
        wording = wordings.get(level)
        if wording is None:
            message = f"{norm} corrects {level}, of which the norm's item gives no wording"
            raise boe_item.CutError(message)
        text, problems = apply(wording.text, changes)
        articles.append(
            Corrected(
                wording.provision,
                wording.title,
                wording.status,
                wording.text,
                text,
                tuple(changes),
                problems,
            )
        )
    reached = {each.provision for each in articles}
    return Reading(
        norm,
        day,
        tuple(articles),
        {
            version.provision: version
            for version in first.cut.versions
            if version.provision in reached and version.status == layout.NOT_HELD
        },
        {
            item.provision: item.remark
            for item in first.cut.left_out
            if item.provision in reached and item.reason == "changed"
        },
    )

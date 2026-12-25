"""Provision ids for the norms of Cuba's official gazette, by the rule that contract 1 states.

schemas/README.md ("Provision ids from Cuba's gazette") gives the rule in
words, and schemas/vectors/cu-provision-ids.json its test vectors. The gazette
publishes its issues as PDF files, which no adapter reads, so for now the rule
names the provisions that a person imports by hand.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from boe_ids import ORDINAL, ORDINAL_TENS, ORDINAL_UNITS, ROMAN, SUFFIX, fold, word_value

HEADING = "heading"
PROVISION = "provision"
UNLABELLED = "unlabelled"
ANNEX = "annex"
KINDS = frozenset({HEADING, PROVISION, UNLABELLED, ANNEX})

DISPOSITIONS = {
    "general": "generales",
    "especial": "especiales",
    "transitoria": "transitorias",
    "final": "finales",
    "adicional": "adicionales",
    "complementaria": "complementarias",
    "derogatoria": "derogatorias",
}
"""The kinds of disposition the rule knows, in the singular, each with its plural."""

ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}

EDITION = r"(?:O|EX|EXE|ES|OS)"
OLDER_EDITION = rf"(?:{EDITION}|NA)"
"""An edition of an issue, or NA before the annual number of one whose masthead names none."""
REGISTERED_RE = re.compile(rf"GOC-[0-9]{{4}}-[0-9]+-{EDITION}[0-9]+")
"""The registration number that the gazette prints above a norm since 2016."""
YEAR_RE = re.compile(r"[1-9][0-9]{3}")
PAGE = r"P[1-9][0-9]*(?:-(?:[2-9]|[1-9][0-9]+))?"
"""The page of a norm with no number, or with a shared one, and its place among such on it."""
OLDER_RE = re.compile(
    rf"GO-[0-9]{{4}}-{OLDER_EDITION}[1-9][0-9]*-[A-Z]+(?:-[A-Z]+)*-(?:[1-9][0-9]*(?:-{PAGE})?|{PAGE})"
)
"""The identifier of a norm without a registration number: its issue, its kind, and its number
or its page. A Roman numeral before the number, as in VII-49, reads as a word of the kind."""
NUMERAL = rf"(?=[ivx]\b|[a-z]{{2}}){ROMAN}"
"""A Roman numeral. One letter alone is one only when it is i, v or x."""
TAIL = rf"(?: ?(?P<suffix>{SUFFIX})|(?! ?{SUFFIX}))(?![0-9a-z]|-[0-9a-z])"
"""What ends a number: its suffix, if any, then no letter or digit, nor a hyphen and one."""

ARTICLE_RE = re.compile(
    r"^articulo(?:s(?= [0-9]+\. (?!y )[a-z]))?\.?"
    rf"(?: ?(?P<digits>[0-9]+)| (?P<words>{ORDINAL}|{NUMERAL})){TAIL}"
)
"""An article's label. A full stop right after the word, a misprint, is not read, nor is the
plural of the word before one number, its full stop and the text of the article."""
GROUP_RE = re.compile(
    r"^disposicion(?:es)?\b(?: (?P<kind>[a-z]+)(?: y (?P<second>[a-z]+))?[^a-z0-9]*$)?"
)
DISPOSITION_RE = re.compile(
    rf"^disposicion (?P<kind>{'|'.join(DISPOSITIONS)})"
    rf"(?: (?P<number>{ORDINAL}){TAIL}|[^a-z0-9]*$)"
)
ORDINAL_RE = re.compile(rf"^(?P<number>{ORDINAL}){TAIL}")
ANNEX_RE = re.compile(
    r"^anexos?\b(?: (?:(?:n|no|nro|num|numero)\b\.? ?)?"
    rf"(?:(?P<number>[0-9]+|unic[oa]|{NUMERAL}){TAIL}|(?P<letter>[a-z])[^a-z0-9]*$))?"
)


@dataclass(frozen=True)
class Block:
    """A heading or a provision of a norm, as the rule reads it."""

    kind: str
    """heading; provision; unlabelled, for a provision that the gazette prints with no
    label; or annex, for the heading of an annex that has words of its own."""
    title: str
    """A heading's words, or the words that open a provision, its label first."""


def norm_level(number: str) -> str:
    """Return the first level of a norm's ids: its identifier, in lower case.

    Raises:
        ValueError: the number is neither of the form the gazette prints above a norm nor of
            the one the rule gives a norm without a registration number.
    """
    if REGISTERED_RE.fullmatch(number) is None and OLDER_RE.fullmatch(number) is None:
        message = f"{number!r} is not the identifier of a norm of Cuba's gazette"
        raise ValueError(message)
    return number.lower()


def value(number: str) -> int:
    """Return what a folded number is worth: in digits, an ordinal in words, or Roman numerals."""
    if number.isdigit():
        return int(number)
    words = word_value(number)
    if words is not None:
        return words
    digits = [ROMAN_VALUES[letter] for letter in number]
    return sum(-a if a < b else a for a, b in zip(digits, [*digits[1:], 0], strict=True))


def ordinal(number: str) -> str:
    """Return an ordinal in the one way an id writes it, such as decimoprimero for undecimo.

    It keeps the ending that the label gives it, o or a.
    """
    if number.startswith("unic"):
        return number
    tens = {worth // 10: stem for stem, worth in ORDINAL_TENS.items()}
    units = {worth: stem for stem, worth in ORDINAL_UNITS.items()}
    ten, unit = divmod(value(number), 10)
    if not unit:
        return tens[ten] + number[-1]
    joint = "" if not ten or units[unit].startswith("o") else "o"
    return tens.get(ten, "") + joint + units[unit] + number[-1]


def annex_name(title: str) -> str | None:
    """Return the name of the annex a heading opens, or None when it opens none."""
    match = ANNEX_RE.match(fold(title))
    if match is None:
        return None
    number, suffix, letter = match.group("number", "suffix", "letter")
    return _joined("anexo", _digits(number) if number else letter, suffix)


def group_kind(title: str) -> str | None:
    """Return the kind of disposition a heading opens: "" for one the rule does not know.

    A heading that joins two different kinds in the plural gives both, as in transitoria-y-final.
    Returns None when the heading is not one of dispositions.
    """
    match = GROUP_RE.match(fold(title))
    if match is None:
        return None
    named, second = match.group("kind", "second")
    if second:
        singular = {many: one for one, many in DISPOSITIONS.items()}
        if named == second or not {named, second} <= singular.keys():
            return ""
        return f"{singular[named]}-y-{singular[second]}"
    return next((one for one, many in DISPOSITIONS.items() if named in (one, many)), "")


def level(title: str, group: str | None) -> str | None:
    """Return the level of a provision by its label, or None when the rule cannot read it.

    Args:
        title: the words that open the provision, its label first.
        group: the kind of the last heading of dispositions before it, as group_kind gives
            it, or None when it comes after none.
    """
    folded = fold(title)
    if match := ARTICLE_RE.match(folded):
        number = match.group("digits") or match.group("words")
        return _joined("articulo", _digits(number), match.group("suffix"))
    if match := DISPOSITION_RE.match(folded):
        number = match.group("number")
        named = ordinal(number) if number else None
        return _joined("disposicion", match.group("kind"), named, match.group("suffix"))
    match = ORDINAL_RE.match(folded)
    if match is None:
        return None
    named = _joined(ordinal(match.group("number")), match.group("suffix"))
    if group is None or match.group("number").endswith("o"):
        return named
    return _joined("disposicion", group, named) if group else None


def name(number: str, blocks: Sequence[Block]) -> list[str | None]:
    """Name every provision of a norm as first published.

    Args:
        number: the norm's identifier: its registration number, such as GOC-2019-406-EX5, or,
            for a norm without one, the one the rule gives it, such as GO-2009-EX4-LEY-105.
        blocks: every heading, provision and annex of the norm, in the order it prints them.

    Returns:
        Each block's id, in the same order. It is None for a heading, for a provision whose
        label the rule cannot read, and for each of the provisions that would share an id.

    Raises:
        ValueError: the rule knows no such identifier, or no such kind of block.
    """
    norm = norm_level(number)
    given: list[str | None] = []
    annex, group = "", None
    for block in blocks:
        if block.kind not in KINDS:
            message = f"a block of kind {block.kind!r}"
            raise ValueError(message)
        named = None
        if block.kind in (PROVISION, UNLABELLED):
            named = "precepto" if block.kind == UNLABELLED else level(block.title, group)
            named = f"{annex}.{named}" if annex and named else named
        elif opened := annex_name(block.title):
            annex, group = opened, None
            named = annex if block.kind == ANNEX else None
        elif (kind := group_kind(block.title)) is not None:
            group = kind
        given.append(f"{norm}/{named}" if named else None)
    shared = Counter(given)
    return [None if shared[provision] > 1 else provision for provision in given]


def name_added(
    number: str, year: int, blocks: Sequence[Block], given: Collection[str]
) -> list[str | None]:
    """Name every provision that a later norm adds to a norm.

    Args:
        number: the identifier of the norm that the provisions are added to.
        year: the year in the identifier of the norm that adds them, or, when that norm has
            none, the year of the issue that first published it.
        blocks: what the later norm adds, with the headings that say how to read a label.
        given: every id that a provision of the norm was ever given, those of repealed and
            renumbered provisions included.

    Returns:
        Each block's id, in the same order. It is None where name gives None, and for a
        provision whose id with the year is taken too.

    Raises:
        ValueError: the rule knows no such identifier, no such kind of block or no such year.
    """
    if YEAR_RE.fullmatch(str(year)) is None:
        message = f"{year!r} is not a year of four digits"
        raise ValueError(message)
    added: list[str | None] = []
    for plain in name(number, blocks):
        named = f"{plain}-de-{year}" if plain in given else plain
        added.append(None if named in given else named)
    return added


def _digits(number: str) -> str:
    """Return the number of an article or an annex as an id writes it: in digits, or unico."""
    return number if number.startswith("unic") else str(value(number))


def _joined(*words: str | None) -> str:
    """Return words as one level, leaving out the ones that are missing."""
    return "-".join(word for word in words if word)

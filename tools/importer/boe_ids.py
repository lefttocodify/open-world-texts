"""Provision ids for Spain's consolidated texts, by the rule that contract 1 states.

schemas/README.md ("Provision ids from Spain's gazette") gives the rule in
words, and schemas/vectors/es-provision-ids.json its test vectors. The corpus
audit derives ids from the same raw copies by the same rule, so that what it
finds names a snapshot the mirror holds.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

HEADING = "heading"
PRECEPTO = "precepto"
ANNEX = "annex"
KINDS = frozenset({HEADING, PRECEPTO, ANNEX})

UNITS = {
    "uno": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
}
TEENS = {
    "diez": 10,
    "once": 11,
    "doce": 12,
    "trece": 13,
    "catorce": 14,
    "quince": 15,
    "dieciseis": 16,
    "diecisiete": 17,
    "dieciocho": 18,
    "diecinueve": 19,
    "veinte": 20,
    "veintiuno": 21,
    "veintidos": 22,
    "veintitres": 23,
    "veinticuatro": 24,
    "veinticinco": 25,
    "veintiseis": 26,
    "veintisiete": 27,
    "veintiocho": 28,
    "veintinueve": 29,
}
TENS = {
    "treinta": 30,
    "cuarenta": 40,
    "cincuenta": 50,
    "sesenta": 60,
    "setenta": 70,
    "ochenta": 80,
    "noventa": 90,
}
ORDINAL_UNITS = {
    "primer": 1,
    "segund": 2,
    "tercer": 3,
    "cuart": 4,
    "quint": 5,
    "sext": 6,
    "septim": 7,
    "octav": 8,
    "noven": 9,
}
"""Ordinals one to nine, without their ending: o in the masculine, a in the feminine."""

ORDINAL_TENS = {"decim": 10, "vigesim": 20, "trigesim": 30, "cuadragesim": 40, "quincuagesim": 50}
ORDINAL_TEENS = {"undecim": 11, "duodecim": 12}
SUFFIXES = ("bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "nonies", "decies")
PARTS = ("nuevo anexo", "anexo", "texto refundido", "reglamento", "estatuto")
RANGE_MAX = 50
"""The widest range of articles that carries every number in it."""

SIGNS = {
    ord("\N{MASCULINE ORDINAL INDICATOR}"): None,
    ord("\N{FEMININE ORDINAL INDICATOR}"): None,
    ord("\N{DEGREE SIGN}"): None,
}


def _either(words: Iterable[str]) -> str:
    """Return a pattern that matches any of the words, trying the longest first."""
    return "|".join(re.escape(word) for word in sorted(words, key=lambda word: (-len(word), word)))


SUFFIX = rf"(?:{_either(SUFFIXES)})\b"
CARDINAL = rf"(?:(?:{_either(TENS)})(?: y (?:{_either(UNITS)}))?|{_either([*TEENS, *UNITS])})\b"
_UNIT = _either(ORDINAL_UNITS)
_TEN = _either(ORDINAL_TENS)
ORDINAL = (
    rf"(?:(?:{_TEN})(?:[oa] ?(?:{_UNIT})|octav)[oa]"
    rf"|(?:{_TEN}|{_either(ORDINAL_TEENS)})[oa]|(?:{_UNIT})[oa]|unic[oa])\b"
)
ROMAN = (
    r"(?=[ivxlcdm]+\b)m{0,4}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})"
    r"(?<=[ivxlcdm])\b"
)
"""A Roman numeral: a whole word of at least one letter, in the usual order."""
NUMBER = rf"(?:[0-9]+(?:[-.][0-9]+)*|{CARDINAL}|{ORDINAL}|{ROMAN})(?: ?{SUFFIX})?"

ARTICLE_RE = re.compile(
    rf"^(?:articulos?|arts?\.?) (?P<first>{NUMBER})(?: (?P<joint>a|al|y) (?P<last>{NUMBER}))?"
)
DISPOSITION_RE = re.compile(
    rf"^disposicion\b(?: (?P<kind>adicional|transitoria|final|derogatoria)\b)?"
    rf"(?: (?P<number>{ORDINAL})(?: ?{SUFFIX})?)?"
)
ORDINAL_RE = re.compile(rf"^{ORDINAL}(?: ?{SUFFIX})?")
SECTION_RE = re.compile(r"^seccion (?P<number>[0-9]+)\b")
PART_RE = re.compile(rf"^(?P<part>{_either(PARTS)})s?\b(?: (?P<numeral>[ivxlcd]+|[0-9]+|unico)\b)?")
NUMBER_RE = re.compile(rf"(?P<base>.+?)(?: ?(?P<suffix>{SUFFIX}))?")
ORDINAL_VALUE_RE = re.compile(
    rf"(?:(?P<ten>{_TEN}|{_either(ORDINAL_TEENS)})[oa]?)? ?(?:(?P<unit>{_UNIT})[oa])?"
)


@dataclass(frozen=True)
class Block:
    """One block of a norm's text, as the rule reads it."""

    kind: str
    """heading, precepto (a block of kind precepto with a version) or annex."""
    title: str
    anchor: str = ""
    """The block's id in the page: the publisher's own anchor for it."""
    headings: tuple[str | None, ...] = ()
    """For a precepto: each version's heading, or None for a version without one."""


@dataclass(frozen=True)
class Named:
    """What the rule makes of one block."""

    part: str
    """The part the block is in, "" outside any part."""
    provision: str | None
    """The provision id, or None for a heading and for a block left out."""


def fold(text: str) -> str:
    """Return text as the rule reads it: case folded, signs and accents dropped, spaces single."""
    text = text.casefold().translate(SIGNS)
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(plain.split())


def slug(text: str) -> str:
    """Return folded text as a level: each run of characters but a-z and 0-9 one hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def word_value(words: str) -> int | None:
    """Return the value of a number in words, cardinal or ordinal, or None for other words."""
    for table in (UNITS, TEENS):
        if words in table:
            return table[words]
    tens, _, unit = words.partition(" y ")
    if tens in TENS and (not unit or unit in UNITS):
        return TENS[tens] + UNITS.get(unit, 0)
    match = re.fullmatch(ORDINAL, words)
    if match is None or words in ("unico", "unica"):
        return None
    parts = ORDINAL_VALUE_RE.fullmatch(words)
    if parts is None:
        return None
    ten = {**ORDINAL_TENS, **ORDINAL_TEENS}.get(parts.group("ten") or "", 0)
    return ten + ORDINAL_UNITS.get(parts.group("unit") or "", 0)


def article_number(number: str) -> str:
    """Return an article's number as a level: articulo-5-bis for 5 bis, articulo-4 for cuarto."""
    match = NUMBER_RE.fullmatch(number)
    base, suffix = (match.group("base"), match.group("suffix")) if match else (number, None)
    value = word_value(base)
    level = "articulo-" + (str(value) if value is not None else slug(base))
    return f"{level}-{suffix}" if suffix else level


def _range(first: str, last: str) -> list[str]:
    """Return the numbers from first to last when they differ in a last group of digits."""
    a, b = article_number(first), article_number(last)
    head_a, _, low = a.rpartition("-")
    head_b, _, high = b.rpartition("-")
    digits = head_a == head_b and low.isdigit() and high.isdigit()
    if digits and 0 < int(high) - int(low) <= RANGE_MAX:
        return [f"{head_a}-{n}" for n in range(int(low), int(high) + 1)]
    return [a, b]


def _articles(match: re.Match[str]) -> tuple[str, ...]:
    """Return the numbers of the articles a title names: one, two, or each of a range."""
    first = match.group("first").replace(".", "-")
    last, joint = match.group("last"), match.group("joint")
    if last is None:
        return (article_number(first),)
    last = last.replace(".", "-")
    if joint == "y":
        return (article_number(first), article_number(last))
    return tuple(_range(first, last))


def numbers(title: str) -> tuple[str, ...]:
    """Return the numbers a title or a heading carries, as levels: none when it reads none."""
    folded = fold(title)
    if match := ARTICLE_RE.match(folded):
        return _articles(match)
    match = DISPOSITION_RE.match(folded)
    if match and (match.group("kind") or match.group("number")):
        return (slug(match.group(0)),)
    if match := ORDINAL_RE.match(folded):
        return (slug(match.group(0)),)
    if match := SECTION_RE.match(folded):
        return (f"seccion-{match.group('number')}",)
    return ()


def part_name(title: str) -> str | None:
    """Return the name of the part a heading opens, or None when it opens none."""
    match = PART_RE.match(fold(title))
    if match is None:
        return None
    return slug(" ".join(word for word in match.group("part", "numeral") if word))


def anchor_level(anchor: str) -> str:
    """Return the level a block's anchor gives: precepto for a block without one."""
    return slug(fold(anchor)) or "precepto"


@dataclass(frozen=True)
class _Precepto:
    index: int
    part: str
    anchor: str
    label: tuple[str, ...]
    carried: tuple[str, ...]


def _read(blocks: Sequence[Block]) -> tuple[list[str], list[_Precepto]]:
    """Return the part of each block, and what each precepto's title and headings carry."""
    parts: list[str] = []
    preceptos: list[_Precepto] = []
    part = ""
    for index, block in enumerate(blocks):
        if block.kind not in KINDS:
            message = f"a block of kind {block.kind!r}"
            raise ValueError(message)
        if block.kind != PRECEPTO:
            part = part_name(block.title) or part
        parts.append(part)
        if block.kind == PRECEPTO:
            label = numbers(block.title)
            carried = label + tuple(
                number
                for heading in block.headings
                for number in ((numbers(heading) if heading is not None else ()) or label)
            )
            preceptos.append(_Precepto(index, part, block.anchor, label, carried))
    return parts, preceptos


def _levels(preceptos: Sequence[_Precepto]) -> dict[int, str]:
    """Return each precepto's level by rules 1 to 4."""
    where: defaultdict[str, set[str]] = defaultdict(set)
    for precepto in preceptos:
        for number in precepto.carried:
            where[number].add(precepto.part)
    levels: dict[int, str] = {}
    for precepto in preceptos:
        part = precepto.part
        label = [f"{part}.{n}" if part and where[n] - {part} else n for n in precepto.label]
        if len(label) == 1:
            levels[precepto.index] = label[0]
        elif label:
            levels[precepto.index] = f"{label[0]}-a-{label[-1].rsplit('-', 1)[-1]}"
        else:
            levels[precepto.index] = anchor_level(precepto.anchor)
    return levels


def _settle(
    norm: str, first: dict[int, str], blocks: Sequence[Block], remarks: list[str]
) -> dict[int, str | None]:
    """Apply rule 5: blocks that share an id take their anchors; any still shared are left out."""
    shared = Counter(first.values())
    given = dict(first)
    for provision in sorted(provision for provision, count in shared.items() if count > 1):
        same = [index for index, named in first.items() if named == provision]
        anchors = ", ".join(blocks[index].anchor or "?" for index in same)
        remarks.append(f"blocks {anchors} would all be {provision}; each is named by its anchor")
        for index in same:
            given[index] = f"{norm.lower()}/{anchor_level(blocks[index].anchor)}"
    return _left_out(given, Counter(given.values()), blocks, remarks)


def _left_out(
    given: dict[int, str], every: Counter[str], blocks: Sequence[Block], remarks: list[str]
) -> dict[int, str | None]:
    """Leave out every block whose id another block still has, with a remark for each id."""
    final: dict[int, str | None] = dict(given)
    for provision in sorted(provision for provision in set(given.values()) if every[provision] > 1):
        same = [index for index, named in given.items() if named == provision]
        anchors = ", ".join(blocks[index].anchor or "?" for index in same)
        remarks.append(f"blocks {anchors} would still be {provision}; none is cut")
        for index in same:
            final[index] = None
    return final


def _annexes(
    norm: str, blocks: Sequence[Block], ids: dict[int, str | None], remarks: list[str]
) -> dict[int, str | None]:
    """Name the annexes: each by its title, or by its anchor where its title's id is taken."""
    first = {
        index: f"{norm.lower()}/{slug(fold(block.title)) or anchor_level(block.anchor)}"
        for index, block in enumerate(blocks)
        if block.kind == ANNEX
    }
    taken = Counter(provision for provision in ids.values() if provision is not None)
    clashing = Counter(first.values())
    given = dict(first)
    for index, provision in first.items():
        if taken[provision] or clashing[provision] > 1:
            anchor = blocks[index].anchor
            remarks.append(f"annex {anchor or '?'} would be {provision}; named by its anchor")
            given[index] = f"{norm.lower()}/{anchor_level(anchor)}"
    return _left_out(given, taken + Counter(given.values()), blocks, remarks)


def name(norm: str, blocks: Sequence[Block]) -> tuple[list[Named], list[str]]:
    """Name every block of a norm's text, in the order of the page.

    Args:
        norm: the norm's identifier, such as BOE-A-1981-12774.
        blocks: every heading, every precepto with a version, and every annex.

    Returns:
        What each block is, in the same order, and the remarks the rule made.

    Raises:
        ValueError: a block of a kind the rule does not know.
    """
    remarks: list[str] = []
    parts, preceptos = _read(blocks)
    first = {index: f"{norm.lower()}/{level}" for index, level in _levels(preceptos).items()}
    ids = _settle(norm, first, blocks, remarks)
    ids.update(_annexes(norm, blocks, ids, remarks))
    return [Named(parts[index], ids.get(index)) for index in range(len(blocks))], remarks

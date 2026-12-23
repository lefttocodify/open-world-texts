"""Spain's official gazette, the Boletín Oficial del Estado: a norm as first published.

Written for the XML that the agency serves for each item of the gazette, at
/diario_boe/xml.php?id=<id>, and checked against the items it serves.
README.md gives the rules in words.

An item is <documento>, whose fecha_actualizacion is when the agency last
updated it, with <metadatos>, what the agency says about the norm, as for a
consolidated text; <analisis>, with the norm's record of references to
earlier norms (anteriores) and to later ones (posteriores), each with the
other norm's identifier, a kind (palabra) and words (texto); and <texto>, the
text as the gazette first published it: paragraphs, each with a class, and
tables.

The item holds one wording of each provision, the one the gazette first
published. The import holds it from the norm's first day until the first
later change that the norm's record lists for the provision, where a marker
begins. A correction of errors marks what it corrects from the first day.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text"))

import adapter
import boe
import boe_ids
import extract
import layout
import normalise

SITE = boe.SITE
ITEM_PATH = "/diario_boe/xml.php"
LANGUAGE = "es"
UPDATED_RE = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})([0-9]{2})([0-9]{2})([0-9]{2})")

HEADING_CLASS = "articulo"
"""The class of a provision's heading: Artículo primero., or Primera. under dispositions."""
GROUP_CLASS = "capitulo"
"""The class of a heading such as DISPOSICIONES FINALES, or of a single DISPOSICIÓN TRANSITORIA."""
OUTLINE_CLASSES = {
    "libro_num": "libro",
    "libro": "libro",
    "titulo_num": "titulo",
    "titulo": "titulo",
    "capitulo_num": "capitulo",
    "seccion": "seccion",
    "subseccion": "subseccion",
}
"""Classes of a heading that opens a book, a title, a chapter, a section or a subsection."""
NAME_CLASSES = frozenset({"libro_tit", "titulo_tit", "capitulo_tit"})
"""Classes of the name of a book, a title or a chapter, under its heading."""
HEADING_CLASSES = frozenset({HEADING_CLASS, GROUP_CLASS, *OUTLINE_CLASSES, *NAME_CLASSES})
"""Classes of the norm's own headings: a provision's, a part's and its name, and dispositions'."""
SIGNATURE_CLASSES = frozenset({"firma_rey", "firma_ministro"})
TEXT_CLASSES = frozenset(
    {
        "parrafo",
        "parrafo_2",
        "parrafo_3",
        "centro_redonda",
        "centro_cursiva",
        "centro_negrita",
        "sangrado",
        "sangrado_2",
        "sangrado_articulo",
        "cita",
        "cita_con_pleca",
    }
)
"""Classes of a paragraph of a provision's text. A norm that amends another prints the wording
it gives in the indented classes sangrado, sangrado_2 and sangrado_articulo, and a note of its
own under a table, such as one that starts (*) or (1), in cita or cita_con_pleca: an item holds
the gazette's text, with no note of the agency's."""
QUOTE_CLASSES = boe.QUOTE_CLASSES
"""Classes of a <blockquote> of a provision's text: sangrado, in which a later item prints the
wording a norm gives another, its headings included."""
TAG_RE = re.compile(r"\[(?P<tag>[a-z]+)\]")
TAGS = frozenset({"precepto", "encabezado", "ignorar"})
"""The agency's tags, which some items put at the start of a paragraph, and which are not the
text: [precepto] marks a provision's heading, [encabezado] the heading of a part or of
dispositions, and [ignorar] a paragraph that looks like a heading and is not one, such as a
heading that an amendment quotes."""
OPENS = "«"
CLOSES = "»"
"""The marks that open and close a quotation, such as the wording an amendment gives. The
gazette does not always balance them: a quotation is sometimes never closed, or closed twice."""
CLOSING_RE = re.compile(
    r"dad[oa] en |por tanto,?$|mando a todos |palacio\b|asi lo dispongo\b|lo que comunico\b"
)
"""How the closing formula's first paragraph starts, folded: Dado en Madrid a…, Por tanto,…"""
LEVELS = ("libro", "titulo", "capitulo", "seccion", "subseccion")
"""The parts of a norm, from the largest; a heading of one closes every smaller one."""
GROUP_RE = re.compile(
    r"disposicion(?P<plural>es)? (?P<kind>adicional|transitoria|final|derogatoria)(?:e?s)?"
    r"(?: (?P<only>unica))?\.?$"
)
PART_HEADING_RE = re.compile(
    rf"(?P<level>{'|'.join(LEVELS)}) (?P<numeral>[a-z0-9]+)(?: (?P<suffix>{boe_ids.SUFFIX}))?"
)

CORRECTION = "correction"
NO_CHANGE = "no change"
ADDITION = "addition"
CHANGE = "change"
NO_CHANGE_KINDS = frozenset(
    {"se dicta de conformidad", "de conformidad", "se desarrolla", "desarrolla", "cita"}
)
"""Kinds of reference that change no wording: a norm made under this one, or one it cites."""
ADDITION_KINDS = frozenset({"se anade", "anade"})
DECLARED_CHANGE = ("inconstitucional", "nulidad", "nulo", "nula", "anula")
DECLARED_NO_CHANGE = ("de aplicacion", "desestim", "constitucional")
"""What a ruling or declaration («SE DECLARA») says when it changes no wording: the norm is
applied, or a challenge is dismissed, or the provision is upheld. Read after DECLARED_CHANGE."""
CLAUSE_RE = re.compile(r"\bSE(?: [A-ZÁÉÍÓÚÑ]{2,})+\b")
"""A kind of change in capitals within a reference's words, as in «… y SE AÑADE los arts. …»."""

MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
_MONTH = "|".join(MONTHS)
DATE_RE = re.compile(rf"\b([0-9]{{1,2}}) de ({_MONTH})(?: de ([0-9]{{4}}))?\b")
EFFECT_RE = re.compile(
    rf"\bcon efectos?(?: desde)?(?: el)?(?: de)?(?: dia)? ([0-9]{{1,2}}) de ({_MONTH})"
    rf"(?: de ([0-9]{{4}}))?\b"
)
NUMBERED_RE = re.compile(r"\b[0-9]+ ?/ ?([0-9]{4})\b")
GROUNDS_RE = re.compile(r"\bf\. ?j\. ?[0-9]+|\bfj [0-9]+|\bfundamentos? juridicos? [0-9]+")
"""A ground of a judgment, as in «en el sentido del F.J.9»: its number names no provision."""
RANK_WORDS = (
    r"real decreto(?:-ley| legislativo)?|decreto(?:-ley| legislativo| foral)?"
    r"|ley(?: organica| foral)?|orden(?: ministerial)?|resolucion|reglamento|acuerdo"
    r"|sentencia|auto|instrumento|circular|instruccion|real orden"
)
CITATION_RE = re.compile(
    rf"\b(?:{RANK_WORDS})\b(?: (?:n\. ?|num\. ?)?[0-9]+ ?/ ?[0-9]{{4}})?"
    rf"(?:,? de [0-9]{{1,2}} de (?:{_MONTH})(?: de [0-9]{{4}})?)"
    rf"|\b(?:{RANK_WORDS})\b (?:n\. ?|num\. ?)?[0-9]+ ?/ ?[0-9]{{4}}"
)
"""Another norm, cited: its rank, its number and the day it was made, as in Ley 39/1974, de
28 de noviembre, or Reglamento de 3 de mayo de 1994. Its numbers name no provision."""
WHOLE_RE = re.compile(
    r"\b(?:determinados (?:preceptos|articulos)|(?:en )?cuanto se opong|lo que se opong"
    r"|excepto|salvo|(?:el|la|los|las) (?:reglamento|ley|codigo|texto|estatuto|decreto|norma"
    r"|real decreto|disposicion)(?:es|s)?\b(?! (?:adicional|transitoria|final|derogatoria)))"
)
"""Words that give a change the whole norm's reach: «determinados preceptos», «en cuanto se
oponga», «excepto …», or the norm named as a whole, as in «SE MODIFICA el Reglamento»."""
SOME_RE = re.compile(r"\blo indicado\b")
"""«lo indicado»: a part of what follows it, or of the whole norm when nothing follows."""
ARTICLE_WORDS = frozenset({"art", "arts", "articulo", "articulos"})
PART_WORDS = frozenset(LEVELS)
SUBPART_WORDS = frozenset(
    {
        "apartado",
        "apartados",
        "parrafo",
        "parrafos",
        "num",
        "nums",
        "numero",
        "numeros",
        "punto",
        "puntos",
        "letra",
        "letras",
        "regla",
        "reglas",
        "inciso",
        "incisos",
        "subapartado",
        "subapartados",
        "ordinal",
        "ordinales",
        "rubrica",
        "denominacion",
    }
)
"""Words that name a part of an article, whose numbers name no other article."""
JOINS = frozenset({"y", "e", ",", "a", "al"})
TOKEN_RE = re.compile(r"[a-z]+|[0-9]+(?:\.[0-9]+)*|\S")
DISPOSITION_KINDS = frozenset({"adicional", "transitoria", "final", "derogatoria"})
DISPOSITION_LEVEL_RE = re.compile(
    rf"disposicion-(?P<kind>{'|'.join(sorted(DISPOSITION_KINDS))})-(?P<number>[a-z0-9-]+?)"
    rf"(?:-(?P<suffix>{'|'.join(boe_ids.SUFFIXES)}))?"
)


class CutError(ValueError):
    """A page that is not an item of the gazette."""


def norm_url(norm: str) -> str:
    """Return the link of a norm's item in the gazette.

    Raises:
        CutError: the identifier is not one the gazette gives.
    """
    if boe.ID_RE.fullmatch(norm) is None:
        message = f"'{norm}' is not an identifier of the gazette, such as BOE-A-1980-720"
        raise CutError(message)
    return f"{SITE}{ITEM_PATH}?id={norm}"


def norm_from_link(url: str) -> str | None:
    """Return the norm a link to a gazette item's XML is about, or None for any other link."""
    parts = urlsplit(url)
    if parts.path != ITEM_PATH:
        return None
    candidate = parse_qs(parts.query).get("id", [""])[0]
    return candidate if boe.ID_RE.fullmatch(candidate) else None


@dataclass(frozen=True)
class _Item:
    """An item of the gazette, read."""

    root: extract.Element
    metadata: extract.Element
    text: extract.Element | None


def _item(data: bytes) -> _Item:
    """Read an item of the gazette.

    Raises:
        CutError: the bytes are not XML, or not an item, such as the agency's
            answer <error> for an identifier it does not know.
    """
    try:
        root = extract.read_xml(data)
    except extract.ExtractionError as error:
        raise CutError(str(error)) from error
    metadata = root.first("metadatos")
    if root.tag != "documento" or metadata is None:
        found = root.first("descripcion")
        said = f": {found.text().strip()}" if found is not None else ""
        message = f"not an item of the gazette{said}"
        raise CutError(message)
    return _Item(root, metadata, root.first("texto"))


def _updated(root: extract.Element) -> str | None:
    """Return the day of the agency's last update of the item, from its fecha_actualizacion."""
    match = UPDATED_RE.fullmatch(root.attributes.get("fecha_actualizacion", "").strip())
    if match is None:
        return None
    day = "-".join(match.groups()[:3])
    return day if layout.is_date(day) else None


def _norm(item: _Item, retrieved: str, problems: list[str]) -> adapter.Norm:
    """Read what the agency says about the norm, on the scale of contract 1."""
    metadata = item.metadata
    identifier = boe._field(metadata, "identificador") or ""
    if boe.ID_RE.fullmatch(identifier) is None:
        message = f"the item names no norm the gazette identifies: {identifier!r}"
        raise CutError(message)
    title = boe._field(metadata, "titulo")
    if title is None:
        message = f"{identifier}: the item gives the norm no title"
        raise CutError(message)
    rank_field = metadata.first("rango")
    code = rank_field.attributes.get("codigo", "") if rank_field is not None else ""
    rank = boe.RANKS.get(code, "other")
    if code not in boe.RANKS:
        name = rank_field.text().strip() if rank_field is not None else ""
        problems.append(f"rank code {code!r} ({name}) is not in the adapter's table; rank other")
    first_day = boe._day(boe._field(metadata, "fecha_vigencia"))
    if boe._field(metadata, "judicialmente_anulada") == "S":
        status, ended = "annulled", boe._day(boe._field(metadata, "fecha_anulacion"))
    elif boe._field(metadata, "estatus_derogacion") == "S":
        status, ended = "repealed", boe._day(boe._field(metadata, "fecha_derogacion"))
    elif boe._field(metadata, "vigencia_agotada") == "S":
        status, ended = "spent", None
    elif first_day is not None and first_day > retrieved:
        status, ended = "not-yet-in-force", None
    else:
        status, ended = "in-force", None
    return adapter.Norm(
        norm=identifier,
        title=title,
        rank=rank,
        dated=boe._day(boe._field(metadata, "fecha_disposicion")),
        published=boe._day(boe._field(metadata, "fecha_publicacion")),
        in_force_from=first_day,
        ended=ended,
        updated=_updated(item.root),
        status=status,
    )


def read_norm(data: bytes, retrieved: str) -> tuple[adapter.Norm, tuple[str, ...]]:
    """Read what an item says about the whole norm, without cutting its text.

    Raises:
        CutError: the page is not an item of the gazette.
    """
    problems: list[str] = []
    return _norm(_item(data), retrieved, problems), tuple(problems)


def _numeral(word: str) -> str | None:
    """Return a part's number as the rule compares it: 3 for III, tercero or 3; or None."""
    if word.isdigit():
        return str(int(word))
    if word in ("unico", "unica"):
        return "unico"
    if word == "preliminar":
        return word
    if re.fullmatch(boe_ids.ROMAN, word):
        values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
        total = 0
        for index, letter in enumerate(word):
            amount = values[letter]
            following = values[word[index + 1]] if index + 1 < len(word) else 0
            total += -amount if amount < following else amount
        return str(total)
    value = boe_ids.word_value(word)
    return str(value) if value is not None else None


def _text_of(element: extract.Element) -> str:
    """Return an element's text in the matching form: one line, single spaces."""
    return normalise.match_form(extract.extract(element).text)


def _untagged(element: extract.Element) -> tuple[str | None, extract.Element]:
    """Return the agency's tag at the start of an element's text, and the element without it.

    The tag is the first thing in the text, such as [precepto] in
    <p class="articulo">[precepto]Primera. Seguimiento de objetivos.</p>; an
    element without one comes back as it is, with None.
    """
    children = list(element.children)
    for place, child in enumerate(children):
        if isinstance(child, str):
            if not child.strip():
                continue
            found = TAG_RE.match(child.lstrip())
            if found is None:
                return None, element
            rest = child.lstrip()[found.end() :]
            children[place : place + 1] = [rest] if rest else []
            return found["tag"], extract.Element(element.tag, dict(element.attributes), children)
        tag, inner = _untagged(child)
        if tag is None:
            return None, element
        children[place] = inner
        return tag, extract.Element(element.tag, dict(element.attributes), children)
    return None, element


def _quotations(words: str) -> int:
    """Return how many quotations a paragraph's words open and leave open, or close if negative."""
    return words.count(OPENS) - words.count(CLOSES)


@dataclass
class _Block:
    """One provision of the item's text, as read before it is named."""

    title: str
    """Its title as the id rule reads it, such as Artículo primero or Disposición final primera."""
    heading: str
    """Its heading as the gazette printed it, such as Artículo primero. or Primera."""
    parts: tuple[tuple[str, str | None], ...]
    """The parts it is in, each a level and its number, from the largest."""
    elements: list[extract.Element] = field(default_factory=list)
    unknown: str | None = None
    """Why its text cannot be cut, as its remark says after «holds»: a paragraph of a class or
    a tag the adapter does not know; None when it can."""


@dataclass
class _Text:
    """The item's text, read into provisions, with what is not one."""

    blocks: list[_Block]
    headings: list[tuple[int, str]]
    """Each heading of a part, with the number of blocks before it, for the id rule."""
    not_provisions: Counter[str]
    outside: list[str]
    """Text that is in no provision and is neither preamble nor closing, in words."""


def _group(folded: str) -> tuple[str, bool, bool] | None:
    """Read a heading of dispositions: its kind, whether it is plural, and whether it says única."""
    match = GROUP_RE.fullmatch(folded)
    if match is None:
        return None
    return match["kind"], bool(match["plural"]), bool(match["only"])


@dataclass
class _Reading:
    """What the reading of an item's text has found so far, paragraph by paragraph."""

    children: list[extract.Element]
    blocks: list[_Block] = field(default_factory=list)
    headings: list[tuple[int, str]] = field(default_factory=list)
    not_provisions: Counter[str] = field(default_factory=Counter)
    outside: list[str] = field(default_factory=list)
    parts: dict[str, str | None] = field(default_factory=dict)
    kind: str | None = None
    """The kind of the dispositions under the last heading of dispositions, such as final."""
    current: _Block | None = None
    quoting: int = 0
    """How many quotations the current provision has opened by the gazette's marks and not yet
    closed, never fewer than none."""
    follows_quoted: bool = False
    """Whether the paragraph before was read as quoted text."""
    started: bool = False
    closed: bool = False
    after: list[str] = field(default_factory=list)
    """The paragraphs after the closing formula and the signatures that are neither."""

    def close(self) -> None:
        """End the current provision, and any quotation it leaves open."""
        self.current = None
        self.quoting = 0

    def closing(self, element: extract.Element, css: str, folded: str, words: str) -> bool:
        """Read a paragraph of the closing formula or a signature; say whether it was one."""
        if self.closed or css in SIGNATURE_CLASSES:
            self.closed = True
            self.close()
            if css in SIGNATURE_CLASSES or CLOSING_RE.match(folded):
                self.not_provisions["cierre"] += 1
            else:
                self.after.append(words)
            return True
        if not (self.started and element.name == "p" and css in TEXT_CLASSES):
            return False
        if not CLOSING_RE.match(folded):
            return False
        self.closed = True
        self.close()
        self.not_provisions["cierre"] += 1
        return True

    def quoted(self, element: extract.Element, css: str, tag: str | None, words: str) -> bool:
        """Read a paragraph of quoted text, whatever its class; say whether it was one.

        A paragraph is quoted text when the agency tags it [ignorar], or when
        it opens a quotation itself, as «Sección 4.ª Incompatibilidad de las
        prestaciones does: its class then gives the structure of the text
        quoted, and does not make it a heading. So is the name of a part that
        follows quoted text, such as Equidad y compensación de las
        desigualdades en educación under «CAPÍTULO II; and a paragraph of a
        class that is none of the norm's headings, such as the name of an
        annex an amendment quotes, while a quotation the provision opened is
        still open. A paragraph the agency tags [precepto] or [encabezado] is
        never quoted.
        """
        opens = tag == "ignorar" or words[:1] == OPENS
        named = css in NAME_CLASSES and self.follows_quoted
        within = self.current is not None and self.quoting > 0 and css not in HEADING_CLASSES
        quoted = tag not in ("precepto", "encabezado") and (opens or named or within)
        self.follows_quoted = quoted
        if quoted:
            self.text(element, css, words, tag, quoted=True)
        return quoted

    def heading(self, css: str, folded: str, words: str) -> bool:
        """Read the heading or the name of a book, a title, a chapter or a section."""
        level = OUTLINE_CLASSES.get(css)
        if css == GROUP_CLASS and _group(folded) is None and folded.startswith("capitulo"):
            level = "capitulo"
        if level is None and css not in NAME_CLASSES:
            return False
        self.started = True
        self.close()
        self.not_provisions["encabezado"] += 1
        if level is not None:
            match = PART_HEADING_RE.match(folded)
            number = _numeral(match["numeral"]) if match else None
            if number is not None and match and match["suffix"]:
                number = f"{number}-{match['suffix']}"
            cut = LEVELS.index(level)
            self.parts = {name: self.parts.get(name) for name in LEVELS[:cut]} | {level: number}
            self.kind = None
            self.headings.append((len(self.blocks), words))
        return True

    def group(self, place: int, element: extract.Element, folded: str, words: str) -> bool:
        """Read a heading of dispositions, or a single disposition; say whether it was one."""
        css = element.attributes.get("class", "")
        group = _group(folded) if css == GROUP_CLASS else None
        if group is None:
            return False
        self.started = True
        self.close()
        self.kind, plural, only = group
        self.parts = {}
        following = next((later for later in self.children[place + 1 :] if _text_of(later)), None)
        if plural or (following is not None and following.attributes.get("class") == HEADING_CLASS):
            self.not_provisions["encabezado"] += 1
            self.headings.append((len(self.blocks), words))
            return True
        title = f"Disposición {self.kind}" + (" única" if only else "")
        self.current = _Block(title, words, (), [element])
        self.blocks.append(self.current)
        return True

    def provision(self, element: extract.Element, css: str, words: str) -> bool:
        """Open a provision at its heading, a paragraph of class articulo; say whether it was."""
        if css != HEADING_CLASS:
            return False
        self.started = True
        self.close()
        label = words.rstrip(" .")
        ordinal = boe_ids.ORDINAL_RE.match(boe_ids.fold(label))
        title = f"Disposición {self.kind} {ordinal.group(0)}" if self.kind and ordinal else label
        self.current = _Block(title, words, tuple(self.parts.items()), [element])
        self.blocks.append(self.current)
        return True

    def text(
        self,
        element: extract.Element,
        css: str,
        words: str,
        tag: str | None = None,
        *,
        quoted: bool = False,
    ) -> None:
        """Add a paragraph, a table or a quoted passage to the provision it is in, or count it.

        A quoted paragraph is text whatever its class, which prints the
        structure of the text quoted, such as an article's heading.
        """
        if not self.started:
            self.not_provisions["preambulo"] += 1
            return
        if self.current is None:
            self.outside.append(f"outside any provision: {words[:80]}")
            return
        self.current.elements.append(element)
        self.quoting = max(0, self.quoting + _quotations(words))
        unknown = None
        if tag is not None and tag not in TAGS:
            unknown = f"the tag [{tag}]"
        elif tag in ("precepto", "encabezado"):
            unknown = f"a paragraph tagged [{tag}] that is not a heading"
        elif element.name == "blockquote" and css not in QUOTE_CLASSES:
            unknown = f"a <blockquote> of class {css!r}" if css else "a <blockquote>"
        elif element.name == "p" and not quoted and css not in TEXT_CLASSES:
            unknown = f"a p of class {css!r}"
        elif element.name not in ("p", "table", "blockquote"):
            unknown = f"a <{element.name}>"
        if unknown is not None and self.current.unknown is None:
            self.current.unknown = f"{unknown}, which the adapter does not know"


def _read_text(text: extract.Element | None) -> _Text:
    """Read the item's text into provisions, in order.

    Before the first heading is the preamble; from the closing formula, such
    as Dado en Madrid a…, or the first signature, is the closing. Between them,
    a paragraph of class articulo opens a provision, and a heading of a part
    closes it; a heading of dispositions, such as DISPOSICIONES FINALES, gives
    the kind of the provisions under it, so that Primera. under it is the
    Disposición final primera, and a single DISPOSICIÓN TRANSITORIA with no
    such paragraph under it opens a provision of its own.

    The text a provision quotes, such as the wording an amendment gives
    another norm, is its text: the indented paragraphs it is printed in, a
    <blockquote class="sangrado">, and a paragraph that opens a quotation,
    whatever its class. The agency's tags at the start of a paragraph are
    read and left out of the text: [ignorar] marks a paragraph that is not a
    heading, and [precepto] and [encabezado] one that is. A paragraph of a
    heading's class is a heading of the norm unless it opens a quotation, is
    tagged [ignorar], or is the name of a part that follows quoted text; so it
    is even where the gazette's marks leave a quotation open before it, since
    they are not always balanced.
    """
    reading = _Reading(list(text.elements()) if text is not None else [])
    for place, tagged in enumerate(reading.children):
        tag, element = _untagged(tagged)
        css = element.attributes.get("class", "")
        words = _text_of(element)
        folded = boe_ids.fold(words)
        if not folded and element.name != "table":
            continue
        if (
            reading.closing(element, css, folded, words)
            or reading.quoted(element, css, tag, words)
            or reading.heading(css, folded, words)
            or reading.group(place, element, folded, words)
            or reading.provision(element, css, words)
        ):
            continue
        reading.text(element, css, words, tag)
    reading.close()
    outside = list(reading.outside)
    if reading.after:
        outside.append(
            f"the text goes on after the closing formula and the signatures, "
            f"{len(reading.after)} paragraphs from «{reading.after[0][:60]}»"
        )
    return _Text(reading.blocks, reading.headings, reading.not_provisions, outside)


@dataclass(frozen=True)
class _Named:
    """What a reference's words name: the whole norm, or provisions and parts."""

    whole: bool
    articles: tuple[tuple[str, ...], ...] = ()
    """Each article named, as the ids it may have, the most precise first: 65.2 is article
    65's paragraph 2, or an article numbered 65.2."""
    dispositions: tuple[str, ...] = ()
    """Each disposition named, as the start of its level: disposicion-final-primera, or
    disposicion-transitoria for every transitory disposition when it names no ordinal."""
    parts: tuple[tuple[tuple[str, str], ...], ...] = ()
    """Each part named, as its levels and numbers: capítulo III del título VI is
    (("capitulo", "3"), ("titulo", "6"))."""
    unread: tuple[str, ...] = ()
    """Numbers the words give that the reading cannot place."""

    @property
    def empty(self) -> bool:
        """Say whether the words name nothing."""
        return not (self.whole or self.articles or self.dispositions or self.parts or self.unread)


def _plain(words: str) -> str:
    """Return a reference's words folded, without the norms, days and judgment grounds they give."""
    folded = boe_ids.fold(words)
    folded = GROUNDS_RE.sub(" ", folded)
    folded = EFFECT_RE.sub(" ", folded)
    folded = CITATION_RE.sub(" ", folded)
    folded = DATE_RE.sub(" ", folded)
    return NUMBERED_RE.sub(" ", folded)


def _article(tokens: list[str], index: int) -> tuple[tuple[str, ...] | None, int]:
    """Read an article's number at a token: digits, or a number in words, with a suffix.

    Returns the ids it may have, the most precise first, or None when there is
    no number there, and the index after it.
    """
    token = tokens[index]
    if token[0].isdigit():
        groups = token.split(".")
        end = index + 1
        suffix = ""
        if end < len(tokens) and tokens[end] in boe_ids.SUFFIXES:
            suffix = f"-{tokens[end]}"
            end += 1
        if end + 1 < len(tokens) and len(tokens[end]) == 1 and tokens[end + 1] == ")":
            end += 2
        first = f"articulo-{int(groups[0])}{suffix}"
        if len(groups) > 1:
            return (f"articulo-{'-'.join(str(int(g)) for g in groups)}{suffix}", first), end
        return (first,), end
    for width in (3, 2, 1):
        words = " ".join(tokens[index : index + width])
        value = boe_ids.word_value(words)
        if value is not None and words not in ("primera", "segunda"):
            end = index + width
            suffix = ""
            if end < len(tokens) and tokens[end] in boe_ids.SUFFIXES:
                suffix = f"-{tokens[end]}"
                end += 1
            return (f"articulo-{value}{suffix}",), end
    return None, index


def _range(first: tuple[str, ...], last: tuple[str, ...]) -> list[tuple[str, ...]] | None:
    """Return every article from one to another, or None when the range cannot be read."""
    low, high = first[-1].removeprefix("articulo-"), last[-1].removeprefix("articulo-")
    if not (low.isdigit() and high.isdigit()) or not 0 < int(high) - int(low) <= boe_ids.RANGE_MAX:
        return None
    return [(f"articulo-{number}",) for number in range(int(low), int(high) + 1)]


def _part(tokens: list[str], index: int) -> tuple[tuple[tuple[str, str], ...] | None, int]:
    """Read a part named at a token, such as capítulo III del título VI, with each level in it."""
    levels: list[tuple[str, str]] = []
    while index + 1 < len(tokens) and tokens[index] in PART_WORDS:
        number = _numeral(tokens[index + 1])
        if number is None:
            return None, index + 1
        end = index + 2
        if end < len(tokens) and tokens[end] in boe_ids.SUFFIXES:
            number = f"{number}-{tokens[end]}"
            end += 1
        levels.append((tokens[index], number))
        index = end
        if (
            index + 1 < len(tokens)
            and tokens[index] in ("del", "de")
            and (
                tokens[index + 1] in PART_WORDS
                or (tokens[index + 1] == "la" and index + 2 < len(tokens))
            )
        ):
            index += 2 if tokens[index + 1] == "la" else 1
            continue
        break
    return tuple(levels), index


def _disposition_kind(token: str) -> str | None:
    """Return the kind of disposition a word gives, singular or plural, or None: adicionales."""
    kind = re.sub(r"(?:e?s)$", "", token)
    return kind if kind in DISPOSITION_KINDS else None


def _disposition(tokens: list[str], index: int) -> tuple[list[str] | None, int]:
    """Read dispositions named at a token: disposición final primera, or each of a list.

    Each is named by its ordinal in words, of one word or two, or by its
    number, which may be followed by a part of it: the record's «disposición
    adicional 42.3.c)» names disposicion-adicional-42, the forty-second. A list
    may change kind, as «las disposiciones adicional 18, transitoria 15» does,
    and «3 a 5» names each from the third to the fifth. A kind named with no
    number, as in «la disposición final», names every disposition of the kind.
    """
    index += 1
    if index >= len(tokens):
        return None, index
    kind = _disposition_kind(tokens[index])
    if kind is None:
        return None, index
    index += 1
    named: list[str] = []
    numbered = spans = False
    while index < len(tokens):
        token = tokens[index]
        pair = " ".join(tokens[index : index + 2])
        if numbered and token in ("a", "al"):
            spans, index = True, index + 1
            continue
        if token in JOINS:
            index += 1
            continue
        if re.fullmatch(boe_ids.ORDINAL, pair):
            number, index = pair.replace(" ", "-"), index + 2
        elif re.fullmatch(boe_ids.ORDINAL, token) or token[0].isdigit():
            number, index = token.split(".")[0], index + 1
        elif (other := _disposition_kind(token)) is not None:
            if not numbered:
                named.append(f"disposicion-{kind}")
            kind, numbered, spans, index = other, False, False, index + 1
            continue
        else:
            break
        name = f"disposicion-{kind}-{number}"
        if spans:
            named.extend(_spanned(named[-1], name))
        named.append(name)
        numbered, spans = True, False
    if not numbered:
        named.append(f"disposicion-{kind}")
    return named, index


def _spanned(first: str, last: str) -> list[str]:
    """Return the dispositions between two that a range names, as in 3 a 5: the fourth."""
    low, high = _disposition_number(first), _disposition_number(last)
    if low is None or high is None or low[0] != high[0]:
        return []
    if not 0 < high[1] - low[1] <= boe_ids.RANGE_MAX:
        return []
    return [f"disposicion-{low[0]}-{value}" for value in range(low[1] + 1, high[1])]


def _disposition_number(level: str) -> tuple[str, int, str] | None:
    """Return a disposition's kind, number and suffix from its level, or None when it has none.

    disposicion-final-cuarta and disposicion-final-4 both give ("final", 4, ""),
    and disposicion-adicional-decima-tercera-bis gives ("adicional", 13, "bis").
    """
    match = DISPOSITION_LEVEL_RE.fullmatch(level)
    if match is None:
        return None
    number = match["number"]
    value = int(number) if number.isdigit() else boe_ids.word_value(number.replace("-", " "))
    return (match["kind"], value, match["suffix"] or "") if value is not None else None


def _same_disposition(named: str, level: str) -> bool:
    """Say whether a provision's level is a disposition a reference names.

    disposicion-final names every final disposition, disposicion-final-primera
    the first and those after it with a suffix, and disposicion-final-4 the
    fourth, whether its title gives cuarta or 4.
    """
    if level == named or level.startswith(f"{named}-"):
        return True
    number = _disposition_number(named)
    return number is not None and number == _disposition_number(level)


@dataclass
class _NameReading:
    """What the reading of a reference's words has found so far, token by token."""

    tokens: list[str]
    index: int = 0
    articles: list[tuple[str, ...]] = field(default_factory=list)
    dispositions: list[str] = field(default_factory=list)
    parts: list[tuple[tuple[str, str], ...]] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)
    in_list: bool = False
    """Whether the token follows a list of articles, so that a number is an article."""
    seen_article: bool = False
    kind: str | None = None
    """The kind of the dispositions last read, so that «la 9» after them names the ninth, as
    in «las disposiciones finales 2 y 5, y con los efectos indicados, la 9»."""

    def step(self) -> None:
        """Read the token at the index, and move the index past what it read."""
        tokens, token = self.tokens, self.tokens[self.index]
        if token in ARTICLE_WORDS:
            self.in_list = self.seen_article = True
            dotted = self.index + 1 < len(tokens) and tokens[self.index + 1] == "."
            self.index += 2 if dotted else 1
        elif token in PART_WORDS:
            found, self.index = _part(tokens, self.index)
            if found:
                self.parts.append(found)
            else:
                self.unread.append(token)
            self.in_list = False
        elif token in ("disposicion", "disposiciones"):
            self.disposition()
        elif token[0].isdigit() and self.kind and tokens[self.index - 1] in ("la", "las"):
            self.dispositions.append(f"disposicion-{self.kind}-{int(token.split('.')[0])}")
            self.index += 1
        elif token in SUBPART_WORDS:
            self.index += 1
            while self.index < len(tokens) and _in_subpart(tokens[self.index]):
                self.index += 1
        elif token[0].isdigit() or (self.in_list and _article(tokens, self.index)[0] is not None):
            self.article()
        else:
            if token not in JOINS and token not in (".", ")", "(", ";", ":"):
                self.in_list = False
            self.index += 1

    def disposition(self) -> None:
        """Read the dispositions a list names, as in las disposiciones finales 2 a 4."""
        token = self.tokens[self.index]
        named, self.index = _disposition(self.tokens, self.index)
        if named is None:
            self.unread.append(token)
        else:
            self.dispositions.extend(named)
            self.kind = named[-1].split("-")[1]
        self.in_list = False

    def article(self) -> None:
        """Read an article's number, or a range of them, as in los arts. 4 a 7."""
        tokens, token = self.tokens, self.tokens[self.index]
        found, end = (None, 0)
        if self.in_list or self.seen_article:
            found, end = _article(tokens, self.index)
        if found is None:
            self.unread.append(token)
            self.index += 1
            return
        self.index, self.in_list = end, True
        if end + 1 < len(tokens) and tokens[end] in ("a", "al"):
            last, after = _article(tokens, end + 1)
            if last is not None:
                spanned = _range(found, last)
                if spanned is None:
                    self.unread.append(f"{found[-1]} a {last[-1]}")
                else:
                    self.articles.extend(spanned)
                self.index = after
                return
        self.articles.append(found)


def _in_subpart(token: str) -> bool:
    """Say whether a token is part of the name of a part of an article: 2, b), y, tercero."""
    return (
        token in JOINS
        or token in (".", ")")
        or token[0].isdigit()
        or len(token) == 1
        or _numeral(token) is not None
    )


def _names(words: str) -> _Named:
    """Read what a reference's words name, after the norms they cite are taken out."""
    plain = _plain(words)
    if WHOLE_RE.search(plain):
        return _Named(whole=True)
    reading = _NameReading(TOKEN_RE.findall(plain))
    while reading.index < len(reading.tokens):
        reading.step()
    named = _Named(
        False,
        tuple(reading.articles),
        tuple(reading.dispositions),
        tuple(reading.parts),
        tuple(reading.unread),
    )
    if named.empty and SOME_RE.search(plain):
        return _Named(whole=True)
    return named


@dataclass(frozen=True)
class _Reference:
    """A later norm that the norm's record lists, with the kind and the words it gives."""

    norm: str
    word: str
    """The kind, as the record gives it, such as SE MODIFICA."""
    words: str
    kind: str
    """CORRECTION, NO_CHANGE, ADDITION or CHANGE: how the adapter reads the kind."""


def _kind(word: str, words: str) -> str:
    """Read a kind of reference: a correction, no change, an addition, or a change.

    A kind the adapter does not know counts as a change.
    """
    folded = boe_ids.fold(word)
    if folded.startswith("correccion"):
        return CORRECTION
    if folded in NO_CHANGE_KINDS:
        return NO_CHANGE
    if folded in ADDITION_KINDS:
        return ADDITION
    if folded in ("se declara", "declara"):
        said = boe_ids.fold(words)
        if any(part in said for part in DECLARED_CHANGE):
            return CHANGE
        if any(part in said for part in DECLARED_NO_CHANGE):
            return NO_CHANGE
    return CHANGE


def _references(root: extract.Element, direction: str) -> list[_Reference]:
    """Return the references of an item's record, later (posteriores) or earlier (anteriores)."""
    analysis = root.first("analisis")
    found = analysis.first("referencias") if analysis is not None else None
    listed = found.first(direction) if found is not None else None
    references: list[_Reference] = []
    for each in listed.elements() if listed is not None else []:
        word_field, words_field = each.first("palabra"), each.first("texto")
        word = " ".join(word_field.text().split()) if word_field is not None else ""
        words = " ".join(words_field.text().split()) if words_field is not None else ""
        norm = each.attributes.get("referencia", "").strip()
        references.append(_Reference(norm, word, words, _kind(word, words)))
    return references


def _clauses(reference: _Reference) -> list[tuple[str, str, str]]:
    """Split a reference's words into clauses, each with its kind in capitals, as the record does.

    «el art. 319, SE DEJA SIN EFECTO el capítulo VI … y SE AÑADE los arts. 349 …» under
    SE DEROGA is three clauses: a repeal, a change and an addition.
    """
    clauses: list[tuple[str, str, str]] = []
    word, start = reference.word, 0
    for match in CLAUSE_RE.finditer(reference.words):
        clauses.append((word, reference.words[start : match.start()], ""))
        word, start = match.group(0), match.end()
    clauses.append((word, reference.words[start:], ""))
    return [(word, words, _kind(word, words)) for word, words, _ in clauses]


def _date_of(words: str) -> tuple[str | None, str | None]:
    """Return the day a change takes effect, and the day the changing norm was made.

    The first is the day its words give with «con efectos de». The second is
    the last day its words give, with the year of its number, such as
    33/1979, where the day gives none. Either is None where the words give none.
    """
    folded = boe_ids.fold(words)
    effect = None
    for match in EFFECT_RE.finditer(folded):
        day = _real(match.group(3), match.group(2), match.group(1))
        if day is not None and (effect is None or day < effect):
            effect = day
    rest = EFFECT_RE.sub(" ", folded)
    made = None
    dates = list(DATE_RE.finditer(rest))
    if dates:
        last = dates[-1]
        year = last.group(3)
        if year is None:
            numbered = [m for m in NUMBERED_RE.finditer(rest) if m.end() <= last.start()]
            year = numbered[-1].group(1) if numbered else None
        made = _real(year, last.group(2), last.group(1))
    return effect, made


def _real(year: str | None, month: str, day: str) -> str | None:
    """Return a day as YYYY-MM-DD, or None when it is no real day or has no year."""
    if year is None:
        return None
    value = f"{year}-{MONTHS[month]:02d}-{int(day):02d}"
    return value if layout.is_date(value) else None


@dataclass(frozen=True)
class _Provision:
    """A provision named, with what the references are matched against."""

    provision: str
    block: _Block
    levels: tuple[str, ...]
    """The levels its title carries, such as articulo-1 or disposicion-final-primera."""


def _matches(named: _Named, provisions: list[_Provision]) -> tuple[set[str], list[str]]:
    """Return the provisions a reference's names match, and the names that match none."""
    found: set[str] = set()
    missing: list[str] = list(named.unread)
    for candidates in named.articles:
        hits = next(
            (
                {p.provision for p in provisions if candidate in p.levels}
                for candidate in candidates
                if any(candidate in p.levels for p in provisions)
            ),
            set(),
        )
        if hits:
            found |= hits
        else:
            missing.append(candidates[0])
    for disposition in named.dispositions:
        hits = {
            p.provision
            for p in provisions
            if any(_same_disposition(disposition, level) for level in p.levels)
        }
        if hits:
            found |= hits
        else:
            missing.append(disposition)
    for part in named.parts:
        hits = {p.provision for p in provisions if set(part) <= set(p.block.parts)}
        if hits:
            found |= hits
        else:
            missing.append(" del ".join(f"{level} {number}" for level, number in part))
    return found, missing


@dataclass(frozen=True)
class _Reach:
    """Which provisions a change marks, and how the adapter read it."""

    provisions: frozenset[str]
    how: str
    asked: bool = False
    """Whether the change's words name what the norm does not have, so that the changing
    norm's own record is read."""


def _reach(
    reference: _Reference,
    provisions: list[_Provision],
    norm: str,
    related: Mapping[str, bytes],
) -> _Reach:
    """Read which provisions a change marks.

    A clause that names nothing, or names the whole norm, marks every
    provision. An addition marks each provision it names that the norm has,
    such as an article it adds a paragraph to; one it names that the norm does
    not have is new, and marks none. Where a change names a provision or a part
    that the norm does not have, the changing norm's own record is read, and its
    reference back to this norm gives the reach; where that cannot be read, or
    also names what the norm does not have, the change marks every provision.
    """
    every = frozenset(p.provision for p in provisions)
    found: set[str] = set()
    missing: list[str] = []
    for word, words, kind in _clauses(reference):
        if kind in (NO_CHANGE, CORRECTION) and word != reference.word:
            continue
        named = _names(words)
        if named.whole or named.empty:
            return _Reach(every, "names the whole norm" if named.whole else "names no provision")
        if kind == ADDITION:
            hits, _ = _matches(_Named(False, named.articles, named.dispositions), provisions)
            found |= hits
            continue
        hits, unmatched = _matches(named, provisions)
        found |= hits
        missing += unmatched
    if not missing:
        if not found:
            return _Reach(frozenset(), "adds only provisions the norm does not have")
        return _Reach(frozenset(found), f"names {_listed(found)}")
    lacks = ", ".join(missing)
    own = _own_record(reference, provisions, norm, related)
    if own is None:
        return _Reach(
            every,
            f"names {lacks}, which the norm does not have, and the changing norm's own record "
            "cannot be read; the whole norm",
            asked=True,
        )
    hits, unmatched = own
    if unmatched:
        return _Reach(
            every,
            f"names {lacks}, which the norm does not have, and so does the changing norm's own "
            f"record ({', '.join(unmatched)}); the whole norm",
            asked=True,
        )
    reach = found | hits
    return _Reach(
        frozenset(reach),
        f"names {lacks}, which the norm does not have; the changing norm's own record names "
        f"{_listed(hits)}, so it marks {_listed(reach)}",
        asked=True,
    )


def _own_record(
    reference: _Reference, provisions: list[_Provision], norm: str, related: Mapping[str, bytes]
) -> tuple[set[str], list[str]] | None:
    """Read a changing norm's own record: what its references back to the norm name.

    Returns the provisions they name and the names that match none, or None
    when the record cannot be read or names nothing of the norm.
    """
    data = related.get(reference.norm)
    if data is None:
        return None
    try:
        item = _item(data)
    except CutError:
        return None
    back = [
        each
        for each in _references(item.root, "anteriores")
        if each.norm == norm and each.kind in (CHANGE, ADDITION)
    ]
    found: set[str] = set()
    missing: list[str] = []
    for each in back:
        for _, words, kind in _clauses(each):
            if kind in (NO_CHANGE, CORRECTION):
                continue
            named = _names(words)
            if named.whole or named.empty:
                return {p.provision for p in provisions}, []
            hits, unmatched = _matches(named, provisions)
            found |= hits
            if kind != ADDITION:
                missing += unmatched
    if not back:
        return None
    return found, missing


def _corrected(
    reference: _Reference, provisions: list[_Provision], norm: str, related: Mapping[str, bytes]
) -> _Reach:
    """Read which provisions a correction of errors corrects.

    The correction's own record is read: the provisions its text names, as in
    «En el artículo cuatro…», and those its reference back to the norm names.
    Where that record cannot be read, names none, or names what the norm does
    not have, the norm's record is read instead: the provisions its reference
    to the correction names, or every provision when it names none.
    """
    every = frozenset(p.provision for p in provisions)
    data = related.get(reference.norm)
    named: set[str] = set()
    missing: list[str] = []
    readable = False
    if data is not None:
        try:
            item = _item(data)
            readable = True
        except CutError:
            item = None
        if item is not None:
            for each in _references(item.root, "anteriores"):
                if each.norm == norm:
                    found, unmatched = _matches(_names(each.words), provisions)
                    named |= found
                    missing += unmatched
            for paragraph in item.text.elements() if item.text is not None else []:
                found, unmatched = _matches(_text_names(_text_of(paragraph)), provisions)
                named |= found
                missing += unmatched
    if readable and named and not missing:
        return _Reach(frozenset(named), f"its own record names {_listed(named)}")
    why = (
        "its own record cannot be read"
        if not readable
        else f"its own record names {', '.join(missing)}, which the norm does not have"
        if missing
        else "its own record names no provision"
    )
    words = _names(reference.words)
    if words.whole or words.empty:
        return _Reach(every, f"{why}, and the norm's record names none; the whole norm")
    found, unmatched = _matches(words, provisions)
    if unmatched:
        return _Reach(every, f"{why}, and the norm's record names what the norm does not have")
    return _Reach(frozenset(found), f"{why}; the norm's record names {_listed(found)}")


QUOTE_RE = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"]*\"")
MENTION_RE = re.compile(r"\b(?:articulos?|arts?\.?|disposicion)\b")


def _text_names(words: str) -> _Named:
    """Read what a correction's paragraph names, outside the passages it quotes.

    Each mention of an article or a disposition is read by the id rule's
    numbers, as in «En el artículo treinta y nueve», which names article 39.
    """
    folded = boe_ids.fold(QUOTE_RE.sub(" ", words))
    articles: list[tuple[str, ...]] = []
    dispositions: list[str] = []
    for match in MENTION_RE.finditer(folded):
        for level in boe_ids.numbers(folded[match.start() :]):
            if level.startswith("articulo-"):
                base = level.split("-")[1]
                articles.append(
                    (level, f"articulo-{base}") if level != f"articulo-{base}" else (level,)
                )
            elif level.startswith("disposicion"):
                dispositions.append(level)
    return _Named(False, tuple(articles), tuple(dispositions))


def _listed(provisions: Iterable[str]) -> str:
    """Name provisions by their last level, in order: articulo-64, articulo-65."""
    levels = sorted({p.rsplit("/", 1)[-1] for p in provisions}, key=_order)
    return ", ".join(levels) if levels else "no provision"


def _order(level: str) -> tuple[str, int, str]:
    head, _, tail = level.partition("-")
    number = re.match(r"[0-9]+", tail)
    return head, int(number.group(0)) if number else 0, tail


@dataclass(frozen=True)
class _Mark:
    """The first change a provision has: the day its marker starts, and why."""

    day: str
    reason: str
    """corrected, changed-from-start or changed: how the cut entry lists the wording."""
    gazette: str
    remark: str


def _ends(reference: _Reference) -> str | None:
    """Return the status a change gives what it reaches: repealed, annulled, or None."""
    word, said = boe_ids.fold(reference.word), boe_ids.fold(reference.words)
    declared = word in ("se declara", "declara") and any(part in said for part in DECLARED_CHANGE)
    if "anula" in word or declared:
        return "annulled"
    if any(part in word for part in ("deroga", "suprime", "deja sin efecto")):
        return "repealed"
    return None


def _marks(
    norm: adapter.Norm,
    references: list[_Reference],
    provisions: list[_Provision],
    related: Mapping[str, bytes],
    problems: list[str],
) -> tuple[dict[str, _Mark], dict[str, str]]:
    """Find each provision's first change in the norm's record, and the day its marker starts.

    Returns the marks by provision, and the status of each provision that a
    change named it in repealed or annulled.
    """
    first = norm.in_force_from or ""
    own = boe.gazette_link(norm.norm, norm.norm)
    found: dict[str, _Mark] = {}
    ended: dict[str, str] = {}

    def mark(reach: Iterable[str], day: str | None, reason: str, gazette: str, said: str) -> None:
        start = first if day is None or day <= first else day
        why = reason if start > first or reason == "corrected" else "changed-from-start"
        for provision in reach:
            held = found.get(provision)
            if held is None or start < held.day:
                found[provision] = _Mark(start, why, gazette, said)

    repeals = [
        reference
        for reference in references
        if boe_ids.fold(reference.word) in ("se deroga", "deroga") and _names(reference.words).empty
    ]
    for reference in references:
        link = (
            boe.gazette_link(reference.norm, norm.norm)
            if boe.ID_RE.fullmatch(reference.norm)
            else own
        )
        label = f"{reference.norm or '?'} ({reference.word})"
        if reference.kind == NO_CHANGE:
            problems.append(f"{label}: changes no wording")
            continue
        if reference.kind == CORRECTION:
            reach = _corrected(reference, provisions, norm.norm, related)
            said = (
                f"{label}: a correction of errors; {reach.how}; "
                f"a marker from the first day, {first}"
            )
            problems.append(said)
            mark(reach.provisions, None, "corrected", link, said)
            continue
        effect, made = _date_of(reference.words)
        if reference in repeals and norm.ended is not None:
            day = min(norm.ended, effect) if effect else norm.ended
            said = f"{label}: the repeal of the whole norm, from {day}, as the record dates it"
            problems.append(said)
            mark((p.provision for p in provisions), day, "changed", link, said)
            continue
        reach = _reach(reference, provisions, norm.norm, related)
        if not reach.provisions:
            problems.append(f"{label}: {reach.how}; marks none")
            continue
        when = (
            f"with effect from {effect}"
            if effect
            else f"made on {made}"
            if made
            else "on a day its words do not give, so from the first day"
        )
        said = f"{label}: {reach.how}; {when}"
        problems.append(said)
        mark(reach.provisions, effect or made, "changed", link, said)
        status = _ends(reference)
        if status is not None:
            for provision in reach.provisions:
                before = ended.get(provision)
                ended[provision] = "annulled" if "annulled" in (status, before) else status
    if norm.ended is not None and not any(reference in repeals for reference in references):
        said = f"{norm.norm}: the record says the norm was {norm.status} on {norm.ended}"
        problems.append(said)
        mark((p.provision for p in provisions), norm.ended, "changed", own, said)
    return found, ended


@dataclass(frozen=True)
class Uncorrected:
    """A norm cut as the gazette first printed it, as if nothing had corrected it."""

    cut: adapter.Cut
    corrections: tuple[str, ...]
    """The corrections of errors that the norm's record lists, which the cut does not read."""


def uncorrected(
    data: bytes, retrieved: str, related: Mapping[str, bytes] | None = None
) -> Uncorrected:
    """Cut an item without reading its corrections of errors, for correction.py to put in.

    The wordings are the ones the gazette printed with their errors, so the
    import never writes this cut.

    Raises:
        CutError: the page is not an item of the gazette, or holds no text.
    """
    found = _references(_item(data).root, "posteriores")
    corrections = tuple(each.norm for each in found if each.kind == CORRECTION)
    return Uncorrected(_cut(data, retrieved, related, corrected=False), corrections)


def cut(data: bytes, retrieved: str, related: Mapping[str, bytes] | None = None) -> adapter.Cut:
    """Cut an item into its norm entry, its provisions' first wordings and their markers.

    Args:
        data: the item as fetched from /diario_boe/xml.php?id=<id>.
        retrieved: the day it was fetched, YYYY-MM-DD.
        related: the records of other norms that related() asks for, by norm:
            the corrections of errors, and the changing norms whose own record
            gives a change's reach. One missing counts as one that cannot be read.

    Raises:
        CutError: the page is not an item of the gazette, or holds no text.
    """
    return _cut(data, retrieved, related, corrected=True)


def _cut(
    data: bytes, retrieved: str, related: Mapping[str, bytes] | None, *, corrected: bool
) -> adapter.Cut:
    """Cut an item, with the markers of its corrections of errors or without them."""
    item = _item(data)
    problems: list[str] = []
    norm = _norm(item, retrieved, problems)
    if item.text is None:
        message = f"{norm.norm}: the item holds no text"
        raise CutError(message)
    text = _read_text(item.text)
    left_out: list[adapter.LeftOut] = []
    provisions = _name(norm.norm, text, problems, left_out)
    for words in text.outside:
        remark = f"{words}; not cut"
        problems.append(remark)
        left_out.append(adapter.LeftOut(None, None, None, None, "unknown-kind", remark))
    versions: list[adapter.Version] = []
    first = norm.in_force_from
    if first is None:
        remark = "the record gives no day the norm came into force, so no provision is cut"
        problems.append(remark)
        left_out.extend(
            adapter.LeftOut(None, p.block.title, p.provision, None, "no-day", remark)
            for p in provisions
        )
        return _result(norm, (), _Found(problems, text, left_out, provisions))
    references = [
        reference
        for reference in _references(item.root, "posteriores")
        if corrected or reference.kind != CORRECTION
    ]
    marks, ended = _marks(norm, references, provisions, related or {}, problems)
    own = boe.gazette_link(norm.norm, norm.norm)
    for each in provisions:
        block = each.block
        mark = marks.get(each.provision)
        wording = _wording(block, problems)
        if isinstance(wording, str):
            left_out.append(
                adapter.LeftOut(None, block.title, each.provision, first, "cannot-cut", wording)
            )
            continue
        text_of, title = wording
        status = norm.status
        if first > retrieved:
            status = "not-yet-in-force"
        elif norm.status not in ("repealed", "annulled"):
            status = ended.get(each.provision, norm.status)
        if mark is None or mark.day > first:
            versions.append(adapter.Version(each.provision, first, title, text_of, status, own))
        if mark is not None:
            versions.append(
                adapter.Version(each.provision, mark.day, None, "", layout.NOT_HELD, mark.gazette)
            )
            left_out.append(
                adapter.LeftOut(
                    None,
                    block.title,
                    each.provision,
                    mark.day if mark.day > first else first,
                    mark.reason,
                    mark.remark,
                )
            )
    return _result(norm, tuple(versions), _Found(problems, text, left_out, provisions))


def _wording(block: _Block, problems: list[str]) -> tuple[str, str | None] | str:
    """Return a provision's text and title, or the remark on why it cannot be cut."""
    label = f"{block.title}"
    if block.unknown is not None:
        remark = f"{label}: holds {block.unknown}; not cut"
        problems.append(remark)
        return remark
    extraction = extract.extract(extract.Element("version", {}, list(block.elements)))
    if extraction.losses:
        lost = ", ".join(sorted(set(extraction.losses)))
        remark = f"{label}: holds what text cannot show ({lost}); not cut"
        problems.append(remark)
        return remark
    try:
        text = normalise.normalise(extraction.text)
    except normalise.NormalisationError as error:
        remark = f"{label}: {error}; not cut"
        problems.append(remark)
        return remark
    rest = boe._after_label(block.heading)
    title = None
    if rest is not None:
        title = rest.lstrip(boe.LABEL_SIGNS).rstrip(" .") or None
    return text, title


def _name(
    norm: str, text: _Text, problems: list[str], left_out: list[adapter.LeftOut]
) -> list[_Provision]:
    """Name the provisions by contract 1's rule for Spain, which boe_ids applies.

    The item gives no anchors, so provisions that would share an id are all
    left out, as rule 5 leaves out blocks that still share one.
    """
    ordered: list[boe_ids.Block] = []
    where: list[int | None] = []
    headings = iter(text.headings)
    pending = next(headings, None)
    for index, block in enumerate(text.blocks):
        while pending is not None and pending[0] <= index:
            ordered.append(boe_ids.Block(boe_ids.HEADING, pending[1]))
            where.append(None)
            pending = next(headings, None)
        ordered.append(boe_ids.Block(boe_ids.PRECEPTO, block.title, "", (block.title,)))
        where.append(index)
    while pending is not None:
        ordered.append(boe_ids.Block(boe_ids.HEADING, pending[1]))
        where.append(None)
        pending = next(headings, None)
    named, _ = boe_ids.name(norm, ordered)
    first_ids: dict[int, str] = {}
    for result, place, entry in zip(named, where, ordered, strict=True):
        if place is not None and entry.kind == boe_ids.PRECEPTO:
            first_ids[place] = result.provision or ""
    provisions: list[_Provision] = []
    shared = Counter(
        boe_ids.numbers(block.title) for block in text.blocks if boe_ids.numbers(block.title)
    )
    for index, block in enumerate(text.blocks):
        provision = first_ids.get(index) or None
        levels = boe_ids.numbers(block.title)
        if provision is None:
            same = [
                other.heading for other in text.blocks if boe_ids.numbers(other.title) == levels
            ]
            remark = (
                f"{len(same)} provisions headed {' and '.join(dict.fromkeys(same))} would share "
                "one id, and the item gives no anchor to tell them apart; none is cut"
                if levels and shared[levels] > 1
                else f"{block.heading}: no provision id; not cut"
            )
            if remark not in problems:
                problems.append(remark)
            reason = "shared-id" if levels and shared[levels] > 1 else "no-provision-id"
            left_out.append(adapter.LeftOut(None, block.title, None, None, reason, remark))
            continue
        if not layout.PROVISION_RE.fullmatch(provision) or len(provision) > layout.PROVISION_MAX:
            remark = f"{block.heading}: no provision id: {provision!r}; not cut"
            problems.append(remark)
            left_out.append(
                adapter.LeftOut(None, block.title, None, None, "no-provision-id", remark)
            )
            continue
        provisions.append(_Provision(provision, block, levels))
    return provisions


@dataclass(frozen=True)
class _Found:
    """What a cut found besides the versions.

    Its remarks, the text as read, what it left out, and the provisions it named.
    """

    problems: list[str]
    text: _Text
    left_out: list[adapter.LeftOut]
    provisions: list[_Provision]


def _result(
    norm: adapter.Norm, versions: tuple[adapter.Version, ...], found: _Found
) -> adapter.Cut:
    """Return the cut of a first publication."""
    return adapter.Cut(
        norm=norm,
        language=LANGUAGE,
        authentic=False,
        versions=versions,
        problems=tuple(found.problems),
        not_provisions=tuple(sorted(found.text.not_provisions.items())),
        left_out=tuple(found.left_out),
        blocks=tuple((p.provision, None, p.block.title) for p in found.provisions),
        first_published=True,
    )


def related(data: bytes) -> tuple[str, ...]:
    """Return the norms whose records the cut of an item also reads, in the record's order.

    They are each correction of errors the norm's record lists, and each
    changing norm whose reference names a provision or a part that the norm
    does not have, so that its own record gives the change's reach.

    Raises:
        CutError: the page is not an item of the gazette.
    """
    item = _item(data)
    norm = boe._field(item.metadata, "identificador") or ""
    problems: list[str] = []
    provisions = _name(norm, _read_text(item.text), problems, [])
    wanted: list[str] = []
    for reference in _references(item.root, "posteriores"):
        if not boe.ID_RE.fullmatch(reference.norm):
            continue
        changes = reference.kind in (CHANGE, ADDITION)
        if reference.kind == CORRECTION or (
            changes and _reach(reference, provisions, norm, {}).asked
        ):
            wanted.append(reference.norm)
    return tuple(dict.fromkeys(wanted))


@dataclass(frozen=True)
class Item:
    """The adapter, as the import uses it."""

    accept: str | None = "application/xml"

    def norm_url(self, norm: str) -> str:
        """Return the link of a norm's item in the gazette."""
        return norm_url(norm)

    def norm_from_link(self, url: str) -> str | None:
        """Return the norm a link to a gazette item's XML is about, or None."""
        return norm_from_link(url)

    def read_norm(self, data: bytes, retrieved: str) -> tuple[adapter.Norm, tuple[str, ...]]:
        """Read what an item says about the whole norm, without cutting its text."""
        return read_norm(data, retrieved)

    def related(self, data: bytes) -> tuple[str, ...]:
        """Return the norms whose records the cut also reads."""
        return related(data)

    def cut(
        self, data: bytes, retrieved: str, related: Mapping[str, bytes] | None = None
    ) -> adapter.Cut:
        """Cut an item into its norm entry, its provisions' first wordings and their markers."""
        return cut(data, retrieved, related)


ADAPTER = Item()

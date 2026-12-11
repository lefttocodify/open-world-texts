"""Spain's official gazette, the Boletín Oficial del Estado: its consolidated legislation.

Written for the agency's own documentation of its open data interface, "API
para el acceso a la colección de Legislación Consolidada" (version of
2 September 2025), and checked against the pages it serves. README.md gives
the rules in words.

A norm's page is GET /datosabiertos/api/legislacion-consolidada/id/<id> in
XML: <response><status> with <code> 200, then <data> with <metadatos> (what
the agency says about the norm), <analisis>, <metadata-eli> and <texto>.
The text is a list of <bloque> elements, each with an id, a tipo and a
titulo, and each holds one <version> for every wording it has had, with the
day that wording came into force (fecha_vigencia) and the norm that
published it (id_norma).
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text"))

import adapter
import boe_ids
import extract
import layout
import normalise

SITE = "https://www.boe.es"
API = f"{SITE}/datosabiertos/api/legislacion-consolidada"
LANGUAGE = "es"
ID_RE = re.compile(r"[A-Z]{2,5}-[A-Za-z]-[0-9]{4}-[0-9]{1,6}")
PSEUDO_RE = re.compile(r"BOE-A-([0-9]{4})-(9[0-9]{4})")
"""A version published in a regional gazette is listed under BOE-A and a number from 90000."""

DAY_RE = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})")
STAMP_RE = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})Z")
MARK_RE = re.compile(r"\((Derogad[oa]s?|Suprimid[oa]s?|Sin efecto|Sin contenido)\)\.?")
ANNULLED_RE = re.compile(r"\(Anulad[oa]s?\)\.?")
ARTICLE_LABEL_RE = re.compile(r"(?:articulos?|arts?\.?) ")
"""The word an article's label starts with, in folded form: Artículo 5, Art. 240, Arts. 1 a 3."""
LABEL_END_RE = re.compile(r"\.(?![0-9])")
"""The full stop that ends a label: the first that is not inside a number, as 9.2 is."""
LABEL_SIGNS = (
    " .:-\N{EN DASH}\N{EM DASH}"
    "\N{MASCULINE ORDINAL INDICATOR}\N{FEMININE ORDINAL INDICATOR}\N{DEGREE SIGN}"
)
"""What can stand between a label and the heading after it, as in Artículo 1.º Objeto."""

RANKS = {
    "1070": "constitution",  # Constitución
    "1180": "treaty",  # Acuerdo Internacional
    "1290": "statute",  # Ley Orgánica
    "1300": "statute",  # Ley
    "1450": "statute",  # Ley Foral
    "1310": "statute",  # Real Decreto Legislativo
    "1470": "statute",  # Decreto Legislativo
    "1480": "statute",  # Decreto Foral Legislativo
    "1320": "decree",  # Real Decreto-ley
    "1500": "decree",  # Decreto-ley
    "1325": "decree",  # Decreto-ley Foral
    "1220": "regulation",  # Reglamento
    "1340": "regulation",  # Real Decreto
    "1510": "regulation",  # Decreto
    "1350": "regulation",  # Orden
    "1370": "regulation",  # Resolución
    "1390": "regulation",  # Circular
    "1410": "regulation",  # Instrucción
    "1020": "agreement",  # Acuerdo
}
"""The agency's rank codes (rango) on contract 1's scale. Any other code is other."""

PROVISION_KIND = "precepto"
HEADING_KIND = "encabezado"
OTHER_KINDS = frozenset({"nota_inicial", HEADING_KIND, "firma", "preambulo", "instrumento"})
"""Kinds of block that are not provisions: the initial note, headings, signatures, preambles."""

ANNEX_CLASS = "anexo"
"""The class of an annex's heading. The agency files an annex as a block of kind encabezado."""

NOTE_CLASSES = frozenset({"", "soloTexto", "siempreSeVe", "docrel", "codigos", "nota_pie_2"})
"""Classes of <blockquote> that hold the agency's notes, which are not the law's text: codigos
holds its references, such as "Véase el artículo 161.1 de la Constitución Española"."""

NOTE_PREFIX = "noDesde"
QUOTE_CLASSES = frozenset({"sangrado"})
"""Classes of <blockquote> that are part of the law's text, such as a quoted passage."""

NOTE_PARAGRAPHS = frozenset({"siempreSeVe", "nota_pie", "cita_con_pleca"})
"""Classes of <p> that hold the agency's notes: cita_con_pleca is its note that starts "(*)",
such as "(*) Entiéndase que se refiere al art. 83."."""
REFERENCE_CLASS = "refPost"
REFERENCE_RE = re.compile(r"Ref\.\s*(?P<norm>[A-Z]{2,5}-[A-Za-z]-[0-9]{4}-[0-9]{1,6})")
"""The agency's reference to a norm, as Ref. BOE-A-2012-9364; an anchor after it is not read."""
NOTE_DAY_RE = re.compile(rf"{NOTE_PREFIX}(?P<day>[0-9]{{8}})")
"""A note's class that dates the version beside it, as noDesde20120901; noDesde99999999 gives
no day."""
EARLIER_RE = re.compile(r"Redacción anterior\s*:")
"""Where a note starts to quote an earlier wording, which the record does not keep."""
MONTHS = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
EFFECT_PHRASES = (
    "con efecto",
    "con efectos",
    "surte efecto",
    "surte efectos",
    "surten efecto",
    "surten efectos",
    "entra en vigor",
    "entran en vigor",
    "entrará en vigor",
    "entrarán en vigor",
    "produce efecto",
    "produce efectos",
    "producen efecto",
    "producen efectos",
    "producirá efecto",
    "producirá efectos",
    "producirán efecto",
    "producirán efectos",
)
"""The phrases after which a note's words give a day, as the contract lists them."""
EFFECT_RE = re.compile(
    rf"\b(?:{'|'.join(sorted(EFFECT_PHRASES, key=len, reverse=True))})\b[^.;]*?"
    rf"\b(?P<day>1º|[0-9]{{1,2}}) de (?P<month>{'|'.join(MONTHS)}) de (?P<year>[0-9]{{4}})\b",
    re.IGNORECASE,
)
"""A day written «<d> de <mes> de <año>» after one of the phrases, with no full stop or
semicolon between them, as in «con efectos desde el 1 de septiembre de 2012»."""
HEADING_CLASSES = frozenset({"articulo", ANNEX_CLASS})
OUTLINE_CLASSES = frozenset(
    {
        "libro_num",
        "libro_tit",
        "titulo",
        "titulo_num",
        "titulo_tit",
        "capitulo",
        "capitulo_num",
        "capitulo_tit",
        "seccion",
        "subseccion",
    }
)
"""Classes of <p> that head a book, a title, a chapter, a section or a subsection of a norm,
as in a block of kind encabezado, and that a block of kind precepto can hold too: the
Criminal Code files its TÍTULO XIX bis as one."""


class CutError(ValueError):
    """A page that is not a consolidated text of the gazette's interface."""


def norm_url(norm: str) -> str:
    """Return the link of a norm's page in the interface.

    Raises:
        CutError: the identifier is not one the gazette gives.
    """
    if ID_RE.fullmatch(norm) is None:
        message = f"'{norm}' is not an identifier of the gazette, such as BOE-A-2015-11430"
        raise CutError(message)
    return f"{API}/id/{norm}"


def norm_from_link(url: str) -> str | None:
    """Return the norm a link of the gazette is about, or None.

    The interface's link, /datosabiertos/api/legislacion-consolidada/id/<id>,
    the consolidated text's page, /buscar/act.php?id=<id>, and the gazette
    item's page, /buscar/doc.php?id=<id>, all name the norm.
    """
    parts = urlsplit(url)
    prefix = urlsplit(API).path + "/id/"
    if parts.path.startswith(prefix):
        candidate = parts.path.removeprefix(prefix).split("/")[0]
    elif parts.path in ("/buscar/act.php", "/buscar/doc.php"):
        candidate = parse_qs(parts.query).get("id", [""])[0]
    else:
        return None
    return candidate if ID_RE.fullmatch(candidate) else None


def list_url(offset: int, limit: int) -> str:
    """Return the link of one page of the list of every consolidated norm."""
    return f"{API}?offset={offset}&limit={limit}"


def _response_data(data: bytes) -> extract.Element:
    """Read a response of the interface and return its <data>.

    Raises:
        CutError: the bytes are not XML, or not a successful response.
    """
    try:
        root = extract.read_xml(data)
    except extract.ExtractionError as error:
        raise CutError(str(error)) from error
    status = root.first("status")
    code = status.first("code") if status is not None else None
    found = root.first("data")
    if root.tag != "response" or code is None or code.text().strip() != "200" or found is None:
        message = "not a successful response of the gazette's interface"
        raise CutError(message)
    return found


def parse_list(data: bytes) -> list[adapter.Listed]:
    """Return the norms on one page of the list of consolidated norms, with their last update.

    Raises:
        CutError: the page is not a list of the interface.
    """
    listed: list[adapter.Listed] = []
    for item in _response_data(data).elements("item"):
        found = item.first("identificador")
        identifier = found.text().strip() if found is not None else ""
        if ID_RE.fullmatch(identifier) is None:
            message = f"an item of the list has no identifier of the gazette: {identifier!r}"
            raise CutError(message)
        listed.append(adapter.Listed(identifier, _stamp(_field(item, "fecha_actualizacion"))))
    return listed


def _stamp(value: str | None) -> str | None:
    """Return an AAAAMMDDTHHMMSSZ time as YYYY-MM-DDTHH:MM:SSZ, or None when it is no real time."""
    match = STAMP_RE.fullmatch((value or "").strip())
    if match is None:
        return None
    year, month, day, hour, minute, second = match.groups()
    time = f"{year}-{month}-{day}T{hour}:{minute}:{second}Z"
    return time if layout.is_time(time) else None


def _day(value: str | None) -> str | None:
    """Return an AAAAMMDD date as YYYY-MM-DD, or None when it is missing or no real date."""
    match = DAY_RE.fullmatch((value or "").strip())
    if match is None:
        return None
    day = "-".join(match.groups())
    return day if layout.is_date(day) else None


def _field(metadata: extract.Element, name: str) -> str | None:
    """Return the text of a field of <metadatos>, or None when it is missing or empty."""
    found = metadata.first(name)
    text = found.text().strip() if found is not None else ""
    return text or None


def _norm(metadata: extract.Element, retrieved: str, problems: list[str]) -> adapter.Norm:
    """Read what the agency says about the norm."""
    identifier = _field(metadata, "identificador") or ""
    if ID_RE.fullmatch(identifier) is None:
        message = f"the page names no norm the gazette identifies: {identifier!r}"
        raise CutError(message)
    title = _field(metadata, "titulo")
    if title is None:
        message = f"{identifier}: the page gives the norm no title"
        raise CutError(message)
    rank_field = metadata.first("rango")
    code = rank_field.attributes.get("codigo", "") if rank_field is not None else ""
    rank = RANKS.get(code, "other")
    if code not in RANKS:
        name = rank_field.text().strip() if rank_field is not None else ""
        problems.append(f"rank code {code!r} ({name}) is not in the adapter's table; rank other")
    in_force_from = _day(_field(metadata, "fecha_vigencia"))
    if _field(metadata, "estatus_anulacion") == "S":
        status, ended = "annulled", _day(_field(metadata, "fecha_anulacion"))
    elif _field(metadata, "estatus_derogacion") == "S":
        status, ended = "repealed", _day(_field(metadata, "fecha_derogacion"))
    elif _field(metadata, "vigencia_agotada") == "S":
        status, ended = "spent", None
    elif in_force_from is not None and in_force_from > retrieved:
        status, ended = "not-yet-in-force", None
    else:
        status, ended = "in-force", None
    updated = _stamp(_field(metadata, "fecha_actualizacion"))
    return adapter.Norm(
        norm=identifier,
        title=title,
        rank=rank,
        dated=_day(_field(metadata, "fecha_disposicion")),
        published=_day(_field(metadata, "fecha_publicacion")),
        in_force_from=in_force_from,
        ended=ended,
        updated=updated[:10] if updated is not None else None,
        status=status,
    )


def gazette_link(id_norma: str, norm: str) -> str:
    """Return the link of the gazette item that published a version.

    A version published in a regional gazette is listed as BOE-A-<year>-<n>
    with n from 90000; its item is under the norm's own prefix, such as
    DOGC-f-<year>-<n>.
    """
    match = PSEUDO_RE.fullmatch(id_norma)
    prefix = norm.rsplit("-", 2)[0]
    if match is not None and prefix != "BOE-A":
        id_norma = f"{prefix}-{match[1]}-{match[2]}"
    return f"{SITE}/buscar/doc.php?id={id_norma}"


@dataclass(frozen=True)
class _Wording:
    """One version of a block, read, or a marker in place of wordings the page does not date."""

    day: str
    text: str
    title: str | None
    mark: str | None
    gazette: str
    marker: bool = False
    page_day: str | None = None
    """The day the page gives the version the wording comes from."""
    written_by: str | None = None
    """The norm the page names as the wording's own."""
    kept_notes: tuple[adapter.Note, ...] = ()
    """The agency's notes beside the version that the record keeps."""


@dataclass(frozen=True)
class _Listed:
    """A version as the page lists it, for the rule on versions that a later norm undid."""

    day: str | None
    published: str | None
    """The day the norm that made the wording was published."""
    text: str | None = None
    """The wording, or None when the version is not cut."""


@dataclass(frozen=True)
class _Notes:
    """The remarks on one block, and the record of what its cut leaves out."""

    label: str
    """The block, as its remarks name it: its id, then its title in brackets."""
    block: str | None
    title: str | None
    provision: str | None
    problems: list[str]
    left_out: list[adapter.LeftOut]

    def say(self, remark: str) -> None:
        """Make a remark on the block that leaves nothing out."""
        self.problems.append(f"{self.label}: {remark}")

    def leave_out(self, remark: str, reason: str, versions: Iterable[str | None]) -> None:
        """Make a remark on what is left out: each version by its day, or None for the block."""
        said = f"{self.label}: {remark}"
        self.problems.append(said)
        self.left_out.extend(
            adapter.LeftOut(self.block, self.title, self.provision, version, reason, said)
            for version in versions
        )


def _notes(
    block: extract.Element,
    provision: str | None,
    problems: list[str],
    left_out: list[adapter.LeftOut],
    *,
    short: bool = False,
) -> _Notes:
    """Return where the remarks on a block go; a short label names it by its id alone."""
    anchor, title = block.attributes.get("id", ""), block.attributes.get("titulo", "")
    label = (anchor or "?") if short else f"{block.attributes.get('id', '?')} ({title})"
    return _Notes(label, anchor or None, title or None, provision, problems, left_out)


def _without_references(element: extract.Element) -> extract.Element:
    """Return a copy of an element without the agency's reference links to other norms."""
    children: list[extract.Element | str] = []
    for child in element.children:
        if isinstance(child, str):
            children.append(child)
        elif child.name != "a" or child.attributes.get("class") != REFERENCE_CLASS:
            children.append(_without_references(child))
    return extract.Element(element.tag, dict(element.attributes), children)


def _law_text(version: extract.Element) -> tuple[extract.Element | None, str | None]:
    """Keep the parts of a version that are the law's text, leaving the agency's notes out.

    Returns the version with its notes left out, or None and the reason when
    it holds a part the adapter does not know.
    """
    kept: list[extract.Element | str] = []
    for child in version.children:
        if isinstance(child, str):
            kept.append(child)
            continue
        kind = child.attributes.get("class", "")
        if child.name == "blockquote":
            if kind in NOTE_CLASSES or kind.startswith(NOTE_PREFIX):
                continue
            if kind not in QUOTE_CLASSES:
                return None, f"a passage of unknown class {kind!r}"
        elif child.name == "p" and kind in NOTE_PARAGRAPHS:
            continue
        kept.append(_without_references(child))
    return extract.Element("version", {}, kept), None


def _word_days(text: str) -> tuple[str, ...]:
    """Return each real day a note's words give after one of the phrases, in their order, once."""
    days: list[str] = []
    for found in EFFECT_RE.finditer(text):
        number = 1 if found["day"] == "1º" else int(found["day"])
        month = MONTHS.index(found["month"].lower()) + 1
        day = f"{found['year']}-{month:02d}-{number:02d}"
        if layout.is_date(day) and day not in days:
            days.append(day)
    return tuple(days)


def _note(element: extract.Element, note_class: str | None, class_day: str | None) -> adapter.Note:
    """Read one note: its words as one line, up to any earlier wording it quotes, and its days."""
    text = normalise.match_form(extract.extract(element).text)
    earlier = EARLIER_RE.search(text)
    if earlier is not None:
        text = text[: earlier.start()].rstrip()
    return adapter.Note(note_class or None, text, earlier is not None, class_day, _word_days(text))


def _names(element: extract.Element, norm: str) -> bool:
    """Say whether a note names a norm in the agency's reference to it, as Ref. BOE-A-2012-9364."""
    for part in element.descendants():
        if part.name == "a" and part.attributes.get("class") == REFERENCE_CLASS:
            found = REFERENCE_RE.search(normalise.match_form(extract.extract(part).text))
            if found is not None and found["norm"] == norm:
                return True
    return False


def _kept_notes(version: extract.Element, own: str) -> tuple[adapter.Note, ...]:
    """Return the agency's notes beside a version that the record keeps, in the page's order.

    Every note whose class dates the version, as noDesde20120901, is kept: it
    speaks of the version itself, as «esta última actualización», and names no
    norm. Any other note is kept when it names the version's own norm in the
    agency's reference to it, as Ref. BOE-A-2012-9364. The agency repeats each
    earlier change note in every later version, so the paragraphs of a
    <blockquote> without a class are read one at a time, and a version keeps
    only those that name its own norm, never another norm's. A note with no
    words of its own before the earlier wording it quotes is not kept.
    """
    found: list[adapter.Note] = []
    for child in version.elements():
        kind = child.attributes.get("class", "")
        if child.name == "blockquote" and kind.startswith(NOTE_PREFIX):
            dated = NOTE_DAY_RE.fullmatch(kind)
            found.append(_note(child, kind, _day(dated["day"]) if dated else None))
        elif child.name == "blockquote" and kind in NOTE_CLASSES:
            parts = child.elements("p") if not kind else [child]
            found.extend(
                _note(part, kind or part.attributes.get("class"), None)
                for part in parts
                if _names(part, own)
            )
        elif child.name == "p" and kind in NOTE_PARAGRAPHS and _names(child, own):
            found.append(_note(child, kind, None))
    return tuple(note for note in found if note.text)


def _after_label(text: str) -> str | None:
    """Return what follows the label a heading starts with, or None when it starts with none.

    A label is the provision's kind and number: an article's, as Artículo 240
    or Art. 240, whatever its number, or the numbers the id rule reads, as in
    Disposición adicional primera, DISPOSICION ADICIONAL or Primera. It runs to
    its first full stop that is not inside a number, or to the end.
    """
    folded = boe_ids.fold(text)
    if ARTICLE_LABEL_RE.match(folded):
        start = text.find(" ") + 1
    elif boe_ids.numbers(text):
        start = 0
    else:
        return None
    end = LABEL_END_RE.search(text, start)
    return "" if end is None else text[end.end() :]


def _title(version: extract.Element, block_title: str) -> str | None:
    """Return a version's heading without its label, or None when it carries nothing more.

    The label is read in the heading itself, however the block's title writes
    it: Artículo 240. under Art 240 gives no title, and Artículo 208. Objeto.
    under Artículo doscientos ocho gives Objeto. A heading with no label loses
    the block's title from its front instead. A mark such as (Derogado) is
    the version's status, not its title.
    """
    heading = next(
        (p for p in version.elements() if p.attributes.get("class") in HEADING_CLASSES), None
    )
    if heading is None:
        return None
    text = normalise.match_form(extract.extract(heading).text)
    rest = _after_label(text)
    if rest is None:
        name = normalise.match_form(block_title)
        rest = text[len(name) :] if text.casefold().startswith(name.casefold()) else text
    title = rest.lstrip(LABEL_SIGNS).rstrip(" .")
    if not title or MARK_RE.fullmatch(title) or ANNULLED_RE.fullmatch(title):
        return None
    return title


def _is_heading(part: extract.Element) -> bool:
    """Say whether a part of a version's text is a heading: a paragraph of a heading's class."""
    kind = part.attributes.get("class")
    return part.name == "p" and (kind in HEADING_CLASSES or kind in OUTLINE_CLASSES)


def _mark(law: extract.Element) -> str | None:
    """Return the status a version's text marks, such as (Derogado), or None.

    The mark is the text's last part, alone or after headings only, however
    many, as in TÍTULO XIX bis, its name, then (Suprimido); or a heading
    whose label the mark follows, as in Artículo 1231. (Derogado). Parts of
    white space alone do not count.
    """
    parts = [(part, normalise.match_form(extract.extract(part).text)) for part in law.elements()]
    parts = [(part, text) for part, text in parts if text]
    if not parts or not all(_is_heading(part) for part, _ in parts[:-1]):
        return None
    last = parts[-1][1]
    rest = _after_label(last)
    if rest is not None:
        last = rest.lstrip(LABEL_SIGNS)
    if MARK_RE.fullmatch(last):
        return "repealed"
    if ANNULLED_RE.fullmatch(last):
        return "annulled"
    return None


def _undone(
    listed: list[_Listed], by_day: dict[str, tuple[int, _Wording]], notes: _Notes
) -> dict[str, tuple[int, _Wording]]:
    """Leave out every version that a later norm undid, with a remark.

    A version is undone when the version the page lists right after it was
    published after it, comes into force before it, and gives back the
    wording the page lists right before it: from that earlier day on, the
    later norm's wording is in force, so the version undone never is. So a
    decree-law's wording for a day to come is undone by the decree-law's
    repeal before that day, and the wording that a repeal gives back is
    undone by a later norm that gives the repealed wording again from before
    the repeal. Left in, an undone version would make the page look out of
    order, or, folded with an equal wording after it, date that wording from
    its own day.

    Args:
        listed: every version, in the order of the page.
        by_day: the wordings cut, by day, each with where the page lists it.
        notes: the block's remarks, which this extends.
    """
    kept = dict(by_day)
    for place in range(1, len(listed) - 1):
        before, undone, after = listed[place - 1 : place + 2]
        if undone.day is None or undone.published is None or undone.text is None:
            continue
        if before.text is None or after.text != before.text:
            continue
        if after.day is None or after.published is None:
            continue
        if after.day >= undone.day or after.published <= undone.published:
            continue
        held = kept.get(undone.day)
        if held is None or held[0] != place:
            continue
        del kept[undone.day]
        notes.leave_out(
            f"version {undone.day} is undone by the version of {after.day}, published later, "
            "which gives back the wording before it; not cut",
            "undone",
            [undone.day],
        )
    return kept


def _after_left_out(
    by_day: dict[str, tuple[int, _Wording]], left_out: list[str], notes: _Notes
) -> dict[str, tuple[int, _Wording]]:
    """Leave out every wording up to the day of the last version left out, with a remark."""
    if not left_out:
        return by_day
    last = max(left_out)
    if all(day > last for day in by_day):
        return by_day
    notes.leave_out(
        f"the wordings up to {last} are not cut, since the version of {last} is left out",
        "replaced-by-left-out",
        sorted(day for day in by_day if day <= last),
    )
    return {day: item for day, item in by_day.items() if day > last}


def _out_of_order(
    wordings: list[_Wording], places: list[int], last: _Wording | None, notes: _Notes
) -> list[_Wording]:
    """Keep what a page that lists a block's wordings out of the order of their days still says.

    From the first wording out of order on, the page does not say which
    wording was in force when. The wordings before it are kept when they come
    in order and their days are all before every day of the rest. The agency
    writes each wording on the one it lists before it, so the last in the page
    holds every amendment it lists: it is kept, as the wording in force from
    the latest day of the rest. A marker, dated by the earliest day of the
    rest, says that the mirror holds no wording from that day, and the other
    wordings of the rest are not cut. When the page's last wording is itself
    left out, no wording follows the marker.

    Args:
        wordings: the block's wordings, in the order of their days, one per day.
        places: where the page lists each of them.
        last: the wording the page lists last, or None when it is left out.
        notes: the block's remarks, which this extends.
    """
    pairs = sorted(zip(places, wordings, strict=True), key=lambda pair: pair[0])
    listed = [wording for _, wording in pairs]
    days = [wording.day for wording in listed]
    kept = 0
    while kept + 1 < len(days) and days[kept] < min(days[kept + 1 :]):
        kept += 1
    rest = listed[kept:]
    first = min(rest, key=lambda wording: wording.day)
    marker = _Wording(first.day, "", None, None, first.gazette, marker=True)
    opening = (
        "the page lists its wordings out of the order of their days, so a marker from "
        f"{first.day} says that the mirror holds no wording from then"
    )
    if last is None:
        others = [wording.day for wording in rest]
        notes.leave_out(
            f"{opening}, and the page's last wording is left out; {len(others)} "
            f"{'wording is' if len(others) == 1 else 'wordings are'} not cut",
            "out-of-order",
            others,
        )
        return [*listed[:kept], marker]
    latest = max(wording.day for wording in rest)
    others = [wording.day for wording in rest if wording.text != last.text]
    notes.leave_out(
        f"{opening}, and the page's last wording, of {last.day}, is kept from {latest}; "
        f"{len(others)} other {'wording is' if len(others) == 1 else 'wordings are'} not cut",
        "out-of-order",
        others,
    )
    return [*listed[:kept], marker, replace(last, day=latest)]


def _wordings(block: extract.Element, norm: str, made: str | None, notes: _Notes) -> list[_Wording]:
    """Read every version of a block that can be cut cleanly, in date order, one per day.

    A version with no day it came into force is left out: the agency gives
    none for a wording that is not in force, such as one that comes into
    force on a later event, one that never came into force, or an older
    wording that it lists again under a court's ruling.

    A version that cannot be cut cleanly, such as one that holds an image, is
    left out, and so is every wording up to its day: the last of them would
    read as in force after the day it was replaced.

    No version may come into force before the day the norm was made:
    otherwise the block is not cut, an empty list. A version that a later
    norm undid is not cut, as _undone says. The wordings should come in the
    page in the order of their days; where they do not, _out_of_order keeps
    what the page still says, with a marker for what it does not.
    """
    by_day: dict[str, tuple[int, _Wording]] = {}
    left_out: list[str] = []
    last_dated = -1
    listed = [
        _Listed(
            _day(each.attributes.get("fecha_vigencia")),
            _day(each.attributes.get("fecha_publicacion")),
        )
        for each in block.elements("version")
    ]
    for place, version in enumerate(block.elements("version")):
        day = listed[place].day
        if day is None:
            notes.leave_out("a version gives no day it came into force; left out", "no-day", [None])
            continue
        last_dated = place
        if made is not None and day < made:
            notes.leave_out(
                f"version {day} comes before the norm was made; not cut", "before-made", [None]
            )
            return []
        law, reason = _law_text(version)
        if law is None:
            notes.leave_out(f"version {day} holds {reason}; left out", "cannot-cut", [day])
            left_out.append(day)
            continue
        extraction = extract.extract(law)
        if extraction.losses:
            lost = ", ".join(sorted(set(extraction.losses)))
            notes.leave_out(
                f"version {day} holds what text cannot show ({lost}); left out", "cannot-cut", [day]
            )
            left_out.append(day)
            continue
        try:
            text = normalise.normalise(extraction.text)
        except normalise.NormalisationError as error:
            notes.leave_out(f"version {day}: {error}; left out", "cannot-cut", [day])
            left_out.append(day)
            continue
        id_norma = version.attributes.get("id_norma", "")
        if ID_RE.fullmatch(id_norma) is None:
            notes.say(f"version {day} names no norm that published it")
            id_norma = norm
        if day in by_day:
            notes.leave_out(
                f"two versions from {day}; the later one in the page is kept", "same-day", [day]
            )
        title = _title(version, block.attributes.get("titulo", ""))
        wording = _Wording(
            day,
            text,
            title,
            _mark(law),
            gazette_link(id_norma, norm),
            page_day=day,
            written_by=id_norma,
            kept_notes=_kept_notes(version, id_norma),
        )
        by_day[day] = (place, wording)
        listed[place] = replace(listed[place], text=text)
    by_day = _undone(listed, by_day, notes)
    by_day = _after_left_out(by_day, left_out, notes)
    wordings: list[_Wording] = []
    places: list[int] = []
    for place, wording in sorted(by_day.values(), key=lambda item: item[1].day):
        if not wordings or wordings[-1].text != wording.text:
            wordings.append(wording)
            places.append(place)
    if places != sorted(places):
        place, last = max(by_day.values(), key=lambda item: item[0])
        kept = last if place == last_dated else None
        return _out_of_order(wordings, places, kept, notes)
    return wordings


def _is_annex(block: extract.Element) -> bool:
    """Say whether a heading block is an annex: its heading, of class anexo, and then its text.

    A heading block whose only content, the agency's notes left out, is that
    heading is a heading, as the headings of titles and chapters are.
    """
    for version in block.elements("version"):
        parts = version.elements()
        if not parts or parts[0].attributes.get("class") != ANNEX_CLASS:
            continue
        law, _ = _law_text(version)
        if law is None or len(law.elements()) > 1:
            return True
    return False


def _heading(version: extract.Element) -> str | None:
    """Return a version's heading as the id rule reads it: its first paragraph of class articulo."""
    for paragraph in version.elements("p"):
        if paragraph.attributes.get("class") == "articulo":
            return paragraph.text()
    return None


def _named_blocks(
    text: extract.Element,
    problems: list[str],
    not_provisions: Counter[str],
    left_out: list[adapter.LeftOut],
) -> list[tuple[boe_ids.Block, extract.Element]]:
    """Return the blocks the id rule names, in order, counting or remarking the others."""
    found: list[tuple[boe_ids.Block, extract.Element]] = []
    for block in text.elements("bloque"):
        kind = block.attributes.get("tipo", "")
        title, anchor = block.attributes.get("titulo", ""), block.attributes.get("id", "")
        versions = block.elements("version")
        if kind == HEADING_KIND:
            annex = _is_annex(block)
            if not annex:
                not_provisions[kind] += 1
            item = boe_ids.Block(boe_ids.ANNEX if annex else boe_ids.HEADING, title, anchor)
            found.append((item, block))
        elif kind == PROVISION_KIND and versions:
            headings = tuple(_heading(version) for version in versions)
            found.append((boe_ids.Block(boe_ids.PRECEPTO, title, anchor, headings), block))
        elif kind in OTHER_KINDS:
            not_provisions[kind] += 1
        elif kind != PROVISION_KIND:
            notes = _notes(block, None, problems, left_out, short=True)
            notes.leave_out(f"a block of kind {kind!r}, not cut", "unknown-kind", [None])
    return found


def _shared(item: boe_ids.Block, remarks: list[str]) -> adapter.LeftOut:
    """Record a block that the id rule leaves out, since another block still has its id."""
    anchor = item.anchor or "?"
    remark = next(
        (
            remark
            for remark in remarks
            if remark.endswith("; none is cut")
            and anchor in remark.removeprefix("blocks ").split(" would still be ")[0].split(", ")
        ),
        f"{anchor}: another block still has its provision id; not cut",
    )
    return adapter.LeftOut(item.anchor or None, item.title or None, None, None, "shared-id", remark)


def _blocks(
    text: extract.Element,
    norm: str,
    problems: list[str],
    not_provisions: Counter[str],
    left_out: list[adapter.LeftOut],
) -> dict[str, extract.Element]:
    """Return the provision blocks by provision id, leaving out what is not a provision.

    The ids follow contract 1's rule for Spain, which boe_ids applies.
    """
    found = _named_blocks(text, problems, not_provisions, left_out)
    named, remarks = boe_ids.name(norm, [item for item, _ in found])
    problems.extend(remarks)
    blocks: dict[str, extract.Element] = {}
    for (item, block), result in zip(found, named, strict=True):
        provision = result.provision
        if provision is None:
            if item.kind != boe_ids.HEADING:
                left_out.append(_shared(item, remarks))
            continue
        if item.title.startswith("["):
            not_provisions[item.title] += 1
        elif layout.PROVISION_RE.fullmatch(provision) and len(provision) <= layout.PROVISION_MAX:
            blocks[provision] = block
        else:
            notes = _notes(block, None, problems, left_out, short=True)
            notes.leave_out(f"no provision id: {provision!r}", "no-provision-id", [None])
    return blocks


def _parts(data: bytes) -> tuple[extract.Element, extract.Element]:
    """Return the <metadatos> and the <texto> of a norm's page.

    Raises:
        CutError: the page is not a successful response that holds both.
    """
    found = _response_data(data)
    metadata, text = found.first("metadatos"), found.first("texto")
    if metadata is None or text is None:
        message = "the page has no <metadatos> or no <texto>"
        raise CutError(message)
    return metadata, text


def read_norm(data: bytes, retrieved: str) -> tuple[adapter.Norm, tuple[str, ...]]:
    """Read what a norm's page says about the whole norm, without cutting its text.

    The page must be one the cut takes, and the norm is the one its cut gives.

    Raises:
        CutError: the page is not a consolidated text of the interface.
    """
    metadata, _ = _parts(data)
    problems: list[str] = []
    return _norm(metadata, retrieved, problems), tuple(problems)


def _status(wording: _Wording, retrieved: str, current: str) -> str:
    """Return a version's status: a marker's, that of a wording not yet in force, or current."""
    if wording.marker:
        return layout.NOT_HELD
    return "not-yet-in-force" if wording.day > retrieved else current


def cut(data: bytes, retrieved: str) -> adapter.Cut:
    """Cut a norm's page into its norm entry and its provisions' versions.

    Args:
        data: the page as fetched from /id/<id>.
        retrieved: the day it was fetched, YYYY-MM-DD.

    Raises:
        CutError: the page is not a consolidated text of the interface.
    """
    metadata, text = _parts(data)
    problems: list[str] = []
    not_provisions: Counter[str] = Counter()
    left_out: list[adapter.LeftOut] = []
    norm = _norm(metadata, retrieved, problems)
    versions: list[adapter.Version] = []
    blocks = _blocks(text, norm.norm, problems, not_provisions, left_out)
    for provision, block in blocks.items():
        notes = _notes(block, provision, problems, left_out)
        wordings = _wordings(block, norm.norm, norm.dated, notes)
        effective = [w for w in wordings if w.day <= retrieved]
        current = (effective[-1].mark if effective else None) or norm.status
        versions.extend(
            adapter.Version(
                provision=provision,
                version=wording.day,
                title=wording.title,
                text=wording.text,
                status=_status(wording, retrieved, current),
                gazette=wording.gazette,
                notes=None if wording.marker else wording.kept_notes,
                block=None if wording.marker else block.attributes.get("id") or None,
                page_day=None if wording.marker else wording.page_day,
                written_by=None if wording.marker else wording.written_by,
            )
            for wording in wordings
        )
    return adapter.Cut(
        norm=norm,
        language=LANGUAGE,
        authentic=False,
        versions=tuple(versions),
        problems=tuple(problems),
        not_provisions=tuple(sorted(not_provisions.items())),
        left_out=tuple(left_out),
        blocks=tuple(
            (provision, block.attributes.get("id") or None, block.attributes.get("titulo") or None)
            for provision, block in blocks.items()
        ),
    )


@dataclass(frozen=True)
class Gazette:
    """The adapter, as the import uses it."""

    accept: str | None = "application/xml"

    def norm_url(self, norm: str) -> str:
        """Return the link of a norm's page in the interface."""
        return norm_url(norm)

    def norm_from_link(self, url: str) -> str | None:
        """Return the norm a link of the gazette is about, or None."""
        return norm_from_link(url)

    def list_url(self, offset: int, limit: int) -> str:
        """Return the link of one page of the list of every consolidated norm."""
        return list_url(offset, limit)

    def parse_list(self, data: bytes) -> list[adapter.Listed]:
        """Return the norms on one page of the list, with their last update."""
        return parse_list(data)

    def read_norm(self, data: bytes, retrieved: str) -> tuple[adapter.Norm, tuple[str, ...]]:
        """Read what a norm's page says about the whole norm, without cutting its text."""
        return read_norm(data, retrieved)

    def cut(self, data: bytes, retrieved: str) -> adapter.Cut:
        """Cut a norm's page into its norm entry and its provisions' versions."""
        return cut(data, retrieved)


ADAPTER = Gazette()

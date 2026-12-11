"""Tests for the adapter of Spain's official gazette, on real raw copies and on made-up pages."""

from __future__ import annotations

import hashlib
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import adapter
import boe
import importer_fixtures
from importer_fixtures import RETRIEVED

METADATA = {
    "fecha_actualizacion": "20261201T101010Z",
    "identificador": "BOE-A-2020-1",
    "rango": '<rango codigo="1300">Ley</rango>',
    "fecha_disposicion": "20200101",
    "titulo": "Ley 1/2020, de 1 de enero, de prueba.",
    "fecha_publicacion": "20200102",
    "fecha_vigencia": "20200103",
    "estatus_derogacion": "N",
    "estatus_anulacion": "N",
    "vigencia_agotada": "N",
}


def page(blocks: str, **changes: str | None) -> bytes:
    """Return a made-up page of the interface with some blocks and some metadata changed."""
    fields = {**METADATA, **changes}
    lines = []
    for name, value in fields.items():
        if value is None:
            continue
        lines.append(value if value.startswith("<") else f"<{name}>{value}</{name}>")
    metadata = "".join(lines)
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<response><status><code>200</code>'
        f"<text>ok</text></status><data><metadatos>{metadata}</metadatos>"
        f"<texto>{blocks}</texto></data></response>"
    ).encode()


def article(number: str, *versions: str, kind: str = "precepto", titulo: str = "") -> str:
    """Return a block of a made-up page, titled Artículo <number> unless a titulo is given."""
    titulo = titulo or f"Artículo {number}"
    head = f'<bloque id="a{number}" tipo="{kind}" titulo="{titulo}">'
    return f"{head}{''.join(versions)}</bloque>"


def version(
    day: str, *paragraphs: str, norm: str = "BOE-A-2020-1", published: str = "20200102"
) -> str:
    """Return a version of a made-up block, its paragraphs given as XML."""
    when = f' fecha_vigencia="{day}"' if day else ""
    head = f'<version id_norma="{norm}" fecha_publicacion="{published}"{when}>'
    return f"{head}{''.join(paragraphs)}</version>"


def p(text: str, kind: str = "parrafo") -> str:
    return f'<p class="{kind}">{text}</p>'


def heading(number: str, title: str = "Objeto.") -> str:
    return p(f"Artículo {number}. {title}", "articulo")


class Fixtures(unittest.TestCase):
    def test_each_fixture_is_the_raw_copy_its_readme_names(self) -> None:
        readme = (importer_fixtures.FIXTURES / "README.md").read_text(encoding="utf-8")
        for norm in importer_fixtures.NORMS:
            with self.subTest(norm):
                digest = hashlib.sha256(importer_fixtures.raw(norm)).hexdigest()
                self.assertRegex(readme, rf"`{re.escape(norm)}\.xml\.gz` \|.*`{digest}` \|")
        self.assertIn("Fuente de los datos: [Agencia Estatal Boletín Oficial del Estado]", readme)

    def cut(self, norm: str) -> adapter.Cut:
        return boe.cut(importer_fixtures.raw(norm), RETRIEVED)

    def versions(self, cut: adapter.Cut, provision: str) -> list[adapter.Version]:
        return [v for v in cut.versions if v.provision == provision]

    def test_the_constitution(self) -> None:
        cut = self.cut("BOE-A-1978-31229")
        self.assertEqual(cut.norm.norm, "BOE-A-1978-31229")
        self.assertEqual(cut.norm.title, "Constitución Española.")
        self.assertEqual(cut.norm.rank, "constitution")
        self.assertEqual(cut.norm.status, "in-force")
        self.assertEqual(
            (cut.norm.dated, cut.norm.published, cut.norm.in_force_from),
            ("1978-12-27", "1978-12-29", "1978-12-29"),
        )
        self.assertEqual((cut.language, cut.authentic), ("es", False))
        self.assertEqual((cut.provisions, len(cut.versions)), (184, 188))
        self.assertEqual(cut.problems, ())
        self.assertIn(("preambulo", 1), cut.not_provisions)
        thirteen = self.versions(cut, "boe-a-1978-31229/articulo-13")
        self.assertEqual([v.version for v in thirteen], ["1978-12-29", "1992-08-28"])
        self.assertEqual(
            [v.gazette for v in thirteen],
            [
                "https://www.boe.es/buscar/doc.php?id=BOE-A-1978-31229",
                "https://www.boe.es/buscar/doc.php?id=BOE-A-1992-20403",
            ],
        )
        self.assertIsNone(thirteen[0].title)
        self.assertTrue(thirteen[0].text.startswith("Artículo 13\n\n1. Los extranjeros"))
        self.assertIn("sufragio activo y pasivo", thirteen[1].text)
        self.assertNotIn("sufragio activo y pasivo", thirteen[0].text)

    def test_a_long_code_with_many_versions(self) -> None:
        cut = self.cut("BOE-A-2015-11430")
        self.assertEqual(cut.norm.rank, "statute")
        self.assertEqual(cut.provisions, 143)
        self.assertGreater(len(cut.versions), 250)
        counted = Counter(v.provision for v in cut.versions)
        self.assertGreater(max(counted.values()), 5)
        forty_eight = self.versions(cut, "boe-a-2015-11430/articulo-48")
        self.assertEqual(forty_eight[0].title, "Suspensión con reserva de puesto de trabajo")
        self.assertEqual(forty_eight[0].version, "2015-11-13")
        self.assertEqual([v.version for v in forty_eight], sorted(v.version for v in forty_eight))
        self.assertEqual(
            cut.problems,
            ("a37 (Artículo 37): two versions from 2026-10-23; the later one in the page is kept",),
        )
        repealed = self.versions(cut, "boe-a-2015-11430/disposicion-adicional-vigesimoprimera")
        self.assertTrue(repealed[-1].text.endswith("\n\n(Derogada)\n"))
        self.assertEqual({v.status for v in repealed}, {"repealed"})
        seventh = self.versions(cut, "boe-a-2015-11430/disposicion-transitoria-septima")
        self.assertTrue(seventh[0].text.startswith("Disposición transitoria séptima."))
        self.assertNotIn("(*) Téngase en cuenta", seventh[0].text, "the agency's starred note")

    def test_a_short_law(self) -> None:
        cut = self.cut("BOE-A-2018-16672")
        self.assertEqual(
            [(v.provision, v.version, v.status) for v in cut.versions],
            [
                ("boe-a-2018-16672/articulo-unico", "2018-12-07", "in-force"),
                ("boe-a-2018-16672/disposicion-final-unica", "2018-12-07", "in-force"),
            ],
        )
        self.assertEqual(cut.problems, ())

    def test_a_repealed_norm(self) -> None:
        cut = self.cut("BOE-A-2007-5585")
        self.assertEqual((cut.norm.status, cut.norm.ended), ("repealed", "2023-03-02"))
        self.assertEqual({v.status for v in cut.versions}, {"repealed"})
        first = self.versions(cut, "boe-a-2007-5585/articulo-1")
        self.assertEqual(len(first), 1, "a later version that only adds the agency's notes")
        self.assertNotIn("Téngase en cuenta", first[0].text)
        self.assertNotIn("Ref. BOE", first[0].text)

    def test_a_regional_law(self) -> None:
        cut = self.cut("DOGC-f-2019-90507")
        self.assertEqual((cut.norm.norm, cut.norm.rank), ("DOGC-f-2019-90507", "statute"))
        gazettes = {v.gazette for v in cut.versions}
        self.assertIn("https://www.boe.es/buscar/doc.php?id=DOGC-f-2019-90507", gazettes)
        self.assertFalse(any("BOE-A-2019-90507" in (link or "") for link in gazettes))
        self.assertTrue(all(v.provision.startswith("dogc-f-2019-90507/") for v in cut.versions))

    def test_every_fixture_gives_provision_ids_and_stored_texts(self) -> None:
        for norm in importer_fixtures.NORMS:
            cut = self.cut(norm)
            for v in cut.versions:
                with self.subTest(norm, provision=v.provision, version=v.version):
                    self.assertRegex(v.provision, r"^[a-z][a-z0-9-]*/[a-z0-9]+(-[a-z0-9]+)*$")
                    self.assertTrue(v.text.endswith("\n") and not v.text.endswith("\n\n"))
                    self.assertNotIn("\r", v.text)


class Rules(unittest.TestCase):
    def test_the_notes_of_the_agency_are_left_out_and_quoted_text_kept(self) -> None:
        data = page(
            article(
                "1",
                version(
                    "20200103",
                    heading("1"),
                    p('Texto. <a class="refPost">Ref. BOE-A-2021-1</a>'),
                    '<blockquote class="sangrado"><p>«Texto citado.»</p></blockquote>',
                    '<blockquote><p class="nota_pie">Se modifica por la Ley 2/2021.</p>'
                    "</blockquote>",
                    '<blockquote class="noDesde20210101"><p>Téngase en cuenta.</p></blockquote>',
                    p("Norma derogada.", "siempreSeVe"),
                    '<blockquote class="codigos"><p class="parrafo">Véase el artículo 161.1 de la '
                    'Constitución Española. <a class="refPost">Ref. BOE-A-1978-31229#a161</a>.'
                    "</p></blockquote>",
                    p("(*) Entiéndase que se refiere al art. 83.", "cita_con_pleca"),
                    '<blockquote class="nota_pie_2"><p class="nota_pie">Se modifica y se renumera.'
                    '</p><p class="nota_pie_2">Su anterior numeración era art. 50.</p>'
                    "</blockquote>",
                ),
            )
        )
        cut = boe.cut(data, RETRIEVED)
        self.assertEqual(cut.versions[0].text, "Artículo 1. Objeto.\n\nTexto.\n\n«Texto citado.»\n")
        self.assertEqual(cut.versions[0].title, "Objeto")
        self.assertEqual(cut.problems, ())

    def test_each_wording_keeps_the_notes_that_speak_of_it(self) -> None:
        # Article 90 of the VAT Act, BOE-A-1992-28740, with its notes as the agency gives them
        # and its paragraphs shortened. The wording of 1995 gives its day of effect only in the
        # words of its change note; that of 2012 also in an «Atención» whose class dates it.
        # Each version repeats the change notes before it, which name other norms.
        def note(words: str, norm: str, after: str = "") -> str:
            return f'<p class="nota_pie">{words} <a class="refPost">Ref. {norm}</a>{after}</p>'

        of_1994 = note(
            "Se modifica el apartado 1, con efectos desde el 1 de enero de 1995, por el art. "
            "78.1 de la Ley 41/1994, de 30 de diciembre.",
            "BOE-A-1994-28967",
        )
        of_1995 = note(
            "Se modifica el apartado 3 por el art. 28.13 del Real Decreto-Ley 12/1995, de 28 de "
            "diciembre.",
            "BOE-A-1995-27964",
        )
        of_2012 = note(
            "Se modifica el apartado 1, con efectos desde el 1 de septiembre de 2012, por el art. "
            "23.2 del Real Decreto-ley 20/2012, de 13 de julio.",
            "BOE-A-2012-9364",
            ".",
        )
        attention = (
            '<blockquote class="noDesde20120901"><p class="parrafo"><strong>Atención: </strong>'
            "esta última actualización del apartado 1 surte efectos desde el 1 de septiembre de "
            "2012.</p></blockquote>"
        )
        title = heading("90", "Tipo impositivo general.")
        data = page(
            article(
                "90",
                version("19930101", title, p("Uno. 15."), norm="BOE-A-1992-28740"),
                version(
                    "19950120",
                    title,
                    p("Uno. 16."),
                    f"<blockquote>{of_1994}</blockquote>",
                    norm="BOE-A-1994-28967",
                    published="19941231",
                ),
                version(
                    "19960101",
                    title,
                    p("Uno. 16."),
                    p("Tres. Bis."),
                    f"<blockquote>{of_1995}{of_1994}</blockquote>",
                    norm="BOE-A-1995-27964",
                    published="19951230",
                ),
                version(
                    "20120715",
                    title,
                    p("Uno. 21."),
                    attention,
                    p("Tres. Bis."),
                    f"<blockquote>{of_2012}{of_1995}{of_1994}</blockquote>",
                    norm="BOE-A-2012-9364",
                    published="20120714",
                ),
            ),
            identificador="BOE-A-1992-28740",
            fecha_disposicion="19921228",
            fecha_publicacion="19921229",
            fecha_vigencia="19930101",
        )
        cut = boe.cut(data, RETRIEVED)
        self.assertEqual(
            [(v.version, v.block, v.page_day, v.written_by) for v in cut.versions],
            [
                ("1993-01-01", "a90", "1993-01-01", "BOE-A-1992-28740"),
                ("1995-01-20", "a90", "1995-01-20", "BOE-A-1994-28967"),
                ("1996-01-01", "a90", "1996-01-01", "BOE-A-1995-27964"),
                ("2012-07-15", "a90", "2012-07-15", "BOE-A-2012-9364"),
            ],
        )
        self.assertEqual(
            [v.notes for v in cut.versions],
            [
                (),
                (
                    adapter.Note(
                        "nota_pie",
                        "Se modifica el apartado 1, con efectos desde el 1 de enero de 1995, por "
                        "el art. 78.1 de la Ley 41/1994, de 30 de diciembre. Ref. BOE-A-1994-28967",
                        False,
                        None,
                        ("1995-01-01",),
                    ),
                ),
                (
                    adapter.Note(
                        "nota_pie",
                        "Se modifica el apartado 3 por el art. 28.13 del Real Decreto-Ley 12/1995, "
                        "de 28 de diciembre. Ref. BOE-A-1995-27964",
                        False,
                        None,
                        (),
                    ),
                ),
                (
                    adapter.Note(
                        "noDesde20120901",
                        "Atención: esta última actualización del apartado 1 surte efectos desde el "
                        "1 de septiembre de 2012.",
                        False,
                        "2012-09-01",
                        ("2012-09-01",),
                    ),
                    adapter.Note(
                        "nota_pie",
                        "Se modifica el apartado 1, con efectos desde el 1 de septiembre de 2012, "
                        "por el art. 23.2 del Real Decreto-ley 20/2012, de 13 de julio. Ref. "
                        "BOE-A-2012-9364.",
                        False,
                        None,
                        ("2012-09-01",),
                    ),
                ),
            ],
        )
        self.assertNotIn("Atención", cut.versions[-1].text)

    def test_a_note_s_days_come_from_its_class_and_from_its_words(self) -> None:
        # Each case: a note beside a wording of BOE-A-2020-2, then the note kept, or None.
        own = '<a class="refPost">Ref. BOE-A-2020-2#df-10</a>'
        cases: dict[str, tuple[str, adapter.Note | None]] = {
            # The class the agency gives notes on court rulings and partial repeals, which
            # dates nothing; «de 1 de junio» follows none of the phrases.
            "a class that gives no day": (
                '<blockquote class="noDesde99999999"><p class="parrafo">Se declara '
                "inconstitucional y nulo el inciso destacado del apartado 2 por Sentencia del TC "
                '149/2000, de 1 de junio. <a class="refPost">Ref. BOE-T-2000-12320</a> .</p>'
                "</blockquote>",
                adapter.Note(
                    "noDesde99999999",
                    "Se declara inconstitucional y nulo el inciso destacado del apartado 2 por "
                    "Sentencia del TC 149/2000, de 1 de junio. Ref. BOE-T-2000-12320 .",
                    False,
                    None,
                    (),
                ),
            ),
            "two days, in the order of the words": (
                '<blockquote class="nota_pie_2"><p class="nota_pie_2">Esta modificación entra en '
                "vigor el 18 de marzo de 2020, con efectos desde el 1 de enero de 2020, según "
                f"establece la disposición final 10. {own}</p></blockquote>",
                adapter.Note(
                    "nota_pie_2",
                    "Esta modificación entra en vigor el 18 de marzo de 2020, con efectos desde el "
                    "1 de enero de 2020, según establece la disposición final 10. Ref. "
                    "BOE-A-2020-2#df-10",
                    False,
                    None,
                    ("2020-03-18", "2020-01-01"),
                ),
            ),
            "three phrases, «produce efectos» among them": (
                '<blockquote class="nota_pie_2"><p class="nota_pie_2">La derogación del apartado 4 '
                "produce efectos el 1 de enero de 2022, la modificación del apartado 2 entra en "
                "vigor el 1 de enero de 2021, y el nuevo apartado 5 entra en vigor el 18 de marzo "
                f"de 2020. {own}</p></blockquote>",
                adapter.Note(
                    "nota_pie_2",
                    "La derogación del apartado 4 produce efectos el 1 de enero de 2022, la "
                    "modificación del apartado 2 entra en vigor el 1 de enero de 2021, y el nuevo "
                    "apartado 5 entra en vigor el 18 de marzo de 2020. Ref. BOE-A-2020-2#df-10",
                    False,
                    None,
                    ("2022-01-01", "2021-01-01", "2020-03-18"),
                ),
            ),
            "capitals, «1º», and a day that is not a date": (
                '<blockquote><p class="nota_pie">Se modifica, Con Efectos de 1º de enero de 2021 '
                f"y con efectos de 31 de febrero de 2021. {own}</p></blockquote>",
                adapter.Note(
                    "nota_pie",
                    "Se modifica, Con Efectos de 1º de enero de 2021 y con efectos de 31 de "
                    "febrero de 2021. Ref. BOE-A-2020-2#df-10",
                    False,
                    None,
                    ("2021-01-01",),
                ),
            ),
            "a full stop between the phrase and the day": (
                '<blockquote><p class="nota_pie">Se modifica y entra en vigor. Desde el 1 de enero '
                f"de 2021 se aplica. {own}</p></blockquote>",
                adapter.Note(
                    "nota_pie",
                    "Se modifica y entra en vigor. Desde el 1 de enero de 2021 se aplica. Ref. "
                    "BOE-A-2020-2#df-10",
                    False,
                    None,
                    (),
                ),
            ),
            "an earlier wording quoted, whose days are not read": (
                '<blockquote class="soloTexto"><p class="parrafo">Téngase en cuenta que esta '
                f"actualización, establecida por el art. único.5, {own} , entra en vigor el 1 de "
                'enero de 2021. Redacción anterior: "2. Con efectos desde el 1 de enero de 2019, '
                'las pensiones se revalorizarán."</p></blockquote>',
                adapter.Note(
                    "soloTexto",
                    "Téngase en cuenta que esta actualización, establecida por el art. único.5, "
                    "Ref. BOE-A-2020-2#df-10 , entra en vigor el 1 de enero de 2021.",
                    True,
                    None,
                    ("2021-01-01",),
                ),
            ),
            "nothing of its own before the earlier wording": (
                '<blockquote class="soloTexto"><p class="parrafo">Redacción anterior: "2. Texto." '
                f"{own}</p></blockquote>",
                None,
            ),
            "a note of another norm": (
                '<blockquote><p class="nota_pie">Se modifica, con efectos de 1 de enero de 2021. '
                '<a class="refPost">Ref. BOE-A-2020-20</a></p></blockquote>',
                None,
            ),
            "a note that names the norm outside the agency's reference": (
                '<blockquote><p class="nota_pie">Se modifica por BOE-A-2020-2, con efectos de 1 '
                "de enero de 2021.</p></blockquote>",
                None,
            ),
        }
        for name, (notes, kept) in cases.items():
            with self.subTest(name):
                data = page(
                    article(
                        "1",
                        version("20200103", heading("1"), p("Uno.")),
                        version("20200601", heading("1"), p("Dos."), notes, norm="BOE-A-2020-2"),
                    )
                )
                cut = boe.cut(data, RETRIEVED)
                self.assertEqual(cut.versions[-1].notes, () if kept is None else (kept,))
                self.assertEqual(cut.versions[-1].text, "Artículo 1. Objeto.\n\nDos.\n")

    def test_a_marker_keeps_no_notes_and_the_wording_after_it_keeps_its_own(self) -> None:
        # The page lists a wording of 2020-06-01 after one of 2021-01-01: the mirror holds the
        # page's last wording from 2021-01-01, with the notes and the day the page gives it,
        # and a marker from 2020-06-01, which keeps no notes.
        def note(norm: str) -> str:
            return (
                f'<blockquote><p class="nota_pie">Se modifica. <a class="refPost">Ref. {norm}</a>'
                "</p></blockquote>"
            )

        data = page(
            article(
                "1",
                version("20200103", heading("1"), p("Uno.")),
                version(
                    "20210101", heading("1"), p("Dos."), note("BOE-A-2020-2"), norm="BOE-A-2020-2"
                ),
                version(
                    "20200601", heading("1"), p("Tres."), note("BOE-A-2020-3"), norm="BOE-A-2020-3"
                ),
            )
        )
        cut = boe.cut(data, RETRIEVED)
        self.assertEqual(
            [
                (v.version, v.status == "not-held", v.page_day, v.written_by, v.notes)
                for v in cut.versions
            ],
            [
                ("2020-01-03", False, "2020-01-03", "BOE-A-2020-1", ()),
                ("2020-06-01", True, None, None, None),
                (
                    "2021-01-01",
                    False,
                    "2020-06-01",
                    "BOE-A-2020-3",
                    (adapter.Note("nota_pie", "Se modifica. Ref. BOE-A-2020-3", False, None, ()),),
                ),
            ],
        )

    def test_a_version_the_adapter_cannot_cut_cleanly_is_left_out_and_said(self) -> None:
        cases = {
            "unknown class": '<blockquote class="nuevo"><p>?</p></blockquote>',
            "image": '<p class="imagen"><img src="data:image/png;base64,AAAA"/></p>',
        }
        for name, extra in cases.items():
            data = page(
                article(
                    "1",
                    version("20200103", heading("1"), extra),
                    version("20210101", heading("1"), p("Dos.")),
                )
            )
            with self.subTest(name):
                cut = boe.cut(data, RETRIEVED)
                self.assertEqual([v.version for v in cut.versions], ["2021-01-01"])
                self.assertEqual(len(cut.problems), 1)
                self.assertIn("version 2020-01-03", cut.problems[0])
                self.assertIn("left out", cut.problems[0])

    def test_the_wordings_up_to_a_version_left_out_are_not_cut(self) -> None:
        # Kept, the wording before a version left out would read as in force after the day it
        # was replaced, as the Social Security Act's article 210 of 2016 would, whose wordings
        # of 2022 and 2025 hold images.
        image = '<p class="imagen"><img src="data:image/png;base64,AAAA"/></p>'
        cases = {
            "the latest version": (
                (
                    version("20200103", heading("1"), p("Uno.")),
                    version("20210101", heading("1"), image),
                ),
                [],
            ),
            "a version between two": (
                (
                    version("20200103", heading("1"), p("Uno.")),
                    version("20210101", heading("1"), image),
                    version("20220101", heading("1"), p("Tres.")),
                ),
                [("boe-a-2020-1/articulo-1", "2022-01-01")],
            ),
            "a version of the same day": (
                (
                    version("20210101", heading("1"), p("Uno.")),
                    version("20210101", heading("1"), image),
                ),
                [],
            ),
        }
        kept = article("2", version("20200103", heading("2"), p("Uno.")))
        for name, (versions, cut_from_1) in cases.items():
            with self.subTest(name):
                cut = boe.cut(page(article("1", *versions) + kept), RETRIEVED)
                self.assertEqual(
                    [(v.provision, v.version) for v in cut.versions],
                    [*cut_from_1, ("boe-a-2020-1/articulo-2", "2020-01-03")],
                )
                self.assertEqual(len(cut.problems), 2)
                self.assertIn("version 2021-01-01 holds what text cannot show", cut.problems[0])
                self.assertEqual(
                    cut.problems[1],
                    "a1 (Artículo 1): the wordings up to 2021-01-01 are not cut, since the "
                    "version of 2021-01-01 is left out",
                )

    def test_versions_are_one_per_day_and_unchanged_texts_folded(self) -> None:
        # The last version repeats, out of its place, the wording in force on its day, as the
        # agency lists a block again to add a note: it changes nothing.
        data = page(
            article(
                "1",
                version("20200103", heading("1"), p("Uno.")),
                version("20210101", heading("1"), p("Dos.")),
                version("20210101", heading("1"), p("Dos bis.")),
                version("20220101", heading("1"), p("Tres.")),
                version("20230101", heading("1"), p("Tres.")),
                version("20200601", heading("1"), p("Uno.")),
            )
        )
        cut = boe.cut(data, RETRIEVED)
        self.assertEqual(
            [(v.version, v.text.split("\n\n")[1].strip()) for v in cut.versions],
            [("2020-01-03", "Uno."), ("2021-01-01", "Dos bis."), ("2022-01-01", "Tres.")],
        )
        self.assertEqual(
            cut.problems,
            ("a1 (Artículo 1): two versions from 2021-01-01; the later one in the page is kept",),
        )

    def test_a_block_listed_out_of_the_order_of_its_days_keeps_what_the_page_says(self) -> None:
        # Each case: the versions in page order, then the versions cut, each as its day, its
        # text (None for a marker) and its gazette item, then the remark.
        cases = {
            # Two amendments of one summer, the later listed first, as article 599 of the
            # Judiciary Act: the last wording holds both, and no wording is given between them.
            "an amendment listed after a later one": (
                (
                    version("20200103", heading("1"), p("Uno.")),
                    version("20220101", heading("1"), p("Dos."), norm="BOE-A-2021-2"),
                    version("20240822", heading("1"), p("Tres."), norm="BOE-A-2024-3"),
                    version("20240806", heading("1"), p("Tres y cuatro."), norm="BOE-A-2024-4"),
                ),
                [
                    ("2020-01-03", "Uno.", "BOE-A-2020-1"),
                    ("2022-01-01", "Dos.", "BOE-A-2021-2"),
                    ("2024-08-06", None, "BOE-A-2024-4"),
                    ("2024-08-22", "Tres y cuatro.", "BOE-A-2024-4"),
                ],
                "a marker from 2024-08-06 says that the mirror holds no wording from then, and "
                "the page's last wording, of 2024-08-06, is kept from 2024-08-22; 1 other "
                "wording is not cut",
            ),
            # A decree-law's wording for a later day, then a wording from before that day that
            # is not the one listed before the decree-law's, as the Social Security Act's
            # article 275: the page does not say that the decree-law was undone.
            "a decree-law's wording, then another one from before its day": (
                (
                    version("20200103", heading("1"), p("Uno.")),
                    version("20210101", heading("1"), p("Dos."), norm="BOE-A-2020-2"),
                    version(
                        "20240601",
                        heading("1"),
                        p("Tres."),
                        norm="BOE-A-2023-3",
                        published="20231220",
                    ),
                    version(
                        "20240112",
                        heading("1"),
                        p("Dos bis."),
                        norm="BOE-A-2024-4",
                        published="20240112",
                    ),
                    version(
                        "20240523",
                        heading("1"),
                        p("Cuatro."),
                        norm="BOE-A-2024-5",
                        published="20240522",
                    ),
                ),
                [
                    ("2020-01-03", "Uno.", "BOE-A-2020-1"),
                    ("2021-01-01", "Dos.", "BOE-A-2020-2"),
                    ("2024-01-12", None, "BOE-A-2024-4"),
                    ("2024-06-01", "Cuatro.", "BOE-A-2024-5"),
                ],
                "a marker from 2024-01-12 says that the mirror holds no wording from then, and "
                "the page's last wording, of 2024-05-23, is kept from 2024-06-01; 2 other "
                "wordings are not cut",
            ),
            "two wordings listed the wrong way round": (
                (
                    version("20220101", heading("1"), p("Dos.")),
                    version("20210101", heading("1"), p("Uno."), norm="BOE-A-2020-2"),
                ),
                [("2021-01-01", None, "BOE-A-2020-2"), ("2022-01-01", "Uno.", "BOE-A-2020-2")],
                "a marker from 2021-01-01 says that the mirror holds no wording from then, and "
                "the page's last wording, of 2021-01-01, is kept from 2022-01-01; 1 other "
                "wording is not cut",
            ),
            # The wording of 2023 comes in order, but after a day of the rest: it is not kept.
            "a wording in order after a day of the rest": (
                (
                    version("20200103", heading("1"), p("Uno.")),
                    version("20230101", heading("1"), p("Dos."), norm="BOE-A-2022-2"),
                    version("20220101", heading("1"), p("Tres."), norm="BOE-A-2021-3"),
                    version("20240101", heading("1"), p("Cuatro."), norm="BOE-A-2023-4"),
                ),
                [
                    ("2020-01-03", "Uno.", "BOE-A-2020-1"),
                    ("2022-01-01", None, "BOE-A-2021-3"),
                    ("2024-01-01", "Cuatro.", "BOE-A-2023-4"),
                ],
                "a marker from 2022-01-01 says that the mirror holds no wording from then, and "
                "the page's last wording, of 2024-01-01, is kept from 2024-01-01; 2 other "
                "wordings are not cut",
            ),
        }
        for name, (versions, expected, remark) in cases.items():
            with self.subTest(name):
                cut = boe.cut(page(article("1", *versions)), RETRIEVED)
                self.assertEqual(
                    [
                        (
                            v.version,
                            None if v.status == "not-held" else v.text.split("\n\n")[1].strip(),
                            v.gazette.rsplit("=", 1)[1] if v.gazette else None,
                        )
                        for v in cut.versions
                    ],
                    expected,
                )
                opening = (
                    "a1 (Artículo 1): the page lists its wordings out of the order of their days"
                )
                self.assertEqual(cut.problems, (f"{opening}, so {remark}",))
                [marker] = [v for v in cut.versions if v.status == "not-held"]
                self.assertEqual((marker.title, marker.text), (None, ""))
                self.assertEqual({v.status for v in cut.versions if v is not marker}, {"in-force"})

    def test_a_version_that_a_later_norm_undid_is_not_cut(self) -> None:
        # Each case: the versions in page order, each with its day, text, norm and the day the
        # norm was published, then the versions cut, then the days of the versions undone.
        uno = ("20200103", "Uno.", "BOE-A-2020-1", "20200102")
        cases = {
            # A decree-law's wording for 1 June 2024, repealed on 12 January before its day came,
            # then the wording of another decree-law, as the Social Security Act's article 274.
            "a decree-law repealed before its day came": (
                [
                    uno,
                    ("20210101", "Dos.", "BOE-A-2020-2", "20201231"),
                    ("20240601", "Tres.", "BOE-A-2023-3", "20231220"),
                    ("20240112", "Dos.", "BOE-A-2024-4", "20240112"),
                    ("20240523", "Cuatro.", "BOE-A-2024-5", "20240522"),
                ],
                [
                    ("2020-01-03", "Uno.", "BOE-A-2020-1"),
                    ("2021-01-01", "Dos.", "BOE-A-2020-2"),
                    ("2024-05-23", "Cuatro.", "BOE-A-2024-5"),
                ],
                [("2024-06-01", "2024-01-12")],
            ),
            # The same, where the repeal that took the place of the decree-law's has its words,
            # as the Social Security Act's twenty-seventh additional provision: folded with the
            # decree-law's, the repeal would be kept from the decree-law's day.
            "a repeal repealed before its day came, then made again for a later day": (
                [
                    uno,
                    ("20240601", "(Derogado)", "BOE-A-2023-3", "20231220"),
                    ("20240112", "Uno.", "BOE-A-2024-4", "20240112"),
                    ("20241101", "(Derogado)", "BOE-A-2024-5", "20240522"),
                ],
                [
                    ("2020-01-03", "Uno.", "BOE-A-2020-1"),
                    ("2024-11-01", "(Derogado)", "BOE-A-2024-5"),
                ],
                [("2024-06-01", "2024-01-12")],
            ),
            # A decree-law's wording, its repeal, then a later decree-law that gives the wording
            # again from the first one's day, as the Social Security Act's thirty-fifth
            # transitional provision: the wording the repeal gave back is not cut.
            "a wording made again from before its repeal": (
                [
                    uno,
                    ("20251229", "Dos.", "BOE-A-2025-2", "20251224"),
                    ("20260128", "Uno.", "BOE-A-2026-3", "20260128"),
                    ("20251229", "Dos.", "BOE-A-2026-4", "20260204"),
                ],
                [("2020-01-03", "Uno.", "BOE-A-2020-1"), ("2025-12-29", "Dos.", "BOE-A-2026-4")],
                [("2026-01-28", "2025-12-29")],
            ),
            # The version listed after the decree-law's was published first: the page does not
            # say that it undid the decree-law, and the wordings are cut as ever.
            "a version published before the one listed before it": (
                [
                    uno,
                    ("20240601", "Dos.", "BOE-A-2024-2", "20240501"),
                    ("20240112", "Uno.", "BOE-A-2023-3", "20231201"),
                ],
                [("2020-01-03", "Uno.", "BOE-A-2020-1"), ("2024-06-01", "Dos.", "BOE-A-2024-2")],
                [],
            ),
            # The version listed after it gives a wording other than the one before it: the
            # page does not say which wording was in force when.
            "a version that gives back another wording": (
                [
                    uno,
                    ("20240601", "Dos.", "BOE-A-2023-2", "20231220"),
                    ("20240112", "Uno bis.", "BOE-A-2024-3", "20240112"),
                ],
                [
                    ("2020-01-03", "Uno.", "BOE-A-2020-1"),
                    ("2024-01-12", None, "BOE-A-2024-3"),
                    ("2024-06-01", "Uno bis.", "BOE-A-2024-3"),
                ],
                [],
            ),
        }
        for name, (listed, expected, undone) in cases.items():
            with self.subTest(name):
                versions = [
                    version(day, heading("1"), p(text), norm=norm, published=published)
                    for day, text, norm, published in listed
                ]
                cut = boe.cut(page(article("1", *versions)), RETRIEVED)
                self.assertEqual(
                    [
                        (
                            v.version,
                            None if v.status == "not-held" else v.text.split("\n\n")[1].strip(),
                            v.gazette.rsplit("=", 1)[1] if v.gazette else None,
                        )
                        for v in cut.versions
                    ],
                    expected,
                )
                self.assertEqual(
                    [problem for problem in cut.problems if "undone" in problem],
                    [
                        f"a1 (Artículo 1): version {day} is undone by the version of {later}, "
                        "published later, which gives back the wording before it; not cut"
                        for day, later in undone
                    ],
                )

    def test_no_wording_follows_the_marker_when_the_page_s_last_wording_is_left_out(self) -> None:
        # The page's last wording holds an image: the wording listed before it lacks its
        # amendment, so it cannot stand for the latest day.
        image = '<p class="imagen"><img src="data:image/png;base64,AAAA"/></p>'
        versions = (
            version("20200103", heading("1"), p("Uno.")),
            version("20240101", heading("1"), p("Dos."), norm="BOE-A-2023-2"),
            version("20220101", heading("1"), p("Tres."), norm="BOE-A-2021-3"),
            version("20210101", heading("1"), image, norm="BOE-A-2020-4"),
        )
        cut = boe.cut(page(article("1", *versions)), RETRIEVED)
        self.assertEqual(
            [(v.version, v.status, v.gazette) for v in cut.versions],
            [("2022-01-01", "not-held", "https://www.boe.es/buscar/doc.php?id=BOE-A-2021-3")],
        )
        self.assertEqual(
            cut.problems[-1],
            "a1 (Artículo 1): the page lists its wordings out of the order of their days, so a "
            "marker from 2022-01-01 says that the mirror holds no wording from then, and the "
            "page's last wording is left out; 2 wordings are not cut",
        )

    def test_the_last_wording_kept_after_the_fetch_is_not_yet_in_force(self) -> None:
        versions = (
            version("20200103", heading("1", "Objeto."), p("Uno.")),
            version("20301001", heading("1", "Fin."), p("Dos.")),
            version("20250101", heading("1", "Alcance."), p("Tres.")),
        )
        cut = boe.cut(page(article("1", *versions)), RETRIEVED)
        self.assertEqual(
            [(v.version, v.status, v.title) for v in cut.versions],
            [
                ("2020-01-03", "in-force", "Objeto"),
                ("2025-01-01", "not-held", None),
                ("2030-10-01", "not-yet-in-force", "Alcance"),
            ],
        )

    def test_a_block_with_a_version_before_the_norm_was_made_is_not_cut(self) -> None:
        cases = {
            # The VAT Act's article 115 has a version of 0998-01-01, with the text of the one
            # before it, and the Corporate Income Tax Act's article 22 an amendment of 2016
            # dated 2006-12-03.
            "with the text of the next": (
                version("09980101", heading("1"), p("Uno.")),
                version("20200103", heading("1"), p("Uno.")),
                version("20210101", heading("1"), p("Dos.")),
            ),
            "with a text of its own": (
                version("20200103", heading("1"), p("Uno.")),
                version("20061203", heading("1"), p("Dos.")),
            ),
        }
        kept = article("2", version("20200103", heading("2"), p("Uno.")))
        for name, versions in cases.items():
            with self.subTest(name):
                cut = boe.cut(page(article("1", *versions) + kept), RETRIEVED)
                self.assertEqual([v.provision for v in cut.versions], ["boe-a-2020-1/articulo-2"])
                self.assertEqual(len(cut.problems), 1)
                self.assertRegex(
                    cut.problems[0],
                    r"^a1 \(Artículo 1\): version (0998-01-01|2006-12-03) comes before the "
                    r"norm was made; not cut$",
                )

    def test_a_version_without_a_day_is_left_out(self) -> None:
        # As the Civil Code's article 56 lists a wording of 2015 that never came into force,
        # and the standing orders of the Congress one that comes into force in a later term.
        data = page(
            article(
                "1",
                version("20200103", heading("1"), p("Uno.")),
                version("", heading("1"), p("Dos.")),
                version("20210101", heading("1"), p("Tres.")),
                version("", heading("1"), p("Cuatro.")),
            )
        )
        cut = boe.cut(data, RETRIEVED)
        self.assertEqual(
            [(v.version, v.text.split("\n\n")[1].strip()) for v in cut.versions],
            [("2020-01-03", "Uno."), ("2021-01-01", "Tres.")],
        )
        self.assertEqual(
            cut.problems,
            ("a1 (Artículo 1): a version gives no day it came into force; left out",) * 2,
        )

    def test_the_status_of_a_provision(self) -> None:
        derogado = version("20240101", heading("1"), p("(Derogado)"))
        anulado = version("20240101", heading("1"), p("(Anulado)."))
        future = version("20270101", heading("1"), p("Dos."))
        first = version("20200103", heading("1"), p("Uno."))
        cases = {
            "in force": ([first], {}, ["in-force"]),
            "repealed by a mark": ([first, derogado], {}, ["repealed", "repealed"]),
            "repealed by a mark after the label": (
                [first, version("20240101", p("Artículo 1. (Derogado)", "articulo"))],
                {},
                ["repealed", "repealed"],
            ),
            "repealed by a mark after the label and a no-break space": (
                [
                    first,
                    version("20240101", p("Artículo 1.\N{NO-BREAK SPACE}(Derogado)", "articulo")),
                ],
                {},
                ["repealed", "repealed"],
            ),
            "repealed by a mark before a paragraph of white space": (
                [
                    first,
                    version(
                        "20240101", heading("1"), p("(Sin contenido)"), p("\N{NO-BREAK SPACE}")
                    ),
                ],
                {},
                ["repealed", "repealed"],
            ),
            "repealed by a mark after headings, however many": (
                [
                    first,
                    version(
                        "20240101",
                        p("TÍTULO XIX bis", "titulo_num"),
                        p("De los delitos de corrupción", "titulo_tit"),
                        p("(Suprimido)", "centro_negrita"),
                    ),
                ],
                {},
                ["repealed", "repealed"],
            ),
            "a mark after a paragraph that is not a heading is not a mark of the whole": (
                [first, version("20240101", heading("1"), p("Uno."), p("(Derogado)"))],
                {},
                ["in-force", "in-force"],
            ),
            "a mark after a heading is not a mark of the whole": (
                [first, version("20240101", p("Artículo 1. Objeto. (Derogado)", "articulo"))],
                {},
                ["in-force", "in-force"],
            ),
            "annulled by a mark": ([first, anulado], {}, ["annulled", "annulled"]),
            "a wording not yet in force": ([first, future], {}, ["in-force", "not-yet-in-force"]),
            "repealed with its norm": (
                [first],
                {"estatus_derogacion": "S", "fecha_derogacion": "20250101"},
                ["repealed"],
            ),
            "spent with its norm": ([first], {"vigencia_agotada": "S"}, ["spent"]),
        }
        for name, (versions, changes, statuses) in cases.items():
            with self.subTest(name):
                cut = boe.cut(page(article("1", *versions), **changes), RETRIEVED)
                self.assertEqual([v.status for v in cut.versions], statuses)

    def test_the_title_is_the_heading_without_its_label(self) -> None:
        cases = {
            "the label alone, the block's title abridged": (
                "240",
                "Art 240",
                "Artículo 240.",
                None,
            ),
            "the label alone, the block's title in words": (
                "208",
                "Artículo doscientos ocho",
                "Artículo 208.",
                None,
            ),
            "a heading after the label, the block's title in words": (
                "208",
                "Artículo doscientos ocho",
                "Artículo 208. Objeto.",
                "Objeto",
            ),
            "a number in words the id rule does not read": (
                "100",
                "Artículo ciento",
                "Artículo cien",
                None,
            ),
            "a suffix the id rule does not read": (
                "163",
                "Artículo 163 sexvivies",
                "Artículo 163 sexvicies. Devengo.",
                "Devengo",
            ),
            "a full stop inside the number": (
                "9",
                "Artículo 9.2",
                "Artículo 9.2. Objeto.",
                "Objeto",
            ),
            "a sign after the number": ("1", "Artículo 1", "Artículo 1.º Objeto", "Objeto"),
            "a range": ("1231", "Artículos 1231 a 1253", "Arts. 1231 a 1253.", None),
            "a disposition without its number": (
                "1",
                "Disposición adicional primera",
                "DISPOSICION ADICIONAL",
                None,
            ),
            "an ordinal alone": ("1", "Disposición transitoria primera", "Primera.", None),
            "a disposition whose number the id rule does not read": (
                "62",
                "Disposición adicional sexagésima segunda",
                "Disposición adicional nueva [sic]. Mejora de la gestión.",
                "Mejora de la gestión",
            ),
            "a heading that starts as a label does": (
                "121",
                "Artículo 121",
                "Artículo 121. Disposición de activos del Fondo.",
                "Disposición de activos del Fondo",
            ),
            "a mark after the label": ("1231", "Art 1231", "Artículo 1231. (Derogado)", None),
        }
        for name, (number, titulo, text, title) in cases.items():
            with self.subTest(name):
                block = article(
                    number, version("20200103", p(text, "articulo"), p("Uno.")), titulo=titulo
                )
                cut = boe.cut(page(block), RETRIEVED)
                self.assertEqual([v.title for v in cut.versions], [title])
                self.assertEqual(cut.problems, ())
        annex = (
            '<bloque id="ai" tipo="encabezado" titulo="ANEXO I">'
            + version("20200103", p("ANEXO I. Cuadro de valores", "anexo"), p("Uno."))
            + "</bloque>"
        )
        cut = boe.cut(page(annex), RETRIEVED)
        self.assertEqual([v.title for v in cut.versions], ["Cuadro de valores"])

    def test_the_status_of_a_norm(self) -> None:
        cases = {
            "in-force": ({}, None),
            "repealed": ({"estatus_derogacion": "S", "fecha_derogacion": "20250101"}, "2025-01-01"),
            "annulled": (
                {
                    "estatus_derogacion": "S",
                    "estatus_anulacion": "S",
                    "fecha_anulacion": "20240505",
                },
                "2024-05-05",
            ),
            "spent": ({"vigencia_agotada": "S"}, None),
            "not-yet-in-force": ({"fecha_vigencia": "20270101"}, None),
        }
        for status, (changes, ended) in cases.items():
            with self.subTest(status):
                norm = boe.cut(page("", **changes), RETRIEVED).norm
                self.assertEqual((norm.status, norm.ended), (status, ended))

    def test_the_norm_entry_reads_the_metadata(self) -> None:
        norm = boe.cut(page(""), RETRIEVED).norm
        self.assertEqual(
            norm,
            adapter.Norm(
                norm="BOE-A-2020-1",
                title="Ley 1/2020, de 1 de enero, de prueba.",
                rank="statute",
                dated="2020-01-01",
                published="2020-01-02",
                in_force_from="2020-01-03",
                ended=None,
                updated="2026-12-01",
                status="in-force",
            ),
        )

    def test_an_unknown_rank_is_other_and_said(self) -> None:
        cut = boe.cut(page("", rango='<rango codigo="9999">Nueva</rango>'), RETRIEVED)
        self.assertEqual(cut.norm.rank, "other")
        self.assertIn("9999", cut.problems[0])

    def test_the_norm_is_read_alone_as_the_cut_reads_it(self) -> None:
        pages = [importer_fixtures.raw(norm) for norm in importer_fixtures.NORMS]
        pages.append(page(article("1", version("20200103", p("Uno."))), fecha_vigencia="20270101"))
        for data in pages:
            with self.subTest(data[:200]):
                cut = boe.cut(data, RETRIEVED)
                self.assertEqual(boe.ADAPTER.read_norm(data, RETRIEVED), (cut.norm, ()))
        unknown = page("", rango='<rango codigo="9999">Nueva</rango>')
        norm, remarks = boe.read_norm(unknown, RETRIEVED)
        self.assertEqual((norm.rank, len(remarks)), ("other", 1))
        self.assertIn("9999", remarks[0])

    def test_blocks_that_are_not_provisions_are_left_out(self) -> None:
        blocks = (
            '<bloque id="pr" tipo="preambulo" titulo="[preambulo]">'
            + version("20200103", p("P."))
            + "</bloque>"
            + '<bloque id="ir" tipo="precepto" titulo="[Información relacionada]">'
            + version("20200103", p("I."))
            + "</bloque>"
            + '<bloque id="x" tipo="parte_nueva" titulo="Parte">'
            + version("20200103", p("X."))
            + "</bloque>"
            + article("1", version("20200103", heading("1"), p("Uno.")))
        )
        cut = boe.cut(page(blocks), RETRIEVED)
        self.assertEqual([v.provision for v in cut.versions], ["boe-a-2020-1/articulo-1"])
        self.assertEqual(dict(cut.not_provisions), {"preambulo": 1, "[Información relacionada]": 1})
        self.assertEqual(cut.problems, ("x: a block of kind 'parte_nueva', not cut",))

    def test_an_annex_is_a_provision_and_other_headings_are_not(self) -> None:
        blocks = (
            '<bloque id="ti" tipo="encabezado" titulo="TÍTULO I">'
            + version("20200103", p("TÍTULO I", "titulo_num"), p("De la prueba", "titulo_tit"))
            + "</bloque>"
            + article("1", version("20200103", heading("1"), p("Uno.")))
            + '<bloque id="ai" tipo="encabezado" titulo="ANEXO I">'
            + version("20200103", p("ANEXO I", "anexo"), "<blockquote><p>Nota.</p></blockquote>")
            + version("20210101", p("ANEXO I", "anexo"), p("Cuadro de valores."))
            + "</bloque>"
            + '<bloque id="aii" tipo="encabezado" titulo="ANEXO II">'
            + version("20200103", p("ANEXO II", "anexo"), "<blockquote><p>Nota.</p></blockquote>")
            + "</bloque>"
        )
        cut = boe.cut(page(blocks), RETRIEVED)
        annex = [v for v in cut.versions if v.provision == "boe-a-2020-1/anexo-i"]
        self.assertEqual(
            [(v.version, v.text) for v in annex],
            [
                ("2020-01-03", "ANEXO I\n"),
                ("2021-01-01", "ANEXO I\n\nCuadro de valores.\n"),
            ],
        )
        self.assertEqual({v.title for v in annex}, {None})
        self.assertEqual(cut.provisions, 2)
        self.assertEqual(dict(cut.not_provisions), {"encabezado": 2})
        self.assertEqual(cut.problems, ())

    def test_a_number_that_repeats_in_a_part_takes_the_part_s_name(self) -> None:
        blocks = (
            '<bloque id="au" tipo="precepto" titulo="Artículo único">'
            + version("20200103", heading("1", "Aprobación."), p("Se aprueba."))
            + "</bloque>"
            + '<bloque id="re" tipo="encabezado" titulo="REGLAMENTO DE PRUEBA">'
            + version("20200103", p("REGLAMENTO DE PRUEBA", "centro_redonda"))
            + "</bloque>"
            + article("1", version("20200103", heading("1"), p("Uno.")))
            + article("2", version("20200103", heading("2"), p("Dos.")))
        )
        cut = boe.cut(page(blocks), RETRIEVED)
        self.assertEqual(
            sorted(v.provision for v in cut.versions),
            [
                "boe-a-2020-1/articulo-2",
                "boe-a-2020-1/articulo-unico",
                "boe-a-2020-1/reglamento.articulo-1",
            ],
        )
        self.assertEqual(cut.problems, ())

    def test_blocks_with_one_provision_id_take_their_anchors(self) -> None:
        one = article("1", version("20200103", heading("1"), p("Uno.")))
        cut = boe.cut(page(one + one.replace('id="a1"', 'id="a1b"')), RETRIEVED)
        self.assertEqual(
            sorted(v.provision for v in cut.versions), ["boe-a-2020-1/a1", "boe-a-2020-1/a1b"]
        )
        self.assertEqual(
            cut.problems,
            ("blocks a1, a1b would all be boe-a-2020-1/articulo-1; each is named by its anchor",),
        )

    def test_blocks_that_still_share_a_provision_id_are_not_cut(self) -> None:
        one = article("1", version("20200103", heading("1"), p("Uno.")))
        cut = boe.cut(page(one + one), RETRIEVED)
        self.assertEqual(cut.versions, ())
        self.assertIn("blocks a1, a1 would still be boe-a-2020-1/a1; none is cut", cut.problems)

    def test_what_the_cut_leaves_out_is_recorded_with_its_reason(self) -> None:
        image = '<p class="imagen"><img src="data:image/png;base64,AAAA"/></p>'
        anchor = "a" * 200

        def law(number: str, *versions: tuple[str, str, str, str]) -> str:
            made = (
                version(d, heading(number), p(t), norm=n, published=w) for d, t, n, w in versions
            )
            return article(number, *made)

        uno = ("20200103", "Uno.", "BOE-A-2020-1", "20200102")
        blocks = (
            law("1", ("", "Uno.", "BOE-A-2020-1", "20200102"), uno),
            law("2", ("20190101", "Uno.", "BOE-A-2020-1", "20200102")),
            article(
                "3",
                version("20200103", heading("3"), p("Uno.")),
                version("20210101", heading("3"), image),
                version("20220101", heading("3"), p("Tres.")),
            ),
            law(
                "4",
                uno,
                ("20210101", "Dos.", "BOE-A-2020-2", "20201231"),
                ("20210101", "Bis.", "BOE-A-2020-3", "20201231"),
            ),
            law(
                "5",
                uno,
                ("20240601", "Dos.", "BOE-A-2023-3", "20231220"),
                ("20240112", "Uno.", "BOE-A-2024-4", "20240112"),
            ),
            law(
                "6",
                uno,
                ("20240822", "Dos.", "BOE-A-2024-15936", "20240821"),
                ("20240806", "Tres.", "BOE-A-2024-16127", "20240805"),
            ),
            '<bloque id="x" tipo="parte_nueva" titulo="Parte">' + version("20200103", p("X.")),
            "</bloque>",
            f'<bloque id="{anchor}" tipo="precepto" titulo="Norma">' + version("20200103", p("N.")),
            "</bloque>",
            law("7", uno) * 2,
        )
        cut = boe.cut(page("".join(blocks)), RETRIEVED)
        self.assertCountEqual(
            [(i.block, i.title, i.provision, i.version, i.reason) for i in cut.left_out],
            [
                ("a1", "Artículo 1", "boe-a-2020-1/articulo-1", None, "no-day"),
                ("a2", "Artículo 2", "boe-a-2020-1/articulo-2", None, "before-made"),
                ("a3", "Artículo 3", "boe-a-2020-1/articulo-3", "2021-01-01", "cannot-cut"),
                (
                    "a3",
                    "Artículo 3",
                    "boe-a-2020-1/articulo-3",
                    "2020-01-03",
                    "replaced-by-left-out",
                ),
                ("a4", "Artículo 4", "boe-a-2020-1/articulo-4", "2021-01-01", "same-day"),
                ("a5", "Artículo 5", "boe-a-2020-1/articulo-5", "2024-06-01", "undone"),
                ("a6", "Artículo 6", "boe-a-2020-1/articulo-6", "2024-08-22", "out-of-order"),
                ("x", "Parte", None, None, "unknown-kind"),
                (anchor, "Norma", None, None, "no-provision-id"),
                ("a7", "Artículo 7", None, None, "shared-id"),
                ("a7", "Artículo 7", None, None, "shared-id"),
            ],
        )
        first_published = {"corrected", "changed-from-start", "changed"}
        self.assertEqual(
            {i.reason for i in cut.left_out},
            set(adapter.REASONS) - {"repeats-taken-down", *first_published},
        )
        for item in cut.left_out:
            with self.subTest(item.block, reason=item.reason):
                self.assertIn(item.remark, cut.problems)
        self.assertEqual(
            [(v.provision, v.version) for v in cut.versions if v.provision.endswith("/articulo-6")],
            [
                ("boe-a-2020-1/articulo-6", "2020-01-03"),
                ("boe-a-2020-1/articulo-6", "2024-08-06"),
                ("boe-a-2020-1/articulo-6", "2024-08-22"),
            ],
        )

    def test_a_page_that_is_not_a_consolidated_text_is_refused(self) -> None:
        cases = (
            b"not xml",
            b'<!DOCTYPE r [<!ENTITY e "x">]><response/>',
            b"<response><status><code>404</code></status></response>",
            page("").replace(b"<identificador>BOE-A-2020-1</identificador>", b""),
        )
        for data in cases:
            with self.subTest(data[:40]), self.assertRaises(boe.CutError):
                boe.cut(data, RETRIEVED)
            with self.subTest(data[:40]), self.assertRaises(boe.CutError):
                boe.read_norm(data, RETRIEVED)
        without_text = page("").replace(b"<texto></texto>", b"")
        for read in (boe.cut, boe.read_norm):
            with self.subTest(read.__name__), self.assertRaisesRegex(boe.CutError, "no <texto>"):
                read(without_text, RETRIEVED)


class Links(unittest.TestCase):
    def test_the_norm_a_link_names(self) -> None:
        api = "https://www.boe.es/datosabiertos/api/legislacion-consolidada"
        cases = {
            f"{api}/id/BOE-A-2015-11430": "BOE-A-2015-11430",
            f"{api}/id/BOE-A-2015-11430/texto": "BOE-A-2015-11430",
            "https://www.boe.es/buscar/act.php?id=BOE-A-2015-11430&p=20231220": "BOE-A-2015-11430",
            "https://www.boe.es/buscar/doc.php?id=DOGC-f-2019-90507": "DOGC-f-2019-90507",
            "https://www.boe.es/eli/es/rdlg/2015/10/23/2": None,
            "https://www.boe.es/buscar/act.php?id=../etc": None,
        }
        for url, norm in cases.items():
            with self.subTest(url):
                self.assertEqual(boe.norm_from_link(url), norm)

    def test_a_norm_s_page_and_the_list(self) -> None:
        self.assertEqual(
            boe.norm_url("BOE-A-2015-11430"), f"{importer_fixtures.API}/id/BOE-A-2015-11430"
        )
        self.assertEqual(
            boe.list_url(10000, 10000), f"{importer_fixtures.API}?offset=10000&limit=10000"
        )
        with self.assertRaises(boe.CutError):
            boe.norm_url("BOE-A-2015-11430/../x")

    def test_the_gazette_item_of_a_version(self) -> None:
        cases = {
            ("BOE-A-2023-5366", "BOE-A-2015-11430"): "BOE-A-2023-5366",
            ("BOE-A-2019-90507", "DOGC-f-2019-90507"): "DOGC-f-2019-90507",
            ("BOE-A-2020-90370", "BOJA-b-2020-90326"): "BOJA-b-2020-90370",
            ("BOE-A-2021-21113", "DOGC-f-2019-90507"): "BOE-A-2021-21113",
        }
        for (id_norma, norm), item in cases.items():
            with self.subTest(id_norma):
                self.assertEqual(
                    boe.gazette_link(id_norma, norm), f"https://www.boe.es/buscar/doc.php?id={item}"
                )

    def test_a_page_of_the_list(self) -> None:
        stamps = ["20251216T110635Z", None, "20251316T110635Z", " 20200229T235959Z ", "2025"]
        items = "".join(
            f"<item><identificador>{norm}</identificador>"
            + (f"<fecha_actualizacion>{stamp}</fecha_actualizacion>" if stamp else "")
            + "</item>"
            for norm, stamp in zip(importer_fixtures.NORMS, stamps, strict=True)
        )
        data = f"<response><status><code>200</code></status><data>{items}</data></response>"
        updated = ["2025-12-16T11:06:35Z", None, None, "2020-02-29T23:59:59Z", None]
        self.assertEqual(
            boe.parse_list(data.encode()),
            [
                adapter.Listed(norm, when)
                for norm, when in zip(importer_fixtures.NORMS, updated, strict=True)
            ],
        )
        with self.assertRaises(boe.CutError):
            boe.parse_list(
                b"<response><status><code>200</code></status><data><item/></data></response>"
            )


if __name__ == "__main__":
    unittest.main()

"""Tests for the adapter of a norm as Spain's gazette first published it."""

from __future__ import annotations

import gzip
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))

import adapter
import boe_item
import layout

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "boe_item"
RETRIEVED = "2026-12-11"
NORM = "BOE-A-2000-1"
DOC = "https://www.boe.es/buscar/doc.php?id="


def raw(norm: str) -> bytes:
    """Return the raw copy of a fixture item, as the gazette served it."""
    return gzip.decompress((FIXTURES / f"{norm}.xml.gz").read_bytes())


def by_provision(cut: adapter.Cut) -> dict[str, list[tuple[str, str, str | None]]]:
    """Return each provision's versions: day, status and gazette, in order."""
    found: dict[str, list[tuple[str, str, str | None]]] = {}
    for version in cut.versions:
        found.setdefault(version.provision, []).append(
            (version.version, version.status, version.gazette)
        )
    return found


def reference(norm: str, word: str, words: str) -> str:
    return (
        f'<posterior referencia="{norm}" orden="1"><palabra codigo="1">{word}</palabra>'
        f"<texto>{words}</texto></posterior>"
    )


def item(
    *later: str,
    first: str = "20000201",
    ended: str = "",
    earlier: str = "",
    norm: str = NORM,
    body: str | None = None,
) -> bytes:
    """Return an item of the gazette with a record of later references and three articles.

    The body, when given, is the text between the preamble and the closing formula instead.
    """
    if body is None:
        body = "".join(
            f'<p class="articulo">Artículo {number}.</p><p class="parrafo">Texto {number}.</p>'
            for number in range(1, 4)
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<documento fecha_actualizacion="20241015100000"><metadatos>'
        f"<identificador>{norm}</identificador>"
        '<rango codigo="1300">Ley</rango>'
        "<fecha_disposicion>20000103</fecha_disposicion>"
        "<titulo>Ley 1/2000, de 3 de enero, de pruebas.</titulo>"
        "<fecha_publicacion>20000104</fecha_publicacion>"
        f"<fecha_vigencia>{first}</fecha_vigencia>"
        f"<estatus_derogacion>{'S' if ended else 'N'}</estatus_derogacion>"
        f"<fecha_derogacion>{ended}</fecha_derogacion>"
        "<judicialmente_anulada>N</judicialmente_anulada><fecha_anulacion/>"
        "<vigencia_agotada>N</vigencia_agotada>"
        "</metadatos><analisis><referencias>"
        f"<anteriores>{earlier}</anteriores><posteriores>{''.join(later)}</posteriores>"
        "</referencias></analisis><texto>"
        '<p class="parrafo">Preámbulo.</p>'
        f"{body}"
        '<p class="parrafo">Por tanto,</p>'
        '<p class="parrafo">Mando a todos los españoles que guarden y hagan guardar esta Ley.</p>'
        '<p class="parrafo_2">Dado en Madrid a tres de enero de dos mil.</p>'
        '<p class="firma_rey">JUAN CARLOS R.</p>'
        "</texto></documento>"
    ).encode()


def earlier(norm: str, word: str, words: str) -> str:
    return (
        f'<anterior referencia="{norm}" orden="1"><palabra codigo="1">{word}</palabra>'
        f"<texto>{words}</texto></anterior>"
    )


def article(number: int) -> str:
    return f"{NORM.lower()}/articulo-{number}"


ORDINALS = ("Primera", "Segunda", "Tercera", "Cuarta", "Quinta")


def dispositions(*groups: tuple[str, int]) -> str:
    """Return a norm's text: one article, then under each heading that many dispositions."""
    body = '<p class="articulo">Artículo 1.</p><p class="parrafo">Texto 1.</p>'
    for heading, count in groups:
        body += f'<p class="capitulo">{heading}</p>'
        body += "".join(
            f'<p class="articulo">{ordinal}.</p><p class="parrafo">Texto.</p>'
            for ordinal in ORDINALS[:count]
        )
    return body


def texts(cut: adapter.Cut) -> dict[str, str]:
    """Return each provision's first wording, by its last level."""
    return {
        version.provision.rsplit("/", 1)[-1]: version.text
        for version in cut.versions
        if version.status != layout.NOT_HELD
    }


class Links(unittest.TestCase):
    def test_an_item_s_link_names_its_norm(self) -> None:
        url = "https://www.boe.es/diario_boe/xml.php?id=BOE-A-1980-720"
        self.assertEqual(boe_item.norm_from_link(url), "BOE-A-1980-720")
        self.assertEqual(boe_item.norm_url("BOE-A-1980-720"), url)

    def test_any_other_link_names_no_norm(self) -> None:
        for url in (
            "https://www.boe.es/buscar/act.php?id=BOE-A-1980-720",
            "https://www.boe.es/buscar/doc.php?id=BOE-A-1980-720",
            "https://www.boe.es/diario_boe/xml.php?id=nothing",
        ):
            with self.subTest(url):
                self.assertIsNone(boe_item.norm_from_link(url))
        with self.assertRaises(boe_item.CutError):
            boe_item.norm_url("../BOE-A-1980-720")

    def test_the_agency_s_answer_for_an_unknown_item_is_refused(self) -> None:
        answer = b"<error><descripcion>Documento no encontrado</descripcion></error>"
        with self.assertRaisesRegex(boe_item.CutError, "not an item of the gazette: Documento"):
            boe_item.cut(answer, RETRIEVED)


class Fixtures(unittest.TestCase):
    def test_a_law_whose_record_lists_its_repeal_is_held_until_then(self) -> None:
        cut = boe_item.cut(raw("BOE-A-1978-29843"), RETRIEVED)
        self.assertTrue(cut.first_published)
        self.assertFalse(cut.authentic)
        self.assertEqual(
            (cut.norm.in_force_from, cut.norm.ended, cut.norm.status, cut.norm.updated),
            ("1978-12-09", "2002-06-29", "repealed", "2024-10-15"),
        )
        found = by_provision(cut)
        self.assertEqual(len(found), 9)
        own, repeal = f"{DOC}BOE-A-1978-29843", f"{DOC}BOE-A-2002-12756"
        for provision, versions in found.items():
            with self.subTest(provision):
                self.assertEqual(
                    versions,
                    [("1978-12-09", "repealed", own), ("2002-06-29", layout.NOT_HELD, repeal)],
                )
        self.assertEqual(Counter(item.reason for item in cut.left_out), {"changed": 9})
        wording = next(v for v in cut.versions if v.provision.endswith("/articulo-1"))
        self.assertTrue(wording.text.startswith("Artículo primero."), wording.text[:40])
        self.assertNotIn("JUAN CARLOS", "".join(v.text for v in cut.versions))

    def test_references_that_change_nothing_mark_nothing(self) -> None:
        cut = boe_item.cut(raw("BOE-A-1980-720"), RETRIEVED)
        found = by_provision(cut)
        self.assertEqual(len(found), 70)
        days = {tuple(day for day, _, _ in versions) for versions in found.values()}
        self.assertEqual(days, {("1980-02-01", "1985-07-03")})

    def test_a_correction_and_a_change_reach_what_their_own_records_name(self) -> None:
        data = raw("BOE-A-1977-7445")
        self.assertEqual(boe_item.related(data), ("BOE-A-1979-364", "BOE-A-1977-9741"))
        records = {norm: raw(norm) for norm in ("BOE-A-1979-364", "BOE-A-1977-9741")}
        cut = boe_item.cut(data, RETRIEVED, records)
        found = by_provision(cut)
        corrected = {4, 7, 8, 18, 20, 27, 39, 41, 57, 66}
        correction = f"{DOC}BOE-A-1977-9741"
        for number in corrected:
            with self.subTest(article=number):
                self.assertEqual(
                    found[f"boe-a-1977-7445/articulo-{number}"],
                    [("1977-03-24", layout.NOT_HELD, correction)],
                )
        for number in (64, 65):
            with self.subTest(article=number):
                self.assertEqual(
                    found[f"boe-a-1977-7445/articulo-{number}"],
                    [
                        ("1977-03-24", "repealed", f"{DOC}BOE-A-1977-7445"),
                        ("1979-01-05", layout.NOT_HELD, f"{DOC}BOE-A-1979-364"),
                    ],
                )
        later = [p for p, v in found.items() if v[-1][0] == "1985-06-21"]
        self.assertEqual(len(later), 88)
        reasons = Counter(item.reason for item in cut.left_out)
        self.assertEqual(reasons, {"changed": 90, "corrected": 10, "shared-id": 2})
        remark = next(
            i.remark for i in cut.left_out if i.provision == "boe-a-1977-7445/articulo-64"
        )
        self.assertIn("the changing norm's own record names", remark)

    def test_without_the_records_a_correction_marks_the_whole_norm_from_the_first_day(self) -> None:
        cut = boe_item.cut(raw("BOE-A-1977-7445"), RETRIEVED)
        found = by_provision(cut)
        self.assertEqual(
            {tuple(v) for v in found.values()},
            {(("1977-03-24", layout.NOT_HELD, f"{DOC}BOE-A-1977-9741"),)},
        )
        self.assertEqual({item.reason for item in cut.left_out}, {"corrected", "shared-id"})

    def test_a_norm_whose_record_gives_no_first_day_has_no_wording(self) -> None:
        cut = boe_item.cut(raw("BOE-A-1977-25701"), RETRIEVED)
        self.assertEqual(cut.versions, ())
        self.assertIsNone(cut.norm.in_force_from)
        self.assertEqual({item.reason for item in cut.left_out}, {"no-day"})


class Rule(unittest.TestCase):
    def cut(self, data: bytes, related: dict[str, bytes] | None = None) -> adapter.Cut:
        return boe_item.cut(data, RETRIEVED, related)

    def test_a_norm_with_no_later_change_is_held_without_a_marker(self) -> None:
        cut = self.cut(item())
        self.assertEqual(
            by_provision(cut)[article(1)], [("2000-02-01", "in-force", f"{DOC}{NORM}")]
        )
        self.assertEqual(cut.left_out, ())
        self.assertEqual(
            [v.text for v in cut.versions], [f"Artículo {n}.\n\nTexto {n}.\n" for n in (1, 2, 3)]
        )

    def test_a_change_marks_what_it_names_from_the_day_it_was_made(self) -> None:
        cut = self.cut(
            item(
                reference("BOE-A-2005-9", "SE MODIFICA", "el art. 2, por Ley 9/2005, de 7 de junio")
            )
        )
        found = by_provision(cut)
        self.assertEqual(found[article(1)], [("2000-02-01", "in-force", f"{DOC}{NORM}")])
        self.assertEqual(
            found[article(2)],
            [
                ("2000-02-01", "in-force", f"{DOC}{NORM}"),
                ("2005-06-07", layout.NOT_HELD, f"{DOC}BOE-A-2005-9"),
            ],
        )
        [left] = cut.left_out
        self.assertEqual(
            (left.provision, left.version, left.reason), (article(2), "2005-06-07", "changed")
        )

    def test_a_change_with_effect_from_a_day_marks_from_that_day(self) -> None:
        words = "el art. 3, con efectos de 1 de enero de 2006, por Ley 9/2005, de 7 de junio"
        found = by_provision(self.cut(item(reference("BOE-A-2005-9", "SE MODIFICA", words))))
        self.assertEqual(found[article(3)][-1][:2], ("2006-01-01", layout.NOT_HELD))

    def test_a_change_from_before_the_first_day_leaves_no_wording(self) -> None:
        words = "el art. 1, por Ley 2/2000, de 20 de enero"
        cut = self.cut(item(reference("BOE-A-2000-9", "SE MODIFICA", words)))
        self.assertEqual(
            by_provision(cut)[article(1)],
            [("2000-02-01", layout.NOT_HELD, f"{DOC}BOE-A-2000-9")],
        )
        self.assertEqual([i.reason for i in cut.left_out], ["changed-from-start"])

    def test_a_repeal_of_the_whole_norm_marks_from_the_day_the_record_ends_it(self) -> None:
        later = reference("BOE-A-2010-4", "SE DEROGA", ", por Ley 4/2010, de 2 de marzo")
        found = by_provision(self.cut(item(later, ended="20100303")))
        self.assertEqual(
            {tuple(v) for v in found.values()},
            {
                (
                    ("2000-02-01", "repealed", f"{DOC}{NORM}"),
                    ("2010-03-03", layout.NOT_HELD, f"{DOC}BOE-A-2010-4"),
                )
            },
        )

    def test_a_repeal_by_name_ends_only_what_it_names(self) -> None:
        later = reference("BOE-A-2010-4", "SE DEROGA", "el art. 3, por Ley 4/2010, de 2 de marzo")
        found = by_provision(self.cut(item(later)))
        self.assertEqual(found[article(3)][0][1], "repealed")
        self.assertEqual(found[article(1)], [("2000-02-01", "in-force", f"{DOC}{NORM}")])

    def test_an_addition_to_a_provision_marks_it_and_a_new_provision_marks_none(self) -> None:
        to_one = reference(
            "BOE-A-2005-9", "SE AÑADE", "un apartado 3 al art. 1, por Ley 9/2005, de 7 de junio"
        )
        new = reference("BOE-A-2006-2", "SE AÑADE", "el art. 2 bis, por Ley 2/2006, de 9 de enero")
        found = by_provision(self.cut(item(to_one, new)))
        self.assertEqual(found[article(1)][-1][:2], ("2005-06-07", layout.NOT_HELD))
        self.assertEqual(len(found[article(2)]), 1)
        self.assertEqual(len(found[article(3)]), 1)

    def test_a_kind_the_adapter_does_not_know_counts_as_a_change(self) -> None:
        later = reference(
            "BOE-A-2005-9", "SE INTERPRETA", "el art. 2, por Ley 9/2005, de 7 de junio"
        )
        found = by_provision(self.cut(item(later)))
        self.assertEqual(found[article(2)][-1][:2], ("2005-06-07", layout.NOT_HELD))

    def test_what_develops_applies_or_cites_the_norm_marks_nothing(self) -> None:
        for word, words in (
            ("SE DICTA DE CONFORMIDAD", "con el art. 2, Real Decreto 5/2001, de 9 de enero"),
            ("SE DESARROLLA", "el art. 2, por Real Decreto 5/2001, de 9 de enero"),
            ("SE DECLARA", "de aplicación, por Orden de 17 de enero de 2001"),
            ("CITA", "el art. 2"),
        ):
            with self.subTest(word):
                cut = self.cut(item(reference("BOE-A-2001-5", word, words)))
                self.assertEqual(cut.left_out, ())

    def test_a_declaration_of_nullity_is_a_change(self) -> None:
        words = "la nulidad del art. 2, por Sentencia 5/2003, de 30 de enero"
        found = by_provision(self.cut(item(reference("BOE-T-2003-5", "SE DECLARA", words))))
        self.assertEqual(found[article(2)][-1][:2], ("2003-01-30", layout.NOT_HELD))

    def test_a_correction_marks_what_its_own_record_names_from_the_first_day(self) -> None:
        later = reference(
            "BOE-A-2000-7", "CORRECCIÓN de errores", "en BOE núm. 9, de 11 de enero de 2000"
        )
        data = item(later)
        self.assertEqual(boe_item.related(data), ("BOE-A-2000-7",))
        correction = item(
            first="",
            norm="BOE-A-2000-7",
            body="",
            earlier=earlier(NORM, "CORRECCIÓN de errores", "la Ley 1/2000, de 3 de enero"),
        ).replace(
            b'<p class="parrafo">Pre\xc3\xa1mbulo.</p>',
            '<p class="parrafo">En el artículo 2, donde dice: «Texto», debe decir: '
            "«Textos».</p>".encode(),
        )
        cut = self.cut(data, {"BOE-A-2000-7": correction})
        found = by_provision(cut)
        self.assertEqual(found[article(2)], [("2000-02-01", layout.NOT_HELD, f"{DOC}BOE-A-2000-7")])
        self.assertEqual(found[article(1)], [("2000-02-01", "in-force", f"{DOC}{NORM}")])
        self.assertEqual([i.reason for i in cut.left_out], ["corrected"])

    def test_a_correction_whose_record_cannot_be_read_marks_the_whole_norm(self) -> None:
        later = reference(
            "BOE-A-2000-7", "CORRECCIÓN de errores", "en BOE núm. 9, de 11 de enero de 2000"
        )
        for related in ({}, {"BOE-A-2000-7": b"<error><descripcion>No</descripcion></error>"}):
            with self.subTest(related=bool(related)):
                cut = self.cut(item(later), related)
                found = by_provision(cut)
                self.assertEqual(
                    {tuple(v) for v in found.values()},
                    {(("2000-02-01", layout.NOT_HELD, f"{DOC}BOE-A-2000-7"),)},
                )

    def test_without_its_own_record_a_correction_marks_what_the_norm_s_record_names(
        self,
    ) -> None:
        later = reference("BOE-A-2000-7", "CORRECCIÓN de errores", "en el art. 2")
        for related in ({}, {"BOE-A-2000-7": b"<error><descripcion>No</descripcion></error>"}):
            with self.subTest(related=bool(related)):
                cut = self.cut(item(later), related)
                found = by_provision(cut)
                self.assertEqual(
                    found[article(2)], [("2000-02-01", layout.NOT_HELD, f"{DOC}BOE-A-2000-7")]
                )
                self.assertEqual(found[article(1)], [("2000-02-01", "in-force", f"{DOC}{NORM}")])
                self.assertIn("the norm's record names", cut.left_out[0].remark)

    def test_a_change_that_names_what_the_norm_lacks_takes_its_reach_from_its_own_record(
        self,
    ) -> None:
        later = reference(
            "BOE-A-2005-9", "SE MODIFICA", "el capítulo II, por Ley 9/2005, de 7 de junio"
        )
        data = item(later)
        self.assertEqual(boe_item.related(data), ("BOE-A-2005-9",))
        own = item(
            norm="BOE-A-2005-9",
            earlier=earlier(NORM, "MODIFICA", "el art. 3 de la Ley 1/2000, de 3 de enero"),
        )
        found = by_provision(self.cut(data, {"BOE-A-2005-9": own}))
        self.assertEqual(found[article(3)][-1][:2], ("2005-06-07", layout.NOT_HELD))
        self.assertEqual(len(found[article(1)]), 1)
        whole = by_provision(self.cut(data))
        self.assertEqual({v[-1][:2] for v in whole.values()}, {("2005-06-07", layout.NOT_HELD)})

    def test_a_norm_not_yet_in_force_says_so(self) -> None:
        cut = self.cut(item(first="20270101"))
        self.assertEqual({v.status for v in cut.versions}, {"not-yet-in-force"})

    def marked(self, words: str, word: str = "SE MODIFICA") -> set[str]:
        """Return the provisions that one change with these words marks, by their last level."""
        body = dispositions(
            ("DISPOSICIONES ADICIONALES", 3),
            ("DISPOSICIONES TRANSITORIAS", 3),
            ("DISPOSICIONES FINALES", 5),
        )
        cut = self.cut(item(reference("BOE-A-2005-9", word, words), body=body))
        return {
            version.provision.rsplit("/", 1)[-1]
            for version in cut.versions
            if version.status == layout.NOT_HELD
        }

    def test_a_disposition_the_record_names_by_number_is_the_one_of_that_ordinal(self) -> None:
        for words, marked in (
            ("la disposición transitoria 2", {"disposicion-transitoria-segunda"}),
            ("la disposición adicional 3.2.c)", {"disposicion-adicional-tercera"}),
            (
                "las disposiciones adicionales 1 y 3",
                {"disposicion-adicional-primera", "disposicion-adicional-tercera"},
            ),
            ("la disposición final tercera", {"disposicion-final-tercera"}),
        ):
            with self.subTest(words):
                self.assertEqual(self.marked(f"{words}, por Ley 9/2005, de 7 de junio"), marked)

    def test_a_list_of_dispositions_may_change_kind_span_some_and_go_on_after_la(self) -> None:
        for words, marked in (
            (
                "las disposiciones adicional 2, transitoria 3",
                {"disposicion-adicional-segunda", "disposicion-transitoria-tercera"},
            ),
            (
                "las disposiciones finales 2 a 4",
                {
                    "disposicion-final-segunda",
                    "disposicion-final-tercera",
                    "disposicion-final-cuarta",
                },
            ),
            (
                "las disposiciones finales 1 y 2, y con los efectos indicados, la 5",
                {
                    "disposicion-final-primera",
                    "disposicion-final-segunda",
                    "disposicion-final-quinta",
                },
            ),
            (
                "las disposiciones transitorias y finales",
                {
                    *(f"disposicion-transitoria-{n}" for n in ("primera", "segunda", "tercera")),
                    *(f"disposicion-final-{n}" for n in ("primera", "segunda", "tercera")),
                    "disposicion-final-cuarta",
                    "disposicion-final-quinta",
                },
            ),
        ):
            with self.subTest(words):
                self.assertEqual(self.marked(f"{words}, por Ley 9/2005, de 7 de junio"), marked)

    def test_the_grounds_of_a_judgment_name_no_provision(self) -> None:
        words = (
            "en el recurso 10/2003, en relación con la disposición adicional 2, que el párrafo 2 "
            "es inconstitucional y nulo en sentido del F.J.9, y el párrafo 3 es constitucional en "
            "el sentido del F.J.8, por Sentencia 190/2005, de 7 de junio"
        )
        self.assertEqual(self.marked(words, "SE DECLARA"), {"disposicion-adicional-segunda"})


class Text(unittest.TestCase):
    """How the text of an item is read into provisions: quoted text and the agency's tags."""

    def cut(self, body: str) -> adapter.Cut:
        return boe_item.cut(item(body=body), RETRIEVED)

    def test_the_wording_an_amendment_gives_is_the_provision_s_text(self) -> None:
        cut = self.cut(
            '<p class="articulo">Artículo 1. Modificación de la Ley 2/1990.</p>'
            '<p class="parrafo">Se modifica la Ley 2/1990 en los siguientes términos:</p>'
            '<p class="sangrado_articulo">«Artículo 4. Plazos.</p>'
            '<p class="sangrado_2">1. El plazo será de un mes.</p>'
            '<p class="sangrado">2. El plazo podrá ampliarse.»</p>'
            '<p class="centro_negrita">Cuadro</p>'
            '<p class="cita">(*) Una nota del cuadro.</p>'
            '<blockquote class="sangrado"><p class="articulo">«Artículo 5. Prórroga.</p>'
            '<p class="parrafo">La prórroga será de un mes.»</p></blockquote>'
            '<p class="articulo">Artículo 2.</p><p class="parrafo">Texto 2.</p>'
        )
        self.assertEqual(cut.left_out, ())
        wordings = texts(cut)
        self.assertEqual(set(wordings), {"articulo-1", "articulo-2"})
        for words in ("«Artículo 4. Plazos.", "(*) Una nota del cuadro.", "«Artículo 5. Prórroga."):
            with self.subTest(words):
                self.assertIn(words, wordings["articulo-1"])
        self.assertIn("La prórroga será de un mes.»", wordings["articulo-1"])
        self.assertEqual(wordings["articulo-2"], "Artículo 2.\n\nTexto 2.\n")

    def test_the_agency_s_tags_are_read_and_left_out_of_the_text(self) -> None:
        cut = self.cut(
            '<p class="articulo">Artículo 1.</p><p class="parrafo">Texto 1.</p>'
            '<p class="capitulo">[encabezado]DISPOSICIONES ADICIONALES</p>'
            '<p class="articulo">[precepto]Primera. Seguimiento de objetivos.</p>'
            '<p class="parrafo">Se modifica el anexo de la Ley 2/1990:</p>'
            '<p class="anexo_num">[ignorar]ANEXO</p>'
            '<p class="parrafo_2">[ignorar]Artículo 7. Plazos.</p>'
            '<p class="articulo">[precepto]Segunda.</p><p class="parrafo">Texto.</p>'
        )
        self.assertEqual(cut.left_out, ())
        wordings = texts(cut)
        self.assertEqual(
            set(wordings),
            {"articulo-1", "disposicion-adicional-primera", "disposicion-adicional-segunda"},
        )
        first = wordings["disposicion-adicional-primera"]
        self.assertTrue(first.startswith("Primera. Seguimiento de objetivos."), first[:40])
        self.assertIn("\n\nANEXO\n\nArtículo 7. Plazos.\n", first)
        self.assertNotIn("[", "".join(wordings.values()))
        title = next(v.title for v in cut.versions if v.provision.endswith("adicional-primera"))
        self.assertEqual(title, "Seguimiento de objetivos")

    def test_a_tag_the_adapter_does_not_read_leaves_the_provision_out(self) -> None:
        for paragraph, remark in (
            ('<p class="parrafo">[otro]Texto.</p>', "holds the tag [otro], which"),
            (
                '<p class="parrafo">[precepto]Texto.</p>',
                "holds a paragraph tagged [precepto] that is not a heading, which",
            ),
        ):
            with self.subTest(paragraph):
                cut = self.cut(f'<p class="articulo">Artículo 1.</p>{paragraph}')
                [left] = cut.left_out
                self.assertEqual((left.provision, left.reason), (article(1), "cannot-cut"))
                self.assertIn(remark, left.remark)

    def test_a_paragraph_that_opens_a_quotation_is_text_whatever_its_class(self) -> None:
        cut = self.cut(
            '<p class="articulo">Artículo 1.</p>'
            '<p class="parrafo_2">Nueve. Se introduce una sección 4.ª con este contenido:</p>'
            '<p class="seccion">«Sección 4.ª Incompatibilidad de las prestaciones</p>'
            '<p class="sangrado_articulo">[ignorar]Artículo 25 bis. Régimen.</p>'
            '<p class="sangrado">1. Las prestaciones serán incompatibles.»</p>'
            '<p class="articulo">Artículo 2.</p><p class="parrafo">Texto 2.</p>'
        )
        self.assertEqual(cut.left_out, ())
        wordings = texts(cut)
        self.assertIn("«Sección 4.ª Incompatibilidad de las prestaciones", wordings["articulo-1"])
        self.assertIn("Artículo 25 bis. Régimen.", wordings["articulo-1"])
        self.assertNotIn("encabezado", dict(cut.not_provisions))

    def test_the_name_of_a_part_after_quoted_text_is_quoted_text(self) -> None:
        cut = self.cut(
            '<p class="articulo">Artículo único.</p>'
            '<p class="parrafo_2">Uno. Se modifica la rúbrica del capítulo II:</p>'
            '<p class="capitulo_num">«CAPÍTULO II</p>'
            '<p class="capitulo_tit">Equidad y compensación de las desigualdades</p>'
            '<p class="sangrado_articulo">Artículo 80. Principios.</p>'
            '<p class="sangrado">1. Texto.»</p>'
            '<p class="parrafo_2">Dos. Se modifica el artículo 81.</p>'
        )
        self.assertEqual(cut.left_out, ())
        wording = texts(cut)["articulo-unico"]
        self.assertIn("«CAPÍTULO II\n\nEquidad y compensación de las desigualdades\n", wording)
        self.assertTrue(wording.endswith("Dos. Se modifica el artículo 81.\n"), wording[-40:])
        self.assertNotIn("encabezado", dict(cut.not_provisions))

    def test_within_an_open_quotation_a_class_that_is_no_heading_is_text(self) -> None:
        cut = self.cut(
            '<p class="articulo">Artículo 1.</p>'
            '<p class="parrafo_2">Dos. Los anexos quedan redactados así:</p>'
            '<p class="anexo_num">«ANEXO IV</p>'
            '<p class="anexo_tit">Módulos económicos</p>'
            '<p class="sangrado_2">Texto del anexo.</p>'
            '<p class="articulo">Artículo 2.</p>'
            '<p class="anexo_tit">Un nombre fuera de comillas</p>'
        )
        self.assertIn("«ANEXO IV\n\nMódulos económicos\n", texts(cut)["articulo-1"])
        [left] = cut.left_out
        self.assertEqual((left.provision, left.reason), (article(2), "cannot-cut"))
        self.assertIn("holds a p of class 'anexo_tit', which the adapter", left.remark)

    def test_a_heading_of_the_norm_ends_a_provision_that_leaves_a_quotation_open(self) -> None:
        cut = self.cut(
            '<p class="articulo">Artículo 1.</p>'
            '<p class="parrafo">Uno. Se modifica la nota común:</p>'
            '<p class="sangrado_2">«Nota común a las agrupaciones:</p>'
            '<p class="sangrado_2">Un texto que no se cierra.</p>'
            '<p class="capitulo_num">CAPÍTULO II</p>'
            '<p class="capitulo_tit">Impuestos indirectos</p>'
            '<p class="articulo">Artículo 2.</p><p class="parrafo">Texto 2.</p>'
            '<p class="articulo">Artículo 3.</p><p class="parrafo">«Uno. Sin cierre.</p>'
        )
        self.assertEqual(cut.left_out, ())
        wordings = texts(cut)
        self.assertEqual(set(wordings), {"articulo-1", "articulo-2", "articulo-3"})
        self.assertTrue(wordings["articulo-1"].endswith("no se cierra.\n"), wordings["articulo-1"])
        self.assertEqual(wordings["articulo-3"], "Artículo 3.\n\n«Uno. Sin cierre.\n")
        self.assertEqual(dict(cut.not_provisions)["encabezado"], 2)


if __name__ == "__main__":
    unittest.main()

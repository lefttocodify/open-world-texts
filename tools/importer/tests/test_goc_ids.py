"""Tests for the ids of Cuba's provisions: contract 1's vectors, and the rule's parts."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import goc_ids

SCHEMAS = Path(__file__).resolve().parents[3] / "schemas"
VECTORS = SCHEMAS / "vectors" / "cu-provision-ids.json"
REAL = ("GOC-2019-406-EX5", "GOC-2024-452-O78", "GOC-2024-456-O78", "GOC-2025-418-EX56")
UNITS = ("primer", "segund", "tercer", "cuart", "quint", "sext", "septim", "octav", "noven")
TENS = ("decim", "vigesim", "trigesim", "cuadragesim", "quincuagesim")


def vectors() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(VECTORS.read_text(encoding="utf-8"))
    return document


def blocks(case: dict[str, Any]) -> list[goc_ids.Block]:
    return [goc_ids.Block(block["kind"], block["title"]) for block in case["blocks"]]


def provisions(*labels: str) -> list[goc_ids.Block]:
    return [goc_ids.Block(goc_ids.PROVISION, label) for label in labels]


def written(value: int, ending: str) -> dict[str, str]:
    """Return the ways of writing an ordinal from 1 to 59, each with the one an id takes."""
    ten, unit = divmod(value, 10)
    if not ten or not unit:
        word = (TENS[ten - 1] if ten else UNITS[unit - 1]) + ending
        return {word: word}
    stem, units = TENS[ten - 1], UNITS[unit - 1] + ending
    one = stem + units if unit == 8 else f"{stem}o{units}"
    ways = [one, f"{stem}{ending} {units}", f"{stem}o {units}", f"{stem}{ending}{units}"]
    ways += {11: [f"undecim{ending}"], 12: [f"duodecim{ending}"]}.get(value, [])
    return dict.fromkeys(ways, one)


class Vectors(unittest.TestCase):
    def test_the_file_names_its_format(self) -> None:
        self.assertEqual(vectors()["schema"], "cu-provision-ids-vectors/1")

    def test_the_cases_hold_every_kind_of_block_and_the_real_norms(self) -> None:
        cases = vectors()["cases"]
        self.assertEqual({b["kind"] for case in cases for b in case["blocks"]}, goc_ids.KINDS)
        self.assertLessEqual(set(REAL), {case["norm"] for case in cases})

    def test_cases(self) -> None:
        for case in vectors()["cases"]:
            with self.subTest(case["name"]):
                expected = [block.get("provision") for block in case["blocks"]]
                self.assertEqual(goc_ids.name(case["norm"], blocks(case)), expected)

    def test_every_id_is_one_that_the_contract_takes(self) -> None:
        schema = json.loads((SCHEMAS / "texts-snapshot.schema.json").read_text(encoding="utf-8"))
        pattern = re.compile(schema["$defs"]["provision"]["pattern"], re.ASCII)
        for case in vectors()["cases"]:
            for provision in goc_ids.name(case["norm"], blocks(case)):
                with self.subTest(provision):
                    self.assertTrue(provision is None or pattern.search(provision))

    def test_additions(self) -> None:
        schema = json.loads((SCHEMAS / "texts-snapshot.schema.json").read_text(encoding="utf-8"))
        pattern = re.compile(schema["$defs"]["provision"]["pattern"], re.ASCII)
        for case in vectors()["additions"]:
            with self.subTest(case["name"]):
                expected = [block.get("provision") for block in case["blocks"]]
                named = goc_ids.name_added(case["norm"], case["year"], blocks(case), case["given"])
                self.assertEqual(named, expected)
                self.assertTrue(all(pattern.search(one) for one in named if one))


class Rule(unittest.TestCase):
    def test_an_ordinal_has_one_spelling_in_each_gender(self) -> None:
        for value in range(1, 60):
            for ending in "oa":
                for way, one in written(value, ending).items():
                    with self.subTest(way):
                        self.assertEqual(goc_ids.value(way), value)
                        self.assertEqual(goc_ids.ordinal(way), one)

    def test_roman_numerals_read_as_their_values(self) -> None:
        values = {"i": 1, "iv": 4, "ix": 9, "x": 10, "xiv": 14, "xl": 40, "xciii": 93, "cxlix": 149}
        for number, value in values.items():
            with self.subTest(number):
                self.assertEqual(goc_ids.level(f"ARTÍCULO {number}.", None), f"articulo-{value}")

    def test_a_full_stop_after_the_word_article_is_not_read(self) -> None:
        labels = {
            "Artículo. 137. Los planteamientos": "articulo-137",
            "ARTÍCULO.5.1.": "articulo-5",
            "Artículo. 12 bis.": "articulo-12-bis",
            "Artículo. Único:": "articulo-unico",
            "Artículo. 12-A.": None,
            "Artículo.. 5.": None,
            "Artículo.Único:": None,
        }
        for label, level in labels.items():
            with self.subTest(label):
                self.assertEqual(goc_ids.level(label, None), level)

    def test_the_plural_before_one_number_is_not_read(self) -> None:
        labels = {
            "Artículos 205. Corresponde a las comisiones": "articulo-205",
            "ARTÍCULOS 5. Los jueces": "articulo-5",
            "Artículos 5 y 6. Los jueces": None,
            "Artículos 5. y 6. Los jueces": None,
            "Artículos 5, 6 y 7.": None,
            "Artículos 5 al 9. Los jueces": None,
            "Artículos 5.1 y 5.2.": None,
            "Artículos 5.": None,
            "Artículos únicos. Los jueces": None,
        }
        for label, level in labels.items():
            with self.subTest(label):
                self.assertEqual(goc_ids.level(label, None), level)

    def test_a_number_never_loses_what_follows_it(self) -> None:
        for label in ("Artículo 12A.", "Artículo 12-A.", "Artículo 12 bis-A.", "PRIMERO BIS-A:"):
            with self.subTest(label):
                self.assertIsNone(goc_ids.level(label, None))

    def test_a_heading_opens_an_annex_only_with_that_word(self) -> None:
        names = {
            "ANEXOS": "anexo",
            "ANEXO N.\N{MASCULINE ORDINAL INDICATOR} 7": "anexo-7",
            "ANEXO II: Modelo": "anexo-2",
            "ANEXO DE LA RESOLUCIÓN 5": "anexo",
            "ANEXO 7-B": "anexo",
            "REGLAMENTO": None,
            "Anexión": None,
        }
        for title, name in names.items():
            with self.subTest(title):
                self.assertEqual(goc_ids.annex_name(title), name)

    def test_a_number_that_is_not_the_gazette_s_is_refused(self) -> None:
        for edition in ("O1", "EX5", "EXE3", "ES2", "OS1"):
            with self.subTest(edition):
                number = f"GOC-2021-9-{edition}"
                named = goc_ids.name(number, provisions("ÚNICO:"))
                self.assertEqual(named, [f"{number.lower()}/unico"])
        for number in ("GOC-2019-406", "goc-2019-406-ex5", "GOC-2019-406-EX5 ", "BOE-A-2019-1"):
            with self.subTest(number), self.assertRaisesRegex(ValueError, "not the identifier"):
                goc_ids.name(number, provisions("ÚNICO:"))

    def test_a_norm_without_a_registration_number_has_an_identifier_of_its_own(self) -> None:
        for number in (
            "GO-2009-EX4-LEY-105",
            "GO-2001-O75-DECRETO-LEY-224",
            "GO-2010-EXE12-RESOLUCION-35",
            "GO-2013-O11-ACUERDO-VII-49",
            "GO-2013-O11-PROCLAMA-P449",
            "GO-2013-O11-ACUERDO-P450-4",
            "GO-2014-O7-RESOLUCION-14-P92",
            "GO-2014-O7-RESOLUCION-14-P92-2",
            "GO-1944-NA112-DECRETO-358",
        ):
            with self.subTest(number):
                self.assertEqual(goc_ids.norm_level(number), number.lower())
        for number in (
            "GO-2009-EX4",
            "GO-2009-EX4-LEY",
            "GO-2009-EX4-105",
            "GO-2009-EX04-LEY-105",
            "GO-2009-EX4-LEY-0105",
            "GO-2009-X4-LEY-105",
            "GO-1944-NA0112-DECRETO-358",
            "GOC-2019-406-NA5",
            "GO-2013-O11-PROCLAMA-P449-1",
            "GO-2013-O11-PROCLAMA-449-2",
            "GO-2014-O7-RESOLUCIÓN-14",
            "go-2009-ex4-ley-105",
            "GOC-2009-EX4-LEY-105",
        ):
            with self.subTest(number), self.assertRaisesRegex(ValueError, "not the identifier"):
                goc_ids.norm_level(number)

    def test_a_block_of_another_kind_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "a block of kind 'preambulo'"):
            goc_ids.name("GOC-2019-406-EX5", [goc_ids.Block("preambulo", "PREÁMBULO")])

    def test_a_year_of_an_addition_has_four_digits(self) -> None:
        for year in (92, 0, 19920):
            with self.subTest(year), self.assertRaisesRegex(ValueError, "not a year"):
                goc_ids.name_added("GOC-2019-406-EX5", year, provisions("ÚNICO:"), ())


if __name__ == "__main__":
    unittest.main()

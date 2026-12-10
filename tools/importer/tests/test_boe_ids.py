"""Tests for the ids of Spain's provisions: contract 1's vectors, and the rule's parts."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import boe_ids

VECTORS = Path(__file__).resolve().parents[3] / "schemas" / "vectors" / "es-provision-ids.json"
REAL = (
    "BOE-A-1945-7401",
    "BOE-A-1976-15545",
    "BOE-A-1980-21211",
    "BOE-A-1981-12774",
    "BOE-A-1990-3265",
    "BOE-A-1991-28517",
    "BOE-A-1992-20655",
    "BOE-A-2015-11430",
    "BOE-A-2019-2444",
)
UNITS = ("primer", "segund", "tercer", "cuart", "quint", "sext", "septim", "octav", "noven")
TENS = ("decim", "vigesim", "trigesim", "cuadragesim", "quincuagesim")


def vectors() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(VECTORS.read_text(encoding="utf-8"))
    return document


def blocks(case: dict[str, Any]) -> list[boe_ids.Block]:
    return [
        boe_ids.Block(
            block["kind"], block["title"], block.get("anchor", ""), tuple(block.get("headings", ()))
        )
        for block in case["blocks"]
    ]


def ordinals(value: int, ending: str) -> set[str]:
    """Return the ways of writing an ordinal from 1 to 59 that the rule reads, in one gender."""
    ten, unit = divmod(value, 10)
    if not ten:
        return {UNITS[unit - 1] + ending}
    tens = TENS[ten - 1] + ending
    if not unit:
        return {tens}
    units = UNITS[unit - 1] + ending
    written = {f"{tens} {units}", f"{tens}{units}", f"{TENS[ten - 1]}o{units}"}
    if units.startswith("octav"):
        written.add(TENS[ten - 1] + units)
    if value in (11, 12):
        written.add(("undecim" if value == 11 else "duodecim") + ending)
    return written


class Vectors(unittest.TestCase):
    def test_the_file_names_its_format(self) -> None:
        self.assertEqual(vectors()["schema"], "es-provision-ids-vectors/1")

    def test_the_cases_hold_every_kind_of_block_and_the_real_norms(self) -> None:
        cases = vectors()["cases"]
        kinds = {block["kind"] for case in cases for block in case["blocks"]}
        self.assertEqual(kinds, boe_ids.KINDS)
        self.assertLessEqual(set(REAL), {case["norm"] for case in cases})
        left_out = [b for case in cases for b in case["blocks"] if b.get("provision", "") is None]
        self.assertTrue(left_out)

    def test_cases(self) -> None:
        for case in vectors()["cases"]:
            with self.subTest(case["name"]):
                named, _ = boe_ids.name(case["norm"], blocks(case))
                expected = [
                    boe_ids.Named(block["part"], block.get("provision")) for block in case["blocks"]
                ]
                self.assertEqual(named, expected)

    def test_no_id_depends_on_the_order_of_the_blocks(self) -> None:
        for case in vectors()["cases"]:
            if any(block["kind"] != boe_ids.PRECEPTO for block in case["blocks"]):
                continue
            with self.subTest(case["name"]):
                named, _ = boe_ids.name(case["norm"], blocks(case))
                backwards, _ = boe_ids.name(case["norm"], blocks(case)[::-1])
                self.assertEqual(backwards[::-1], named)


class Rule(unittest.TestCase):
    def test_folding_drops_case_signs_accents_and_extra_spaces(self) -> None:
        title = "  ARTÍCULO\N{NO-BREAK SPACE}7.\N{MASCULINE ORDINAL INDICATOR} "
        self.assertEqual(boe_ids.fold(title), "articulo 7.")
        self.assertEqual(boe_ids.slug("disposicion adicional 1.a"), "disposicion-adicional-1-a")

    def test_numbers_in_words_read_as_their_values(self) -> None:
        cardinals = {"uno": 1, "nueve": 9, "diez": 10, "dieciseis": 16, "veintinueve": 29}
        cardinals |= {"treinta": 30, "cuarenta y dos": 42, "noventa y nueve": 99}
        for words, value in cardinals.items():
            with self.subTest(words):
                self.assertEqual(boe_ids.word_value(words), value)
        for value in range(1, 60):
            for words in ordinals(value, "o") | ordinals(value, "a"):
                with self.subTest(words):
                    self.assertEqual(boe_ids.word_value(words), value)
        for words in ("unico", "unica", "cien", "decimtercero", "manufacturados"):
            with self.subTest(words):
                self.assertIsNone(boe_ids.word_value(words))

    def test_a_title_carries_its_numbers(self) -> None:
        carried = {
            "Artículo 160.1": ("articulo-160-1",),
            "Artículos 5 y 6": ("articulo-5", "articulo-6"),
            "Artículos 5 a 8": ("articulo-5", "articulo-6", "articulo-7", "articulo-8"),
            "Artículos 1 a 52": ("articulo-1", "articulo-52"),
            "Artículos 4 bis a 4 quater": ("articulo-4-bis", "articulo-4-quater"),
            "Disposición adicional vigésima primera bis": (
                "disposicion-adicional-vigesima-primera-bis",
            ),
            "Sección 2.ª Del registro": ("seccion-2",),
            "Capítulo I": (),
            "Disposición": (),
        }
        for title, numbers in carried.items():
            with self.subTest(title):
                self.assertEqual(boe_ids.numbers(title), numbers)

    def test_a_heading_opens_a_part_only_with_a_part_s_word(self) -> None:
        names = {
            "ANEXO": "anexo",
            "Anexo único": "anexo-unico",
            "ANEXO 3": "anexo-3",
            "Estatuto de la entidad": "estatuto",
            "TÍTULO I": None,
            "Anexión": None,
        }
        for title, name in names.items():
            with self.subTest(title):
                self.assertEqual(boe_ids.part_name(title), name)

    def test_shared_ids_are_remarked(self) -> None:
        items = [
            boe_ids.Block(boe_ids.PRECEPTO, "Artículo 1", "a1"),
            boe_ids.Block(boe_ids.PRECEPTO, "Artículo 1", "a1b"),
            boe_ids.Block(boe_ids.PRECEPTO, "Artículo 2", "a2"),
            boe_ids.Block(boe_ids.PRECEPTO, "Artículo 2", "a2"),
        ]
        named, remarks = boe_ids.name("N-1", items)
        self.assertEqual([n.provision for n in named], ["n-1/a1", "n-1/a1b", None, None])
        self.assertEqual(
            remarks,
            [
                "blocks a1, a1b would all be n-1/articulo-1; each is named by its anchor",
                "blocks a2, a2 would all be n-1/articulo-2; each is named by its anchor",
                "blocks a2, a2 would still be n-1/a2; none is cut",
            ],
        )

    def test_a_block_of_another_kind_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "a block of kind 'preambulo'"):
            boe_ids.name("BOE-A-2020-1", [boe_ids.Block("preambulo", "Preámbulo")])


if __name__ == "__main__":
    unittest.main()

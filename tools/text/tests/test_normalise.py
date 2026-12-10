"""Tests for text normalisation, version 1: the vectors, and what the specification promises."""

from __future__ import annotations

import hashlib
import itertools
import json
import sys
import unicodedata
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "mirror"))

import front_matter
import normalise

VECTORS = Path(__file__).resolve().parent / "vectors" / "normalisation.json"
ERRORS = {"empty": "the text is empty", "surrogate": "surrogate"}
SCRIPTS = {
    "Latin",
    "Greek",
    "Cyrillic",
    "Arabic",
    "Hebrew",
    "Devanagari",
    "Chinese",
    "Japanese",
    "Korean",
    "Thai",
}


def vectors() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(VECTORS.read_text(encoding="utf-8"))
    return document


class Vectors(unittest.TestCase):
    def test_the_file_names_its_format(self) -> None:
        self.assertEqual(vectors()["schema"], "text-normalisation-vectors/1")

    def test_every_script_the_specification_names_has_vectors(self) -> None:
        document = vectors()
        for part in ("stored", "matching"):
            with self.subTest(part=part):
                found = {case["script"] for case in document[part]}
                self.assertLessEqual(SCRIPTS, found)

    def test_each_hash_is_the_hash_of_its_output(self) -> None:
        for case in vectors()["stored"]:
            if "output" in case:
                with self.subTest(case["name"]):
                    expected = hashlib.sha256(case["output"].encode("utf-8")).hexdigest()
                    self.assertEqual(case["sha256"], expected)

    def test_stored_form(self) -> None:
        for case in vectors()["stored"]:
            with self.subTest(case["name"]):
                if "error" in case:
                    with self.assertRaisesRegex(
                        normalise.NormalisationError, ERRORS[case["error"]]
                    ):
                        normalise.normalise(case["input"])
                    with self.assertRaises(normalise.NormalisationError):
                        normalise.text_sha256(case["input"])
                else:
                    self.assertEqual(normalise.normalise(case["input"]), case["output"])
                    self.assertEqual(normalise.text_sha256(case["input"]), case["sha256"])
                    self.assertEqual(
                        normalise.stored_bytes(case["input"]), case["output"].encode("utf-8")
                    )

    def test_the_stored_form_does_not_change_when_normalised_again(self) -> None:
        for case in vectors()["stored"]:
            if "output" in case:
                with self.subTest(case["name"]):
                    self.assertEqual(normalise.normalise(case["output"]), case["output"])
                    self.assertTrue(normalise.is_stored_form(case["output"].encode("utf-8")))

    def test_matching_form(self) -> None:
        for case in vectors()["matching"]:
            with self.subTest(case["name"]):
                self.assertEqual(normalise.match_form(case["quote"]), case["matching_form"])
                self.assertEqual(normalise.contains(case["text"], case["quote"]), case["occurs"])

    def test_a_text_and_its_stored_form_match_the_same(self) -> None:
        for case in vectors()["stored"]:
            if "output" in case:
                with self.subTest(case["name"]):
                    self.assertEqual(
                        normalise.match_form(case["input"]), normalise.match_form(case["output"])
                    )


class Characters(unittest.TestCase):
    def test_white_space_is_the_unicode_property(self) -> None:
        separators = {
            chr(code)
            for code in range(sys.maxunicode + 1)
            if unicodedata.category(chr(code)) in {"Zs", "Zl", "Zp"}
        }
        self.assertEqual(len(normalise.WHITE_SPACE), 25)
        self.assertEqual(normalise.WHITE_SPACE, separators | set("\t\n\v\f\r\x85"))

    def test_blank_is_what_python_strips(self) -> None:
        stripped = {chr(code) for code in range(sys.maxunicode + 1) if chr(code).isspace()}
        self.assertEqual(normalise.BLANK, stripped)

    def test_the_tables_are_those_of_python_3_12(self) -> None:
        self.assertEqual(unicodedata.unidata_version, normalise.UNICODE_VERSION)

    def test_other_tables_are_refused(self) -> None:
        with (
            mock.patch.object(unicodedata, "unidata_version", "15.1.0"),
            self.assertRaisesRegex(normalise.NormalisationError, "Python 3.12"),
        ):
            normalise.normalise("a")


class StoredForm(unittest.TestCase):
    def test_bytes_that_are_not_utf_8_are_not_in_the_stored_form(self) -> None:
        self.assertFalse(normalise.is_stored_form(b"caf\xe9\n"))

    def test_a_carriage_return_is_not_in_the_stored_form(self) -> None:
        self.assertFalse(normalise.is_stored_form(b"a\r\n"))

    def test_the_mirror_check_accepts_exactly_the_stored_form(self) -> None:
        # The check in tools/mirror tests texts; normalisation makes them. A text
        # passes the check exactly when normalising it changes nothing.
        pieces = [
            "a",
            "Z",
            "\xe9",
            "e",
            "\u0301",
            "\u0323",
            "\u0302",
            "\u1100",
            "\u1161",
            "\u0e48",
            "\u0e38",
            " ",
            "\t",
            "\n",
            "\r",
            "\ufeff",
            "\xa0",
            "\u3000",
            "\u2028",
            "\x1c",
            "\x0b",
        ]
        samples = [case["input"] for case in vectors()["stored"] if "\ud800" not in case["input"]]
        samples += [
            "".join(combination)
            for length in range(4)
            for combination in itertools.product(pieces, repeat=length)
        ]
        for text in samples:
            for candidate in (text, *self._stored(text)):
                data = candidate.encode("utf-8")
                with self.subTest(text=candidate):
                    self.assertEqual(
                        normalise.is_stored_form(data), not front_matter.text_problems(data, 1)
                    )

    @staticmethod
    def _stored(text: str) -> list[str]:
        try:
            return [normalise.normalise(text)]
        except normalise.NormalisationError:
            return []


if __name__ == "__main__":
    unittest.main()

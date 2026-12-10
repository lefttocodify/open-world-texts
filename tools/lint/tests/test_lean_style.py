"""Tests for the Lean layout check. Style kit 1: the same file in every repository."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lean_style

HEADER = "/-! A module made for a test. -/\n"


def problems_in(text: str) -> list[str]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "Sample.lean"
        path.write_bytes(text.encode("utf-8"))
        return [problem.split(": ", 1)[1] for problem in lean_style.check_file(path)]


class CodeOnly(unittest.TestCase):
    def test_positions_are_kept(self) -> None:
        text = 'def a := "x" -- note\n/- one /- two -/ one -/ def b := 1\n'
        result = lean_style.code_only(text)
        self.assertEqual(len(result), len(text))
        self.assertEqual(result.count("\n"), text.count("\n"))
        self.assertIn("def b := 1", result)
        self.assertNotIn("note", result)
        self.assertNotIn("two", result)

    def test_escaped_quote_stays_inside_the_string(self) -> None:
        result = lean_style.code_only('def a := "x \\" sorry" ++ b\n')
        self.assertNotIn("sorry", result)
        self.assertIn("++ b", result)

    def test_quote_character_literal_does_not_open_a_string(self) -> None:
        result = lean_style.code_only("def q : Char := '\"'\ndef b := 1\n")
        self.assertIn("def b := 1", result)

    def test_unclosed_comment_runs_to_the_end(self) -> None:
        self.assertNotIn("sorry", lean_style.code_only("/- never closed\nsorry\n"))


class CheckFile(unittest.TestCase):
    def test_clean_file(self) -> None:
        self.assertEqual(problems_in(HEADER + "\n/-- The answer. -/\ndef answer : Nat := 42\n"), [])

    def test_forbidden_words_in_code(self) -> None:
        text = HEADER + "theorem t : True := by sorry\naxiom bad : False\n"
        text += "example : 1 = 1 := by native_decide\nset_option autoImplicit true\n"
        found = problems_in(text)
        self.assertEqual(len(found), 4, found)

    def test_forbidden_words_elsewhere_are_fine(self) -> None:
        text = HEADER + '-- sorry\n/- native_decide -/\ndef s := "axiom sorry"\n'
        text += "def sorry_free := 1\ndef x.sorry := 2\n"
        self.assertEqual(problems_in(text), [])

    def test_layout(self) -> None:
        found = problems_in("def a := 1 \n\tdef b := 2\n" + "-- " + "x" * 100 + "\ndef c := 3")
        self.assertTrue(any("module comment" in problem for problem in found), found)
        self.assertTrue(any("end of the line" in problem for problem in found), found)
        self.assertTrue(any("a tab" in problem for problem in found), found)
        self.assertTrue(any("the limit is 100" in problem for problem in found), found)
        self.assertTrue(any("line break" in problem for problem in found), found)

    def test_long_line_with_a_link_is_fine(self) -> None:
        self.assertEqual(problems_in(HEADER + "-- https://example.org/" + "a" * 100 + "\n"), [])

    def test_not_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Sample.lean"
            path.write_bytes(b"\xff\xfe")
            self.assertIn("not UTF-8", lean_style.check_file(path)[0])


if __name__ == "__main__":
    unittest.main()

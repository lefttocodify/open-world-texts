"""Tests for the commit message check. Style kit 1: the same file in every repository."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import commit_msg

SIGN_OFF = "Signed-off-by: Ada Example <ada@example.org>"


def message(subject: str, *body: str, sign_off: bool = True) -> str:
    lines = [subject, "", *body]
    if sign_off:
        lines += ["", SIGN_OFF]
    return "\n".join(lines) + "\n"


class GoodMessages(unittest.TestCase):
    def test_type_and_summary(self) -> None:
        self.assertEqual(commit_msg.check_message(message("docs: explain the pin file")), [])

    def test_scope_may_be_a_cell_id(self) -> None:
        text = message("feat(ES:labor.minimum-wage)!: encode the wage floor", "Why.")
        self.assertEqual(commit_msg.check_message(text), [])

    def test_links_trailers_and_output_may_be_long(self) -> None:
        text = message(
            "fix(tools): read the manifest once",
            "See https://example.org/" + "a" * 80,
            "    " + "indented output " * 8,
            "Co-Authored-By: " + "A Very Long Name " * 5 + "<a@example.org>",
        )
        self.assertEqual(commit_msg.check_message(text), [])

    def test_comment_lines_are_ignored(self) -> None:
        text = message("chore: tidy") + "# Please enter the commit message\n" + "x" * 200 + "\n"
        text = text.replace("x" * 200, "# " + "x" * 200)
        self.assertEqual(commit_msg.check_message(text), [])


class BadMessages(unittest.TestCase):
    def assert_problem(self, text: str, fragment: str) -> None:
        problems = commit_msg.check_message(text)
        self.assertTrue(any(fragment in problem for problem in problems), problems)

    def test_empty(self) -> None:
        self.assert_problem("\n# only a comment\n", "empty")

    def test_no_type(self) -> None:
        self.assert_problem(message("Add the pin file"), "not of the form")

    def test_unknown_type(self) -> None:
        self.assert_problem(message("feature: add the pin file"), "unknown type")

    def test_full_stop(self) -> None:
        self.assert_problem(message("docs: explain the pin file."), "full stop")

    def test_long_subject(self) -> None:
        self.assert_problem(message("docs: " + "x" * 70), "the limit is 72")

    def test_unfinished(self) -> None:
        self.assert_problem(message("fixup! docs: explain the pin file"), "unfinished")
        self.assert_problem(message("WIP parser"), "unfinished")

    def test_second_line_not_blank(self) -> None:
        self.assert_problem(f"docs: explain\nmore\n\n{SIGN_OFF}\n", "second line")

    def test_long_body_line(self) -> None:
        self.assert_problem(message("docs: explain", "word " * 20), "wrap the body")

    def test_no_sign_off(self) -> None:
        self.assert_problem(message("docs: explain", sign_off=False), "Signed-off-by")

    def test_sign_off_needs_an_address(self) -> None:
        self.assert_problem("docs: explain\n\nSigned-off-by: Ada Example\n", "Signed-off-by")


if __name__ == "__main__":
    unittest.main()

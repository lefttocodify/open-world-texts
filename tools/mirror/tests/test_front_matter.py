"""Tests for reading and writing front matter, and for the stored form of the text."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixtures
import front_matter

COMBINING_ACUTE = chr(0x301)
LINE_SEPARATOR = chr(0x2028)


def problems_with(line: str, replacing: str) -> list[str]:
    """Parse valid front matter in which one line is replaced."""
    front = front_matter.render(fixtures.fields())
    lines = front.decode("utf-8").split("\n")
    index = next(i for i, text in enumerate(lines) if text.split(":")[0] == replacing)
    lines[index] = line
    return front_matter.parse("\n".join(lines).encode("utf-8"))[1]


class Split(unittest.TestCase):
    def test_front_matter_and_text(self) -> None:
        parts = front_matter.split(fixtures.snapshot())
        self.assertEqual(parts.front_matter, front_matter.render(fixtures.fields()))
        self.assertEqual(parts.text, fixtures.TEXT)
        # Line 1 is "---", then 23 fields, then "---": the text starts on line 26.
        self.assertEqual(parts.text_line, 26)

    def test_the_first_closing_line_ends_the_front_matter(self) -> None:
        text = b"1. Example\n\n---\n\nMore text.\n"
        self.assertEqual(front_matter.split(fixtures.snapshot(text)).text, text)

    def test_the_text_may_start_with_a_line_of_dashes(self) -> None:
        text = b"---\nText after a rule.\n"
        self.assertEqual(front_matter.split(fixtures.snapshot(text)).text, text)

    def test_the_text_is_every_byte_after_the_closing_line(self) -> None:
        for text in (b"", b"no line feed", b"\n\nblank lines first\n", b"a\r\nb\r\n"):
            with self.subTest(text=text):
                self.assertEqual(front_matter.split(fixtures.snapshot(text)).text, text)

    def test_a_file_must_open_and_close_its_front_matter(self) -> None:
        for data, message in (
            (b"provision: a\n---\ntext\n", "does not start"),
            (b"\xef\xbb\xbf---\nprovision: a\n---\ntext\n", "does not start"),
            (b"---\r\nprovision: a\r\n---\r\ntext\r\n", "does not start"),
            (b"---\nprovision: a\n", "closes the front matter"),
            (b"---\nprovision: a\n--- \ntext\n", "closes the front matter"),
        ):
            with (
                self.subTest(data=data),
                self.assertRaisesRegex(front_matter.FrontMatterError, message),
            ):
                front_matter.split(data)


class Parse(unittest.TestCase):
    def test_valid_front_matter(self) -> None:
        fields, problems = front_matter.parse(front_matter.render(fixtures.fields()))
        self.assertEqual(problems, [])
        self.assertEqual(fields, fixtures.fields())

    def test_values_keep_their_types(self) -> None:
        fields, _ = front_matter.parse(front_matter.render(fixtures.fields()))
        self.assertIs(fields["authentic"], True)
        self.assertEqual(fields["norm"], 1)
        self.assertIsNone(fields["gazette"])
        self.assertEqual(fields["version"], "2026-01-01")

    def test_rendering_is_the_inverse_of_parsing(self) -> None:
        values = fixtures.fields(
            title='Salaire minimum: "taux" d' + chr(0x2019) + "heure",
            requested_by="ada-example",
            requested_by_id=1234567,
            authentic=False,
            gazette="https://laws.zz.example/gazette/2026/4",
        )
        front = front_matter.render(values)
        self.assertIn(
            'title: "Salaire minimum: \\"taux\\" d' + chr(0x2019) + 'heure"', front.decode()
        )
        fields, problems = front_matter.parse(front)
        self.assertEqual(problems, [])
        self.assertEqual(fields, values)

    def test_each_field_on_its_own_line_in_order(self) -> None:
        lines = front_matter.render(fixtures.fields()).decode().split("\n")[:-1]
        self.assertEqual(
            [line.split(":")[0] for line in lines], [n for n, _ in front_matter.FIELDS]
        )
        self.assertIn("gazette:", lines)
        self.assertIn("authentic: true", lines)

    def test_bad_lines(self) -> None:
        cases = [
            ("title: Example", "title", "not written as a JSON string"),
            ("title: 'Example'", "title", "not written as a JSON string"),
            ('title: "Caf\\u00e9"', "title", 'write it as "Caf' + chr(0xE9) + '"'),
            ('title: "a\\/b"', "title", 'write it as "a/b"'),
            ('title: ""', "title", "an empty string"),
            ('title: "Example" # note', "title", "not written as a JSON string"),
            ('url: "https://laws.zz.example/acts/2026/1/en"', "url", "bare, without quotes"),
            ("rank: statute ", "rank", "a space at an end"),
            ("rank: ", "rank", "a space after the colon but no value"),
            ("rank:statute", "rank", "not a line of the form"),
            (" rank: statute", "rank", "not a line of the form"),
            ("# a comment", "rank", "not a line of the form"),
            ("authentic: yes", "authentic", "must be true or false"),
            ("authentic: True", "authentic", "must be true or false"),
            ("norm: 01", "norm", "a whole number written in digits"),
            ("norm: 1.0", "norm", "a whole number written in digits"),
            ("colour: blue", "rank", "'colour' is not a front matter field"),
            ("version: 2026-01-01", "rank", "'version' appears twice"),
            ("language: en", "version", "expected 'version' here, found 'language'"),
        ]
        for line, replacing, message in cases:
            with self.subTest(line=line):
                problems = problems_with(line, replacing)
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_first_published_comes_last_and_only_where_it_is_given(self) -> None:
        plain = front_matter.render(fixtures.fields()).decode()
        self.assertNotIn("first_published", plain)
        self.assertEqual(front_matter.render(fixtures.fields(first_published=None)).decode(), plain)
        values = fixtures.fields(first_published=True)
        front = front_matter.render(values)
        self.assertTrue(
            front.decode().endswith(
                "\nsha256: " + str(values["sha256"]) + "\nfirst_published: true\n"
            )
        )
        fields, problems = front_matter.parse(front)
        self.assertEqual(problems, [])
        self.assertEqual(fields, values)

    def test_first_published_out_of_its_place(self) -> None:
        front = front_matter.render(fixtures.fields(first_published=True)).decode()
        lines = front.split("\n")[:-1]
        before = [*lines[:-2], lines[-1], lines[-2]]
        cases = {
            "before sha256": (before, "line 24: expected 'sha256' here, found 'first_published'"),
            "twice": ([*lines, lines[-1]], "'first_published' appears twice"),
            "a field after it": ([*lines, "colour: blue"], "'colour' is not a front matter field"),
            "a field again after it": (
                [*lines, "rank: statute"],
                "line 26: 'rank' appears twice",
            ),
        }
        for name, (found, message) in cases.items():
            with self.subTest(name):
                problems = front_matter.parse(("\n".join(found) + "\n").encode())[1]
                self.assertTrue(any(message in problem for problem in problems), problems)
        wrong = "\n".join([*lines[:-1], "first_published: yes"]) + "\n"
        self.assertEqual(
            front_matter.parse(wrong.encode())[1],
            ["line 25: 'first_published' must be true or false"],
        )

    def test_requested_by_id_comes_last_after_first_published_where_each_is_given(self) -> None:
        values = fixtures.fields(requested_by="ada-example", requested_by_id=1234567)
        front = front_matter.render(values).decode()
        self.assertTrue(front.endswith(f"\nsha256: {values['sha256']}\nrequested_by_id: 1234567\n"))
        both = {**values, "first_published": True}
        lines = front_matter.render(both).decode().split("\n")[:-1]
        self.assertEqual(lines[-2:], ["first_published: true", "requested_by_id: 1234567"])
        for given in (values, both):
            with self.subTest(given=sorted(given)):
                fields, problems = front_matter.parse(front_matter.render(given))
                self.assertEqual(problems, [])
                self.assertEqual(fields, given)
        swapped = "\n".join([*lines[:-2], lines[-1], lines[-2]]) + "\n"
        self.assertEqual(
            front_matter.parse(swapped.encode())[1],
            ["line 26: expected no further field here, found 'first_published'"],
        )
        wrong = "\n".join([*lines[:-1], "requested_by_id: 12a"]) + "\n"
        self.assertEqual(
            front_matter.parse(wrong.encode())[1],
            ["line 26: 'requested_by_id' must be a whole number written in digits"],
        )

    def test_problems_name_their_line(self) -> None:
        self.assertEqual(
            problems_with("authentic: yes", "authentic"),
            ["line 5: 'authentic' must be true or false"],
        )

    def test_a_missing_field(self) -> None:
        front = front_matter.render(fixtures.fields()).decode()
        lines = [line for line in front.split("\n") if not line.startswith("sha256:")]
        problems = front_matter.parse("\n".join(lines).encode())[1]
        self.assertEqual(problems, ["line 24: 'sha256' is missing"])

    def test_empty_front_matter(self) -> None:
        fields, problems = front_matter.parse(b"")
        self.assertEqual(fields, {})
        self.assertEqual(len(problems), len(front_matter.FIELDS))

    def test_front_matter_must_be_utf8(self) -> None:
        self.assertEqual(
            front_matter.parse(b"title: \xff\n")[1], ["line 2: the front matter is not UTF-8"]
        )

    def test_one_line_values_only(self) -> None:
        problems = problems_with("url: https://laws.zz.example/a" + LINE_SEPARATOR + "b", "url")
        self.assertTrue(any("cannot be printed" in problem for problem in problems), problems)


class StoredForm(unittest.TestCase):
    def test_a_text_in_stored_form(self) -> None:
        self.assertEqual(front_matter.text_problems(fixtures.TEXT, 1), [])

    def test_texts_not_in_stored_form(self) -> None:
        cases = [
            (b"", "the text is empty"),
            (b"\n", "the text is empty"),
            (b"\xef\xbb\xbfText.\n", "byte-order mark"),
            (b"Line one.\r\nLine two.\r\n", "carriage return"),
            (b"Text.", "exactly one line feed"),
            (b"Text.\n\n", "exactly one line feed"),
            (b"Text. \n", "ends with a space or a tab"),
            (b"Text.\t\n", "ends with a space or a tab"),
            (("Caf" + "e" + COMBINING_ACUTE + "\n").encode(), "normal form NFC"),
            (b"\xff\n", "not UTF-8"),
        ]
        for text, message in cases:
            with self.subTest(text=text):
                problems = front_matter.text_problems(text, 1)
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_a_line_ending_in_a_space_is_named_by_its_line_in_the_file(self) -> None:
        problems = front_matter.text_problems(b"One.\nTwo. \n", 1, first_line=26)
        self.assertEqual(problems, ["line 27: ends with a space or a tab"])

    def test_only_version_1_is_defined(self) -> None:
        self.assertEqual(
            front_matter.text_problems(fixtures.TEXT, 2),
            ["normalisation version 2 is not defined"],
        )


if __name__ == "__main__":
    unittest.main()

"""Tests for the takedown list: what takedowns.json may hold."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixtures
import gitrepo
import takedowns

LIST = "takedowns.json"


class TakedownList(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = fixtures.make_repo(Path(self.folder.name))
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())

    def tearDown(self) -> None:
        self.folder.cleanup()

    def load(self, data: str) -> tuple[dict[str, takedowns.Takedown], list[str]]:
        fixtures.write(self.root, LIST, data)
        return takedowns.load(self.root, gitrepo.files(self.root))

    def test_no_list_is_an_empty_list(self) -> None:
        self.assertEqual(takedowns.load(self.root, gitrepo.files(self.root)), ({}, []))
        self.assertEqual(takedowns.parse(None), [])

    def test_a_valid_list(self) -> None:
        listed, problems = self.load(fixtures.takedown_list(fixtures.PATH))
        self.assertEqual(problems, [])
        self.assertEqual(
            listed,
            {
                fixtures.PATH: takedowns.Takedown(
                    fixtures.PATH, "2026-12-10", "An invented request."
                )
            },
        )

    def test_bad_lists(self) -> None:
        item = {"path": fixtures.PATH, "date": "2026-12-10", "reason": "An invented request."}
        cases = {
            "not JSON": ("{\n", "takedowns.json: not JSON"),
            "another contract": (
                json.dumps({"schema": "texts-takedowns/2", "takedowns": []}),
                "schema:",
            ),
            "a missing reason": (
                json.dumps(
                    {
                        "schema": "texts-takedowns/1",
                        "takedowns": [{"path": fixtures.PATH, "date": "2026-12-10"}],
                    }
                ),
                "reason: is missing",
            ),
            "not a snapshot path": (
                fixtures.takedown_list("README.md"),
                "path:",
            ),
            "a file that is not there": (
                fixtures.takedown_list("ZZ/example-act/2@2026-01-01.en.md"),
                "ZZ/example-act/2@2026-01-01.en.md is not a file of the mirror",
            ),
            "a date that is not real": (
                fixtures.takedown_list(fixtures.PATH, date="2026-02-30"),
                "date '2026-02-30' is not a real date",
            ),
            "a file listed twice": (
                json.dumps({"schema": "texts-takedowns/1", "takedowns": [item, item]}),
                f"takedown 2: {fixtures.PATH} is already on the list",
            ),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                problems = self.load(data)[1]
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_parse_refuses_what_is_not_a_list(self) -> None:
        for data in (b"{}", b"[]", b'{"takedowns": [1]}', b"\xff"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                takedowns.parse(data)


if __name__ == "__main__":
    unittest.main()

"""Tests for the small JSON Schema validator the tools carry."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json_schema
from json_schema import SchemaError, Validator


class Keywords(unittest.TestCase):
    def test_a_schema_that_asks_for_more_than_the_validator_knows_is_refused(self) -> None:
        refused: list[dict[str, object]] = [
            {"format": "date"},
            {"properties": {"a": {"minProperties": 1}}},
            {"additionalProperties": True},
            {"additionalProperties": {"type": "string"}},
            {"type": "date"},
            {"pattern": "^[0-9]+\\d$"},
            {"pattern": "("},
            {"properties": []},
            {"allOf": {}},
            {"items": [{"type": "string"}]},
        ]
        for schema in refused:
            with self.subTest(schema=schema), self.assertRaises(SchemaError):
                Validator(schema)

    def test_annotations_are_allowed(self) -> None:
        Validator({"title": "t", "description": "d", "$comment": "c", "examples": [1]})

    def test_a_reference_must_name_a_local_definition(self) -> None:
        for reference in ("https://example.org/other.json", "#/$defs/missing", "#/properties/a"):
            with self.subTest(reference=reference), self.assertRaises(SchemaError):
                Validator({"$ref": reference, "$defs": {"a": {}}}).errors(1)


class Values(unittest.TestCase):
    def test_types(self) -> None:
        self.assertEqual(Validator({"type": "integer"}).errors(1), [])
        self.assertEqual(
            Validator({"type": "integer"}).errors(True),
            ["the value: must be integer, not boolean"],
        )
        self.assertEqual(
            Validator({"type": "integer"}).errors(1.5), ["the value: must be integer, not number"]
        )
        self.assertEqual(Validator({"type": "number"}).errors(1), [])
        self.assertEqual(Validator({"type": ["string", "null"]}).errors(None), [])
        self.assertEqual(Validator({"type": "null"}).errors("x"), ["the value: must be empty"])
        self.assertEqual(
            Validator({"type": "string"}).errors(None), ["the value: must not be empty"]
        )

    def test_true_is_not_one(self) -> None:
        self.assertEqual(Validator({"const": True}).errors(1), ["the value: must be true"])
        self.assertNotEqual(Validator({"enum": [1]}).errors(True), [])
        self.assertEqual(Validator({"enum": [1]}).errors(1.0), [])
        self.assertNotEqual(Validator({"const": [1]}).errors([True]), [])
        self.assertEqual(Validator({"const": {"a": [1, "x"]}}).errors({"a": [1, "x"]}), [])

    def test_a_pattern_ends_at_the_end_of_the_value(self) -> None:
        letters = Validator({"pattern": "^[a-z]+$"})
        self.assertEqual(letters.errors("abc"), [])
        self.assertEqual(letters.errors("abc\n"), ['the value: "abc\\n" is not well formed'])
        self.assertEqual(Validator({"pattern": "^[$]$"}).errors("$"), [])
        self.assertEqual(Validator({"pattern": "^a\\$$"}).errors("a$"), [])

    def test_a_pattern_may_match_anywhere(self) -> None:
        self.assertEqual(Validator({"pattern": "b"}).errors("abc"), [])

    def test_lengths_count_characters(self) -> None:
        length = Validator({"minLength": 2, "maxLength": 3})
        self.assertEqual(length.errors(chr(0xE9) * 3), [])
        self.assertEqual(length.errors("a"), ["the value: shorter than 2 characters"])
        self.assertEqual(length.errors("abcd"), ["the value: longer than 3 characters"])

    def test_bounds(self) -> None:
        bounded = Validator({"type": "integer", "minimum": 0, "maximum": 2})
        self.assertEqual(bounded.errors(3), ["the value: must be at most 2"])
        self.assertEqual(bounded.errors(-1), ["the value: must be at least 0"])

    def test_keywords_for_other_types_do_not_apply(self) -> None:
        self.assertEqual(Validator({"pattern": "^a$", "minimum": 5, "minItems": 1}).errors({}), [])


class Structures(unittest.TestCase):
    SCHEMA: dict[str, object] = {  # noqa: RUF012
        "type": "object",
        "additionalProperties": False,
        "required": ["name", "items"],
        "properties": {
            "name": {"type": "string"},
            "items": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/item"}},
        },
        "$defs": {
            "item": {
                "type": "object",
                "additionalProperties": False,
                "required": ["n"],
                "properties": {"n": {"type": "integer"}},
            }
        },
    }

    def test_each_problem_says_where_it_is(self) -> None:
        errors = Validator(self.SCHEMA).errors({"items": [{"n": 1}, {"n": "2"}, {}], "extra": 1})
        self.assertEqual(
            errors,
            [
                "name: is missing",
                "extra: is not a known field",
                "items[1].n: must be integer, not string",
                "items[2].n: is missing",
            ],
        )

    def test_too_few_items(self) -> None:
        errors = Validator(self.SCHEMA).errors({"name": "a", "items": []})
        self.assertEqual(errors, ["items: must have at least 1 items"])

    def test_if_then_else(self) -> None:
        conditional = Validator(
            {
                "if": {"properties": {"a": {"const": 1}}},
                "then": {"required": ["b"]},
                "else": {"required": ["c"]},
            }
        )
        self.assertEqual(conditional.errors({"a": 1, "b": 0}), [])
        self.assertEqual(conditional.errors({"a": 1}), ["b: is missing"])
        self.assertEqual(conditional.errors({"a": 2}), ["c: is missing"])

    def test_any_of_and_all_of(self) -> None:
        combined = Validator(
            {"anyOf": [{"type": "string"}, {"type": "integer"}], "allOf": [{"minimum": 1}]}
        )
        self.assertEqual(combined.errors("x"), [])
        self.assertEqual(combined.errors(0), ["the value: must be at least 1"])
        self.assertEqual(combined.errors(None), ["the value: matches none of the allowed forms"])


class Loading(unittest.TestCase):
    def test_a_schema_file_holds_an_object(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "list.schema.json"
            path.write_text("[]\n", encoding="utf-8")
            with self.assertRaises(SchemaError):
                json_schema.load(path)


if __name__ == "__main__":
    unittest.main()

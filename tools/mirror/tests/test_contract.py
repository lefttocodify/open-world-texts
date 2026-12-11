"""Tests that contract 1's schemas, examples, README and tools agree with each other."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unittest
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixtures
import front_matter
import json_schema
import layout

SCHEMAS = fixtures.ROOT / "schemas"
NAMES = sorted(path.name.removesuffix(".schema.json") for path in SCHEMAS.glob("*.schema.json"))
VERSIONS = {
    "texts-capture-entry": 1,
    "texts-cut-entry": 2,
    "texts-manifest": 1,
    "texts-manifest-jurisdiction": 6,
    "texts-norm-entry": 2,
    "texts-note-entry": 1,
    "texts-snapshot": 5,
    "texts-snapshot-entry": 5,
    "texts-takedowns": 1,
}
OPTIONAL = ("first_published", "related", "requested_by_id")
"""The only fields an object may leave out: those of a norm cut as first published, and the
id of the account that asked for a snapshot, which only a snapshot that names one gives."""
DOCUMENTS = ("texts-manifest", "texts-manifest-jurisdiction", "texts-takedowns")
RENAMED = {"act": "norm", "norm": "normalisation", "sha256": "text_sha256"}
FILE_FACTS = ("path", "jurisdiction", "licence_class", "file_sha256", "taken_down")


def schema(name: str) -> dict[str, object]:
    return json_schema.load(SCHEMAS / f"{name}.schema.json")


def example(name: str) -> object:
    return json.loads((SCHEMAS / "examples" / f"{name}.json").read_text(encoding="utf-8"))


def properties(node: dict[str, object]) -> dict[str, dict[str, object]]:
    found = node.get("properties", {})
    assert isinstance(found, dict)
    return found


def objects(node: object) -> Iterator[dict[str, object]]:
    """Yield every object definition in a schema, however deep."""
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for value in node.values():
            yield from objects(value)
    elif isinstance(node, list):
        for value in node:
            yield from objects(value)


class Schemas(unittest.TestCase):
    def test_the_contract_has_these_parts_at_these_versions(self) -> None:
        self.assertEqual(NAMES, sorted(VERSIONS))

    def test_each_schema_names_itself(self) -> None:
        for name in NAMES:
            with self.subTest(name):
                found = schema(name)
                self.assertEqual(found["$schema"], "https://json-schema.org/draft/2020-12/schema")
                version = VERSIONS[name]
                self.assertEqual(
                    found["$id"], f"https://lefttocodify.com/schemas/{name}/{version}.schema.json"
                )
                self.assertEqual(found["title"], f"{name}/{version}")
                self.assertTrue(found["description"])

    def test_the_tools_apply_every_schema_in_full(self) -> None:
        for name in NAMES:
            with self.subTest(name):
                json_schema.Validator(schema(name))

    def test_every_object_is_strict_and_every_field_described(self) -> None:
        for name in NAMES:
            for node in objects(schema(name)):
                fields = properties(node)
                with self.subTest(name, fields=list(fields)):
                    self.assertIs(node.get("additionalProperties"), False)
                    self.assertEqual(
                        node.get("required"), [field for field in fields if field not in OPTIONAL]
                    )
                    for field, rules in fields.items():
                        self.assertTrue(rules.get("description"), field)

    def test_only_json_documents_name_their_contract(self) -> None:
        for name in NAMES:
            with self.subTest(name):
                fields = properties(schema(name))
                if name in DOCUMENTS:
                    self.assertEqual(fields["schema"]["const"], f"{name}/{VERSIONS[name]}")
                else:
                    self.assertNotIn("schema", fields)

    def test_definitions_with_one_name_are_the_same_everywhere(self) -> None:
        seen: dict[str, tuple[str, object]] = {}
        for name in NAMES:
            definitions = schema(name).get("$defs", {})
            assert isinstance(definitions, dict)
            for key, value in definitions.items():
                first = seen.setdefault(key, (name, value))
                with self.subTest(key, schemas=(first[0], name)):
                    self.assertEqual(value, first[1])

    def test_the_patterns_are_the_layout_rules(self) -> None:
        rules = {
            "jurisdiction": layout.JURISDICTION_RE.pattern,
            "folder": layout.FOLDER_RE.pattern,
            "provision": layout.PROVISION_RE.pattern,
            "language": layout.LANGUAGE,
            "date": layout.DATE,
        }
        for name in NAMES:
            definitions = schema(name).get("$defs", {})
            assert isinstance(definitions, dict)
            for key, pattern in rules.items():
                if key in definitions:
                    with self.subTest(name, definition=key):
                        self.assertEqual(definitions[key]["pattern"], f"^{pattern}$")


class FrontMatter(unittest.TestCase):
    def test_the_fields_and_their_order_are_the_schema_fields(self) -> None:
        names = [name for name, _ in front_matter.FIELDS + front_matter.OPTIONAL]
        self.assertEqual(list(properties(schema("texts-snapshot"))), names)

    def test_the_optional_fields_are_those_the_contract_lets_a_snapshot_leave_out(self) -> None:
        optional = [name for name, _ in front_matter.OPTIONAL]
        self.assertEqual(optional, [name for name in OPTIONAL if name != "related"])

    def test_a_snapshot_entry_is_the_front_matter_renamed_with_the_file_facts(self) -> None:
        every = front_matter.FIELDS + front_matter.OPTIONAL
        expected = {RENAMED.get(name, name) for name, _ in every} | set(FILE_FACTS)
        self.assertEqual(set(properties(schema("texts-snapshot-entry"))), expected)

    def test_quoted_fields_are_free_text(self) -> None:
        quoted = [name for name, kind in front_matter.FIELDS if kind is front_matter.Kind.QUOTED]
        self.assertEqual(quoted, ["act", "requested_by", "title", "publisher"])


class Examples(unittest.TestCase):
    def test_every_part_has_an_example_that_passes(self) -> None:
        for name in NAMES:
            with self.subTest(name):
                validator = json_schema.Validator(schema(name))
                self.assertEqual(validator.errors(example(name)), [])

    def test_the_snapshot_entry_example_is_the_front_matter_example_renamed(self) -> None:
        fields = example("texts-snapshot")
        entry = example("texts-snapshot-entry")
        assert isinstance(fields, dict)
        assert isinstance(entry, dict)
        self.assertEqual(
            {name: value for name, value in entry.items() if name not in FILE_FACTS},
            {RENAMED.get(name, name): value for name, value in fields.items()},
        )
        self.assertEqual(entry["path"], f"ZZ/{fields['provision']}@{fields['version']}.en.md")

    def test_the_manifest_example_gives_the_hash_of_the_part_example(self) -> None:
        manifest = example("texts-manifest")
        assert isinstance(manifest, dict)
        part = (SCHEMAS / "examples" / "texts-manifest-jurisdiction.json").read_bytes()
        listed = {entry["path"]: entry["file_sha256"] for entry in manifest["jurisdictions"]}
        self.assertEqual(listed["manifest/ZZ.json"], hashlib.sha256(part).hexdigest())

    def test_the_examples_render_as_front_matter_that_parses_back(self) -> None:
        fields = example("texts-snapshot")
        assert isinstance(fields, dict)
        parsed, problems = front_matter.parse(front_matter.render(fields))
        self.assertEqual(problems, [])
        self.assertEqual(parsed, fields)


class Readme(unittest.TestCase):
    def test_the_readme_explains_every_field(self) -> None:
        readme = (SCHEMAS / "README.md").read_text(encoding="utf-8")
        named = set(re.findall(r"`([a-z_0-9]+)`", readme))
        for name in NAMES:
            for node in objects(schema(name)):
                for field in properties(node):
                    with self.subTest(name, field=field):
                        self.assertIn(field, named)

    def test_the_readme_lists_every_part(self) -> None:
        readme = (SCHEMAS / "README.md").read_text(encoding="utf-8")
        for name in NAMES:
            with self.subTest(name):
                part = f"`{name}/{VERSIONS[name]}`"
                self.assertIn(f"| {part} | `{name}.schema.json` | `examples/{name}.json` |", readme)

    def test_the_readme_says_what_changed_in_every_later_version(self) -> None:
        readme = (SCHEMAS / "README.md").read_text(encoding="utf-8")
        changes = readme.partition("\n## Changes\n")[2]
        for name, version in VERSIONS.items():
            for earlier in range(2, version + 1):
                with self.subTest(name, version=earlier):
                    self.assertIn(f"`{name}/{earlier}`", changes)


if __name__ == "__main__":
    unittest.main()

"""Tests that the invented ZZ example shows every case contract 1 describes."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixtures
import front_matter
import layout

ROOT = fixtures.ROOT
FOLDERS = ("ZZ", "ZZ--harbour")
TAKEDOWNS = ROOT / "takedowns.json"
INVENTED = (
    "This text is invented for Open World Laws. It is not the law of any real place.",
    "Ce texte est invent" + chr(0xE9) + " pour Open World Laws.",
)


def snapshot_files() -> dict[str, bytes]:
    return {
        path.relative_to(ROOT).as_posix(): path.read_bytes()
        for folder in FOLDERS
        for path in sorted((ROOT / folder).rglob("*.md"))
    }


def entries(kind: str) -> list[dict[str, object]]:
    return [
        json.loads(line)
        for path in sorted((ROOT / "manifest" / "ZZ" / kind).glob("*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def norm_entries() -> list[dict[str, object]]:
    return entries("norms")


def takedowns() -> list[dict[str, object]]:
    """Return the takedowns of the example's files, which the list holds among the mirror's."""
    listed = json.loads(TAKEDOWNS.read_text(encoding="utf-8"))["takedowns"]
    return [takedown for takedown in listed if str(takedown["path"]).split("/", 1)[0] in FOLDERS]


def taken_down() -> list[str]:
    return [str(takedown["path"]) for takedown in takedowns()]


class Example(unittest.TestCase):
    def setUp(self) -> None:
        self.files = snapshot_files()
        self.fields: dict[str, dict[str, front_matter.Value]] = {}
        for path, data in self.files.items():
            fields, problems = front_matter.parse(front_matter.split(data).front_matter)
            self.assertEqual(problems, [], path)
            self.fields[path] = fields

    def test_front_matter_is_written_the_one_standard_way(self) -> None:
        for path, data in self.files.items():
            with self.subTest(path):
                front = front_matter.split(data).front_matter
                self.assertEqual(front_matter.render(self.fields[path]), front)

    def test_every_text_says_it_is_invented(self) -> None:
        for path, data in self.files.items():
            if path in taken_down() or self.fields[path]["status"] == layout.NOT_HELD:
                continue
            with self.subTest(path):
                text = front_matter.split(data).text.decode("utf-8")
                self.assertTrue(any(sentence in text for sentence in INVENTED), text)

    def test_a_text_taken_down_keeps_its_front_matter_only(self) -> None:
        self.assertTrue(taken_down(), "a takedown")
        for takedown in takedowns():
            with self.subTest(takedown["path"]):
                self.assertEqual(front_matter.split(self.files[str(takedown["path"])]).text, b"")
                self.assertIn("invented", str(takedown["reason"]))

    def test_every_publisher_and_link_is_invented(self) -> None:
        for path, fields in self.fields.items():
            for name in ("url", "gazette"):
                value = fields[name]
                with self.subTest(path, field=name):
                    self.assertTrue(value is None or ".zz.example/" in str(value), value)

    def test_the_example_shows_every_case(self) -> None:
        keys = [layout.parse_snapshot_path(path) for path in self.files]
        languages: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
        versions: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
        for key in keys:
            languages[key.provision, key.version].add(key.language)
            versions[key.provision, key.language].add(key.version)
        fields = list(self.fields.values())
        self.assertTrue(any(len(found) > 1 for found in languages.values()), "two languages")
        self.assertTrue(any(len(found) > 1 for found in versions.values()), "two versions")
        self.assertIn("repealed", [f["status"] for f in fields])
        self.assertIn("annulled", [f["status"] for f in fields])
        self.assertIn("spent", [f["status"] for f in fields])
        self.assertIn(layout.NOT_HELD, [f["status"] for f in fields])
        self.assertTrue(any("/" in key.jurisdiction for key in keys), "a child jurisdiction")
        self.assertTrue(any(f["authentic"] is False and f["gazette"] for f in fields))
        self.assertIn("manual", [f["verification"] for f in fields])
        self.assertGreaterEqual(len(norm_entries()), 2)
        self.assertTrue(self._a_wording_returns(), "a wording that returns to an earlier one")
        failed = {f["raw_sha256"] for f in fields if f["capture"] == "failed"}
        later = [entry for entry in entries("captures") if entry["raw_sha256"] in failed]
        self.assertTrue(later, "a capture made after an import whose own request failed")
        lists = [entry["left_out"] for entry in entries("cuts")]
        left_out = [item for items in lists if isinstance(items, list) for item in items]
        self.assertTrue([i for i in left_out if i["version"]], "a version left out")
        self.assertTrue([i for i in left_out if i["version"] is None], "a block left out")
        first = [f for f in fields if f.get("first_published") is True]
        self.assertIn(layout.NOT_HELD, [f["status"] for f in first], "a first-published marker")
        self.assertTrue([f for f in first if f["status"] != layout.NOT_HELD], "a first wording")
        self.assertTrue(
            [e for e in norm_entries() if e.get("first_published") and e["related"]],
            "a first publication whose cut read another norm's record",
        )
        reasons = {i["reason"] for i in left_out}
        self.assertLessEqual({"corrected", "changed"}, reasons)
        notes = [
            note
            for entry in entries("notes")
            if isinstance(entry["notes"], list)
            for note in entry["notes"]
        ]
        self.assertTrue(
            [n for n in notes if n["class_day"]], "a note whose class dates its version"
        )
        self.assertTrue([n for n in notes if n["quotes_earlier"]], "a note that quoted a wording")

    def _a_wording_returns(self) -> bool:
        texts: defaultdict[tuple[str, str], list[tuple[str, object]]] = defaultdict(list)
        for path, fields in self.fields.items():
            key = layout.parse_snapshot_path(path)
            texts[key.provision, key.language].append((key.version, fields["sha256"]))
        for versions in texts.values():
            hashes = [text for _, text in sorted(versions)]
            if any(
                hashes[later] == hashes[earlier] and hashes[later - 1] != hashes[later]
                for later in range(len(hashes))
                for earlier in range(later - 1)
            ):
                return True
        return False

    def test_the_examples_are_files_of_the_zz_example(self) -> None:
        path = "ZZ/wage-act/3@2026-01-01.en.md"
        examples = ROOT / "schemas" / "examples"
        snapshot = json.loads((examples / "texts-snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(snapshot, self.fields[path])
        entry = json.loads((examples / "texts-snapshot-entry.json").read_text(encoding="utf-8"))
        shard = ROOT / "manifest" / "ZZ" / "snapshots" / f"{layout.shard('wage-act/3')}.jsonl"
        lines = [json.loads(line) for line in shard.read_text(encoding="utf-8").splitlines()]
        self.assertIn(entry, lines)
        norm = json.loads((examples / "texts-norm-entry.json").read_text(encoding="utf-8"))
        self.assertIn(norm, norm_entries())
        capture = json.loads((examples / "texts-capture-entry.json").read_text(encoding="utf-8"))
        self.assertIn(capture, entries("captures"))
        cut = json.loads((examples / "texts-cut-entry.json").read_text(encoding="utf-8"))
        self.assertIn(cut, entries("cuts"))
        note = json.loads((examples / "texts-note-entry.json").read_text(encoding="utf-8"))
        self.assertIn(note, entries("notes"))
        listed = json.loads((examples / "texts-takedowns.json").read_text(encoding="utf-8"))
        self.assertEqual(listed, {"schema": "texts-takedowns/1", "takedowns": takedowns()})

    def test_the_manifest_examples_name_files_of_the_zz_example_by_their_hashes(self) -> None:
        examples = ROOT / "schemas" / "examples"
        part = json.loads(
            (examples / "texts-manifest-jurisdiction.json").read_text(encoding="utf-8")
        )
        for kind in ("snapshot_files", "norm_files", "capture_files", "cut_files", "note_files"):
            for listed in part[kind]:
                with self.subTest(listed["path"]):
                    data = (ROOT / listed["path"]).read_bytes()
                    self.assertEqual(listed["file_sha256"], hashlib.sha256(data).hexdigest())
                    self.assertEqual(listed["entries"], data.count(b"\n"))
        manifest = json.loads((examples / "texts-manifest.json").read_text(encoding="utf-8"))
        for entry in manifest["jurisdictions"]:
            if entry["path"] != "manifest/ZZ.json":
                with self.subTest(entry["path"]):
                    data = (ROOT / entry["path"]).read_bytes()
                    self.assertEqual(entry["file_sha256"], hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    unittest.main()

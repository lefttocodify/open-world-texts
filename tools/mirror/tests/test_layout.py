"""Tests for the layout rules: paths, folders, shards and nested provisions."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import layout


class Paths(unittest.TestCase):
    def test_a_top_level_jurisdiction(self) -> None:
        key = layout.parse_snapshot_path("ZZ/wage-act/3@2026-01-01.en.md")
        self.assertEqual(key, layout.SnapshotKey("ZZ", "wage-act/3", "2026-01-01", "en"))
        self.assertEqual(layout.snapshot_path(key), "ZZ/wage-act/3@2026-01-01.en.md")

    def test_a_child_jurisdiction_has_its_own_top_level_folder(self) -> None:
        key = layout.parse_snapshot_path("ZZ--harbour/wage-bylaw/2@2026-07-01.en.md")
        self.assertEqual(key.jurisdiction, "ZZ/harbour")
        self.assertEqual(key.provision, "wage-bylaw/2")
        self.assertEqual(layout.snapshot_path(key), "ZZ--harbour/wage-bylaw/2@2026-07-01.en.md")

    def test_a_provision_without_subdivisions(self) -> None:
        key = layout.parse_snapshot_path("ES/constitucion@1978-12-29.es.md")
        self.assertEqual(key.provision, "constitucion")

    def test_dots_scripts_and_regions(self) -> None:
        key = layout.parse_snapshot_path("RS/zakon/12.a@2026-01-01.sr-Latn.md")
        self.assertEqual((key.provision, key.language), ("zakon/12.a", "sr-Latn"))
        key = layout.parse_snapshot_path("ES-CT/llei-5-2026/3@2026-01-01.es-419.md")
        self.assertEqual((key.jurisdiction, key.language), ("ES-CT", "es-419"))

    def test_bad_paths(self) -> None:
        bad = {
            "README.md": "inside a jurisdiction folder",
            "ZZ/wage-act/3.en.md": "not a snapshot file name",
            "ZZ/wage-act/3@2026-1-1.en.md": "not a snapshot file name",
            "ZZ/wage-act/3@2026-01-01.EN.md": "not a snapshot file name",
            "ZZ/wage-act/3@2026-01-01.en.txt": "not a snapshot file name",
            "ZZ/wage-act/3@2026-02-30.en.md": "not a real date",
            "ZZ/Wage-act/3@2026-01-01.en.md": "not a provision id segment",
            "ZZ/wage_act/3@2026-01-01.en.md": "not a provision id segment",
            "ZZ/wage-act//3@2026-01-01.en.md": "not a provision id segment",
            "ZZ/3@2026-01-01.en.md": "must start with a letter",
            "ZZ/harbour/wage-bylaw@2026-07-01.en.md": None,
            "ZZ--Harbour/wage-bylaw/2@2026-07-01.en.md": "not a jurisdiction folder name",
            "ZZ-/wage-act/3@2026-01-01.en.md": "not a jurisdiction folder name",
            "Zz/wage-act/3@2026-01-01.en.md": "not a jurisdiction folder name",
        }
        for path, message in bad.items():
            with self.subTest(path=path):
                if message is None:
                    # A slash in a path is always a provision subdivision, never a child.
                    key = layout.parse_snapshot_path(path)
                    self.assertEqual(key.jurisdiction, "ZZ")
                    continue
                with self.assertRaisesRegex(layout.LayoutError, message):
                    layout.parse_snapshot_path(path)

    def test_a_provision_id_has_at_most_200_characters(self) -> None:
        longest = "a" * 200
        self.assertEqual(
            layout.parse_snapshot_path(f"ZZ/{longest}@2026-01-01.en.md").provision, longest
        )
        with self.assertRaisesRegex(layout.LayoutError, "longer than 200"):
            layout.parse_snapshot_path(f"ZZ/{longest}a@2026-01-01.en.md")


class Folders(unittest.TestCase):
    def test_folder_names(self) -> None:
        pairs = {
            "ZZ": "ZZ",
            "ZZ/harbour": "ZZ--harbour",
            "ES-CT": "ES-CT",
            "US-WA/seattle": "US-WA--seattle",
            "INT-un": "INT-un",
        }
        for jurisdiction, folder in pairs.items():
            with self.subTest(jurisdiction=jurisdiction):
                self.assertEqual(layout.folder_of(jurisdiction), folder)
                self.assertEqual(layout.jurisdiction_of(folder), jurisdiction)

    def test_bad_jurisdiction_ids(self) -> None:
        for jurisdiction in ("zz", "ZZZ", "ZZ/Harbour", "ZZ/harbour/old-town", "ZZ--harbour", ""):
            with self.subTest(jurisdiction=jurisdiction), self.assertRaises(layout.LayoutError):
                layout.folder_of(jurisdiction)

    def test_only_upper_case_top_level_folders_hold_snapshots(self) -> None:
        self.assertTrue(layout.is_jurisdiction_folder("ZZ"))
        self.assertTrue(layout.is_jurisdiction_folder("INT-un"))
        for name in ("manifest", "schemas", "tools", "docs", ".github", ""):
            with self.subTest(name=name):
                self.assertFalse(layout.is_jurisdiction_folder(name))


class Dates(unittest.TestCase):
    def test_real_dates_only(self) -> None:
        self.assertTrue(layout.is_date("2024-02-29"))
        for text in ("2026-02-29", "2026-13-01", "2026-1-01", "26-01-01", "2026-01-01 "):
            with self.subTest(text=text):
                self.assertFalse(layout.is_date(text))


class CaptureTimes(unittest.TestCase):
    def test_the_time_of_a_capture_is_in_its_link(self) -> None:
        link = "https://web.archive.org/web/20261210084420/https://www.boe.es/x"
        self.assertEqual(layout.capture_time(link), "2026-12-10T08:44:20Z")
        for wrong in (
            "https://web.archive.org/web/2026121008442/https://www.boe.es/x",
            "https://web.archive.org/web/20261310084420/https://www.boe.es/x",
            "https://web.archive.org/web/20261210084420/ftp://www.boe.es/x",
            "https://web.archive.org/web/https://www.boe.es/x",
        ):
            with self.subTest(wrong):
                self.assertIsNone(layout.capture_time(wrong))


class Shards(unittest.TestCase):
    def test_real_times_in_utc_only(self) -> None:
        self.assertTrue(layout.is_time("2024-02-29T23:59:59Z"))
        for text in ("2026-02-30T09:00:00Z", "2026-12-09T24:00:00Z", "2026-12-09T09:00:00", ""):
            with self.subTest(text):
                self.assertFalse(layout.is_time(text))

    def test_the_shard_is_two_hex_characters_of_the_key_hash(self) -> None:
        self.assertEqual(layout.shard("wage-act/3"), "9e")
        self.assertEqual(layout.shard("ZZ-A-2025-7"), "3d")


class NestedProvisions(unittest.TestCase):
    def test_a_subdivision_of_a_provision_is_found(self) -> None:
        found = layout.nested_provisions(["a/1", "a/1/b", "a", "c"])
        self.assertEqual(found, [("a/1", "a"), ("a/1/b", "a"), ("a/1/b", "a/1")])

    def test_shared_beginnings_are_not_subdivisions(self) -> None:
        self.assertEqual(layout.nested_provisions(["wage-act/3", "wage-act/30", "wage"]), [])


if __name__ == "__main__":
    unittest.main()

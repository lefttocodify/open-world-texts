"""Tests for the append-only check: snapshots and norm entries are added, never changed."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import append_only
import fixtures

LATER = "ZZ/example-act/1@2026-06-01.en.md"
NORMS = "manifest/ZZ/norms/aa.jsonl"
CAPTURES = "manifest/ZZ/captures/aa.jsonl"
CAPTURE = "https://web.archive.org/web/20261210060000/https://laws.zz.example/acts/2026/1/en"


class AppendOnlyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = fixtures.make_repo(Path(self.folder.name))
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        fixtures.write(self.root, NORMS, fixtures.norm_line())
        self.base = fixtures.commit(self.root, "feat: add a snapshot and a norm entry")

    def tearDown(self) -> None:
        self.folder.cleanup()

    def git(self, *arguments: str) -> str:
        return fixtures.git(self.root, *arguments)

    def check(self) -> list[str]:
        head = fixtures.commit(self.root, "test: the change under test")
        return append_only.check_range(self.root, self.base, head)

    def assert_one_problem(self, problems: list[str], ending: str) -> None:
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].endswith(ending), problems[0])


class Snapshots(AppendOnlyTest):
    def test_an_addition_is_accepted(self) -> None:
        later = fixtures.snapshot(b"1. Example\n\nNew wording.\n", version="2026-06-01")
        fixtures.write(self.root, LATER, later)
        self.assertEqual(self.check(), [])

    def test_a_change_is_rejected(self) -> None:
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(b"1. Example\n\nChanged.\n"))
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: changed")

    def test_a_change_to_the_front_matter_alone_is_rejected(self) -> None:
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(title="Another title"))
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: changed")

    def test_a_rename_is_rejected(self) -> None:
        self.git("mv", fixtures.PATH, LATER)
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: renamed to {LATER}")

    def test_a_removal_is_rejected(self) -> None:
        self.git("rm", "-q", fixtures.PATH)
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: removed")

    def test_a_change_of_mode_is_rejected(self) -> None:
        (self.root / fixtures.PATH).chmod(0o755)
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: changed")

    def test_a_change_undone_in_a_later_commit_is_still_rejected(self) -> None:
        original = (self.root / fixtures.PATH).read_bytes()
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(b"Changed.\n"))
        fixtures.commit(self.root, "fix: change the text")
        fixtures.write(self.root, fixtures.PATH, original)
        problems = self.check()
        self.assertEqual(len(problems), 2, problems)
        self.assertRegex(problems[0], f"^[0-9a-f]+ fix: change the text: {fixtures.PATH}: changed$")
        self.assertRegex(problems[1], f"the change under test: {fixtures.PATH}: changed$")

    def test_files_outside_jurisdiction_folders_may_change(self) -> None:
        fixtures.write(self.root, "README.md", "# Mirror\n")
        fixtures.commit(self.root, "docs: add a README")
        fixtures.write(self.root, "README.md", "# Text mirror\n")
        licence_list = self.root / "tools" / "licences.toml"
        licence_list.write_text(licence_list.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        fixtures.write(self.root, "manifest.json", "{}\n")
        self.assertEqual(self.check(), [])

    def test_a_merge_commit_is_rejected(self) -> None:
        self.git("checkout", "-q", "-b", "side")
        fixtures.write(self.root, LATER, fixtures.snapshot(b"Side.\n", version="2026-06-01"))
        fixtures.commit(self.root, "feat: add on a side branch")
        self.git("checkout", "-q", "main")
        fixtures.write(self.root, "README.md", "# Mirror\n")
        fixtures.commit(self.root, "docs: add a README")
        self.git("merge", "-q", "--no-ff", "-m", "Merge side", "side")
        head = self.git("rev-parse", "HEAD")
        problems = append_only.check_range(self.root, self.base, head)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(
            problems[0].endswith("Merge side: a merge or root commit; rebase the branch instead"),
            problems[0],
        )


class NormEntries(AppendOnlyTest):
    def test_an_added_entry_is_accepted(self) -> None:
        later = fixtures.norm_line(fetched_at="2027-01-01T00:00:00Z", raw_sha256="1" * 64)
        fixtures.write(self.root, NORMS, fixtures.norm_line() + later)
        self.assertEqual(self.check(), [])

    def test_a_changed_entry_is_rejected(self) -> None:
        fixtures.write(self.root, NORMS, fixtures.norm_line(title="Another title"))
        self.assert_one_problem(
            self.check(), "norm entry ZZ-A-2026-1 of ZZ, fetched 2026-12-09T09:00:00Z: changed"
        )

    def test_a_removed_entry_is_rejected(self) -> None:
        fixtures.write(self.root, NORMS, "")
        self.assert_one_problem(
            self.check(), "norm entry ZZ-A-2026-1 of ZZ, fetched 2026-12-09T09:00:00Z: removed"
        )

    def test_a_removed_file_is_rejected(self) -> None:
        self.git("rm", "-q", NORMS)
        self.assert_one_problem(self.check(), "fetched 2026-12-09T09:00:00Z: removed")

    def test_an_entry_may_move_to_another_file_of_its_jurisdiction(self) -> None:
        self.git("mv", NORMS, "manifest/ZZ/norms/bb.jsonl")
        self.assertEqual(self.check(), [])

    def test_the_order_and_layout_of_a_line_do_not_matter(self) -> None:
        reordered = dict(reversed(fixtures.norm_entry().items()))
        fixtures.write(self.root, NORMS, json.dumps(reordered, indent=None) + "\n")
        self.assertEqual(self.check(), [])


class CaptureEntries(AppendOnlyTest):
    def setUp(self) -> None:
        super().setUp()
        fixtures.write(self.root, CAPTURES, fixtures.capture_line())
        self.base = fixtures.commit(self.root, "feat: add a capture made after the import")
        self.label = f"capture entry {CAPTURE} of raw copy {fixtures.RAW} of ZZ"

    def test_an_added_entry_is_accepted(self) -> None:
        later = fixtures.capture_line(capture_url=CAPTURE.replace("20261210", "20261217"))
        fixtures.write(self.root, CAPTURES, fixtures.capture_line() + later)
        self.assertEqual(self.check(), [])

    def test_a_changed_entry_is_rejected(self) -> None:
        fixtures.write(
            self.root, CAPTURES, fixtures.capture_line(captured_at="2026-12-11T00:00:00Z")
        )
        self.assert_one_problem(self.check(), f"{self.label}: changed")

    def test_a_removed_entry_is_rejected(self) -> None:
        self.git("rm", "-q", CAPTURES)
        self.assert_one_problem(self.check(), f"{self.label}: removed")

    def test_an_entry_may_move_to_another_file_of_its_jurisdiction(self) -> None:
        self.git("mv", CAPTURES, "manifest/ZZ/captures/bb.jsonl")
        self.assertEqual(self.check(), [])


if __name__ == "__main__":
    unittest.main()

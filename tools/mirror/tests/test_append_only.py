"""Tests for the append-only check: snapshots and entries are added, never changed."""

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
CUTS = "manifest/ZZ/cuts/aa.jsonl"
NOTES = "manifest/ZZ/notes/aa.jsonl"
OTHER = "ZZ/example-act/2@2026-01-01.en.md"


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


class Markers(AppendOnlyTest):
    """A marker gives its place to a wording, and to nothing else."""

    def setUp(self) -> None:
        super().setUp()
        self.marker = fixtures.snapshot(b"", version="2026-06-01", status="not-held", title=None)
        fixtures.write(self.root, LATER, self.marker)
        self.base = fixtures.commit(self.root, "feat: add a marker")

    def test_a_wording_takes_the_place_of_a_marker(self) -> None:
        wording = fixtures.snapshot(b"1. Example\n\nFound later.\n", version="2026-06-01")
        fixtures.write(self.root, LATER, wording)
        self.assertEqual(self.check(), [])

    def test_the_wording_that_took_its_place_never_changes(self) -> None:
        for text in (b"Found later.\n", b"Found again.\n"):
            fixtures.write(self.root, LATER, fixtures.snapshot(text, version="2026-06-01"))
            fixtures.commit(self.root, "feat: write a wording")
        fixtures.write(self.root, LATER, self.marker)
        problems = self.check()
        self.assertEqual(len(problems), 2, problems)
        for problem in problems:
            self.assertTrue(problem.endswith(f"{LATER}: changed"), problem)

    def test_any_other_change_of_a_marker_is_rejected(self) -> None:
        text = b"Found later.\n"
        for name, data in {
            "another marker": fixtures.snapshot(
                b"", version="2026-06-01", status="not-held", title=None, gazette=None, rank="act"
            ),
            "a wording without a text": fixtures.snapshot(b"", version="2026-06-01"),
            "a marker with a text": fixtures.snapshot(
                text, version="2026-06-01", status="not-held", title=None
            ),
            "another version": fixtures.snapshot(text, version="2026-06-02"),
            "another provision": fixtures.snapshot(
                text, version="2026-06-01", provision="example-act/2"
            ),
            "another language": fixtures.snapshot(text, version="2026-06-01", language="fr"),
            "front matter that cannot be read": b"---\nstatus in-force\n---\nFound later.\n",
            "no front matter": text,
        }.items():
            with self.subTest(name=name):
                self.git("reset", "-q", "--hard", self.base)
                fixtures.write(self.root, LATER, data)
                self.assert_one_problem(self.check(), f"{LATER}: changed")

    def test_a_marker_is_not_removed_or_renamed(self) -> None:
        self.git("rm", "-q", LATER)
        self.assert_one_problem(self.check(), f"{LATER}: removed")
        self.git("reset", "-q", "--hard", self.base)
        moved = "ZZ/example-act/1@2026-07-01.en.md"
        self.git("mv", LATER, moved)
        self.assert_one_problem(self.check(), f"{LATER}: renamed to {moved}")

    def test_a_marker_does_not_take_the_place_of_a_wording(self) -> None:
        fixtures.write(
            self.root, fixtures.PATH, fixtures.snapshot(b"", status="not-held", title=None)
        )
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: changed")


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


class CutEntries(AppendOnlyTest):
    def setUp(self) -> None:
        super().setUp()
        fixtures.write(self.root, CUTS, fixtures.cut_line())
        self.base = fixtures.commit(self.root, "feat: add a cut entry")
        self.label = (
            f"cut entry of ZZ-A-2026-1 of ZZ, raw copy {fixtures.RAW}, cut at 2026-12-09T09:05:00Z"
        )

    def test_an_added_entry_is_accepted(self) -> None:
        later = fixtures.cut_line(cut_at="2026-12-17T06:00:00Z", left_out=[])
        fixtures.write(self.root, CUTS, fixtures.cut_line() + later)
        self.assertEqual(self.check(), [])

    def test_a_changed_entry_is_rejected(self) -> None:
        fixtures.write(self.root, CUTS, fixtures.cut_line(left_out=[]))
        self.assert_one_problem(self.check(), f"{self.label}: changed")

    def test_a_removed_entry_is_rejected(self) -> None:
        self.git("rm", "-q", CUTS)
        self.assert_one_problem(self.check(), f"{self.label}: removed")

    def test_an_entry_may_move_to_another_file_of_its_jurisdiction(self) -> None:
        self.git("mv", CUTS, "manifest/ZZ/cuts/bb.jsonl")
        self.assertEqual(self.check(), [])


class NoteEntries(AppendOnlyTest):
    def setUp(self) -> None:
        super().setUp()
        fixtures.write(self.root, NOTES, fixtures.note_line())
        self.base = fixtures.commit(self.root, "feat: add a note entry")
        self.label = f"note entry of {fixtures.PATH} of ZZ, read at 2026-12-09T09:05:00Z"

    def test_an_added_entry_is_accepted(self) -> None:
        later = fixtures.note_line(read_at="2026-12-17T06:00:00Z", notes=[])
        fixtures.write(self.root, NOTES, fixtures.note_line() + later)
        self.assertEqual(self.check(), [])

    def test_a_changed_entry_is_rejected(self) -> None:
        fixtures.write(self.root, NOTES, fixtures.note_line(notes=[]))
        self.assert_one_problem(self.check(), f"{self.label}: changed")

    def test_a_removed_entry_is_rejected(self) -> None:
        self.git("rm", "-q", NOTES)
        self.assert_one_problem(self.check(), f"{self.label}: removed")

    def test_an_entry_may_move_to_another_file_of_its_jurisdiction(self) -> None:
        self.git("mv", NOTES, "manifest/ZZ/notes/bb.jsonl")
        self.assertEqual(self.check(), [])

    def test_a_note_s_text_may_not_be_set_to_null_without_a_takedown(self) -> None:
        fixtures.write(self.root, NOTES, fixtures.note_line(notes=[fixtures.note(text=None)]))
        self.assert_one_problem(self.check(), f"{self.label}: changed")


class Takedowns(AppendOnlyTest):
    def take_down(self) -> None:
        data = (self.root / fixtures.PATH).read_bytes()
        fixtures.write(self.root, fixtures.PATH, data[: len(data) - len(fixtures.TEXT)])

    def record(self, *paths: str) -> None:
        fixtures.write(self.root, "takedowns.json", fixtures.takedown_list(*paths))

    def test_a_recorded_takedown_is_accepted(self) -> None:
        self.take_down()
        self.record(fixtures.PATH)
        self.assertEqual(self.check(), [])

    def test_an_unrecorded_takedown_is_rejected(self) -> None:
        self.take_down()
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: changed")

    def test_a_takedown_recorded_for_another_file_is_rejected(self) -> None:
        fixtures.write(self.root, LATER, fixtures.snapshot(b"New wording.\n", version="2026-06-01"))
        fixtures.commit(self.root, "feat: add a later version")
        self.take_down()
        self.record(LATER)
        problems = self.check()
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(problems[0].endswith(f"{fixtures.PATH}: changed"), problems)
        self.assertTrue(
            problems[1].endswith("does not take its text down, keeping its front matter")
        )

    def test_a_record_without_the_text_taken_down_is_rejected(self) -> None:
        self.record(fixtures.PATH)
        self.assert_one_problem(
            self.check(),
            f"{fixtures.PATH}: added to takedowns.json, but this commit does not take its text "
            "down, keeping its front matter",
        )

    def test_a_takedown_may_not_change_the_front_matter(self) -> None:
        changed = fixtures.snapshot(title="Another title")
        fixtures.write(self.root, fixtures.PATH, changed[: len(changed) - len(fixtures.TEXT)])
        self.record(fixtures.PATH)
        problems = self.check()
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(problems[0].endswith(f"{fixtures.PATH}: changed"), problems)

    def test_a_takedown_may_not_remove_the_file(self) -> None:
        self.git("rm", "-q", fixtures.PATH)
        self.record(fixtures.PATH)
        problems = self.check()
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(problems[0].endswith(f"{fixtures.PATH}: removed"), problems)

    def test_a_takedown_recorded_in_a_later_commit_is_still_rejected(self) -> None:
        self.take_down()
        fixtures.commit(self.root, "fix: take the text down")
        self.record(fixtures.PATH)
        problems = self.check()
        self.assertEqual(len(problems), 2, problems)
        self.assertRegex(problems[0], f"fix: take the text down: {fixtures.PATH}: changed$")
        self.assertRegex(problems[1], "the change under test: .* does not take its text down")

    def test_the_takedown_list_only_grows(self) -> None:
        self.take_down()
        self.record(fixtures.PATH)
        self.base = fixtures.commit(self.root, "feat: take a text down")
        fixtures.write(self.root, "takedowns.json", fixtures.takedown_list())
        self.assert_one_problem(
            self.check(),
            "takedowns.json: an earlier takedown was changed or removed; "
            "takedowns are only added, at the end",
        )

    def with_notes(self) -> str:
        """Add a note entry of each of two versions of the provision, and one of another."""
        fixtures.write(self.root, LATER, fixtures.snapshot(b"New wording.\n", version="2026-06-01"))
        fixtures.write(self.root, OTHER, fixtures.snapshot(provision="example-act/2"))
        lines = [
            fixtures.note_line(),
            fixtures.note_line(path=LATER, version="2026-06-01", page_day="2026-06-01"),
            fixtures.note_line(path=OTHER, provision="example-act/2"),
        ]
        fixtures.write(self.root, NOTES, "".join(lines))
        self.base = fixtures.commit(self.root, "feat: add note entries")
        return "".join(lines)

    def test_a_takedown_may_set_to_null_the_text_of_its_provision_s_notes(self) -> None:
        self.with_notes()
        self.take_down()
        self.record(fixtures.PATH)
        quiet = [fixtures.note(text=None)]
        fixtures.write(
            self.root,
            NOTES,
            fixtures.note_line(notes=quiet)
            + fixtures.note_line(
                path=LATER, version="2026-06-01", page_day="2026-06-01", notes=quiet
            )
            + fixtures.note_line(path=OTHER, provision="example-act/2"),
        )
        self.assertEqual(self.check(), [])

    def test_a_takedown_may_change_nothing_else_in_its_provision_s_notes(self) -> None:
        lines = self.with_notes()
        self.take_down()
        self.record(fixtures.PATH)
        changed = [fixtures.note(text=None, class_day="2026-01-01")]
        first, *rest = lines.splitlines(keepends=True)
        fixtures.write(self.root, NOTES, fixtures.note_line(notes=changed) + "".join(rest))
        self.assert_one_problem(
            self.check(),
            f"note entry of {fixtures.PATH} of ZZ, read at 2026-12-09T09:05:00Z: changed",
        )
        self.assertTrue(first)

    def test_a_takedown_may_not_touch_the_notes_of_another_provision(self) -> None:
        lines = self.with_notes()
        self.take_down()
        self.record(fixtures.PATH)
        *kept, _ = lines.splitlines(keepends=True)
        other = fixtures.note_line(
            path=OTHER, provision="example-act/2", notes=[fixtures.note(text=None)]
        )
        fixtures.write(self.root, NOTES, "".join(kept) + other)
        self.assert_one_problem(
            self.check(), f"note entry of {OTHER} of ZZ, read at 2026-12-09T09:05:00Z: changed"
        )

    def test_a_taken_down_file_stays_as_it_is(self) -> None:
        self.take_down()
        self.record(fixtures.PATH)
        self.base = fixtures.commit(self.root, "feat: take a text down")
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        self.assert_one_problem(self.check(), f"{fixtures.PATH}: changed")


if __name__ == "__main__":
    unittest.main()

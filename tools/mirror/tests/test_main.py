"""Tests for the entry point that CI and people run: python tools/mirror check|manifest."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixtures

SPEC = importlib.util.spec_from_file_location(
    "mirror_main", fixtures.ROOT / "tools/mirror/__main__.py"
)
assert SPEC is not None
assert SPEC.loader is not None
mirror = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mirror)


class EntryPoint(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = fixtures.make_repo(Path(self.folder.name))
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        fixtures.write(self.root, "manifest/ZZ/norms/new.jsonl", fixtures.norm_line())

    def tearDown(self) -> None:
        self.folder.cleanup()

    def run_main(self, *arguments: str) -> tuple[int, list[str]]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = mirror.main(list(arguments), self.root)
        return status, output.getvalue().splitlines()

    def test_write_the_manifest_then_check(self) -> None:
        status, lines = self.run_main("manifest")
        self.assertEqual(status, 0, lines)
        self.assertEqual(
            lines[0],
            "1 snapshot files, 1 norm entries, 0 capture entries, 0 cut entries and"
            " 0 note entries in 1 jurisdictions",
        )
        self.assertEqual(lines[-1], "the manifest is up to date")
        self.assertEqual(self.run_main("check"), (0, [lines[0], "no problems"]))

    def test_a_stale_manifest_fails_the_check(self) -> None:
        self.run_main("manifest")
        later = fixtures.snapshot(b"New wording.\n", version="2026-06-01")
        fixtures.write(self.root, "ZZ/example-act/1@2026-06-01.en.md", later)
        status, lines = self.run_main("check")
        self.assertEqual(status, 1)
        self.assertIn("manifest.json: out of date; run 'python tools/mirror manifest'", lines)
        self.assertEqual(lines[-1], "3 problems")

    def test_a_broken_snapshot_stops_the_manifest(self) -> None:
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(sha256="1" * 64))
        status, lines = self.run_main("manifest")
        self.assertEqual(status, 1)
        self.assertEqual(lines[-1], "the manifest was not written")
        self.assertFalse((self.root / "manifest.json").exists())
        status, lines = self.run_main("check")
        self.assertEqual(status, 1)
        self.assertTrue(lines[0].startswith(f"{fixtures.PATH}: sha256 is "), lines)

    def test_check_since_a_base_commit(self) -> None:
        self.run_main("manifest")
        base = fixtures.commit(self.root, "feat: add a snapshot")
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(b"Changed.\n"))
        self.run_main("manifest")
        fixtures.commit(self.root, "fix: change the snapshot")
        self.assertEqual(self.run_main("check")[0], 0)
        status, lines = self.run_main("check", "--base", base)
        self.assertEqual(status, 1)
        self.assertRegex(lines[-2], f"fix: change the snapshot: {fixtures.PATH}: changed$")
        self.assertEqual(self.run_main("check", "--base", base, "--head", base)[0], 0)

    def test_the_null_commit_as_base_means_no_comparison(self) -> None:
        self.run_main("manifest")
        fixtures.commit(self.root, "feat: add a snapshot")
        status, lines = self.run_main("check", "--base", "0" * 40)
        self.assertEqual(status, 0, lines)
        self.assertIn("no earlier commit to compare with", lines[1])

    def test_an_unknown_commit_is_reported(self) -> None:
        self.run_main("manifest")
        fixtures.commit(self.root, "feat: add a snapshot")
        status, lines = self.run_main("check", "--base", "no-such-commit")
        self.assertEqual(status, 1)
        self.assertTrue(any(line.startswith("git rev-list") for line in lines), lines)


if __name__ == "__main__":
    unittest.main()

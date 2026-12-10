"""Tests for the entry point that CI and people run: python tools/mirror check."""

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

    def tearDown(self) -> None:
        self.folder.cleanup()

    def run_main(self, *arguments: str) -> tuple[int, list[str]]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = mirror.main(list(arguments), self.root)
        return status, output.getvalue().splitlines()

    def test_valid_snapshots_pass(self) -> None:
        self.assertEqual(self.run_main("check"), (0, ["1 snapshot files", "no problems"]))

    def test_a_broken_snapshot_fails(self) -> None:
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(sha256="1" * 64))
        status, lines = self.run_main("check")
        self.assertEqual(status, 1)
        self.assertTrue(lines[0].startswith(f"{fixtures.PATH}: sha256 is "), lines)
        self.assertEqual(lines[-1], "1 problems")


if __name__ == "__main__":
    unittest.main()

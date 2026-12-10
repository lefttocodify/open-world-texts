"""Tests for the CI checks: finding test folders, the mirror check, and replaying commits."""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import checks


class Recorder:
    """A runner that records each command and fails the ones it is told to."""

    def __init__(self, failing: Sequence[str] = ()) -> None:
        self.commands: list[tuple[str, ...]] = []
        self.failing = tuple(failing)

    def __call__(self, command: Sequence[str], cwd: Path) -> int:
        self.commands.append(tuple(command))
        return 1 if any(word in command for word in self.failing) else 0


def write(path: Path, text: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def quietly[**P, R](function: Callable[P, R], *arguments: P.args, **keywords: P.kwargs) -> R:
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*arguments, **keywords)


class TestFolders(unittest.TestCase):
    def test_only_tests_folders_with_test_files_under_tools(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root / "tools/lint/tests/test_a.py")
            write(root / "tools/mirror/tests/test_b.py")
            write(root / "tools/empty/tests/helper.py")
            write(root / "other/tests/test_c.py")
            found = [path.relative_to(root).as_posix() for path in checks.test_folders(root)]
        self.assertEqual(found, ["tools/lint/tests", "tools/mirror/tests"])

    def test_failed_folders_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root / "tools/lint/tests/test_a.py")
            write(root / "tools/mirror/tests/test_b.py")
            runner = Recorder(failing=["tools/lint/tests"])
            failed = quietly(checks.run_tests, root, runner)
        self.assertEqual(failed, ["tools/lint/tests"])
        self.assertEqual(len(runner.commands), 2)
        self.assertEqual(runner.commands[0][1:5], ("-m", "unittest", "discover", "-s"))


class CheckTree(unittest.TestCase):
    def test_no_mirror_tools_means_no_mirror_check(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            runner = Recorder()
            failed = quietly(checks.check_tree, Path(folder), runner)
        self.assertEqual(failed, [])
        self.assertEqual(runner.commands, [checks.LINT])

    def test_the_mirror_check_runs_where_its_tools_are(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root / checks.MIRROR_TOOLS)
            runner = Recorder()
            quietly(checks.check_tree, root, runner)
        self.assertEqual(runner.commands, [checks.LINT, checks.MIRROR_CHECK])

    def test_each_failure_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root / checks.MIRROR_TOOLS)
            write(root / "tools/lint/tests/test_a.py")
            runner = Recorder(failing=["pre-commit", "unittest", "tools/mirror"])
            failed = quietly(checks.check_tree, root, runner)
        self.assertEqual(failed, ["lint", "unit tests in tools/lint/tests", "mirror check"])


class Replay(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("config", "user.name", "Ada Example")
        self.git("config", "user.email", "ada@example.org")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", "/dev/null")
        self.commits = [self.commit(f"file{index}") for index in range(3)]

    def tearDown(self) -> None:
        self.folder.cleanup()

    def git(self, *arguments: str) -> str:
        return subprocess.run(
            ["git", *arguments], cwd=self.root, check=True, capture_output=True, text=True
        ).stdout

    def commit(self, name: str) -> str:
        write(self.root / name, name)
        self.git("add", name)
        self.git("commit", "--quiet", "--message", f"chore: add {name}")
        return self.git("rev-parse", "HEAD").strip()

    def test_every_commit_is_checked_in_its_own_tree(self) -> None:
        seen: list[set[str]] = []

        def runner(command: Sequence[str], cwd: Path) -> int:
            if command == checks.LINT:
                seen.append({path.name for path in cwd.iterdir() if path.name != ".git"})
            return 0

        revisions = f"{self.commits[0]}..{self.commits[2]}"
        failures = quietly(checks.replay, self.root, revisions, runner)
        self.assertEqual(failures, 0)
        self.assertEqual(seen, [{"file0", "file1"}, {"file0", "file1", "file2"}])
        self.assertNotIn("replay-", self.git("worktree", "list"))

    def test_failures_are_counted(self) -> None:
        revisions = f"{self.commits[0]}..{self.commits[2]}"
        failures = quietly(checks.replay, self.root, revisions, Recorder(["pre-commit"]))
        self.assertEqual(failures, 2)

    def test_an_empty_range_has_nothing_to_replay(self) -> None:
        runner = Recorder()
        failures = quietly(checks.replay, self.root, f"{self.commits[2]}..HEAD", runner)
        self.assertEqual(failures, 0)
        self.assertEqual(runner.commands, [])

    def test_long_ranges_are_skipped_with_a_notice(self) -> None:
        for index in range(checks.REPLAY_LIMIT):
            self.commit(f"more{index}")
        output = io.StringIO()
        runner = Recorder()
        with contextlib.redirect_stdout(output):
            failures = checks.replay(self.root, f"{self.commits[0]}..HEAD", runner)
        self.assertEqual(failures, 0)
        self.assertEqual(runner.commands, [])
        self.assertIn("Replay skipped", output.getvalue())


if __name__ == "__main__":
    unittest.main()

"""Run the repository's checks the way CI runs them.

    python tools/ci/checks.py tests
        Run every unit-test folder under tools/, each in its own interpreter.

    python tools/ci/checks.py replay --range BASE..HEAD
        Check out each commit of the range in turn, oldest first, and run there the
        lint, the unit tests and, where the commit has the mirror's tools, the mirror
        check.

A pull request is replayed so that a commit which does not stand on its own fails.
Ranges longer than REPLAY_LIMIT commits are not replayed, with a notice.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

REPLAY_LIMIT = 30
LINT = ("uvx", "--python", "3.12", "pre-commit", "run", "--all-files", "--show-diff-on-failure")
MIRROR_TOOLS = "tools/mirror/__main__.py"
MIRROR_CHECK = (sys.executable, "tools/mirror", "check")

Runner = Callable[[Sequence[str], Path], int]


def run(command: Sequence[str], cwd: Path) -> int:
    """Run a command in a folder, let it print, and return its exit status."""
    sys.stdout.flush()
    return subprocess.run(list(command), cwd=cwd, check=False).returncode


def git(root: Path, *arguments: str) -> str:
    """Run git in a folder and return what it prints."""
    return subprocess.run(
        ["git", *arguments], cwd=root, check=True, capture_output=True, text=True
    ).stdout


def test_folders(root: Path) -> list[Path]:
    """Return every folder named `tests` under tools/ that holds test files, in order."""
    return sorted(
        folder
        for folder in (root / "tools").rglob("tests")
        if folder.is_dir() and any(folder.glob("test_*.py"))
    )


def run_tests(root: Path, runner: Runner = run) -> list[str]:
    """Run each test folder in its own interpreter and return the folders that failed."""
    failed: list[str] = []
    for folder in test_folders(root):
        name = folder.relative_to(root).as_posix()
        print(f"::group::Unit tests in {name}")
        status = runner((sys.executable, "-m", "unittest", "discover", "-s", name), root)
        print("::endgroup::")
        if status != 0:
            failed.append(name)
    return failed


def has_mirror_tools(root: Path) -> bool:
    """Return whether the folder holds the mirror's own checks."""
    return (root / MIRROR_TOOLS).is_file()


def check_tree(root: Path, runner: Runner = run) -> list[str]:
    """Run the lint, the unit tests and the mirror check in one checkout; return what failed."""
    failed: list[str] = []
    if runner(LINT, root) != 0:
        failed.append("lint")
    failed.extend(f"unit tests in {name}" for name in run_tests(root, runner))
    if not has_mirror_tools(root):
        print("::notice::No mirror tools at this commit, so there is no mirror check.")
    elif runner(MIRROR_CHECK, root) != 0:
        failed.append("mirror check")
    return failed


def replay(root: Path, revisions: str, runner: Runner = run) -> int:
    """Check every commit of a range on its own and return the number that failed."""
    commits = git(root, "rev-list", "--reverse", "--end-of-options", revisions).split()
    if not commits:
        print(f"::notice::No commits in {revisions}; nothing to replay.")
        return 0
    if len(commits) > REPLAY_LIMIT:
        print(
            f"::notice title=Replay skipped::{len(commits)} commits is more than "
            f"{REPLAY_LIMIT}, so they were not checked one by one."
        )
        return 0
    failures = 0
    with tempfile.TemporaryDirectory(prefix="replay-") as temporary:
        for commit in commits:
            subject = git(root, "log", "-n", "1", "--format=%s", commit).strip()
            tree = Path(temporary) / commit
            git(root, "worktree", "add", "--detach", "--quiet", str(tree), commit)
            try:
                print(f"::group::{commit[:12]} {subject}")
                failed = check_tree(tree, runner)
                print("::endgroup::")
            finally:
                git(root, "worktree", "remove", "--force", str(tree))
            if failed:
                failures += 1
                print(f"::error::{commit[:12]} {subject}: {', '.join(failed)} failed")
            else:
                print(f"{commit[:12]} {subject}: passed")
    return failures


def main(argv: list[str] | None = None) -> int:
    """Run the command named on the command line and return the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tests", help="run every unit-test folder under tools/")
    replay_parser = commands.add_parser("replay", help="check each commit of a range")
    replay_parser.add_argument("--range", dest="revisions", required=True, help="BASE..HEAD")
    arguments = parser.parse_args(argv)
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    if arguments.command == "tests":
        failed = run_tests(root)
        for name in failed:
            print(f"::error::Unit tests failed in {name}")
        return 1 if failed else 0
    return 1 if replay(root, arguments.revisions) else 0


if __name__ == "__main__":
    sys.exit(main())

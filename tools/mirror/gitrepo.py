"""Run git for the mirror's checks, with fixed arguments and no shell."""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(RuntimeError):
    """A git command that failed."""


def run(root: Path, *arguments: str, stdin: bytes | None = None) -> bytes:
    """Run git in a repository and return what it prints.

    Raises:
        GitError: git exits with an error.
    """
    result = subprocess.run(
        ["git", "-C", str(root), *arguments], input=stdin, capture_output=True, check=False
    )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"git {' '.join(arguments)}: {message}")
    return result.stdout


def files(root: Path) -> list[str]:
    """Return the files a commit would hold now: tracked or new, and not ignored."""
    output = run(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    names = {name for name in output.decode("utf-8").split("\0") if name}
    return sorted(name for name in names if (root / name).is_file() or (root / name).is_symlink())

"""Run git for the mirror's checks, with fixed arguments and no shell."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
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


def commits(root: Path, base: str, head: str) -> list[str]:
    """Return the commits reachable from head but not from base, oldest first."""
    output = run(
        root, "rev-list", "--reverse", "--topo-order", "--end-of-options", f"{base}..{head}"
    )
    return output.decode("ascii").split()


def parents(root: Path, commit: str) -> list[str]:
    """Return a commit's parents."""
    return run(root, "rev-list", "--parents", "-n", "1", commit).decode("ascii").split()[1:]


def subject(root: Path, commit: str) -> str:
    """Return a commit's short hash and the first line of its message."""
    return run(root, "log", "-n", "1", "--format=%h %s", commit).decode("utf-8").strip()


@dataclass(frozen=True)
class Change:
    """One file changed between two commits, as git diff reports it."""

    status: str
    """The first letter of git's status: A, M, D, R, T, C or U."""
    path: str
    """The path before the change."""
    new_path: str
    """The path after the change, which differs from path only for a rename or copy."""


def changes(root: Path, old: str, new: str) -> list[Change]:
    """Return the files that differ between two commits, with renames found."""
    output = run(
        root,
        "diff",
        "--no-color",
        "--no-ext-diff",
        "--name-status",
        "-z",
        "--find-renames",
        old,
        new,
        "--",
    )
    fields = output.decode("utf-8").split("\0")
    found: list[Change] = []
    index = 0
    while index < len(fields) and fields[index]:
        status = fields[index][0]
        if status in "RC":
            found.append(Change(status, fields[index + 1], fields[index + 2]))
            index += 3
        else:
            found.append(Change(status, fields[index + 1], fields[index + 1]))
            index += 2
    return found


def tree_files(root: Path, commit: str, folder: str) -> list[str]:
    """Return every file under a folder at a commit."""
    output = run(root, "ls-tree", "-r", "-z", "--name-only", commit, "--", folder)
    return [name for name in output.decode("utf-8").split("\0") if name]


def read_files(root: Path, commit: str, paths: list[str]) -> dict[str, bytes]:
    """Return the bytes of several files at a commit, read with one git process."""
    if not paths:
        return {}
    request = "".join(f"{commit}:{path}\n" for path in paths).encode("utf-8")
    output = run(root, "cat-file", "--batch", stdin=request)
    contents: dict[str, bytes] = {}
    position = 0
    for path in paths:
        end = output.index(b"\n", position)
        header = output[position:end].split()
        position = end + 1
        if header[-1] == b"missing":
            continue
        size = int(header[2])
        contents[path] = output[position : position + size]
        position += size + 1
    return contents

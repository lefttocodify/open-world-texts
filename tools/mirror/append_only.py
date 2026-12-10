"""Check that the text mirror only grows.

Between two commits, snapshot files, norm entries and capture entries may be
added, but never changed, renamed or removed. A range of commits is checked
one commit at a time against its parent, because each commit lands on main as
it is.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import gitrepo
import layout
import snapshots

WHAT = {
    "M": "changed",
    "T": "changed",
    "D": "removed",
    "U": "left unmerged",
}

type Key = tuple[str, ...]


@dataclass(frozen=True)
class Kind:
    """A kind of manifest entry that is only ever added: where it lives and what names it."""

    name: str
    files: re.Pattern[str]
    key: tuple[str, ...]
    label: str  # Says which entry a key names: str.format of the label with the key's values.


KINDS = (
    Kind(
        "norm entry",
        layout.NORM_FILE_RE,
        ("jurisdiction", "norm", "fetched_at"),
        "norm entry {1} of {0}, fetched {2}",
    ),
    Kind(
        "capture entry",
        layout.CAPTURE_FILE_RE,
        ("jurisdiction", "raw_sha256", "capture_url"),
        "capture entry {2} of raw copy {1} of {0}",
    ),
)


def _snapshot_problems(changes: Iterable[gitrepo.Change]) -> list[str]:
    """Report every snapshot file that a change touches other than by adding it."""
    problems: list[str] = []
    for change in changes:
        if change.status in "AC" or not snapshots.snapshot_paths([change.path]):
            continue
        if change.status == "R":
            problems.append(f"{change.path}: renamed to {change.new_path}")
        else:
            problems.append(f"{change.path}: {WHAT.get(change.status, 'changed')}")
    return problems


def _entries(
    root: Path, commit: str, folders: set[str], kind: Kind
) -> tuple[dict[Key, dict[str, object]], list[str]]:
    """Read the entries of one kind in some jurisdiction folders at a commit, by key."""
    paths = [
        path
        for path in gitrepo.tree_files(root, commit, layout.MANIFEST_FOLDER)
        if (match := kind.files.fullmatch(path)) and match["folder"] in folders
    ]
    entries: dict[Key, dict[str, object]] = {}
    problems: list[str] = []
    for path, data in gitrepo.read_files(root, commit, paths).items():
        for number, raw in enumerate(data.decode("utf-8", "replace").split("\n"), start=1):
            if not raw:
                continue
            try:
                entry = json.loads(raw)
                key = tuple(str(entry[name]) for name in kind.key)
            except (ValueError, TypeError, KeyError):
                problems.append(f"{path}:{number}: cannot read this {kind.name} at {commit[:12]}")
                continue
            entries[key] = entry
    return entries, problems


def _entry_problems(
    root: Path, old: str, new: str, changes: list[gitrepo.Change], kind: Kind
) -> list[str]:
    """Report every entry of one kind that new changes or removes, wherever it moved."""
    folders = {
        match["folder"]
        for change in changes
        for path in (change.path, change.new_path)
        if (match := kind.files.fullmatch(path))
    }
    if not folders:
        return []
    before, problems = _entries(root, old, folders, kind)
    after, found = _entries(root, new, folders, kind)
    problems += found
    for key, entry in sorted(before.items()):
        label = kind.label.format(*key)
        if key not in after:
            problems.append(f"{label}: removed")
        elif after[key] != entry:
            problems.append(f"{label}: changed")
    return problems


def check_pair(root: Path, old: str, new: str) -> list[str]:
    """Report every snapshot file or entry that new changes, renames or removes.

    Args:
        root: the repository.
        old: the commit before.
        new: the commit after.
    """
    changes = gitrepo.changes(root, old, new)
    problems = _snapshot_problems(changes)
    for kind in KINDS:
        problems += _entry_problems(root, old, new, changes, kind)
    return problems


def check_range(root: Path, base: str, head: str) -> list[str]:
    """Check each commit in base..head against its parent.

    Returns:
        The problems found, each starting with the commit it is in.
    """
    problems: list[str] = []
    for commit in gitrepo.commits(root, base, head):
        parents = gitrepo.parents(root, commit)
        label = gitrepo.subject(root, commit)
        if len(parents) != 1:
            problems.append(f"{label}: a merge or root commit; rebase the branch instead")
            continue
        problems += [f"{label}: {problem}" for problem in check_pair(root, parents[0], commit)]
    return problems

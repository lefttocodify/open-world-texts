"""Check that the text mirror only grows.

Between two commits, snapshot files and norm entries may be added, but never
changed, renamed or removed. A range of commits is checked one commit at a
time against its parent, because each commit lands on main as it is.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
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

type Key = tuple[str, str, str]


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


def _norm_entries(
    root: Path, commit: str, folders: set[str]
) -> tuple[dict[Key, dict[str, object]], list[str]]:
    """Read the norm entries of some jurisdiction folders at a commit, by key."""
    paths = [
        path
        for path in gitrepo.tree_files(root, commit, layout.MANIFEST_FOLDER)
        if (match := layout.NORM_FILE_RE.fullmatch(path)) and match["folder"] in folders
    ]
    entries: dict[Key, dict[str, object]] = {}
    problems: list[str] = []
    for path, data in gitrepo.read_files(root, commit, paths).items():
        for number, raw in enumerate(data.decode("utf-8", "replace").split("\n"), start=1):
            if not raw:
                continue
            try:
                entry = json.loads(raw)
                key = (str(entry["jurisdiction"]), str(entry["norm"]), str(entry["fetched_at"]))
            except (ValueError, TypeError, KeyError):
                problems.append(f"{path}:{number}: cannot read this norm entry at {commit[:12]}")
                continue
            entries[key] = entry
    return entries, problems


def check_pair(root: Path, old: str, new: str) -> list[str]:
    """Report every snapshot file or norm entry that new changes, renames or removes.

    Args:
        root: the repository.
        old: the commit before.
        new: the commit after.
    """
    changes = gitrepo.changes(root, old, new)
    problems = _snapshot_problems(changes)
    folders = {
        match["folder"]
        for change in changes
        for path in (change.path, change.new_path)
        if (match := layout.NORM_FILE_RE.fullmatch(path))
    }
    if folders:
        before, found_before = _norm_entries(root, old, folders)
        after, found_after = _norm_entries(root, new, folders)
        problems += found_before + found_after
        for key, entry in sorted(before.items()):
            label = f"norm entry {key[1]} of {key[0]}, fetched {key[2]}"
            if key not in after:
                problems.append(f"{label}: removed")
            elif after[key] != entry:
                problems.append(f"{label}: changed")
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

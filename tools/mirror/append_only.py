"""Check that the text mirror only grows.

Between two commits, snapshot files, norm entries, capture entries, cut
entries and note entries may be added, but never changed, renamed or removed.
There are two exceptions. In a takedown, a commit may cut the text out of a
snapshot file, keeping its front matter byte for byte, if the same commit adds
the file to the takedown list; and the same commit may set to null the text of
each note in the note entries of that file's provision, keeping everything
else. The list itself only grows. And a wording may take the place of a marker
of the same provision, version and language, since a marker never held a text.
A range of commits is checked one commit at a time against its parent, because
each commit lands on main as it is.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path

import front_matter
import gitrepo
import layout
import snapshots
import takedowns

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
    Kind(
        "cut entry",
        layout.CUT_FILE_RE,
        ("jurisdiction", "norm", "raw_sha256", "cut_at"),
        "cut entry of {1} of {0}, raw copy {2}, cut at {3}",
    ),
    Kind(
        "note entry",
        layout.NOTE_FILE_RE,
        ("jurisdiction", "path", "read_at"),
        "note entry of {1} of {0}, read at {2}",
    ),
)


def _takedown_list(root: Path, commit: str) -> tuple[list[takedowns.Takedown], list[str]]:
    """Read the takedown list at a commit."""
    data = gitrepo.read_files(root, commit, [takedowns.TAKEDOWNS_FILE])
    try:
        return takedowns.parse(data.get(takedowns.TAKEDOWNS_FILE)), []
    except ValueError as error:
        return [], [f"{takedowns.TAKEDOWNS_FILE}: cannot read it at {commit[:12]}: {error}"]


def _new_takedowns(root: Path, old: str, new: str) -> tuple[set[str], list[str]]:
    """Return the files that new adds to the takedown list, which may only grow."""
    before, problems = _takedown_list(root, old)
    after, found = _takedown_list(root, new)
    problems += found
    if after[: len(before)] != before:
        problems.append(
            f"{takedowns.TAKEDOWNS_FILE}: an earlier takedown was changed or removed; "
            "takedowns are only added, at the end"
        )
        return set(), problems
    return {takedown.path for takedown in after[len(before) :]}, problems


def _takes_text_down(old: bytes | None, new: bytes | None) -> bool:
    """Say whether new is old with its text cut out and its front matter kept byte for byte."""
    if old is None or new is None:
        return False
    try:
        text = front_matter.split(old).text
    except front_matter.FrontMatterError:
        return False
    return bool(text) and new == old[: len(old) - len(text)]


def _fills_marker(old: bytes | None, new: bytes | None) -> bool:
    """Say whether old is a marker and new a wording of its provision, version and language."""
    if old is None or new is None:
        return False
    try:
        marker, wording = front_matter.split(old), front_matter.split(new)
    except front_matter.FrontMatterError:
        return False
    before, unread = front_matter.parse(marker.front_matter)
    after, unread_after = front_matter.parse(wording.front_matter)
    return (
        not unread
        and not unread_after
        and before.get("status") == layout.NOT_HELD
        and not marker.text
        and after.get("status") != layout.NOT_HELD
        and bool(wording.text)
        and all(
            before.get(name) == after.get(name) for name in ("provision", "version", "language")
        )
    )


def _snapshot_problems(
    root: Path, old: str, new: str, changes: Iterable[gitrepo.Change]
) -> tuple[list[str], set[str]]:
    """Report every snapshot file that a change touches other than by adding it.

    The changes allowed are a takedown that the same commit records, and a wording
    that takes the place of a marker.

    Returns:
        The problems, and the snapshot files whose text the commit takes down.
    """
    changes = list(changes)
    recorded: set[str] = set()
    problems: list[str] = []
    if any(takedowns.TAKEDOWNS_FILE in (change.path, change.new_path) for change in changes):
        recorded, problems = _new_takedowns(root, old, new)
    candidates = sorted(
        c.path for c in changes if c.status == "M" and snapshots.snapshot_paths([c.path])
    )
    before = gitrepo.read_files(root, old, candidates)
    after = gitrepo.read_files(root, new, candidates)
    taken_down: set[str] = set()
    for change in changes:
        if change.status in "AC" or not snapshots.snapshot_paths([change.path]):
            continue
        if change.status == "R":
            problems.append(f"{change.path}: renamed to {change.new_path}")
        elif change.path in recorded and _takes_text_down(
            before.get(change.path), after.get(change.path)
        ):
            taken_down.add(change.path)
        elif not _fills_marker(before.get(change.path), after.get(change.path)):
            problems.append(f"{change.path}: {WHAT.get(change.status, 'changed')}")
    problems += [
        f"{path}: added to {takedowns.TAKEDOWNS_FILE}, but this commit does not take its "
        "text down, keeping its front matter"
        for path in sorted(recorded - taken_down)
    ]
    return problems, taken_down


def _withdraws_notes(before: dict[str, object], after: dict[str, object]) -> bool:
    """Say whether after is a note entry before with the text of each note set to null."""
    notes = before.get("notes")
    if not isinstance(notes, list) or not all(isinstance(note, dict) for note in notes):
        return False
    return after == {**before, "notes": [{**note, "text": None} for note in notes]}


def _provisions(paths: Iterable[str]) -> set[tuple[str, str]]:
    """Return the jurisdiction and the provision of each snapshot file."""
    named: set[tuple[str, str]] = set()
    for path in paths:
        try:
            key = layout.parse_snapshot_path(path)
        except layout.LayoutError:
            continue
        named.add((key.jurisdiction, key.provision))
    return named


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
    root: Path,
    commits: tuple[str, str],
    changes: list[gitrepo.Change],
    kind: Kind,
    withdrawn: AbstractSet[tuple[str, str]],
) -> list[str]:
    """Report every entry of one kind that the later commit changes or removes, wherever it moved.

    A note entry of a provision in withdrawn, which the later commit takes
    down, may have the text of each of its notes set to null, and nothing else
    changed.
    """
    old, new = commits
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
        elif after[key] != entry and not (
            kind.files is layout.NOTE_FILE_RE
            and (str(entry.get("jurisdiction")), str(entry.get("provision"))) in withdrawn
            and _withdraws_notes(entry, after[key])
        ):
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
    problems, taken_down = _snapshot_problems(root, old, new, changes)
    withdrawn = _provisions(taken_down)
    for kind in KINDS:
        problems += _entry_problems(root, (old, new), changes, kind, withdrawn)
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

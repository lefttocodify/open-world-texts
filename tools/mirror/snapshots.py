"""Check the snapshot files of the text mirror.

Each file must sit where its name says, carry front matter that the schema
accepts, hold text whose hash is the one its front matter states, and keep the
stored form of its normalisation version. A file whose text was taken down
holds no text, and only the takedown list may say so. A marker, whose status
is not-held, holds no text either: it says that the mirror holds no wording of
the provision from its day. Across files, a version of a provision in one
language may not hold the same text as the version before it, nor a marker
follow a marker, and no provision id may be a subdivision of another in the
same jurisdiction.
"""

from __future__ import annotations

import hashlib
import itertools
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import archives
import front_matter
import json_schema
import layout
import licences

SCHEMA_FILE = "schemas/texts-snapshot.schema.json"


@dataclass(frozen=True)
class Snapshot:
    """One snapshot file that passed its checks."""

    path: str
    key: layout.SnapshotKey
    fields: dict[str, front_matter.Value]
    text_sha256: str
    file_sha256: str
    taken_down: str | None = None
    """The day its text was taken down, or None while the file holds it."""


@dataclass(frozen=True)
class Rules:
    """What every snapshot file is checked against, as the repository gives it."""

    validator: json_schema.Validator
    """The front matter schema."""
    accepted: dict[str, licences.Licence]
    """The licences accepted for law text."""
    manual_archives: list[archives.Archive]
    """The web archives that a manual import can take its raw copy from."""


def snapshot_paths(paths: list[str]) -> list[str]:
    """Return the paths that lie inside a jurisdiction folder."""
    return [
        path for path in paths if "/" in path and layout.is_jurisdiction_folder(path.split("/")[0])
    ]


def _capture_problems(
    fields: dict[str, front_matter.Value], known: list[archives.Archive]
) -> list[str]:
    """Check the link of the snapshot's capture, where it has one.

    A capture is made after the fetch, or is the fetch itself: the time in
    capture_url's link is not before fetched_at. A manual import links a
    capture of its own page, in one of the archives listed for it.
    """
    link, fetched_at = fields["capture_url"], fields["fetched_at"]
    if not isinstance(link, str):
        return []
    if fields["verification"] == "manual":
        made = archives.capture_time(known, link, str(fields["url"]))
        missing = (
            f"is no link to a capture of {fields['url']} in an archive that "
            f"{archives.SETTINGS_FILE} lists for manual imports"
        )
    else:
        made, missing = layout.capture_time(link), "gives no time the capture was made"
    if made is None:
        return [f"capture_url {link} {missing}"]
    if isinstance(fetched_at, str) and layout.is_time(fetched_at) and made < fetched_at:
        return [
            f"the capture in capture_url was made at {made}, "
            f"before the raw copy was fetched, {fetched_at}"
        ]
    return []


def _field_problems(
    key: layout.SnapshotKey, fields: dict[str, front_matter.Value], rules: Rules
) -> list[str]:
    """Check what the schema cannot: the path, real dates, the capture's link, the licence."""
    problems = [
        f"{name} is '{fields[name]}' but the file name says '{getattr(key, name)}'"
        for name in ("provision", "version", "language")
        if fields[name] != getattr(key, name)
    ]
    retrieved, fetched_at = str(fields["retrieved"]), fields["fetched_at"]
    if not layout.is_date(retrieved):
        problems.append(f"retrieved '{retrieved}' is not a real date")
    if isinstance(fetched_at, str):
        if not layout.is_time(fetched_at):
            problems.append(f"fetched_at '{fetched_at}' is not a real time")
        elif fetched_at[:10] != retrieved:
            problems.append(f"retrieved is {retrieved} but fetched_at is on {fetched_at[:10]}")
    problems += _capture_problems(fields, rules.manual_archives)
    licence = rules.accepted.get(str(fields["licence"]))
    if licence is None:
        problems.append(f"licence '{fields['licence']}' is not in {licences.LICENCES_FILE}")
    elif licence.licence_class != "open":
        problems.append(
            f"licence '{licence.licence}' is {licence.licence_class}: "
            "the mirror holds text only under an open licence"
        )
    return problems


def _text_problems(
    fields: dict[str, front_matter.Value], parts: front_matter.Parts, taken_down: str | None
) -> list[str]:
    """Check the text against its hash and its stored form, or that a file without text has none.

    A file taken down keeps the hash of the text it held. A marker never held
    one: its hash is that of no bytes.
    """
    marker = fields["status"] == layout.NOT_HELD
    if taken_down is not None:
        if marker:
            return ["the takedown list names this file, but a marker holds no text to take down"]
        return ["the takedown list names this file, but it still holds text"] if parts.text else []
    text_sha256 = hashlib.sha256(parts.text).hexdigest()
    found = []
    if fields["sha256"] != text_sha256:
        found.append(f"sha256 is {fields['sha256']} but the text hashes to {text_sha256}")
    if marker:
        if parts.text:
            found.append(f"its status is {layout.NOT_HELD}, a marker, but it holds text")
        return found
    norm = fields["norm"]
    found += front_matter.text_problems(
        parts.text, norm if isinstance(norm, int) else 0, parts.text_line
    )
    return found


def check_file(
    root: Path, path: str, rules: Rules, taken_down: str | None = None
) -> tuple[Snapshot | None, list[str]]:
    """Check one snapshot file.

    Args:
        root: the repository root.
        path: the file, relative to the root.
        rules: what the file is checked against.
        taken_down: the day the takedown list gives for the file, if it names it.

    Returns:
        The snapshot, if it passed, and the problems found, each starting with
        the file's path.
    """
    full = root / path
    if full.is_symlink() or not full.is_file():
        return None, [f"{path}: a jurisdiction folder holds only regular files, not links"]
    try:
        key = layout.parse_snapshot_path(path)
        data = full.read_bytes()
        parts = front_matter.split(data)
    except (layout.LayoutError, front_matter.FrontMatterError) as error:
        return None, [f"{path}: {error}"]
    fields, problems = front_matter.parse(parts.front_matter)
    if not problems:
        problems = rules.validator.errors(fields)
    if not problems:
        problems = _field_problems(key, fields, rules)
    if problems:
        return None, [f"{path}: {problem}" for problem in problems]
    found = _text_problems(fields, parts, taken_down)
    if found:
        return None, [f"{path}: {problem}" for problem in found]
    # The text hashes to sha256, or, if it was taken down, it did.
    text_sha256 = str(fields["sha256"])
    file_sha256 = hashlib.sha256(data).hexdigest()
    return Snapshot(path, key, fields, text_sha256, file_sha256, taken_down), []


def _repeated_texts(snapshots: list[Snapshot]) -> list[str]:
    """Find versions that hold the same text as the version before them, and markers in a row.

    Versions of one provision in one language are taken in the order of their
    dates. A wording may come back after another one, as when an amendment is
    undone; it may not follow itself, because a new version is new wording. A
    marker after a marker says nothing the first does not.
    """
    groups: defaultdict[tuple[str, str, str], list[Snapshot]] = defaultdict(list)
    for snapshot in snapshots:
        key = snapshot.key
        groups[key.jurisdiction, key.provision, key.language].append(snapshot)
    problems: list[str] = []
    for group in groups.values():
        ordered = sorted(group, key=lambda snapshot: snapshot.key.version)
        for earlier, later in itertools.pairwise(ordered):
            if later.fields["status"] == earlier.fields["status"] == layout.NOT_HELD:
                problems.append(
                    f"{later.path}: a marker right after {earlier.path}, another marker; "
                    "the first already says that the mirror holds no wording from its day"
                )
            elif later.fields["sha256"] == earlier.fields["sha256"]:
                problems.append(
                    f"{later.path}: holds the same text as {earlier.path}, the version before "
                    "it; a new version needs new wording"
                )
    return sorted(problems)


def _nested(snapshots: list[Snapshot]) -> list[str]:
    """Find provision ids that are subdivisions of another in the same jurisdiction."""
    by_jurisdiction: defaultdict[str, set[str]] = defaultdict(set)
    for snapshot in snapshots:
        by_jurisdiction[snapshot.key.jurisdiction].add(snapshot.key.provision)
    return [
        f"{jurisdiction}: provision '{inner}' lies inside provision '{outer}'; "
        "one of them must be renamed"
        for jurisdiction, provisions in sorted(by_jurisdiction.items())
        for inner, outer in layout.nested_provisions(provisions)
    ]


def check_all(
    root: Path, paths: list[str], taken_down: Mapping[str, str] | None = None
) -> tuple[list[Snapshot], list[str]]:
    """Check every snapshot file among the given paths, and the rules across files.

    Args:
        root: the repository root.
        paths: every file in the repository, relative to the root.
        taken_down: the day of each takedown, by path, from the takedown list.

    Returns:
        The snapshots that passed, sorted by path, and every problem found.
    """
    problems: list[str] = []
    try:
        validator = json_schema.Validator(json_schema.load(root / SCHEMA_FILE))
        rules = Rules(validator, licences.load(root), archives.load(root))
    except (OSError, ValueError) as error:
        return [], [str(error)]
    snapshots: list[Snapshot] = []
    for path in snapshot_paths(paths):
        day = None if taken_down is None else taken_down.get(path)
        snapshot, found = check_file(root, path, rules, day)
        problems += found
        if snapshot is not None:
            snapshots.append(snapshot)
    problems += _repeated_texts(snapshots)
    problems += _nested(snapshots)
    return sorted(snapshots, key=lambda s: s.path), problems

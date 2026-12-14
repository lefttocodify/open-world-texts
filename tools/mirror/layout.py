"""Where files live in the text mirror: the layout rules of contract 1.

A snapshot is one version of one provision in one language. Its path is

    <folder>/<provision>@<version>.<language>.md

where <folder> is the jurisdiction's folder at the top of the repository and
each slash in the provision id is a folder. schemas/README.md states the rules
in plain words; this module is the one place the tools apply them.
"""

from __future__ import annotations

import datetime
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass

SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
CODE = r"[A-Z]{2}(?:-[A-Z0-9]{1,3})?"
SEGMENT = r"[a-z0-9]+(?:[.-][a-z0-9]+)*"
DATE = r"[0-9]{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])"
LANGUAGE = r"[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|[0-9]{3}))?"

JURISDICTION_RE = re.compile(rf"(?:{CODE}(?:/{SLUG})?|INT-{SLUG})")
FOLDER_RE = re.compile(rf"(?:{CODE}(?:--{SLUG})?|INT-{SLUG})")
SEGMENT_RE = re.compile(SEGMENT)
PROVISION_RE = re.compile(rf"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*(?:/{SEGMENT})*")
FILE_NAME_RE = re.compile(
    rf"(?P<segment>{SEGMENT})@(?P<version>{DATE})\.(?P<language>{LANGUAGE})\.md"
)
PROVISION_MAX = 200

NOT_HELD = "not-held"
"""The status of a marker: a snapshot file with no text, which says that the mirror holds no
wording of the provision from its version's day, until the provision's next version."""

# The mirror's own generated index, beside the jurisdiction folders.
MANIFEST_FILE = "manifest.json"
MANIFEST_FOLDER = "manifest"
# A file of norm entries for the jurisdiction whose folder is <folder>.
NORM_FILE_RE = re.compile(r"manifest/(?P<folder>[^/]+)/norms/[^/]+\.jsonl")
# A file of capture entries for the jurisdiction whose folder is <folder>.
CAPTURE_FILE_RE = re.compile(r"manifest/(?P<folder>[^/]+)/captures/[^/]+\.jsonl")
# A file of cut entries for the jurisdiction whose folder is <folder>.
CUT_FILE_RE = re.compile(r"manifest/(?P<folder>[^/]+)/cuts/[^/]+\.jsonl")
# A file of note entries for the jurisdiction whose folder is <folder>.
NOTE_FILE_RE = re.compile(r"manifest/(?P<folder>[^/]+)/notes/[^/]+\.jsonl")
# The time in a capture's link: 14 digits between slashes, before the page's own link.
CAPTURE_TIME_RE = re.compile(r"/([0-9]{14})/https?://")


class LayoutError(ValueError):
    """A path or an id that breaks the layout rules."""


@dataclass(frozen=True, order=True)
class SnapshotKey:
    """What a snapshot's path says: whose text, which provision, which version, which language."""

    jurisdiction: str
    provision: str
    version: str
    language: str


def is_jurisdiction_folder(name: str) -> bool:
    """Say whether a top-level folder is a jurisdiction folder.

    Every top-level folder whose name starts with an upper-case letter is one,
    and nothing else is: the mirror's own folders are lower case.
    """
    return name[:1].isupper()


def folder_of(jurisdiction: str) -> str:
    """Return the folder that holds a jurisdiction's snapshots.

    Raises:
        LayoutError: the id is not a jurisdiction id.
    """
    if JURISDICTION_RE.fullmatch(jurisdiction) is None:
        raise LayoutError(f"'{jurisdiction}' is not a jurisdiction id")
    return jurisdiction.replace("/", "--")


def jurisdiction_of(folder: str) -> str:
    """Return the jurisdiction id that a folder name stands for.

    Raises:
        LayoutError: the name is not a jurisdiction folder name.
    """
    if FOLDER_RE.fullmatch(folder) is None:
        raise LayoutError(f"'{folder}' is not a jurisdiction folder name")
    return folder.replace("--", "/")


def is_date(text: str) -> bool:
    """Say whether a string is a real calendar date written YYYY-MM-DD."""
    if re.fullmatch(DATE, text) is None:
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def is_time(text: str) -> bool:
    """Say whether a string is a real time in UTC written YYYY-MM-DDTHH:MM:SSZ."""
    try:
        datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def digits_time(digits: str) -> str | None:
    """Return the time that 14 digits give: 2026-12-10T08:44:20Z for 20261210084420.

    Returns None when they give no real time.
    """
    day, time = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}", digits[8:]
    written = f"{day}T{time[:2]}:{time[2:4]}:{time[4:]}Z"
    return written if is_time(written) else None


def capture_time(link: str) -> str | None:
    """Return when a web archive made a capture, from the 14-digit time in its link.

    The time is in UTC, before the page's own link: the capture
    https://web.archive.org/web/20261210084420/<page> was made at
    2026-12-10T08:44:20Z. Returns None when the link has no such time.
    """
    match = CAPTURE_TIME_RE.search(link)
    return None if match is None else digits_time(match[1])


def snapshot_path(key: SnapshotKey) -> str:
    """Return the path, relative to the repository root, of the file a key names."""
    return f"{folder_of(key.jurisdiction)}/{key.provision}@{key.version}.{key.language}.md"


def parse_snapshot_path(path: str) -> SnapshotKey:
    """Read a snapshot's jurisdiction, provision, version and language from its path.

    Args:
        path: the path relative to the repository root, with forward slashes.

    Raises:
        LayoutError: the path is not a valid snapshot path.
    """
    parts = path.split("/")
    if len(parts) < 2:  # noqa: PLR2004
        raise LayoutError("a snapshot sits inside a jurisdiction folder")
    jurisdiction = jurisdiction_of(parts[0])
    name = FILE_NAME_RE.fullmatch(parts[-1])
    if name is None:
        raise LayoutError(
            f"'{parts[-1]}' is not a snapshot file name; "
            "it should be <provision>@<YYYY-MM-DD>.<language>.md"
        )
    for folder in parts[1:-1]:
        if SEGMENT_RE.fullmatch(folder) is None:
            raise LayoutError(f"'{folder}' is not a provision id segment")
    provision = "/".join([*parts[1:-1], name["segment"]])
    if PROVISION_RE.fullmatch(provision) is None:
        raise LayoutError(f"provision id '{provision}' must start with a letter")
    if len(provision) > PROVISION_MAX:
        raise LayoutError(f"provision id '{provision}' is longer than {PROVISION_MAX} characters")
    if not is_date(name["version"]):
        raise LayoutError(f"version '{name['version']}' is not a real date")
    return SnapshotKey(jurisdiction, provision, name["version"], name["language"])


def shard(key: str) -> str:
    """Return the shard of a manifest entry: two hex characters of the SHA-256 of its key.

    The key is a snapshot's provision id, also for a note entry, a norm's id
    for a norm entry or a cut entry, or the raw_sha256 of a capture entry, as
    UTF-8.
    """
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:2]


def nested_provisions(provisions: Iterable[str]) -> list[tuple[str, str]]:
    """Return each pair of provision ids where the first is a subdivision of the second.

    Within one jurisdiction no provision id may be the leading segments of
    another, so that a citation of a subdivision resolves to one snapshot.
    """
    ids = sorted(set(provisions))
    known = set(ids)
    pairs: list[tuple[str, str]] = []
    for provision in ids:
        segments = provision.split("/")
        pairs.extend(
            (provision, "/".join(segments[:end]))
            for end in range(1, len(segments))
            if "/".join(segments[:end]) in known
        )
    return pairs

"""Import a norm from an approved publisher into the mirror, or record a collection's norms.

    python tools/importer/importer.py import ES BOE-A-2015-11430
        --laws ../open-world-laws --store local:../evidence
    python tools/importer/importer.py import ES
        https://www.boe.es/buscar/act.php?id=BOE-A-2015-11430
        --laws ../open-world-laws --store r2 --capture
    python tools/importer/importer.py import ES BOE-A-2015-11430
        --laws ../open-world-laws --store r2 --stored
    python tools/importer/importer.py import ES
        https://www.boe.es/diario_boe/xml.php?id=BOE-A-1980-720
        --laws ../open-world-laws --store r2 --capture
    python tools/importer/importer.py norms ES --laws ../open-world-laws
    python tools/importer/importer.py collection ES
        --laws ../open-world-laws --store local:../evidence --limit 1000
    python tools/importer/importer.py notes ES --store local:../evidence
    python tools/importer/importer.py corrected ES BOE-A-1977-7445
        --store local:../evidence

The import checks the link against the jurisdiction's approved publishers in
the main repository's registry, fetches the page within the limits of
tools/import.toml, keeps its bytes in the evidence store, asks a web archive
for a capture when told to, cuts the page with the publisher's adapter,
writes the snapshot files, the norm entry, the cut entry and the note
entries, and runs the mirror's checks, which also write the manifest. A link
to a norm as its
gazette first published it, or the identifier of a norm whose current entry
is of one, is cut by the jurisdiction's format for first publications, which
also reads the records of other norms that the cut needs. The collection
command records a batch of a collection's norms without cutting them: the raw
copy and the norm entry only. The notes command adds the note entries of the
wordings the mirror holds, each read from the raw copy it was cut from, as the
evidence store keeps it, without fetching. The corrected command adds the
wordings that a correction of errors gives the articles of a norm held as first
published, put together from the two publications as the store keeps them.
README.md gives every rule.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "store"))

import adapter
import boe
import boe_item
import capture
import collection
import correction
import evidence
import extract
import fetch
import front_matter
import gitrepo
import layout
import licences
import manifest_files
import normalise
import registry
import store
import takedowns

ROOT = Path(__file__).resolve().parents[2]
"""The root of this repository: the mirror the import writes to unless told otherwise."""

ADAPTERS: dict[str, adapter.Adapter] = {"ES": boe.ADAPTER}
"""The publisher format of each jurisdiction whose texts the import can cut."""
FIRST_PUBLISHED: dict[str, adapter.FirstPublished] = {"ES": boe_item.ADAPTER}
"""The format of each jurisdiction whose norms the import can cut as their gazette first
published them, for a norm of which the publisher holds no consolidated text."""

type Format = adapter.Adapter | adapter.FirstPublished
"""A publisher format the import can cut with."""
type Entry = dict[str, object]
"""An entry of the manifest, as one line of its file gives it."""

LOGIN_RE = re.compile(r"[A-Za-z0-9](?:-?[A-Za-z0-9])*")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
BREAK_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
"""A control character or a line separator, which a line of text of the manifest never holds."""
LOGIN_MAX = 39
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
LIST_PAGE = 10000
"""How many norms the list command asks for at a time."""
BATCH = 1000
"""How many norms a run of the collection fetches at most, unless told otherwise."""
REFUSED_IN_A_ROW = 5
"""A run of the collection takes no further norm after this many norms in a row are refused."""


def now() -> str:
    """Say the time now, in UTC, to the second."""
    return time.strftime(TIME_FORMAT, time.gmtime())


class ImportRefusedError(Exception):
    """The import cannot go on: what it was asked for, or what it would write, breaks a rule."""


@dataclass(frozen=True)
class Source:
    """Which norm to import, from which page, and who publishes it."""

    jurisdiction: str
    norm: str
    url: str
    publisher: registry.Publisher
    domains: frozenset[str]
    """Every domain approved for the jurisdiction: no fetch leaves them, redirects included."""


@dataclass(frozen=True)
class Steps:
    """How the import reaches the world, so that a test or a dry run can stand in for it."""

    keep: store.Store
    """The evidence store, which keeps every raw copy under its SHA-256."""
    fetch_page: Callable[[Source, Format], fetch.Page]
    capture_page: Callable[[str], str | None] | None
    """Asks a web archive for a capture and returns its link; None when no capture is asked."""
    check: Callable[[Path], list[str]]
    """Runs the mirror's checks on a checkout and returns the problems."""
    clock: Callable[[], str] = now
    """Says the time now, in UTC, for a cut entry's cut_at and a note entry's read_at."""
    related_page: Callable[[Source, str, Format], fetch.Page] | None = None
    """Gets the record of another norm that the cut of a first publication reads, given the
    source of the norm cut and the other norm; None where none can be had, which refuses
    an import whose cut needs one."""


@dataclass(frozen=True)
class Requester:
    """The GitHub account that asked for an import, as the request gave it."""

    login: str
    """Its login when it asked, which it can change, and another account can then take."""
    account_id: int
    """Its numeric id, which stays the account's for good."""


@dataclass(frozen=True)
class Request:
    """What to import."""

    jurisdiction: str
    target: str
    """An official link, or the norm's identifier."""
    requester: Requester | None = None
    """The GitHub account that asked for the import; None for the project's own."""


@dataclass(frozen=True)
class Copy:
    """The raw copy an import cuts: the page as fetched, where it is kept, and its capture."""

    page: fetch.Page
    raw_sha256: str
    store: str
    capture: str
    """captured, failed, or none when no capture was asked for."""
    capture_url: str | None


@dataclass(frozen=True)
class Related:
    """The record of another norm that the cut of a first publication read, as fetched and kept."""

    norm: str
    page: fetch.Page
    raw_sha256: str

    def item(self) -> dict[str, object]:
        """Write it as the norm entry's related list gives it."""
        return {
            "norm": self.norm,
            "url": self.page.url,
            "raw_sha256": self.raw_sha256,
            "fetched_at": self.page.fetched_at,
        }


@dataclass(frozen=True)
class Report:
    """What an import did."""

    source: Source
    cut: adapter.Cut
    copy: Copy
    written: tuple[str, ...]
    unchanged: tuple[str, ...]
    norm_file: str | None
    """The norm file the new norm entry went to; None when the current entry names this raw copy."""
    left_out: tuple[adapter.LeftOut, ...] = ()
    """Each block or version left out: those the cut left out, then those the import did."""
    cut_file: str | None = None
    """The cut file the new cut entry went to; None when the raw copy's latest lists the same."""
    related: tuple[Related, ...] = ()
    """The records of other norms that the cut of a first publication read, by norm."""
    noted: tuple[str, ...] = ()
    """The snapshot files whose wordings got a new note entry."""


def resolve(entry: registry.Entry, chosen: Format, target: str) -> Source:
    """Find the norm and the page that an official link, or a norm's identifier, names.

    Raises:
        ImportRefusedError: the link is not https on an approved domain, names
            no norm, or the norm's page is not on an approved domain.
    """
    domains = ", ".join(sorted(entry.domains)) or "none"
    if "://" in target:
        if entry.publisher_of(target) is None:
            message = (
                f"{target} is not an https link on a domain approved for "
                f"{entry.jurisdiction} ({domains})"
            )
            raise ImportRefusedError(message)
        norm = chosen.norm_from_link(target)
        if norm is None:
            message = f"{target} names no norm the adapter can find; give the norm's identifier"
            raise ImportRefusedError(message)
    else:
        norm = target
    try:
        url = chosen.norm_url(norm)
    except ValueError as error:
        raise ImportRefusedError(str(error)) from error
    publisher = entry.publisher_of(url)
    if publisher is None:
        message = f"{url} is not on a domain approved for {entry.jurisdiction} ({domains})"
        raise ImportRefusedError(message)
    return Source(entry.jurisdiction, norm, url, publisher, entry.domains)


def snapshot_files(
    source: Source, cut: adapter.Cut, copy: Copy, requester: Requester | None
) -> dict[str, bytes]:
    """Write each version of the cut as a snapshot file, by path."""
    files: dict[str, bytes] = {}
    for version in cut.versions:
        text = version.text.encode("utf-8")
        key = layout.SnapshotKey(
            source.jurisdiction, version.provision, version.version, cut.language
        )
        fields: dict[str, front_matter.Value] = {
            "provision": version.provision,
            "version": version.version,
            "language": cut.language,
            "authentic": cut.authentic,
            "gazette": version.gazette,
            "act": cut.norm.norm,
            "status": version.status,
            "requested_by": requester.login if requester is not None else None,
            "title": version.title,
            "publisher": source.publisher.name,
            "url": copy.page.url,
            "retrieved": copy.page.fetched_at[:10],
            "tier": source.publisher.tier,
            "licence": source.publisher.licence,
            "verification": "fetched",
            "norm": normalise.VERSION,
            "extract": extract.VERSION,
            "rank": cut.norm.rank,
            "raw_sha256": copy.raw_sha256,
            "fetched_at": copy.page.fetched_at,
            "capture": copy.capture,
            "capture_url": copy.capture_url,
            "sha256": store.digest(text),
            "first_published": True if cut.first_published else None,
            "requested_by_id": requester.account_id if requester is not None else None,
        }
        files[layout.snapshot_path(key)] = (
            front_matter.OPEN + front_matter.render(fields) + b"---\n" + text
        )
    return files


def norm_entry(
    source: Source,
    norm: adapter.Norm,
    copy: Copy,
    licence_class: str,
    related: tuple[Related, ...] | None = None,
) -> dict[str, object]:
    """Write the norm entry of a fetch: what the publisher says about the whole norm.

    Args:
        source: the norm and its publisher.
        norm: what the page says about the norm.
        copy: the raw copy fetched.
        licence_class: the class of the publisher's licence.
        related: for a first publication, the records of other norms its cut
            read, which the entry lists by norm; None for a consolidated text.
    """
    entry: dict[str, object] = {
        "jurisdiction": source.jurisdiction,
        "norm": norm.norm,
        "title": norm.title,
        "rank": norm.rank,
        "dated": norm.dated,
        "published": norm.published,
        "in_force_from": norm.in_force_from,
        "ended": norm.ended,
        "updated": norm.updated,
        "status": norm.status,
        "publisher": source.publisher.name,
        "url": copy.page.url,
        "raw_sha256": copy.raw_sha256,
        "fetched_at": copy.page.fetched_at,
        "licence": source.publisher.licence,
        "licence_class": licence_class,
    }
    if related is not None:
        entry["first_published"] = True
        entry["related"] = [record.item() for record in sorted(related, key=lambda r: r.norm)]
    return entry


def norm_file(jurisdiction: str, norm: str) -> str:
    """Return the norm file, relative to the mirror's root, that holds a norm's entries."""
    return f"manifest/{layout.folder_of(jurisdiction)}/norms/{layout.shard(norm)}.jsonl"


def cut_file(jurisdiction: str, norm: str) -> str:
    """Return the cut file, relative to the mirror's root, that holds a norm's cut entries."""
    return f"manifest/{layout.folder_of(jurisdiction)}/cuts/{layout.shard(norm)}.jsonl"


def note_file(jurisdiction: str, provision: str) -> str:
    """Return the note file, relative to the mirror's root, of a provision's note entries."""
    return f"manifest/{layout.folder_of(jurisdiction)}/notes/{layout.shard(provision)}.jsonl"


def latest_notes(mirror: Path, jurisdiction: str, provisions: set[str]) -> dict[str, Entry]:
    """Return the current note entry of each wording of some provisions, by its snapshot file."""
    latest: dict[str, Entry] = {}
    for name in sorted({note_file(jurisdiction, provision) for provision in provisions}):
        path = mirror / name
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
        for entry in map(json.loads, lines):
            if (
                entry.get("jurisdiction") != jurisdiction
                or entry.get("provision") not in provisions
            ):
                continue
            held = latest.get(str(entry.get("path")))
            if held is None or str(entry.get("read_at")) > str(held.get("read_at")):
                latest[str(entry.get("path"))] = entry
    return latest


def withdrawn(mirror: Path, jurisdiction: str) -> set[str]:
    """Return the provisions of a jurisdiction with a snapshot file whose text was taken down."""
    provisions: set[str] = set()
    for path in _taken_down(mirror):
        try:
            key = layout.parse_snapshot_path(path)
        except layout.LayoutError:
            continue
        if key.jurisdiction == jurisdiction:
            provisions.add(key.provision)
    return provisions


@dataclass(frozen=True)
class Reading:
    """One read of a raw copy's notes: for which jurisdiction, from which raw copy, and when."""

    jurisdiction: str
    raw_sha256: str
    read_at: str


def note_entry(
    reading: Reading, cut: adapter.Cut, version: adapter.Version, *, taken_down: bool
) -> Entry:
    """Write a wording's kept notes as its note entry; a provision taken down keeps no words."""
    path = layout.snapshot_path(
        layout.SnapshotKey(reading.jurisdiction, version.provision, version.version, cut.language)
    )
    return {
        "jurisdiction": reading.jurisdiction,
        "path": path,
        "norm": cut.norm.norm,
        "provision": version.provision,
        "version": version.version,
        "raw_sha256": reading.raw_sha256,
        "read_at": reading.read_at,
        "block": one_line(version.block),
        "written_by": version.written_by,
        "page_day": version.page_day,
        "notes": [
            {
                "class": one_line(note.note_class),
                "text": None if taken_down else one_line(note.text),
                "quotes_earlier": note.quotes_earlier,
                "class_day": note.class_day,
                "word_days": list(note.word_days),
            }
            for note in version.notes or ()
        ],
    }


def note_entries(mirror: Path, reading: Reading, cut: adapter.Cut, paths: set[str]) -> list[Entry]:
    """Return the note entries to add for the wordings of a cut that some snapshot files hold.

    A wording gets an entry when its file is among the paths and the cut read
    notes beside it, even none, unless the wording's current entry gives the
    same notes. A marker gets none, and so does a wording of a page that gives
    no notes, such as a first publication.
    """
    wordings = [
        version
        for version in cut.versions
        if version.notes is not None and version.status != layout.NOT_HELD
    ]
    provisions = {version.provision for version in wordings}
    current = latest_notes(mirror, reading.jurisdiction, provisions)
    taken = withdrawn(mirror, reading.jurisdiction)
    entries: list[Entry] = []
    for version in wordings:
        entry = note_entry(reading, cut, version, taken_down=version.provision in taken)
        if entry["path"] not in paths:
            continue
        held = current.get(str(entry["path"]))
        if held is None or held.get("notes") != entry["notes"]:
            entries.append(entry)
    return entries


def one_line(text: str | None) -> str | None:
    """Return text as one line, each run of white space one space and none at either end.

    A publisher's page can give a block's id or title with a space at an end, as
    `Artículo 249 quater ` in BOE-A-2015-11724, or a line break; a cut entry
    gives it as one line. None when nothing is left.
    """
    line = " ".join(BREAK_RE.sub(" ", text).split()) if text is not None else ""
    return line or None


def left_out_item(item: adapter.LeftOut) -> dict[str, object]:
    """Write a block or a version left out as a cut entry lists it, each text on one line."""
    return {
        "block": one_line(item.block),
        "title": one_line(item.title),
        "provision": item.provision,
        "version": item.version,
        "reason": item.reason,
        "remark": one_line(item.remark) or item.reason,
    }


def latest_cut(
    mirror: Path, jurisdiction: str, norm: str, raw_sha256: str
) -> dict[str, object] | None:
    """Return the latest cut entry of a norm's raw copy in the mirror, or None."""
    path = mirror / cut_file(jurisdiction, norm)
    if not path.is_file():
        return None
    entries = [
        entry
        for entry in map(json.loads, path.read_text(encoding="utf-8").splitlines())
        if (entry.get("jurisdiction"), entry.get("norm"), entry.get("raw_sha256"))
        == (jurisdiction, norm, raw_sha256)
    ]
    return max(entries, key=lambda entry: str(entry.get("cut_at")), default=None)


def capture_file(jurisdiction: str, raw_sha256: str) -> str:
    """Return the capture file, relative to the mirror's root, that holds a raw copy's captures."""
    folder = layout.folder_of(jurisdiction)
    return f"manifest/{folder}/captures/{layout.shard(raw_sha256)}.jsonl"


def current_entry(mirror: Path, jurisdiction: str, norm: str) -> dict[str, object] | None:
    """Return a norm's current entry: of its entries in the mirror, the latest fetched; or None."""
    path = mirror / norm_file(jurisdiction, norm)
    if not path.is_file():
        return None
    entries: list[dict[str, object]] = [
        entry
        for entry in map(json.loads, path.read_text(encoding="utf-8").splitlines())
        if entry.get("norm") == norm
    ]
    return max(entries, key=lambda entry: str(entry.get("fetched_at")), default=None)


def open_licence(accepted: Mapping[str, licences.Licence], source: Source) -> str:
    """Return the class of the publisher's licence, which the mirror must accept as open.

    Raises:
        ImportRefusedError: the licence is not in tools/licences.toml as open.
    """
    found = accepted.get(source.publisher.licence)
    if found is None or found.licence_class != "open":
        message = (
            f"{source.publisher.name}'s licence {source.publisher.licence} is not accepted as open"
        )
        raise ImportRefusedError(message)
    return found.licence_class


def _held(data: bytes) -> tuple[bytes, bool]:
    """What a snapshot file holds for its version: its text, and whether it is a marker."""
    parts = front_matter.split(data)
    fields, _ = front_matter.parse(parts.front_matter)
    return parts.text, fields.get("status") == layout.NOT_HELD


def compare(mirror: Path, files: Mapping[str, bytes]) -> tuple[dict[str, bytes], list[str]]:
    """Split the files into new ones and those the mirror holds with the same text.

    A marker holds no text, and neither does a file taken down, but the two
    are not the same: a marker is never the same as a wording.

    Raises:
        ImportRefusedError: the mirror holds a version with another text, or
            holds a marker where the cut has a wording, or the other way round;
            a second import of a version may never change its text.
    """
    new: dict[str, bytes] = {}
    unchanged: list[str] = []
    refused: list[str] = []
    for path, data in files.items():
        target = mirror / path
        if not target.exists():
            new[path] = data
            continue
        held, cut = _held(target.read_bytes()), _held(data)
        if held == cut:
            unchanged.append(path)
        elif held[1] != cut[1]:
            kind = "a marker" if held[1] else "a wording"
            refused.append(f"{path}: the mirror holds this version as {kind}")
        else:
            refused.append(f"{path}: the mirror holds this version with another text")
    if refused:
        message = "\n".join(
            [*refused, "a second import of a version may not change its text; nothing was written"]
        )
        raise ImportRefusedError(message)
    return new, unchanged


def _write(
    mirror: Path, files: Mapping[str, bytes], entries: list[tuple[str, str]]
) -> Callable[[], None]:
    """Write new snapshot files and entries, each line to its file, and return what undoes it."""
    created: list[Path] = []
    shards = {mirror / path for path, _ in entries}
    before = {shard: shard.read_bytes() if shard.is_file() else None for shard in shards}

    def undo() -> None:
        for path in created:
            path.unlink(missing_ok=True)
        for shard, data in before.items():
            if data is None:
                shard.unlink(missing_ok=True)
            else:
                shard.write_bytes(data)

    try:
        for path, data in files.items():
            target = mirror / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            created.append(target)
        for path, line in entries:
            shard = mirror / path
            shard.parent.mkdir(parents=True, exist_ok=True)
            with shard.open("a", encoding="utf-8") as out:
                out.write(line)
    except OSError:
        undo()
        raise
    return undo


def _taken_down(mirror: Path) -> set[str]:
    """Return the snapshot files whose text the mirror took down."""
    path = mirror / takedowns.TAKEDOWNS_FILE
    try:
        listed = takedowns.parse(path.read_bytes() if path.is_file() else None)
    except ValueError:
        return set()
    return {takedown.path for takedown in listed}


def _text_hash(data: bytes) -> object:
    """Return the hash of the text a snapshot file holds or held, from its front matter."""
    fields, _ = front_matter.parse(front_matter.split(data).front_matter)
    return fields.get("sha256")


def _versions_held(mirror: Path, key: layout.SnapshotKey) -> dict[str, str]:
    """Return every version the mirror holds of a provision in a language: its path, by day."""
    folder = (mirror / layout.snapshot_path(key)).parent
    found: dict[str, str] = {}
    for path in folder.glob(f"{key.provision.rsplit('/', 1)[-1]}@*.{key.language}.md"):
        relative = path.relative_to(mirror).as_posix()
        held = layout.parse_snapshot_path(relative)
        if (held.provision, held.language) == (key.provision, key.language):
            found[held.version] = relative
    return found


def _repeat(
    days: Mapping[str, str], fresh: set[str], gone: set[str], hashes: Mapping[str, object]
) -> tuple[str, str] | None:
    """Find a new version right before or after a version taken down that held its text."""
    order = sorted(days)
    for place, day in enumerate(order):
        if day not in fresh:
            continue
        for near in (place - 1, place + 1):
            other = order[near] if 0 <= near < len(order) else None
            if other is not None and days[other] in gone and hashes[other] == hashes[day]:
                return day, other
    return None


def repeats_taken_down(
    mirror: Path, new: Mapping[str, bytes], cut: adapter.Cut
) -> tuple[dict[str, bytes], list[adapter.LeftOut]]:
    """Leave out each new version whose text is that of a version next to it, taken down.

    A file taken down keeps the hash of the text it held, and the mirror's
    checks refuse a version that holds the same text as the version before
    it, so such a version is not written, and the cut entry says so.

    Returns:
        The new files still to write, and the versions left out.
    """
    gone = _taken_down(mirror)
    kept = dict(new)
    groups: defaultdict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for path in new:
        key = layout.parse_snapshot_path(path)
        groups[key.provision, key.language][key.version] = path
    blocks = {provision: (block, title) for provision, block, title in cut.blocks}
    left: list[adapter.LeftOut] = []
    for (provision, _), paths in sorted(groups.items()):
        held = _versions_held(mirror, layout.parse_snapshot_path(next(iter(paths.values()))))
        if gone.isdisjoint(held.values()):
            continue
        days = held | paths
        hashes = {day: _text_hash((mirror / path).read_bytes()) for day, path in held.items()}
        hashes |= {day: _text_hash(new[path]) for day, path in paths.items()}
        fresh = set(paths)
        while (found := _repeat(days, fresh, gone, hashes)) is not None:
            day, other = found
            del kept[days.pop(day)]
            fresh.discard(day)
            block, title = blocks.get(provision, (None, None))
            remark = (
                f"{block or '?'} ({title or ''}): version {day} holds the text of the version "
                f"of {other}, which was taken down; not written"
            )
            left.append(adapter.LeftOut(block, title, provision, day, "repeats-taken-down", remark))
    return kept, left


def first_publication(
    mirror: Path, jurisdiction: str, target: str
) -> adapter.FirstPublished | None:
    """Return the format to cut with when the import is of a first publication; None otherwise.

    It is when the target is a link to a norm as its gazette first published
    it, or the norm's identifier and the norm's current entry is of such a
    page. Any other target is cut as a consolidated text.
    """
    chosen = FIRST_PUBLISHED.get(jurisdiction)
    if chosen is None:
        return None
    if "://" in target:
        return chosen if chosen.norm_from_link(target) is not None else None
    current = current_entry(mirror, jurisdiction, target)
    return chosen if current is not None and current.get("first_published") is True else None


def related_records(
    chosen: adapter.FirstPublished, source: Source, page: fetch.Page, steps: Steps
) -> tuple[Related, ...]:
    """Get and keep the records of other norms that the cut of a first publication reads.

    Raises:
        ImportRefusedError: the adapter does not take the page, or the steps
            cannot get the records.
        fetch.FetchError, store.StoreError: as their names say.
    """
    try:
        wanted = chosen.related(page.data)
    except ValueError as error:
        message = f"{page.url}: {error}"
        raise ImportRefusedError(message) from error
    get = steps.related_page
    if not wanted:
        return ()
    if get is None:
        message = (
            f"the cut of {source.norm} reads the records of {', '.join(wanted)}, "
            f"which this import cannot get"
        )
        raise ImportRefusedError(message)
    records: list[Related] = []
    for other in wanted:
        got = get(source, other, chosen)
        records.append(Related(other, got, steps.keep.put(got.data)))
    return tuple(records)


def _same_records(current: Mapping[str, object], related: tuple[Related, ...]) -> bool:
    """Say whether a norm entry lists the same records of other norms, by their raw copies."""
    listed = current.get("related")
    items = listed if isinstance(listed, list) else []
    held = sorted((str(item.get("norm")), str(item.get("raw_sha256"))) for item in items)
    return held == sorted((record.norm, record.raw_sha256) for record in related)


def made_after(link: str, fetched_at: str) -> bool:
    """Say whether a capture's link shows it was made when a page was fetched, or later.

    An archive can answer with a capture it made before, which is not a
    capture of the page as fetched, and neither is one whose link gives no
    time: the import takes either for no capture.
    """
    made = layout.capture_time(link)
    return made is not None and made >= fetched_at


def _format(
    mirror: Path, jurisdiction: str, target: str
) -> tuple[Format, adapter.FirstPublished | None]:
    """Return the format to cut with, and it again when it is one of a first publication.

    Raises:
        ImportRefusedError: no format is written for the jurisdiction.
    """
    first = first_publication(mirror, jurisdiction, target)
    chosen: Format | None = first if first is not None else ADAPTERS.get(jurisdiction)
    if chosen is None:
        message = f"no publisher format is written for {jurisdiction}; its texts come in by hand"
        raise ImportRefusedError(message)
    return chosen, first


def _cut(
    chosen: Format,
    first: adapter.FirstPublished | None,
    page: fetch.Page,
    related: tuple[Related, ...] | None,
) -> adapter.Cut:
    """Cut a fetched page, giving the cut of a first publication the records it reads.

    Raises:
        ImportRefusedError: the format does not take the page.
    """
    try:
        if first is not None and related is not None:
            records = {record.norm: record.page.data for record in related}
            return first.cut(page.data, page.fetched_at[:10], records)
        return chosen.cut(page.data, page.fetched_at[:10])
    except ValueError as error:
        message = f"{page.url}: {error}"
        raise ImportRefusedError(message) from error


def requester_from(login: str | None, account_id: int | None) -> Requester | None:
    """Return the account that asked, from its login and its numeric id, which go together.

    Neither gives None: the project's own import.

    Raises:
        ImportRefusedError: one is given without the other.
    """
    if login is None and account_id is None:
        return None
    if login is None or account_id is None:
        message = "the account that asked is named by its login and its numeric id together"
        raise ImportRefusedError(message)
    return Requester(login, account_id)


def check_requester(requester: Requester) -> None:
    """Refuse an account whose login is not a GitHub account name, or whose id is not one.

    The id is a whole number from 1, as the request gave it: the import never
    looks a login up, since a login that an account gives up can be taken by
    another one.

    Raises:
        ImportRefusedError: as it says.
    """
    login, account_id = requester.login, requester.account_id
    if not (LOGIN_RE.fullmatch(login) and len(login) <= LOGIN_MAX):
        message = f"'{login}' is not a GitHub account name"
        raise ImportRefusedError(message)
    if isinstance(account_id, bool) or account_id < 1:
        message = f"'{account_id}' is not the numeric id of a GitHub account"
        raise ImportRefusedError(message)


def import_norm(request: Request, mirror: Path, laws: Path, steps: Steps) -> Report:
    """Import one norm into a checkout of the mirror.

    Args:
        request: what to import.
        mirror: the root of the checkout of this repository to write to.
        laws: the root of a checkout of open-world-laws, for its registry.
        steps: how to fetch, keep, capture and check.

    Raises:
        ImportRefusedError: a rule refuses the import; nothing stays written.
        registry.RegistryError, fetch.FetchError, store.StoreError: as their
            names say.
    """
    jurisdiction, requester = request.jurisdiction, request.requester
    if requester is not None:
        check_requester(requester)
    entry = registry.load(laws, jurisdiction)
    chosen, first = _format(mirror, jurisdiction, request.target)
    source = resolve(entry, chosen, request.target)
    licence_class = open_licence(licences.load(mirror), source)
    page = steps.fetch_page(source, chosen)
    raw_sha256 = steps.keep.put(page.data)
    related = related_records(first, source, page, steps) if first is not None else None
    capture_url = steps.capture_page(page.url) if steps.capture_page is not None else None
    if capture_url is not None and not made_after(capture_url, page.fetched_at):
        capture_url = None
    state = "none" if steps.capture_page is None else "captured" if capture_url else "failed"
    cut = _cut(chosen, first, page, related)
    if cut.norm.norm != source.norm:
        message = f"{page.url} is the page of {cut.norm.norm}, not of {source.norm}"
        raise ImportRefusedError(message)
    copy = Copy(page, raw_sha256, steps.keep.name, state, capture_url)
    new, unchanged = compare(mirror, snapshot_files(source, cut, copy, requester))
    new, repeats = repeats_taken_down(mirror, new, cut)
    left_out = (*cut.left_out, *repeats)
    entries: list[tuple[str, str]] = []
    entry_path = norm_file(jurisdiction, cut.norm.norm)
    current = current_entry(mirror, jurisdiction, cut.norm.norm)
    if (
        current is None
        or current.get("raw_sha256") != raw_sha256
        or (related is not None and not _same_records(current, related))
    ):
        line = manifest_files.line(norm_entry(source, cut.norm, copy, licence_class, related))
        entries.append((entry_path, line))
    items = [left_out_item(item) for item in left_out]
    latest = latest_cut(mirror, jurisdiction, cut.norm.norm, raw_sha256)
    now = steps.clock()
    if latest is None or latest.get("left_out") != items:
        cut_entry: dict[str, object] = {
            "jurisdiction": jurisdiction,
            "norm": cut.norm.norm,
            "raw_sha256": raw_sha256,
            "cut_at": now,
            "left_out": items,
        }
        entries.append((cut_file(jurisdiction, cut.norm.norm), manifest_files.line(cut_entry)))
    reading = Reading(jurisdiction, raw_sha256, now)
    notes = note_entries(mirror, reading, cut, {*new, *unchanged})
    entries += [
        (note_file(jurisdiction, str(note["provision"])), manifest_files.line(note))
        for note in notes
    ]
    undo = _write(mirror, new, entries)
    problems = steps.check(mirror)
    if problems:
        undo()
        steps.check(mirror)
        message = "\n".join(
            ["the mirror's checks refuse the result, so nothing was kept:", *problems]
        )
        raise ImportRefusedError(message)
    written = {path for path, _ in entries}
    return Report(
        source,
        cut,
        copy,
        tuple(sorted(new)),
        tuple(sorted(unchanged)),
        entry_path if entry_path in written else None,
        left_out,
        cut_file(jurisdiction, cut.norm.norm)
        if cut_file(jurisdiction, cut.norm.norm) in written
        else None,
        related or (),
        tuple(sorted(str(note["path"]) for note in notes)),
    )


def mirror_checks(mirror: Path) -> list[str]:
    """Write the manifest with the mirror's own tool, then check the mirror; return the problems."""
    for command in ("manifest", "check"):
        result = subprocess.run(
            [sys.executable, str(mirror / "tools" / "mirror"), command],
            cwd=mirror,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            lines = [line for line in result.stdout.splitlines() if line]
            return lines or [f"tools/mirror {command} failed: {result.stderr.strip()}"]
    return []


def summary(report: Report) -> list[str]:
    """Say what an import did, in lines of text."""
    cut, norm, copy = report.cut, report.cut.norm, report.copy
    markers = sum(version.status == layout.NOT_HELD for version in cut.versions)
    lines = [
        f"{norm.norm}: {norm.title}",
        f"  {norm.rank}, {norm.status}, last updated by the publisher {norm.updated or 'never'}",
        f"  raw copy {copy.raw_sha256}: {len(copy.page.data)} bytes from {copy.page.url},",
        f"  fetched {copy.page.fetched_at}, kept in {copy.store}",
        f"  capture: {copy.capture}" + (f", {copy.capture_url}" if copy.capture_url else ""),
        *_first_published(report),
        f"  {cut.provisions} provisions, {len(cut.versions)} versions"
        + (f", {markers} of them markers" if markers else "")
        + f": {len(report.written)} files written, {len(report.unchanged)} already in the mirror",
        "  norm entry: "
        + (
            f"added to {report.norm_file}"
            if report.norm_file
            else "none added, since the current one names this raw copy"
        ),
        "  cut entry: "
        + (
            f"added to {report.cut_file}"
            if report.cut_file
            else "none added, since the latest one of this raw copy lists the same"
        ),
        *_noted(report),
    ]
    if cut.not_provisions:
        parts = ", ".join(f"{kind} {count}" for kind, count in cut.not_provisions)
        lines.append(f"  not provisions, left out: {parts}")
    if report.left_out:
        reasons = Counter(item.reason for item in report.left_out)
        parts = ", ".join(f"{reason} {count}" for reason, count in sorted(reasons.items()))
        lines.append(f"  blocks and versions left out: {len(report.left_out)}, {parts}")
    added = [item.remark for item in report.left_out if item not in cut.left_out]
    remarks = [*cut.problems, *dict.fromkeys(added)]
    count = len(remarks)
    clean = "yes" if not count else f"no, {count} remark{'s' if count > 1 else ''}"
    lines.append(f"  cut cleanly: {clean}")
    lines.extend(f"    {remark}" for remark in remarks)
    return lines


def _noted(report: Report) -> list[str]:
    """Say how many wordings got a note entry, in lines of text; none for a first publication."""
    if report.cut.first_published:
        return []
    kept = sum(
        len(version.notes or ())
        for version in report.cut.versions
        if version.status != layout.NOT_HELD
    )
    return [
        f"  note entries: {len(report.noted)} added; the page gives {kept} notes "
        "that name a wording's own norm or date its version"
    ]


def _first_published(report: Report) -> list[str]:
    """Say what the import of a first publication read besides its page, in lines of text."""
    if not report.cut.first_published:
        return []
    return [
        "  as first published: each wording is the one the gazette first published, "
        "held from the norm's first day until its marker",
        f"  records of other norms read: {len(report.related)}",
        *(
            f"    {record.norm}: raw copy {record.raw_sha256}, {len(record.page.data)} bytes "
            f"from {record.page.url}, fetched {record.page.fetched_at}"
            for record in report.related
        ),
    ]


def list_norms(
    entry: registry.Entry,
    chosen: adapter.Adapter,
    limits: fetch.Limits,
    get: Callable[[str, frozenset[str], fetch.Limits, str | None], fetch.Page] = fetch.fetch,
) -> list[adapter.Listed]:
    """Return every norm of a jurisdiction's collection, page by page, until a page is empty.

    Raises:
        ImportRefusedError: a page is not a page of the list, or the list
            repeats itself.
        fetch.FetchError: a page cannot be fetched.
    """
    listed: list[adapter.Listed] = []
    seen: set[str] = set()
    while True:
        page = get(chosen.list_url(len(listed), LIST_PAGE), entry.domains, limits, chosen.accept)
        try:
            found = chosen.parse_list(page.data)
        except ValueError as error:
            message = f"{page.url}: {error}"
            raise ImportRefusedError(message) from error
        if not found:
            return listed
        norms = [item.norm for item in found]
        if seen.intersection(norms) or len(set(norms)) < len(norms):
            message = f"the list repeats norms after the first {len(listed)}"
            raise ImportRefusedError(message)
        seen.update(norms)
        listed.extend(found)


@dataclass(frozen=True)
class Recorded:
    """What recording one norm found."""

    norm: adapter.Norm
    remarks: tuple[str, ...]
    size: int
    """The size of the raw copy, in bytes."""
    entry: dict[str, object] | None
    """The new norm entry; None when the norm's current entry names the same raw copy."""


def record_norm(
    source: Source,
    chosen: adapter.Adapter,
    steps: Steps,
    current: Mapping[str, object] | None,
    licence_class: str,
) -> Recorded:
    """Record a norm without cutting it: fetch its page, keep the raw copy, make its norm entry.

    The adapter reads only the norm's facts, as the cut of the same page
    would give them. The norm gains an entry when the raw copy is not the one
    its current entry names, as with an import.

    Raises:
        ImportRefusedError: the adapter does not take the page, or the page is
            of another norm.
        fetch.FetchError, store.StoreError: as their names say.
    """
    page = steps.fetch_page(source, chosen)
    raw_sha256 = steps.keep.put(page.data)
    try:
        norm, remarks = chosen.read_norm(page.data, page.fetched_at[:10])
    except ValueError as error:
        message = f"{page.url}: {error}"
        raise ImportRefusedError(message) from error
    if norm.norm != source.norm:
        message = f"{page.url} is the page of {norm.norm}, not of {source.norm}"
        raise ImportRefusedError(message)
    entry = None
    if current is None or current.get("raw_sha256") != raw_sha256:
        copy = Copy(page, raw_sha256, steps.keep.name, "none", None)
        entry = norm_entry(source, norm, copy, licence_class)
    return Recorded(norm, remarks, len(page.data), entry)


@dataclass(frozen=True)
class Order:
    """What a run of the collection is asked to do."""

    jurisdiction: str
    listed: tuple[adapter.Listed, ...]
    """The collection's list, as the publisher gives it."""
    held: frozenset[str]
    """The norm files the run leaves alone: those open branches may change, and those main has
    changed since the checkout."""
    limit: int = BATCH
    """The most norms to fetch, in whole norm files."""
    time_is_up: Callable[[], bool] = field(default=lambda: False)
    """Says when the run must take no further norm."""


@dataclass(frozen=True)
class Collected:
    """What a run of the collection did."""

    jurisdiction: str
    listed: int
    """How many norms the list gives."""
    plan: collection.Plan
    entries: tuple[dict[str, object], ...]
    """The new norm entries, in the order of the plan."""
    unchanged: tuple[str, ...]
    """The norms fetched whose raw copy is the one their current entry names."""
    refused: tuple[tuple[str, str], ...]
    """Each norm the run could not record, and why."""
    remarks: tuple[tuple[str, str], ...]
    """The adapter's remarks on the norms recorded, each with its norm."""
    fetched: int
    """The bytes of every raw copy fetched."""
    with_texts: tuple[str, ...]
    """The norms with new entries whose texts the mirror holds, cut from an earlier raw copy."""
    stopped: str | None
    """Why the run took no further norm before the end of its batch, or None."""

    @property
    def shards(self) -> tuple[str, ...]:
        """Return the norm files the new entries went to, by their two hexadecimal characters."""
        return tuple(sorted({layout.shard(str(entry["norm"])) for entry in self.entries}))

    @property
    def unreached(self) -> int:
        """Return how many norms of the batch the run did not take."""
        return len(self.plan.norms) - len(self.entries) - len(self.unchanged) - len(self.refused)


def collect(order: Order, mirror: Path, laws: Path, steps: Steps) -> Collected:
    """Record a batch of a collection's norms in a checkout of the mirror, without cutting them.

    The batch is the plan of collection.py: whole norm files, in order, that
    no open branch holds and main has not changed since the checkout, with
    norms whose current raw copy may have no norm entry. A norm the run cannot
    record is listed with the reason, and the run goes on, unless it has
    refused too many in a row or its time is up. The new entries are written
    together, and the mirror's checks then judge them.

    Raises:
        ImportRefusedError: the jurisdiction has no publisher format, its
            publisher's licence is not open, or the checks refuse the entries;
            nothing stays written.
        registry.RegistryError, store.StoreError: as their names say.
    """
    entry = registry.load(laws, order.jurisdiction)
    chosen = ADAPTERS.get(order.jurisdiction)
    if chosen is None:
        message = f"no publisher format is written for {order.jurisdiction}"
        raise ImportRefusedError(message)
    accepted = licences.load(mirror)
    current = collection.current_entries(mirror, order.jurisdiction)
    plan = collection.plan(order.listed, current, set(order.held), order.limit)
    if plan.norms:
        open_licence(accepted, resolve(entry, chosen, plan.norms[0]))
    entries: list[dict[str, object]] = []
    unchanged: list[str] = []
    refused: list[tuple[str, str]] = []
    remarks: list[tuple[str, str]] = []
    fetched, in_a_row, stopped = 0, 0, None
    for norm in plan.norms:
        if in_a_row >= REFUSED_IN_A_ROW:
            stopped = f"{in_a_row} norms in a row were refused"
            break
        if order.time_is_up():
            stopped = "its time was up"
            break
        try:
            source = resolve(entry, chosen, norm)
            found = record_norm(
                source, chosen, steps, current.get(norm), open_licence(accepted, source)
            )
        except (ImportRefusedError, fetch.FetchError) as error:
            refused.append((norm, str(error)))
            in_a_row += 1
            continue
        in_a_row = 0
        fetched += found.size
        remarks.extend((norm, remark) for remark in found.remarks)
        if found.entry is None:
            unchanged.append(norm)
        else:
            entries.append(found.entry)
    _write_entries(mirror, order.jurisdiction, entries, steps.check)
    texts = collection.norms_with_texts(mirror, order.jurisdiction)
    with_texts = tuple(str(made["norm"]) for made in entries if str(made["norm"]) in texts)
    return Collected(
        order.jurisdiction,
        len(order.listed),
        plan,
        tuple(entries),
        tuple(unchanged),
        tuple(refused),
        tuple(remarks),
        fetched,
        with_texts,
        stopped,
    )


def _write_entries(
    mirror: Path,
    jurisdiction: str,
    entries: list[dict[str, object]],
    check: Callable[[Path], list[str]],
) -> None:
    """Add norm entries to their files, then check the mirror, and undo it all if refused.

    Raises:
        ImportRefusedError: the checks refuse the entries.
    """
    if not entries:
        return
    lines: defaultdict[str, list[str]] = defaultdict(list)
    for entry in entries:
        lines[norm_file(jurisdiction, str(entry["norm"]))].append(manifest_files.line(entry))
    undos: list[Callable[[], None]] = []

    def undo() -> None:
        for one in reversed(undos):
            one()

    try:
        for path in sorted(lines):
            undos.append(_write(mirror, {}, [(path, "".join(lines[path]))]))
    except OSError:
        undo()
        raise
    problems = check(mirror)
    if problems:
        undo()
        check(mirror)
        message = "\n".join(
            ["the mirror's checks refuse the norm entries, so nothing was kept:", *problems]
        )
        raise ImportRefusedError(message)


def collected_summary(done: Collected) -> list[str]:
    """Say what a run of the collection did, in lines of text."""
    plan = done.plan
    later = plan.due - plan.held - len(plan.norms)
    files = f"norm files {plan.shards[0]} to {plan.shards[-1]}" if plan.shards else "no norm file"
    lines = [
        f"{done.jurisdiction}: {done.listed} norms on the publisher's list, {plan.due} to fetch",
        f"  this batch: {files}, {len(plan.norms)} norms to fetch",
        f"  waiting for open branches or for main: {plan.held}; left for later batches: {later}",
        f"  fetched: {len(done.entries) + len(done.unchanged)} norms, {done.fetched} bytes",
        f"  new norm entries: {len(done.entries)}, in {len(done.shards)} norm files",
        f"  unchanged, the current entry names the same raw copy: {len(done.unchanged)}",
        f"  refused: {len(done.refused)}",
        *(f"    {norm}: {reason}" for norm, reason in done.refused),
    ]
    if done.stopped is not None:
        lines.append(f"  not taken: {done.unreached}, since {done.stopped}")
    if done.with_texts:
        lines.append(
            f"  with texts from an earlier raw copy, whose new versions are not cut: "
            f"{len(done.with_texts)}"
        )
        lines.extend(f"    {norm}" for norm in done.with_texts)
    lines.append(f"  remarks of the adapter: {len(done.remarks)}")
    lines.extend(f"    {norm}: {remark}" for norm, remark in done.remarks)
    return lines


def open_branches(mirror: Path, remote: str) -> list[str]:
    """Return the names of a remote's branches, which a batch reads to leave their files alone.

    Raises:
        ImportRefusedError: the remote's name starts with a hyphen.
        gitrepo.GitError: git cannot list them.
    """
    if remote.startswith("-"):
        message = f"'{remote}' is not a remote's name"
        raise ImportRefusedError(message)
    output = gitrepo.run(mirror, "ls-remote", "--heads", remote)
    names: list[str] = []
    for line in output.decode("utf-8").splitlines():
        _, _, ref = line.partition("\t")
        if ref.startswith("refs/heads/"):
            names.append(ref.removeprefix("refs/heads/"))
    return names


NORM_FILE_RE = re.compile(r"[0-9a-f]{2}\.jsonl")
"""The name of a file of norm entries: its two hexadecimal characters."""


def moved_norm_files(mirror: Path, remote: str, jurisdiction: str) -> set[str]:
    """Return the norm files of a jurisdiction that the remote's main changed since the checkout.

    It fetches main as it stands when the batch is planned. A batch merged
    after the checkout was made has changed the norm files it wrote, and they
    count as taken, as an open branch's do, so that no norm of them is
    recorded again from the checkout's older entries.

    Raises:
        ImportRefusedError: the remote's name starts with a hyphen.
        gitrepo.GitError: git cannot fetch main or compare it with the checkout.
    """
    if remote.startswith("-"):
        message = f"'{remote}' is not a remote's name"
        raise ImportRefusedError(message)
    gitrepo.run(mirror, "fetch", "--quiet", "--no-tags", remote, "main")
    folder = f"{layout.MANIFEST_FOLDER}/{layout.folder_of(jurisdiction)}/norms/"
    moved: set[str] = set()
    for change in gitrepo.changes(mirror, "HEAD", "FETCH_HEAD"):
        for path in (change.path, change.new_path):
            name = path.removeprefix(folder)
            if path.startswith(folder) and NORM_FILE_RE.fullmatch(name):
                moved.add(name[:2])
    return moved


def recapture(
    mirror: Path,
    jurisdiction: str,
    raw_sha256: str,
    ask: Callable[[str], str | None],
    check: Callable[[Path], list[str]],
) -> dict[str, object]:
    """Ask again for a capture of the page a raw copy came from, and record it as an entry.

    The page is the one the raw copy's norm entry names. A capture the
    archive makes is added as a capture entry, which the mirror's checks then
    judge; the snapshot files do not change.

    Returns:
        The capture entry.

    Raises:
        ImportRefusedError: no norm entry of the jurisdiction names the raw
            copy, the archive made no capture after the raw copy was fetched,
            or the checks refuse the entry.
    """
    if SHA256_RE.fullmatch(raw_sha256) is None:
        message = f"'{raw_sha256}' is not a SHA-256 of 64 lowercase hexadecimal characters"
        raise ImportRefusedError(message)
    folder = mirror / layout.MANIFEST_FOLDER / layout.folder_of(jurisdiction) / "norms"
    entries = [
        entry
        for path in sorted(folder.glob("*.jsonl"))
        for entry in map(json.loads, path.read_text(encoding="utf-8").splitlines())
        if entry.get("raw_sha256") == raw_sha256
    ]
    if not entries or not isinstance(entries[0].get("url"), str):
        message = f"no norm entry of {jurisdiction} names the raw copy {raw_sha256}"
        raise ImportRefusedError(message)
    url = entries[0]["url"]
    fetched_at = min(str(entry.get("fetched_at")) for entry in entries)
    link = ask(url)
    if link is None or not made_after(link, fetched_at):
        message = (
            f"the archive made no capture of {url} after the raw copy was fetched, "
            f"{fetched_at}; nothing was written"
        )
        raise ImportRefusedError(message)
    captured_at = layout.capture_time(link)
    entry: dict[str, object] = {
        "jurisdiction": jurisdiction,
        "raw_sha256": raw_sha256,
        "url": url,
        "capture_url": link,
        "captured_at": captured_at,
    }
    undo = _write(
        mirror, {}, [(capture_file(jurisdiction, raw_sha256), manifest_files.line(entry))]
    )
    problems = check(mirror)
    if problems:
        undo()
        check(mirror)
        message = "\n".join(
            ["the mirror's checks refuse the capture entry, so nothing was kept:", *problems]
        )
        raise ImportRefusedError(message)
    return entry


@dataclass(frozen=True)
class Noted:
    """What the notes command did."""

    jurisdiction: str
    wordings: int
    """The wordings held that it read, markers and first-published wordings left aside."""
    raw_copies: int
    """The raw copies it read them from."""
    entries: tuple[Entry, ...]
    """The note entries it added."""
    unmatched: tuple[str, ...]
    """The snapshot files whose wording the cut of their raw copy no longer gives with the same
    text, which get no entry."""


def held_wordings(mirror: Path, jurisdiction: str) -> list[Entry]:
    """Return the snapshot entries of a jurisdiction's wordings cut from a consolidated text.

    A marker holds no wording, and a first-published wording's page gives no
    notes, so neither is returned.
    """
    folder = mirror / layout.MANIFEST_FOLDER / layout.folder_of(jurisdiction) / "snapshots"
    return [
        entry
        for path in sorted(folder.glob("*.jsonl"))
        for entry in map(json.loads, path.read_text(encoding="utf-8").splitlines())
        if entry.get("status") != layout.NOT_HELD and not entry.get("first_published")
    ]


def record_notes(
    mirror: Path,
    jurisdiction: str,
    keep: store.Store,
    check: Callable[[Path], list[str]],
    clock: Callable[[], str],
) -> Noted:
    """Add the note entries of the wordings a jurisdiction holds, read from their raw copies.

    Each wording is read from the raw copy its snapshot names, as the evidence
    store keeps it, without fetching, and cut with the jurisdiction's adapter,
    which reads the notes beside each wording. A wording whose version the cut
    gives with the same text gets an entry, unless its current entry gives the
    same notes, so a second run adds none. A wording that the cut no longer
    gives with the same text gets none, and is listed.

    Raises:
        ImportRefusedError: no format is written for the jurisdiction, it
            cannot cut a raw copy, or the checks refuse the entries.
        store.StoreError: the store does not hold a raw copy.
    """
    chosen = ADAPTERS.get(jurisdiction)
    if chosen is None:
        message = f"no publisher format is written for {jurisdiction}"
        raise ImportRefusedError(message)
    by_raw: defaultdict[str, list[Entry]] = defaultdict(list)
    held = held_wordings(mirror, jurisdiction)
    for entry in held:
        by_raw[str(entry["raw_sha256"])].append(entry)
    read_at = clock()
    entries: list[Entry] = []
    unmatched: list[str] = []
    for raw_sha256, wordings in sorted(by_raw.items()):
        data = keep.get(raw_sha256)
        try:
            cut = chosen.cut(data, str(wordings[0]["retrieved"]))
        except ValueError as error:
            message = f"raw copy {raw_sha256}: {error}"
            raise ImportRefusedError(message) from error
        wanted = {str(entry["path"]): entry["text_sha256"] for entry in wordings}
        given = {
            path
            for version in cut.versions
            if version.notes is not None and version.status != layout.NOT_HELD
            for path in [
                layout.snapshot_path(
                    layout.SnapshotKey(
                        jurisdiction, version.provision, version.version, cut.language
                    )
                )
            ]
            if wanted.get(path) == store.digest(version.text.encode("utf-8"))
        }
        unmatched += sorted(set(wanted) - given)
        entries += note_entries(mirror, Reading(jurisdiction, raw_sha256, read_at), cut, given)
    lines = [
        (note_file(jurisdiction, str(entry["provision"])), manifest_files.line(entry))
        for entry in entries
    ]
    undo = _write(mirror, {}, lines)
    problems = check(mirror)
    if problems:
        undo()
        check(mirror)
        message = "\n".join(
            ["the mirror's checks refuse the note entries, so nothing was kept:", *problems]
        )
        raise ImportRefusedError(message)
    return Noted(jurisdiction, len(held), len(by_raw), tuple(entries), tuple(unmatched))


def noted_summary(done: Noted) -> list[str]:
    """Say what the notes command did, in lines of text."""
    files = {note_file(done.jurisdiction, str(entry["provision"])) for entry in done.entries}
    with_notes = sum(bool(entry["notes"]) for entry in done.entries)
    lines = [
        f"notes of {done.jurisdiction}: {done.wordings} wordings held, read from "
        f"{done.raw_copies} raw copies",
        f"  note entries: {len(done.entries)} added, in {len(files)} files; "
        f"{with_notes} of them keep a note",
        f"  not given again with the same text, so not read: {len(done.unmatched)}",
    ]
    return lines + [f"    {path}" for path in done.unmatched]


@dataclass(frozen=True)
class CorrectedNorm:
    """What the corrected command did."""

    reading: correction.Reading
    new: tuple[str, ...]
    """The snapshot files it wrote: the corrected wordings and the markers that end them."""
    unchanged: tuple[str, ...]
    cut_file: str | None
    """The cut file it added an entry to, or None when the record said the same already."""


def _correction_of(
    keep: store.Store, current: Mapping[str, object]
) -> tuple[adapter.Cut, correction.Reading]:
    """Read a norm's one correction of errors, and cut its first publication, from the store.

    Raises:
        ImportRefusedError: the norm's record lists no correction or several,
            the norm entry gives no raw copy of it, or a page cannot be read.
        store.StoreError: the store does not hold a raw copy.
    """
    norm, retrieved = str(current["norm"]), str(current["fetched_at"])[:10]
    data = keep.get(str(current["raw_sha256"]))
    listed = current.get("related")
    records = {
        str(item["norm"]): keep.get(str(item["raw_sha256"]))
        for item in (listed if isinstance(listed, list) else [])
    }
    try:
        corrections = boe_item.uncorrected(data, retrieved, records).corrections
        if len(corrections) != 1 or corrections[0] not in records:
            message = (
                f"the record of {norm} lists {len(corrections)} corrections of errors; the "
                "command reads one, whose raw copy the norm entry gives in related"
            )
            raise ImportRefusedError(message)
        reading = correction.correct(data, records[corrections[0]], retrieved, records)
        return boe_item.cut(data, retrieved, records), reading
    except ValueError as error:
        raise ImportRefusedError(str(error)) from error


def _corrected_files(
    mirror: Path, jurisdiction: str, first_day: str, reading: correction.Reading
) -> dict[str, bytes]:
    """Write each corrected wording, and the marker that ends it, as snapshot files, by path.

    Each takes its front matter from the marker that the mirror holds from the
    norm's first day, since both are of the same raw copy: the marker's gazette
    link is the correction's already.

    Raises:
        ImportRefusedError: the mirror holds no such marker, or a later change
            reaches the article by the day of the correction.
    """
    files: dict[str, bytes] = {}
    for article in reading.articles:
        if article.text is None:
            continue
        key = layout.SnapshotKey(jurisdiction, article.provision, first_day, boe_item.LANGUAGE)
        path = mirror / layout.snapshot_path(key)
        if not path.is_file() or not _held(path.read_bytes())[1]:
            message = f"{layout.snapshot_path(key)}: the mirror holds no marker there to follow"
            raise ImportRefusedError(message)
        held, _ = front_matter.parse(front_matter.split(path.read_bytes()).front_matter)
        versions = [(reading.day, article.title, article.text, article.status, held["gazette"])]
        end = reading.ends.get(article.provision)
        if end is not None:
            if end.version <= reading.day:
                message = f"{article.provision}: a later change reaches it on {end.version}"
                raise ImportRefusedError(message)
            versions.append((end.version, None, "", end.status, end.gazette))
        for day, title, text, status, gazette in versions:
            fields = held | {
                "version": day,
                "gazette": gazette,
                "status": status,
                "title": title,
                "verification": "manual",
                "sha256": store.digest(text.encode("utf-8")),
            }
            later = layout.SnapshotKey(key.jurisdiction, key.provision, day, key.language)
            files[layout.snapshot_path(later)] = (
                front_matter.OPEN + front_matter.render(fields) + b"---\n" + text.encode("utf-8")
            )
    return files


def corrected_items(
    left_out: tuple[adapter.LeftOut, ...], reading: correction.Reading, remarks: Mapping[str, str]
) -> list[dict[str, object]]:
    """List what a norm's cut left out, with what became of each article that was corrected.

    The item of the marker from the first day says until when it stands and
    what each replacement was, or why the words do not settle the text; the
    marker that ends a corrected wording gets an item of its own after it.
    """
    articles = {article.provision: article for article in reading.articles}
    before = datetime.date.fromisoformat(reading.day) - datetime.timedelta(days=1)
    items: list[dict[str, object]] = []
    for item in left_out:
        article = articles.get(item.provision or "")
        if article is None or item.reason != "corrected":
            items.append(left_out_item(item))
            continue
        if article.text is None:
            said = f"the correction's words do not settle the text: {'; '.join(article.problems)}"
        else:
            changes = ", ".join(f"«{each.new}» for «{each.old}»" for each in article.changes)
            said = (
                f"the marker stands until {before.isoformat()}; from {reading.day}, the day the "
                "correction was published, the mirror holds a wording put together from the two "
                f"publications: the one first published, with {changes}"
            )
        extra = remarks.get(article.provision.rsplit("/", 1)[-1])
        remark = "; ".join(filter(None, (item.remark, said, extra)))
        items.append({**left_out_item(item), "remark": one_line(remark)})
        end = reading.ends.get(article.provision)
        if article.text is not None and end is not None:
            items.append(
                {
                    **left_out_item(item),
                    "version": end.version,
                    "reason": "changed",
                    "remark": one_line(reading.ends_why[article.provision]),
                }
            )
    return items


def add_corrected(
    mirror: Path, jurisdiction: str, norm: str, steps: Steps, remarks: Mapping[str, str]
) -> CorrectedNorm:
    """Add the wordings that a correction of errors gives a norm held as first published.

    Nothing is fetched: both publications are read from the evidence store, by
    the hashes the norm's current entry gives. A second run adds nothing.

    Args:
        mirror: the root of the checkout of this repository to write to.
        jurisdiction: the jurisdiction, of which only ES has a format.
        norm: the norm's identifier.
        steps: the evidence store, the checks and the clock.
        remarks: what else the record says of an article, by its level.

    Raises:
        ImportRefusedError: the norm is not held as first published, has no
            one correction to read, or a rule refuses what it would write.
        store.StoreError: the store does not hold a raw copy.
    """
    current = current_entry(mirror, jurisdiction, norm)
    if jurisdiction != "ES" or current is None or current.get("first_published") is not True:
        message = f"{jurisdiction} {norm}: the mirror holds no such norm as first published"
        raise ImportRefusedError(message)
    cut, reading = _correction_of(steps.keep, current)
    unknown = set(remarks) - {each.provision.rsplit("/", 1)[-1] for each in reading.articles}
    if unknown:
        message = f"{reading.norm} does not correct {', '.join(sorted(unknown))}"
        raise ImportRefusedError(message)
    first_day = str(current["in_force_from"])
    new, unchanged = compare(mirror, _corrected_files(mirror, jurisdiction, first_day, reading))
    items = corrected_items(cut.left_out, reading, remarks)
    raw_sha256 = str(current["raw_sha256"])
    latest = latest_cut(mirror, jurisdiction, norm, raw_sha256)
    entries: list[tuple[str, str]] = []
    if latest is None or latest.get("left_out") != items:
        entry: Entry = {
            "jurisdiction": jurisdiction,
            "norm": norm,
            "raw_sha256": raw_sha256,
            "cut_at": steps.clock(),
            "left_out": items,
        }
        entries.append((cut_file(jurisdiction, norm), manifest_files.line(entry)))
    undo = _write(mirror, new, entries)
    problems = steps.check(mirror)
    if problems:
        undo()
        steps.check(mirror)
        message = "\n".join(
            ["the mirror's checks refuse the wordings, so nothing was kept:", *problems]
        )
        raise ImportRefusedError(message)
    return CorrectedNorm(
        reading, tuple(sorted(new)), tuple(sorted(unchanged)), entries[0][0] if entries else None
    )


def corrected_summary(done: CorrectedNorm) -> list[str]:
    """Say what the corrected command did, in lines of text."""
    lines = [f"corrected by {done.reading.norm}, published {done.reading.day}"]
    for article in done.reading.articles:
        lines.append(
            f"  {article.provision}: "
            + ("settled" if article.text is not None else "keeps its marker")
        )
        lines += [f"    {problem}" for problem in article.problems]
    lines.append(f"  new snapshot files: {len(done.new)}; held already: {len(done.unchanged)}")
    lines.append(f"  cut entry: {done.cut_file or 'none, the record says the same already'}")
    return lines


def _remarks(given: list[str]) -> dict[str, str]:
    """Read the command line's remarks, each <level>=<words>.

    Raises:
        ImportRefusedError: one is not of that form.
    """
    remarks: dict[str, str] = {}
    for each in given:
        level, _, words = each.partition("=")
        if not level or not words.strip():
            message = f"--remark {each!r} is not <article>=<words>, such as articulo-20=…"
            raise ImportRefusedError(message)
        remarks[level] = words.strip()
    return remarks


def fetching_steps(keep: store.Store, mirror: Path, *, capture_pages: bool) -> Steps:
    """Build the steps of an import that fetches: within the limits, with a capture if asked.

    Raises:
        fetch.FetchError, capture.CaptureError: the settings are wrong.
    """
    limits = fetch.load_limits(mirror)

    def fetched(source: Source, chosen: Format) -> fetch.Page:
        return fetch.fetch(source.url, source.domains, limits, chosen.accept)

    asked = None
    if capture_pages:
        settings = capture.load_settings(mirror)

        def asked_for(url: str) -> str | None:
            return capture.request_capture(url, settings)

        asked = asked_for
    return Steps(keep, fetched, asked, mirror_checks, related_page=fetching_related(mirror))


def fetching_related(mirror: Path) -> Callable[[Source, str, Format], fetch.Page]:
    """Return what fetches the record of another norm, within the limits, from its own link.

    Raises:
        fetch.FetchError: the settings are wrong.
    """
    limits = fetch.load_limits(mirror)

    def fetched(source: Source, other: str, chosen: Format) -> fetch.Page:
        try:
            url = chosen.norm_url(other)
        except ValueError as error:
            raise ImportRefusedError(str(error)) from error
        return fetch.fetch(url, source.domains, limits, chosen.accept)

    return fetched


def stored_steps(keep: store.Store, mirror: Path) -> Steps:
    """Build the steps of an import that cuts the raw copy the norm's current entry names.

    Nothing is fetched. The page is that raw copy, read back from the evidence
    store, with the entry's url and fetched_at, so the import writes what a
    fetch of the same bytes at the same time writes, and no new norm entry.
    """

    def stored(source: Source, _chosen: Format) -> fetch.Page:
        current = current_entry(mirror, source.jurisdiction, source.norm)
        if current is None:
            message = f"the mirror has no norm entry of {source.norm}, so no raw copy to cut"
            raise ImportRefusedError(message)
        raw_sha256, url, fetched_at = (
            str(current.get(name)) for name in ("raw_sha256", "url", "fetched_at")
        )
        return fetch.Page(url, keep.get(raw_sha256), None, fetched_at)

    def stored_related(source: Source, other: str, _chosen: Format) -> fetch.Page:
        current = current_entry(mirror, source.jurisdiction, source.norm) or {}
        listed = current.get("related")
        for item in listed if isinstance(listed, list) else []:
            if isinstance(item, dict) and item.get("norm") == other:
                raw_sha256, url, fetched_at = (
                    str(item.get(name)) for name in ("raw_sha256", "url", "fetched_at")
                )
                return fetch.Page(url, keep.get(raw_sha256), None, fetched_at)
        message = (
            f"the current entry of {source.norm} lists no record of {other}, "
            f"so its raw copy cannot be cut from the store"
        )
        raise ImportRefusedError(message)

    return Steps(keep, stored, None, mirror_checks, related_page=stored_related)


def _steps(arguments: argparse.Namespace, mirror: Path) -> Steps:
    """Build the steps a command line asks for."""
    keep = evidence.open_store(arguments.store, mirror, os.environ)
    if arguments.stored:
        if arguments.raw is not None or arguments.fetched_at is not None or arguments.capture:
            message = "--stored cannot go with --raw, --fetched-at or --capture"
            raise ImportRefusedError(message)
        return stored_steps(keep, mirror)
    if arguments.raw is not None:
        if arguments.capture or arguments.fetched_at is None:
            message = "--raw needs --fetched-at, and cannot go with --capture"
            raise ImportRefusedError(message)
        if not layout.is_time(arguments.fetched_at):
            message = f"--fetched-at '{arguments.fetched_at}' is not YYYY-MM-DDTHH:MM:SSZ"
            raise ImportRefusedError(message)
        data = arguments.raw.read_bytes()
        fetched_at = str(arguments.fetched_at)

        def saved(source: Source, _chosen: Format) -> fetch.Page:
            return fetch.Page(source.url, data, None, fetched_at)

        return Steps(keep, saved, None, mirror_checks, related_page=fetching_related(mirror))
    return fetching_steps(keep, mirror, capture_pages=arguments.capture)


def deadline(minutes: float | None) -> Callable[[], bool]:
    """Return what says that a number of minutes from now have passed; never, without a number."""
    if minutes is None:
        return lambda: False
    end = time.monotonic() + 60 * minutes
    return lambda: time.monotonic() >= end


def _collection(arguments: argparse.Namespace) -> int:
    """Record a batch of a collection's norms, as the command line asks."""
    if arguments.limit < 1:
        message = f"--limit {arguments.limit}: a batch fetches at least one norm"
        raise ImportRefusedError(message)
    chosen = ADAPTERS.get(arguments.jurisdiction)
    if chosen is None:
        message = f"no publisher format is written for {arguments.jurisdiction}"
        raise ImportRefusedError(message)
    mirror = arguments.mirror.resolve()
    keep = evidence.open_store(arguments.store, mirror, os.environ)
    entry = registry.load(arguments.laws, arguments.jurisdiction)
    listed = list_norms(entry, chosen, fetch.load_limits(mirror))
    # The open branches are listed before main is fetched: a batch merged in
    # between is then held by its branch or by the files it changed on main.
    branches = open_branches(mirror, arguments.remote)
    moved = moved_norm_files(mirror, arguments.remote, arguments.jurisdiction)
    order = Order(
        arguments.jurisdiction,
        tuple(listed),
        frozenset(collection.held_shards(branches, arguments.jurisdiction) | moved),
        arguments.limit,
        deadline(arguments.minutes),
    )
    steps = fetching_steps(keep, mirror, capture_pages=False)
    print("\n".join(collected_summary(collect(order, mirror, arguments.laws, steps))))
    return 0


def _from_store(arguments: argparse.Namespace) -> list[str]:
    """Run a command that reads stored raw copies of norms held: notes or corrected."""
    mirror = arguments.mirror.resolve()
    keep = evidence.open_store(arguments.store, mirror, os.environ)
    if arguments.command == "notes":
        return noted_summary(record_notes(mirror, arguments.jurisdiction, keep, mirror_checks, now))
    steps = stored_steps(keep, mirror)
    remarks = _remarks(arguments.remark)
    return corrected_summary(
        add_corrected(mirror, arguments.jurisdiction, arguments.norm, steps, remarks)
    )


def _parser() -> argparse.ArgumentParser:
    """Return the parser of the command line."""
    parser = argparse.ArgumentParser(
        prog="python tools/importer/importer.py", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("import", help="import one norm")
    one.add_argument("jurisdiction", help="the jurisdiction id, such as ES")
    one.add_argument("target", help="an official link, or the norm's identifier")
    one.add_argument("--laws", type=Path, required=True, help="a checkout of open-world-laws")
    one.add_argument("--store", required=True, help="the evidence store: local:<folder> or r2")
    one.add_argument("--capture", action="store_true", help="ask a web archive for a capture")
    one.add_argument("--requested-by", help="the GitHub account that asked for the import")
    one.add_argument(
        "--requested-by-id",
        type=int,
        help="that account's numeric id, as its request gave it; required with --requested-by",
    )
    one.add_argument(
        "--raw",
        type=Path,
        help="cut a raw copy saved earlier instead of fetching; the records of other norms "
        "that a first publication's cut reads are fetched",
    )
    one.add_argument("--fetched-at", help="with --raw: when it was fetched, YYYY-MM-DDTHH:MM:SSZ")
    one.add_argument(
        "--stored",
        action="store_true",
        help="cut the raw copy the norm's current entry names, from the store, without fetching",
    )
    one.add_argument("--mirror", type=Path, default=ROOT, help="the checkout to write to")
    every = commands.add_parser("norms", help="list every norm of a jurisdiction's collection")
    every.add_argument("jurisdiction", help="the jurisdiction id, such as ES")
    every.add_argument("--laws", type=Path, required=True, help="a checkout of open-world-laws")
    many = commands.add_parser(
        "collection", help="record a batch of a collection's norms, without cutting them"
    )
    many.add_argument("jurisdiction", help="the jurisdiction id, such as ES")
    many.add_argument("--laws", type=Path, required=True, help="a checkout of open-world-laws")
    many.add_argument("--store", required=True, help="the evidence store: local:<folder> or r2")
    many.add_argument(
        "--limit", type=int, default=BATCH, help="the most norms to fetch, in whole norm files"
    )
    many.add_argument("--minutes", type=float, help="take no further norm after so many minutes")
    many.add_argument(
        "--remote", default="origin", help="the remote whose branches the batch leaves alone"
    )
    many.add_argument("--mirror", type=Path, default=ROOT, help="the checkout to write to")
    noted = commands.add_parser(
        "notes", help="add the note entries of the wordings held, from their stored raw copies"
    )
    noted.add_argument("jurisdiction", help="the jurisdiction id, such as ES")
    noted.add_argument("--store", required=True, help="the evidence store: local:<folder> or r2")
    noted.add_argument("--mirror", type=Path, default=ROOT, help="the checkout to write to")
    mended = commands.add_parser(
        "corrected", help="add the wordings a correction of errors gives a norm first published"
    )
    mended.add_argument("jurisdiction", help="the jurisdiction id, such as ES")
    mended.add_argument("norm", help="the norm's identifier")
    mended.add_argument("--store", required=True, help="the evidence store: local:<folder> or r2")
    mended.add_argument(
        "--remark",
        action="append",
        default=[],
        help="<article>=<words>: what else the cut entry says of a corrected article",
    )
    mended.add_argument("--mirror", type=Path, default=ROOT, help="the checkout to write to")
    again = commands.add_parser("capture", help="ask again for a capture of a raw copy's page")
    again.add_argument("jurisdiction", help="the jurisdiction id, such as ES")
    again.add_argument("raw_sha256", help="the raw copy, as its norm entry names it")
    again.add_argument("--mirror", type=Path, default=ROOT, help="the checkout to write to")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run a command and return the exit status."""
    arguments = _parser().parse_args(argv)
    try:
        if arguments.command == "capture":
            mirror = arguments.mirror.resolve()
            settings = capture.load_settings(mirror)

            def asked_for(url: str) -> str | None:
                return capture.request_capture(url, settings)

            recorded = recapture(
                mirror, arguments.jurisdiction, arguments.raw_sha256, asked_for, mirror_checks
            )
            print(manifest_files.line(recorded), end="")
            return 0
        if arguments.command == "collection":
            return _collection(arguments)
        if arguments.command in ("notes", "corrected"):
            print("\n".join(_from_store(arguments)))
            return 0
        if arguments.command == "norms":
            chosen = ADAPTERS.get(arguments.jurisdiction)
            if chosen is None:
                message = f"no publisher format is written for {arguments.jurisdiction}"
                raise ImportRefusedError(message)
            entry = registry.load(arguments.laws, arguments.jurisdiction)
            listed = list_norms(entry, chosen, fetch.load_limits(ROOT))
            for item in listed:
                print(f"{item.norm}\t{item.updated_at}" if item.updated_at else item.norm)
            print(f"{len(listed)} norms", file=sys.stderr)
            return 0
        mirror = arguments.mirror.resolve()
        asked = requester_from(arguments.requested_by, arguments.requested_by_id)
        request = Request(arguments.jurisdiction, arguments.target, asked)
        report = import_norm(request, mirror, arguments.laws, _steps(arguments, mirror))
    except (
        ImportRefusedError,
        registry.RegistryError,
        fetch.FetchError,
        capture.CaptureError,
        store.StoreError,
        gitrepo.GitError,
        OSError,
    ) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    print("\n".join(summary(report)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Keep the raw copy of a manual import in the evidence store, taken from its capture.

A person who imports a text by hand takes the raw copy from a web archive's
capture, and holds no key to the evidence store. Once the text is on main, the
raw copy workflow takes the file from that capture again and keeps it: the
capture's original bytes, with a gzip content coding that the archive gives
undone, within the size limit. The digest decides: the run keeps the file only
when its SHA-256 is the raw_sha256 of a snapshot on main whose verification is
manual, or one that the norm entry of such an import names in related, for a
publication of another norm that the person read. It never changes a copy that
the store holds. Where those snapshots link no capture, as an entry in related
never does, a maintainer gives the address of a copy by hand, and the digest
decides before the store is asked anything. job.py runs it, and README.md says
when and how a maintainer starts it.
"""

from __future__ import annotations

import json
import sys
import zlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "store"))

import archives
import fetch
import layout
import store
import warc

FILE = "{file}"
"""What stands in a link to a capture's bytes for the WARC file that holds its record."""
CODINGS = ("gzip", "x-gzip")
"""The content codings that a run undoes, as an archive gives them: gzip, under its two names."""


class RawCopyError(Exception):
    """The raw copy is not kept: main does not name it, or its archive gives another file."""


@dataclass(frozen=True)
class Place:
    """Where an archive that keeps captures in WARC files holds the record of one."""

    file: str
    """The WARC file, by its path in the archive."""
    part: range
    """The positions of the record's bytes in the file."""


@dataclass(frozen=True)
class Capture:
    """The capture that a manual import took its raw copy from."""

    url: str
    """The link to it, as a snapshot gives it in capture_url."""
    bytes_url: str
    """The link to its original bytes, with {file} where its archive keeps them in WARC files."""
    page: str
    """The page's own link."""
    time: str
    """When the archive made it, YYYY-MM-DDTHH:MM:SSZ."""


@dataclass(frozen=True)
class Kept:
    """A raw copy that the evidence store holds at the end of a run, as the run read it back."""

    capture: Capture | None
    """The capture that the import links; None when the run was given an address by hand."""
    related_to: str | None
    """The norm whose entry alone names the raw copy, in related; None when a snapshot names it."""
    source: str | None
    """Where the run took the bytes from; None when the store held the copy already."""
    store: str
    size: int
    raw_sha256: str


def _entries(mirror: Path, kind: str) -> Iterator[dict[str, object]]:
    """Yield the manifest's entries of one kind, snapshots or norms, of every jurisdiction."""
    for path in sorted((mirror / layout.MANIFEST_FOLDER).glob(f"*/{kind}/*.jsonl")):
        yield from map(json.loads, path.read_text(encoding="utf-8").splitlines())


def _named(mirror: Path, raw_sha256: str) -> list[dict[str, object]]:
    """Return the manifest's entries of the manual imports' snapshots that name a raw copy."""
    return [
        entry
        for entry in _entries(mirror, "snapshots")
        if entry["raw_sha256"] == raw_sha256 and entry["verification"] == "manual"
    ]


def _related_to(mirror: Path, raw_sha256: str) -> str:
    """Return the norm of a manual import whose entry names a raw copy in related.

    An entry is of a manual import when a snapshot whose verification is
    manual is of the same norm and was cut from the entry's own raw copy.

    Raises:
        RawCopyError: there is none.
    """
    for norm in _entries(mirror, "norms"):
        related = norm.get("related")
        listed = related if isinstance(related, list) else []
        if not any(record["raw_sha256"] == raw_sha256 for record in listed):
            continue
        cut = _named(mirror, str(norm["raw_sha256"]))
        if any(
            (entry["jurisdiction"], entry["norm"]) == (norm["jurisdiction"], norm["norm"])
            for entry in cut
        ):
            return str(norm["norm"])
    message = (
        f"no snapshot with verification: manual names the raw copy {raw_sha256!r}, "
        "and no norm entry of a manual import names it in related"
    )
    raise RawCopyError(message)


def _check_digest(data: bytes, raw_sha256: str, source: str) -> None:
    """Refuse bytes that are not the raw copy.

    Raises:
        RawCopyError: they have another SHA-256.
    """
    if store.digest(data) != raw_sha256:
        message = (
            f"{source}: the SHA-256 of the file is {store.digest(data)}, "
            f"not {raw_sha256}, so nothing is stored"
        )
        raise RawCopyError(message)


def capture_of(known: Sequence[archives.Archive], link: str, page: str) -> Capture | None:
    """Return the capture of a page that a link names in one of the archives, or None."""
    bytes_url = archives.bytes_link(known, link, page)
    time = archives.capture_time(known, link, page)
    return None if bytes_url is None or time is None else Capture(link, bytes_url, page, time)


def find(mirror: Path, raw_sha256: str) -> Capture:
    """Return the capture that a raw copy was taken from, as the manual import on main names it.

    Raises:
        RawCopyError: no snapshot of a manual import names the raw copy, or
            none of those links a capture in an archive listed for manual
            imports.
    """
    named = _named(mirror, raw_sha256)
    if not named:
        message = (
            f"only the entry of {_related_to(mirror, raw_sha256)} names the raw copy "
            f"{raw_sha256}, in related, which links no capture: give the address of a copy"
        )
        raise RawCopyError(message)
    known = archives.load(mirror)
    for entry in named:
        capture = capture_of(known, str(entry["capture_url"]), str(entry["url"]))
        if capture is not None:
            return capture
    message = (
        f"no snapshot of the raw copy {raw_sha256} links a capture in an archive that "
        f"{archives.SETTINGS_FILE} lists for manual imports"
    )
    raise RawCopyError(message)


def unpack(data: bytes, max_bytes: int, where: str) -> bytes:
    """Return the file that bytes in the gzip content coding hold.

    Args:
        data: the bytes, in the gzip coding.
        max_bytes: the most bytes the file may have.
        where: where the bytes came from, for a message.

    Raises:
        RawCopyError: the bytes are not one whole file in the gzip coding, or
            the file has more than max_bytes bytes.
    """
    gunzip = zlib.decompressobj(wbits=warc.GZIP)
    try:
        unpacked = gunzip.decompress(data, max_bytes + 1)
    except zlib.error as error:
        message = f"{where}: the bytes are not in the gzip coding that the archive gives: {error}"
        raise RawCopyError(message) from error
    if len(unpacked) > max_bytes:
        message = f"{where}: unpacked, the file is larger than the limit of {max_bytes} bytes"
        raise RawCopyError(message)
    if not gunzip.eof or gunzip.unused_data:
        message = f"{where}: the bytes are not one whole file in the gzip coding"
        raise RawCopyError(message)
    return unpacked


def take(
    capture: Capture, place: Place | None, limits: fetch.Limits, opener: fetch.Connect
) -> tuple[str, bytes]:
    """Take the file that a capture holds from its archive, and say where it was.

    The file is the capture's original bytes, with any content coding that
    the archive recorded undone. The Wayback Machine gives a capture made in
    gzip in that coding, which this undoes, within the size limit. Common
    Crawl's crawler undoes the coding before it writes a record, so the
    record's payload is the file.

    Raises:
        RawCopyError: the capture's bytes are in a WARC file and no place was
            given, or they are not and one was; the record there is not of
            that capture, or does not hold the whole page; or the bytes in the
            gzip coding are not one whole file within the size limit.
        fetch.FetchError: the archive does not give what was asked, or gives
            it in a coding other than gzip.
        warc.WarcError: the place given is not that of a capture's record.
    """
    domains = [urlsplit(capture.bytes_url).netloc]
    if FILE not in capture.bytes_url:
        if place is not None:
            message = f"the bytes of {capture.url} are in no WARC file, so give no place in one"
            raise RawCopyError(message)
        taken = replace(limits, codings=CODINGS)
        page = fetch.fetch(capture.bytes_url, domains, taken, None, opener)
        if page.coding is None:
            return page.url, page.data
        source = f"{page.url}, {len(page.data)} bytes in the {page.coding} coding, unpacked"
        return source, unpack(page.data, limits.max_bytes, page.url)
    if place is None:
        message = (
            f"the bytes of {capture.url} are in a WARC file: give the file, and the offset and "
            "the length of the capture's record in it"
        )
        raise RawCopyError(message)
    link = capture.bytes_url.replace(FILE, place.file)
    record = fetch.fetch_part(link, domains, limits, place.part, opener)
    source = f"{link}, {len(place.part)} bytes from byte {place.part.start}"
    held = warc.read(record, limits.max_bytes)
    if (held.page, held.time) != (capture.page, capture.time):
        message = (
            f"{source}: the record is of {held.page} at {held.time}, "
            f"not of {capture.page} at {capture.time}"
        )
        raise RawCopyError(message)
    if held.status != "200" or held.truncated is not None:
        found = f"an answer {held.status}" if held.truncated is None else "a part of the page only"
        message = f"{source}: the record holds {found}"
        raise RawCopyError(message)
    return source, held.payload


def keep(
    mirror: Path,
    raw_sha256: str,
    place: Place | None,
    into: store.Store,
    opener: fetch.Connect = fetch.connect,
) -> Kept:
    """Keep a manual import's raw copy in the evidence store, unless it holds it, and read it back.

    Args:
        mirror: a checkout of main.
        raw_sha256: the raw copy, as the snapshots of the import name it.
        place: where the capture's record is, in an archive that keeps its
            captures in WARC files.
        into: the evidence store.
        opener: opens a connection to a host; tests pass a fake one.

    Raises:
        RawCopyError, fetch.FetchError, warc.WarcError: the raw copy is
            refused, as find and take say, or the file has another SHA-256.
            Nothing is stored.
        store.StoreError: the store cannot keep the copy or give it back.
    """
    capture = find(mirror, raw_sha256)
    source = None
    if not into.has(raw_sha256):
        source, data = take(capture, place, fetch.load_limits(mirror), opener)
        _check_digest(data, raw_sha256, source)
        into.put(data)
    held = into.get(raw_sha256)
    return Kept(capture, None, source, into.name, len(held), store.digest(held))


def keep_from(
    mirror: Path,
    raw_sha256: str,
    address: str,
    into: store.Store,
    opener: fetch.Connect = fetch.connect,
) -> Kept:
    """Keep a raw copy whose snapshots link no capture, from an address given by hand.

    A raw copy that no snapshot names, but that the norm entry of a manual
    import names in related, is kept in the same way, since related never
    links a capture. The address is not trusted, so nothing is asked of the
    store before the bytes are known to be the raw copy. They are not opened
    or unpacked.

    Args:
        mirror: a checkout of main.
        raw_sha256: the raw copy, as the snapshots of the import or its norm
            entry's related name it.
        address: an https link to a copy.
        into: the evidence store.
        opener: opens a connection to a host; tests pass a fake one.

    Raises:
        RawCopyError: no snapshot or norm entry of a manual import names the
            raw copy, a snapshot that does links a capture, or the file has
            another SHA-256.
        fetch.FetchError: the address, or one it redirects to, is not https
            or does not give a file within the limits.
        store.StoreError: the store cannot keep the copy or give it back.
    """
    named = _named(mirror, raw_sha256)
    if any(entry["capture_url"] is not None for entry in named):
        message = f"a snapshot of the raw copy {raw_sha256} links a capture, so give no address"
        raise RawCopyError(message)
    related_to = None if named else _related_to(mirror, raw_sha256)
    page = fetch.fetch(address, None, fetch.load_limits(mirror), None, opener)
    _check_digest(page.data, raw_sha256, page.url)
    source = None
    if not into.has(raw_sha256):
        source = f"{page.url}, an address given by hand"
        into.put(page.data)
    held = into.get(raw_sha256)
    return Kept(None, related_to, source, into.name, len(held), store.digest(held))


def summary(kept: Kept) -> list[str]:
    """Say what a run did, in lines of text."""
    title = "raw copy whose snapshots link no capture"
    nothing = "nothing was stored"
    if kept.related_to is not None:
        title = f"raw copy that the entry of {kept.related_to} names in related"
    if kept.capture is not None:
        title = f"raw copy of the capture {kept.capture.url}"
        nothing = "nothing was fetched or stored"
    if kept.source is None:
        done = [f"  {kept.store} holds it already, so {nothing}"]
    else:
        done = [f"  taken from {kept.source}", f"  stored in {kept.store}"]
    return [
        title,
        *done,
        f"  read back: key {store.object_key(kept.raw_sha256)}, {kept.size} bytes, "
        f"SHA-256 {kept.raw_sha256}",
    ]

"""Take the raw copy of a manual import from a web archive's capture, before the text is cut.

    python tools/importer/manual_copy.py CU
        https://www.gacetaoficial.gob.cu/sites/default/files/goc-2019-ex5_0.pdf
        --capture https://web.archive.org/web/20261015001003/<the same link>
        --laws ../open-world-laws --store local:../evidence

A person imports a text by hand when the import cannot fetch or read its page,
and can take the raw copy from a capture in an archive that tools/import.toml
lists. This checks the page against the registry, takes the file from that
capture and from nowhere else, keeps it in the evidence store, and prints what
the snapshot's front matter says of it. It reads nothing in the file and writes
nothing in the mirror. The import workflow does not use it. README.md gives
every rule.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "store"))

import archives
import evidence
import fetch
import licences
import raw_copy
import registry
import store
import warc

ROOT = Path(__file__).resolve().parents[2]


class ManualCopyError(Exception):
    """The raw copy cannot be taken by the rules."""


@dataclass(frozen=True)
class Request:
    """The page that a person imports a text from, and the capture of it to take."""

    jurisdiction: str
    page: str
    """The publisher's own link to the page, which the snapshot gives in url."""
    capture: str
    """The link to the capture, in a form that tools/import.toml lists."""
    place: raw_copy.Place | None = None
    """Where the capture's record is, in an archive that keeps its captures in WARC files."""


def check(
    request: Request, laws: Path, mirror: Path
) -> tuple[registry.Publisher, raw_copy.Capture]:
    """Return the page's publisher and the capture, both checked without any request.

    Raises:
        ManualCopyError: the page is on no approved domain, its publisher's
            licence is not open, or the link names no capture of the page in a
            listed archive.
        registry.RegistryError, licences.LicenceError, archives.ArchiveError:
            the registry's entry or a setting cannot be read.
    """
    publisher = registry.load(laws, request.jurisdiction).publisher_of(request.page)
    if publisher is None:
        message = (
            f"{request.page}: not on a domain of an approved publisher of {request.jurisdiction}"
        )
        raise ManualCopyError(message)
    licence = licences.load(mirror).get(publisher.licence)
    if licence is None or licence.licence_class != "open":
        message = f"{publisher.name}'s licence {publisher.licence} is not accepted as open"
        raise ManualCopyError(message)
    capture = raw_copy.capture_of(archives.load(mirror), request.capture, request.page)
    if capture is None:
        message = (
            f"{request.capture}: not a link to a capture of {request.page} in an archive that "
            f"{archives.SETTINGS_FILE} lists for manual imports"
        )
        raise ManualCopyError(message)
    return publisher, capture


def take(
    request: Request, laws: Path, mirror: Path, into: store.Store, opener: fetch.Connect
) -> dict[str, object]:
    """Take the raw copy, keep it in the evidence store, and say what the front matter gives of it.

    Args:
        request: the page and its capture.
        laws: a checkout of the main repository, whose registry approves the publishers.
        mirror: a checkout of this repository, with the archives, the limits and the licences.
        into: the evidence store.
        opener: opens a connection to a host; tests pass a fake one.

    Raises:
        ManualCopyError, and the errors of check: the request is refused before
            any request is sent.
        ManualCopyError, fetch.FetchError, raw_copy.RawCopyError, warc.WarcError:
            the archive does not give the capture asked for. Nothing is kept.
        store.StoreError: the store cannot keep the copy or give it back.
    """
    publisher, capture = check(request, laws, mirror)
    source, data = raw_copy.take(capture, request.place, fetch.load_limits(mirror), opener)
    # From a time it has no capture of, the Wayback Machine redirects to another capture.
    if request.place is None and source.partition(", ")[0] != capture.bytes_url:
        message = f"{capture.url}: the archive gave another capture, {source}"
        raise ManualCopyError(message)
    if not data:
        message = f"{capture.url}: the capture is empty"
        raise ManualCopyError(message)
    raw_sha256 = into.put(data)
    held = into.get(raw_sha256)
    return {
        "publisher": publisher.name,
        "url": capture.page,
        "retrieved": capture.time[:10],
        "tier": publisher.tier,
        "licence": publisher.licence,
        "verification": "manual",
        "raw_sha256": raw_sha256,
        "fetched_at": capture.time,
        "capture": "captured",
        "capture_url": capture.url,
        "taken_from": source,
        "bytes": len(held),
        "evidence_key": store.object_key(raw_sha256),
    }


def _place(arguments: argparse.Namespace) -> raw_copy.Place | None:
    """Read the place of a capture's record, which takes all three of its options.

    Raises:
        ManualCopyError: only some are given, or they are no place in a file.
    """
    file, offset, length = arguments.warc_file, arguments.warc_offset, arguments.warc_length
    if file is None and offset is None and length is None:
        return None
    if not file or offset is None or length is None or offset < 0 or length < 1:
        message = "the place of a record is --warc-file, --warc-offset and --warc-length, together"
        raise ManualCopyError(message)
    return raw_copy.Place(file, range(offset, offset + length))


def _parser() -> argparse.ArgumentParser:
    """Return the parser of the command line."""
    parser = argparse.ArgumentParser(
        prog="python tools/importer/manual_copy.py", description=__doc__.splitlines()[0]
    )
    add = parser.add_argument
    add("jurisdiction", help="the jurisdiction id, such as CU")
    add("page", help="the publisher's own link to the page or file")
    add("--capture", required=True, help="the link to the capture, as capture_url gives it")
    add("--warc-file", help="for a capture in Common Crawl, the filename of its record")
    add("--warc-offset", type=int, help="the record's offset in that file, in bytes")
    add("--warc-length", type=int, help="the record's length in that file, in bytes")
    add("--laws", type=Path, required=True, help="a checkout of open-world-laws")
    add("--store", required=True, help="the evidence store: local:<folder> or r2")
    return parser


def main(argv: list[str] | None = None, environ: Mapping[str, str] = os.environ) -> int:
    """Run the command and return the exit status."""
    arguments = _parser().parse_args(argv)
    try:
        request = Request(
            arguments.jurisdiction, arguments.page, arguments.capture, _place(arguments)
        )
        into = evidence.open_store(arguments.store, ROOT, environ)
        taken = take(request, arguments.laws, ROOT, into, fetch.connect)
    except (
        ManualCopyError,
        registry.RegistryError,
        archives.ArchiveError,
        licences.LicenceError,
        fetch.FetchError,
        raw_copy.RawCopyError,
        warc.WarcError,
        store.StoreError,
    ) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(taken, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

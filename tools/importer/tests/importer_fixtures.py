"""What the importer's tests share: the gazette's raw copies, a registry, a site and a mirror."""

from __future__ import annotations

import gzip
import json
import re
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))

import adapter
import boe
import fetch
import licences
import manifest_files
import snapshots
import takedowns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURES = HERE / "fixtures" / "boe"
RETRIEVED = "2026-12-10"
FETCHED_AT = "2026-12-10T08:44:20Z"
NORMS = (
    "BOE-A-1978-31229",
    "BOE-A-2015-11430",
    "BOE-A-2018-16672",
    "BOE-A-2007-5585",
    "DOGC-f-2019-90507",
)
API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada"
STAMP_RE = re.compile(rb"<fecha_actualizacion>([0-9]{8}T[0-9]{6}Z)</fecha_actualizacion>")

ES_ENTRY = """\
schema = "jurisdiction/1"
id = "ES"
name = "Spain"

[[publishers]]
name = "Agencia Estatal Boletín Oficial del Estado"
tier = "official"
domains = ["www.boe.es", "boe.es"]
licence = "es-boe-2024"
"""

ZZ_ENTRY = """\
schema = "jurisdiction/1"
id = "ZZ"
name = "Zedland"

[[publishers]]
name = "Zedland Office of Legislation"
tier = "official"
domains = ["laws.zz.example"]
licence = "cc-by-4.0"
"""


def raw(norm: str) -> bytes:
    """Return the raw copy of a fixture norm, as the gazette served it."""
    return gzip.decompress((FIXTURES / f"{norm}.xml.gz").read_bytes())


ITEMS = HERE / "fixtures" / "boe_item"
"""Items of the gazette, each a norm as the gazette first published it."""
ITEM = "BOE-A-1977-7445"
"""An item whose cut reads the records of two other norms, RECORDS."""
RECORDS = ("BOE-A-1977-9741", "BOE-A-1979-364")


def item(norm: str) -> bytes:
    """Return the raw copy of a fixture item, as the gazette served it."""
    return gzip.decompress((ITEMS / f"{norm}.xml.gz").read_bytes())


def item_link(norm: str) -> str:
    """Return the link the gazette serves an item at."""
    return f"https://www.boe.es/diario_boe/xml.php?id={norm}"


def item_pages(*norms: str) -> dict[str, Response]:
    """Return the fake site's pages of fixture items, by link."""
    return {item_link(norm): Response(body=item(norm)) for norm in norms}


def listing(*norms: str, stamps: Mapping[str, str] | None = None) -> tuple[adapter.Listed, ...]:
    """Return the gazette's list of fixture norms, each with its page's update time or another.

    Args:
        norms: the fixture norms, in the list's order.
        stamps: a time of the gazette's form, such as 20261211T080000Z, for norms
            whose page the list says the agency updated since.
    """
    items = []
    for norm in norms:
        found = STAMP_RE.search(raw(norm))
        given = (stamps or {}).get(norm) or (found[1].decode() if found else "")
        items.append(
            f"<item><identificador>{norm}</identificador>"
            f"<fecha_actualizacion>{given}</fecha_actualizacion></item>"
        )
    page = f"<response><status><code>200</code></status><data>{''.join(items)}</data></response>"
    return tuple(boe.parse_list(page.encode()))


def pages(*norms: str) -> dict[str, Response]:
    """Return the fake site's pages of fixture norms, by link."""
    return {f"{API}/id/{norm}": Response(body=raw(norm)) for norm in norms}


def laws(folder: Path) -> Path:
    """Write a small registry, of Spain and of Zedland, into a folder, and return it."""
    for name, text in (("ES", ES_ENTRY), ("ZZ", ZZ_ENTRY)):
        path = folder / "OWL" / "World" / name / "jurisdiction.toml"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return folder


def mirror(folder: Path) -> Path:
    """Make a mirror in a folder, with the schemas and licences its checks need, and return it."""
    shutil.copytree(ROOT / "schemas", folder / "schemas")
    (folder / "tools").mkdir()
    shutil.copy(ROOT / "tools" / "licences.toml", folder / "tools" / "licences.toml")
    shutil.copy(ROOT / "tools" / "import.toml", folder / "tools" / "import.toml")
    return folder


def files(folder: Path) -> list[str]:
    """Return every file under a folder, relative to it, sorted."""
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def contents(folder: Path) -> dict[str, bytes]:
    """Return the bytes of every file under a folder, by its path relative to it."""
    return {path: (folder / path).read_bytes() for path in files(folder)}


def write_manifest(folder: Path) -> None:
    """Write the manifest of a mirror as its generator does, without git."""
    paths = files(folder)
    listed, _ = takedowns.load(folder, paths)
    checked, _ = snapshots.check_all(folder, paths, {p: t.date for p, t in listed.items()})
    accepted = licences.load(folder)
    norms, _ = manifest_files.read_norm_entries(folder, paths, accepted)
    captures, _ = manifest_files.read_capture_entries(
        folder, paths, manifest_files.raw_copies(checked, norms)
    )
    cuts, _ = manifest_files.read_cut_entries(folder, paths, norms)
    notes, _ = manifest_files.read_note_entries(folder, paths, checked, norms, listed)
    entries = manifest_files.Entries(norms, captures, cuts, notes)
    for path, data in manifest_files.build(checked, entries, accepted).items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def write_entries(folder: Path, *given: Mapping[str, object]) -> None:
    """Write the snapshot entries of Zedland's manifest, each the example with other values."""
    example = ROOT / "schemas" / "examples" / "texts-snapshot-entry.json"
    fields = json.loads(example.read_text(encoding="utf-8"))
    path = folder / "manifest" / "ZZ" / "snapshots" / "00.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps({**fields, **entry}) + "\n" for entry in given), encoding="utf-8"
    )


def write_norms(folder: Path, *given: Mapping[str, object]) -> None:
    """Write the norm entries of Zedland's manifest, each the example with other values."""
    example = ROOT / "schemas" / "examples" / "texts-norm-entry.json"
    fields = json.loads(example.read_text(encoding="utf-8"))
    path = folder / "manifest" / "ZZ" / "norms" / "00.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps({**fields, **entry}) + "\n" for entry in given), encoding="utf-8"
    )


CRAWLED_PAGE = "https://laws.zz.example/acts/2025/7/en"
"""The page that a made-up record of a capture is of, unless told otherwise."""
CRAWLED_AT = "2026-12-09T09:00:00Z"
"""When that capture was made, unless told otherwise."""


def warc_record(  # noqa: PLR0913 - each part of the record that a test changes
    payload: bytes,
    kind: str = "response",
    answer: str = "content-type: application/pdf",
    *,
    page: str = CRAWLED_PAGE,
    time: str = CRAWLED_AT,
    status: int = 200,
    more: str = "",
) -> bytes:
    """Return a made-up record of a capture, in the form in which Common Crawl's files hold one.

    answer holds the fields of the head of the server's answer, after its
    status line, with a line break between each two of them. more holds
    further fields of the record's own head, each ending in a line break.
    """
    block = f"HTTP/1.1 {status} \r\n{answer}\r\n\r\n".encode() + payload
    head = (
        f"WARC/1.0\r\nWARC-Type: {kind}\r\nWARC-Date: {time}\r\n"
        f"WARC-Target-URI: {page}\r\n{more}"
        f"Content-Length: {len(block)}\r\nContent-Type: application/http; msgtype=response\r\n"
        "WARC-Protocol: h2\r\nWARC-Protocol: tls/1.2\r\n\r\n"
    )
    return gzip.compress(head.encode() + block + b"\r\n\r\n")


def check(folder: Path) -> list[str]:
    """Run the mirror's checks of snapshots and of every kind of entry, without git."""
    paths = files(folder)
    listed, problems = takedowns.load(folder, paths)
    checked, found = snapshots.check_all(folder, paths, {p: t.date for p, t in listed.items()})
    problems += found
    norms, found = manifest_files.read_norm_entries(folder, paths, licences.load(folder))
    fetched = manifest_files.raw_copies(checked, norms)
    _, captured = manifest_files.read_capture_entries(folder, paths, fetched)
    _, cut = manifest_files.read_cut_entries(folder, paths, norms)
    _, noted = manifest_files.read_note_entries(folder, paths, checked, norms, listed)
    return problems + found + captured + cut + noted


@dataclass
class Response:
    """A response of the fake site."""

    status: int = 200
    body: bytes = b""
    head: dict[str, str] = field(default_factory=dict)
    sent: int = 0

    def getheader(self, name: str) -> str | None:
        return next((v for k, v in self.head.items() if k.lower() == name.lower()), None)

    def read1(self, n: int = -1, /) -> bytes:
        size = len(self.body) - self.sent if n < 0 else n
        chunk = self.body[self.sent : self.sent + size]
        self.sent += len(chunk)
        return chunk


@dataclass
class Site:
    """A fake web: a response for each link, and a log of every request."""

    pages: Mapping[str, Response]
    requests: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)

    def open(self, host: str, timeout: float) -> Connection:
        del timeout
        return Connection(self, host)


@dataclass
class Connection:
    """A fake connection to one host of a Site."""

    site: Site
    host: str
    url: str = ""

    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        del body
        self.url = f"https://{self.host}{url}"
        self.site.requests.append((method, self.url, dict(headers or {})))

    def getresponse(self) -> Response:
        page = self.site.pages.get(self.url)
        if page is None:
            return Response(404)
        return Response(page.status, page.body, dict(page.head))

    def close(self) -> None:
        pass


LIMITS = fetch.Limits(max_bytes=4 * 1024 * 1024, timeout=60.0, max_redirects=5)

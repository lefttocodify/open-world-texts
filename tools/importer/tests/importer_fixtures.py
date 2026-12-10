"""What the importer's tests share: a registry and a fake site."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))

import fetch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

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


def laws(folder: Path) -> Path:
    """Write a small registry, of Spain and of Zedland, into a folder, and return it."""
    for name, text in (("ES", ES_ENTRY), ("ZZ", ZZ_ENTRY)):
        path = folder / "OWL" / "World" / name / "jurisdiction.toml"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return folder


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

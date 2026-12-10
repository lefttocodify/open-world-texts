"""Read a jurisdiction's approved publishers from the main repository's registry.

The registry is contract jurisdiction/1 of open-world-laws: one file,
OWL/World/<folder>/jurisdiction.toml, for each jurisdiction. The import reads
only the entry's id and its publishers, and checks every link it fetches
against their domains.
"""

from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))

import layout

SCHEMA = "jurisdiction/1"
WORLD = Path("OWL") / "World"
ENTRY_FILE = "jurisdiction.toml"
TIERS = ("official", "secondary")
DOMAIN_RE = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")


class RegistryError(Exception):
    """The registry has no entry for a jurisdiction that the import can use."""


@dataclass(frozen=True)
class Publisher:
    """An approved publisher of a jurisdiction's law, as the registry lists it."""

    name: str
    tier: str
    domains: tuple[str, ...]
    licence: str


@dataclass(frozen=True)
class Entry:
    """What the import reads from a jurisdiction's registry entry."""

    jurisdiction: str
    publishers: tuple[Publisher, ...]

    @property
    def domains(self) -> frozenset[str]:
        """Return every domain of every approved publisher: the list a link must be on."""
        return frozenset(domain for publisher in self.publishers for domain in publisher.domains)

    def publisher_of(self, url: str) -> Publisher | None:
        """Return the approved publisher whose domain a link is on, or None when it is on none."""
        host = host_of(url)
        return next((p for p in self.publishers if host in p.domains), None)


def host_of(url: str) -> str | None:
    """Return the host of an https link, lowercase.

    Returns None for a link that is not https, names a user or a port other
    than 443, or cannot be read.
    """
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username is not None or parts.password is not None:
        return None
    if port not in (None, 443):
        return None
    return parts.hostname or None


def _upper_camel(slug: str) -> str:
    """Write a slug in upper camel case: harbour is Harbour, new-york is NewYork."""
    return "".join(word[:1].upper() + word[1:] for word in slug.split("-"))


def _segment(text: str) -> str:
    """Prefix a folder name that starts with a digit with N, as contract jurisdiction/1 does."""
    return f"N{text}" if text[:1].isdigit() else text


def folder(jurisdiction: str) -> Path:
    """Return a jurisdiction's folder under OWL/World/ in the main repository.

    Codes stay as they are, the hyphen of an ISO 3166-2 code is a folder
    break, slugs are in upper camel case, and a segment that starts with a
    digit gains the prefix N: ES is ES, JP-13 is JP/N13, US-WA/seattle is
    US/WA/Seattle, INT-ohada is INT/Ohada.

    Raises:
        RegistryError: the id is not a jurisdiction id.
    """
    if layout.JURISDICTION_RE.fullmatch(jurisdiction) is None:
        message = f"'{jurisdiction}' is not a jurisdiction id"
        raise RegistryError(message)
    code, _, slug = jurisdiction.partition("/")
    first, _, rest = code.partition("-")
    segments = [first]
    if rest:
        segments.append(_segment(_upper_camel(rest) if first == "INT" else rest))
    if slug:
        segments.append(_segment(_upper_camel(slug)))
    return Path(*segments)


def _publisher(path: Path, index: int, value: object) -> Publisher:
    """Read one approved publisher of an entry.

    Raises:
        RegistryError: it is not as contract jurisdiction/1 describes it.
    """
    where = f"{path}: publishers[{index}]"
    if not isinstance(value, dict):
        message = f"{where} is not a table"
        raise RegistryError(message)
    name, tier, domains, licence = (
        value.get(key) for key in ("name", "tier", "domains", "licence")
    )
    if not isinstance(name, str) or not name:
        message = f"{where} has no name"
        raise RegistryError(message)
    if tier not in TIERS:
        message = f"{where}: tier must be one of {', '.join(TIERS)}"
        raise RegistryError(message)
    if not (
        isinstance(domains, list)
        and domains
        and all(isinstance(domain, str) and DOMAIN_RE.fullmatch(domain) for domain in domains)
    ):
        message = f"{where}: domains must be a list of lowercase domains"
        raise RegistryError(message)
    if not isinstance(licence, str) or not licence:
        message = f"{where} has no licence"
        raise RegistryError(message)
    return Publisher(name, str(tier), tuple(domains), licence)


def load(laws: Path, jurisdiction: str) -> Entry:
    """Read a jurisdiction's entry from a checkout of the main repository.

    Args:
        laws: the root of a checkout of open-world-laws.
        jurisdiction: the jurisdiction id, such as ES.

    Raises:
        RegistryError: the entry is missing, is not contract jurisdiction/1,
            is another jurisdiction's, or lists a publisher wrongly.
    """
    path = laws / WORLD / folder(jurisdiction) / ENTRY_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        message = f"the registry has no entry for {jurisdiction}: {path} does not exist"
        raise RegistryError(message) from error
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        message = f"{path}: {error}"
        raise RegistryError(message) from error
    if data.get("schema") != SCHEMA:
        message = f"{path}: schema is not {SCHEMA}"
        raise RegistryError(message)
    if data.get("id") != jurisdiction:
        message = f"{path}: id is {data.get('id')!r}, not {jurisdiction!r}"
        raise RegistryError(message)
    publishers = data.get("publishers")
    if not isinstance(publishers, list):
        message = f"{path}: publishers is not a list"
        raise RegistryError(message)
    return Entry(
        jurisdiction,
        tuple(_publisher(path, index, value) for index, value in enumerate(publishers)),
    )

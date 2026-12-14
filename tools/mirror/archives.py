"""Read the web archives that a manual import can take its raw copy from, in tools/import.toml.

Each has a form, the link of one of its captures with {time} for the capture's
time, in UTC, as 14 digits, {page} for the page's own link and {crawl} for the
name of one of the archive's crawls, and the form of the link to the capture's
original bytes. schemas/README.md says when a person can take a raw copy from
one. The import itself takes none: it fetches each page from its publisher.
"""

from __future__ import annotations

import re
import tomllib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import layout

SETTINGS_FILE = "tools/import.toml"
FIELDS = ("name", "capture_url", "bytes_url")
PART_RE = re.compile(r"\{([^{}]*)\}")
CRAWL = r"[A-Z0-9]+(?:-[A-Z0-9]+)*"


class ArchiveError(ValueError):
    """A list of archives that cannot be used."""


@dataclass(frozen=True)
class Archive:
    """One web archive, and the forms of the links to its captures and to their original bytes."""

    name: str
    capture_url: str
    bytes_url: str
    """Answers with a capture's original bytes; or, with {file}, with the WARC file, named by its
    path in the archive, one of whose records holds them."""

    def capture_time(self, link: str, page: str) -> str | None:
        """Return when the archive made the capture of a page that a link names.

        In a form with a query, the page's link is percent-encoded, as a value
        of a query is, but for its colons and slashes. Returns None when the
        link does not name a capture of the page in the archive's form.
        """
        given = quote(page, safe=":/") if "?" in self.capture_url else page
        pattern = re.escape(self.capture_url).replace(r"\{crawl\}", CRAWL)
        pattern = pattern.replace(r"\{time\}", "(?P<time>[0-9]{14})", 1)
        pattern = pattern.replace(r"\{time\}", "(?P=time)")
        match = re.fullmatch(pattern.replace(r"\{page\}", re.escape(given)), link)
        return None if match is None else layout.digits_time(match["time"])

    def bytes_link(self, link: str, page: str) -> str | None:
        """Return the link to the original bytes of the capture of a page that a link names.

        The link keeps its {file} where the archive holds the bytes in a WARC
        file. Returns None when the link given does not name a capture of the
        page in the archive's form.
        """
        time = self.capture_time(link, page)
        if time is None:
            return None
        digits = re.sub(r"[^0-9]", "", time)
        return self.bytes_url.replace("{time}", digits).replace("{page}", page)


def load(root: Path) -> list[Archive]:
    """Read the archives listed for manual imports.

    Raises:
        ArchiveError: the file is missing or malformed, or one of an archive's
            forms is not an https link with its parts: {time}, one {page} and
            no other but {crawl} for a capture, and {time} and {page}, or
            {file}, for its bytes.
    """
    try:
        data = tomllib.loads((root / SETTINGS_FILE).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ArchiveError(f"{SETTINGS_FILE}: {error}") from error
    table = data.get("manual")
    entries = table.get("archives") if isinstance(table, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ArchiveError(f"{SETTINGS_FILE}: no [[manual.archives]] tables")
    archives: list[Archive] = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != set(FIELDS):
            raise ArchiveError(f"{SETTINGS_FILE}: an archive has exactly {', '.join(FIELDS)}")
        values = [entry[field] for field in FIELDS]
        if not all(isinstance(value, str) and value for value in values):
            raise ArchiveError(f"{SETTINGS_FILE}: an archive's {', '.join(FIELDS)} are strings")
        name, form, bytes_form = values
        parts = Counter(PART_RE.findall(form))
        if (
            not form.startswith("https://")
            or not parts["time"]
            or parts["page"] != 1
            or set(parts) - {"time", "page", "crawl"}
        ):
            raise ArchiveError(
                f"{SETTINGS_FILE}: capture_url of {name} must be an https link with {{time}}, "
                "one {page} and no other part but {crawl}"
            )
        if not bytes_form.startswith("https://") or set(PART_RE.findall(bytes_form)) not in (
            {"time", "page"},
            {"file"},
        ):
            raise ArchiveError(
                f"{SETTINGS_FILE}: bytes_url of {name} must be an https link with {{time}} and "
                "{page}, or with {file}, and no other part"
            )
        archives.append(Archive(name, form, bytes_form))
    return archives


def capture_time(archives: Iterable[Archive], link: str, page: str) -> str | None:
    """Return when one of the archives made the capture of a page that a link names, or None."""
    times = (archive.capture_time(link, page) for archive in archives)
    return next((time for time in times if time is not None), None)


def bytes_link(archives: Iterable[Archive], link: str, page: str) -> str | None:
    """Return the link to the original bytes of the capture of a page that a link names, or None."""
    links = (archive.bytes_link(link, page) for archive in archives)
    return next((found for found in links if found is not None), None)

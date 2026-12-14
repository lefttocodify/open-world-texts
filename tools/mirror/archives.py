"""Read the web archives that a manual import can take its raw copy from, in tools/import.toml.

Each has a form, the link of one of its captures with {time} for the capture's
time, in UTC, as 14 digits, {page} for the page's own link and {crawl} for the
name of one of the archive's crawls. schemas/README.md says when a person can
take a raw copy from one. The import itself takes none: it fetches each page
from its publisher.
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
PART_RE = re.compile(r"\{([^{}]*)\}")
CRAWL = r"[A-Z0-9]+(?:-[A-Z0-9]+)*"


class ArchiveError(ValueError):
    """A list of archives that cannot be used."""


@dataclass(frozen=True)
class Archive:
    """One web archive, and the form of its captures' links."""

    name: str
    capture_url: str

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


def load(root: Path) -> list[Archive]:
    """Read the archives listed for manual imports.

    Raises:
        ArchiveError: the file is missing or malformed, or an archive's form
            is not an https link with {time}, one {page} and no part but those
            and {crawl}.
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
        if not isinstance(entry, dict) or set(entry) != {"name", "capture_url"}:
            raise ArchiveError(f"{SETTINGS_FILE}: an archive has exactly name and capture_url")
        name, form = entry["name"], entry["capture_url"]
        if not (isinstance(name, str) and name and isinstance(form, str)):
            raise ArchiveError(f"{SETTINGS_FILE}: an archive's name and capture_url are strings")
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
        archives.append(Archive(name, form))
    return archives


def capture_time(archives: Iterable[Archive], link: str, page: str) -> str | None:
    """Return when one of the archives made the capture of a page that a link names, or None."""
    times = (archive.capture_time(link, page) for archive in archives)
    return next((time for time in times if time is not None), None)

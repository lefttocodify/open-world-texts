"""Ask a public web archive for a capture of a fetched page, as a second copy of it.

A capture is never needed for an import to go on. When the archive makes
none, the snapshot says capture: failed, and a capture made later is
recorded as a capture entry.
"""

from __future__ import annotations

import http.client
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))

import fetch
import layout

TIMESTAMP_RE = re.compile(r"[0-9]{14}/https?://.+")
STAMP_RE = re.compile(r"/([0-9]{4})([0-9]{2})([0-9]{2})([0-9]{2})([0-9]{2})([0-9]{2})/https?://")


class CaptureError(Exception):
    """The capture settings are missing or wrong."""


@dataclass(frozen=True)
class Settings:
    """Where the import asks for a capture, and what a capture's link looks like."""

    save_url: str
    """A page's link is added to this to ask for a capture of the page."""
    capture_prefix: str
    """Every capture's link starts with this, then a 14-digit time and the page's link."""
    timeout: float
    """The longest the import waits for the archive, in seconds."""


def load_settings(root: Path) -> Settings:
    """Read the [capture] table of the import's settings.

    Raises:
        CaptureError: the file is missing, or the table is not as README.md says.
    """
    path = root / fetch.SETTINGS
    try:
        with path.open("rb") as handle:
            table = tomllib.load(handle).get("capture")
    except (OSError, tomllib.TOMLDecodeError) as error:
        message = f"{fetch.SETTINGS}: {error}"
        raise CaptureError(message) from error
    if not isinstance(table, dict) or set(table) != {"save_url", "capture_prefix", "timeout"}:
        message = f"{fetch.SETTINGS}: [capture] must hold save_url, capture_prefix and timeout"
        raise CaptureError(message)
    save_url, prefix, timeout = table["save_url"], table["capture_prefix"], table["timeout"]
    if not all(
        isinstance(value, str) and value.startswith("https://") for value in (save_url, prefix)
    ):
        message = f"{fetch.SETTINGS}: save_url and capture_prefix must be https links"
        raise CaptureError(message)
    if type(timeout) is not int or timeout <= 0:
        message = f"{fetch.SETTINGS}: timeout must be a positive whole number of seconds"
        raise CaptureError(message)
    return Settings(save_url, prefix, float(timeout))


def time_of(link: str) -> str | None:
    """Return when an archive made a capture, from the 14-digit timestamp in its link.

    The link is the archive's, such as
    https://web.archive.org/web/20261210084420/<page>, whose capture was made
    at 2026-12-10T08:44:20Z. Returns None when the link has no such timestamp.
    """
    match = STAMP_RE.search(link)
    if match is None:
        return None
    year, month, day, hour, minute, second = match.groups()
    time = f"{year}-{month}-{day}T{hour}:{minute}:{second}Z"
    return time if layout.is_time(time) else None


def request_capture(
    url: str, settings: Settings, opener: fetch.Connect = fetch.connect
) -> str | None:
    """Ask the archive to capture a page, and return the link of the capture it made.

    Returns None when the archive cannot be reached, answers with an error,
    or names no capture of the page. A failure is never raised: the import
    records it as capture: failed.
    """
    request = settings.save_url + url
    parts = urlsplit(request)
    if not parts.hostname:
        return None
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    try:
        connection = opener(parts.hostname, settings.timeout)
        try:
            connection.request("GET", target)
            response = connection.getresponse()
            location = response.getheader("Content-Location") or response.getheader("Location")
        finally:
            connection.close()
    except (OSError, http.client.HTTPException):
        return None
    if not location:
        return None
    link = urljoin(request, location.strip())
    if not link.startswith(settings.capture_prefix):
        return None
    if TIMESTAMP_RE.fullmatch(link.removeprefix(settings.capture_prefix)) is None:
        return None
    return link

"""Fetch a page from an approved publisher, within limits, and keep its bytes as they came.

Every link, the first and each one a redirect leads to, must be https and on
the jurisdiction's list of approved domains. A response larger than the size
limit, a fetch that takes longer than the time limit, a body cut short and a
compressed body are refused, so the bytes kept are always the page itself. A
part of a file is fetched by the same rules. Only a caller that undoes a
content coding takes a body in it, as the raw copy workflow does with an
archive's capture in gzip; and only that workflow, which knows the digest of
the file it wants, takes a link on any domain.
"""

from __future__ import annotations

import http.client
import ssl
import time
import tomllib
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urljoin, urlsplit

import registry

SETTINGS = Path("tools/import.toml")
"""The import's settings, relative to the repository's root."""

REDIRECTS = frozenset({301, 302, 303, 307, 308})
CHUNK = 64 * 1024
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class FetchError(Exception):
    """A page that cannot be fetched within the rules."""


@dataclass(frozen=True)
class Limits:
    """How far a fetch may go."""

    max_bytes: int
    """The largest body kept, in bytes."""
    timeout: float
    """The longest a fetch may take, in seconds, redirects included."""
    max_redirects: int
    """The most redirects followed."""
    codings: tuple[str, ...] = ()
    """The content codings, lowercase, in which a body is taken as it comes, for a caller that
    undoes them, as the raw copy workflow does with an archive's capture. A fetch from a publisher
    takes none, so a body in any coding is refused."""


def load_limits(root: Path) -> Limits:
    """Read the [fetch] table of the import's settings.

    Raises:
        FetchError: the file is missing, or the table does not hold three
            positive whole numbers, max_bytes, timeout and max_redirects.
    """
    path = root / SETTINGS
    try:
        with path.open("rb") as handle:
            table = tomllib.load(handle).get("fetch")
    except (OSError, tomllib.TOMLDecodeError) as error:
        message = f"{SETTINGS}: {error}"
        raise FetchError(message) from error
    names = ("max_bytes", "timeout", "max_redirects")
    if not (
        isinstance(table, dict)
        and set(table) == set(names)
        and all(type(table[name]) is int and table[name] > 0 for name in names)
    ):
        message = f"{SETTINGS}: [fetch] must hold {', '.join(names)}, each a positive whole number"
        raise FetchError(message)
    return Limits(table["max_bytes"], float(table["timeout"]), table["max_redirects"])


@dataclass(frozen=True)
class Page:
    """A fetched page."""

    url: str
    """The link the bytes came from, after any redirect."""
    data: bytes
    """The body, byte for byte as the publisher sent it."""
    content_type: str | None
    fetched_at: str
    """When the body was received, in UTC, written YYYY-MM-DDTHH:MM:SSZ."""
    coding: str | None = None
    """The content coding the body came in, lowercase, which the caller undoes; None for none."""


class Response(Protocol):
    """The part of an HTTP response a fetch reads."""

    status: int

    def getheader(self, name: str) -> str | None:
        """Return a field of the response's head, or None."""
        ...

    def read1(self, n: int = -1, /) -> bytes:
        """Return at most n bytes of the body, as soon as any arrive; empty at its end."""
        ...


class Connection(Protocol):
    """The part of an HTTP connection a fetch uses."""

    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: Mapping[str, str] = ...,
    ) -> None:
        """Send a request."""
        ...

    def getresponse(self) -> Response:
        """Wait for the response."""
        ...

    def close(self) -> None:
        """Close the connection."""
        ...


Connect = Callable[[str, float], Connection]


def connect(host: str, timeout: float) -> Connection:
    """Open an HTTPS connection that checks the server's certificate."""
    return http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())


def now() -> datetime:
    """Return the current time in UTC."""
    return datetime.now(UTC)


def _coding(response: Response, url: str, codings: Collection[str]) -> str | None:
    """Return the content coding of a response's body, lowercase, or None when it has none.

    Raises:
        FetchError: the body is in a coding that is not one of codings, so it
            is not the page as published.
    """
    encoding = response.getheader("Content-Encoding")
    if encoding is None or encoding in ("", "identity"):
        return None
    coding = encoding.strip().lower()
    if coding not in codings:
        message = f"{url}: the body is compressed ({encoding}), so it is not the page as published"
        raise FetchError(message)
    return coding


def _body(response: Response, url: str, limits: Limits, deadline: float) -> bytes:
    """Read a response's body, refusing one over the limit, past the deadline or cut short."""
    declared = (response.getheader("Content-Length") or "").strip()
    length = int(declared) if declared.isdecimal() else 0
    if length > limits.max_bytes:
        message = f"{url}: the page has {length} bytes, over the limit of {limits.max_bytes}"
        raise FetchError(message)
    chunks: list[bytes] = []
    size = 0
    while chunk := response.read1(CHUNK):
        size += len(chunk)
        if size > limits.max_bytes:
            message = f"{url}: the page is larger than the limit of {limits.max_bytes} bytes"
            raise FetchError(message)
        if time.monotonic() > deadline:
            message = f"{url}: the fetch took longer than {limits.timeout:g} seconds"
            raise FetchError(message)
        chunks.append(chunk)
    # http.client's read1 ends without an error where the connection closes early.
    if size < length:
        message = f"{url}: the body was cut short: {size} bytes came of {length}"
        raise FetchError(message)
    return b"".join(chunks)


def fetch(
    url: str,
    domains: Collection[str] | None,
    limits: Limits,
    accept: str | None = None,
    opener: Connect = connect,
) -> Page:
    """Fetch a page whose link, and every link it redirects to, is on a list of domains.

    Args:
        url: the https link to fetch.
        domains: the approved domains, lowercase; None takes any https link, for a caller
            that knows the digest of the bytes it wants, as the raw copy workflow does.
        limits: how large and how slow the fetch may be, how many redirects
            it follows, and the content codings in which it takes a body.
        accept: the media type to ask for, when the publisher serves several.
        opener: opens a connection to a host; tests pass a fake one.

    Raises:
        FetchError: a link is not https or is off the list, the publisher
            answers with an error, a limit is passed, or the body is in a
            coding that the limits do not take.
    """
    return _get(url, domains, limits, {"Accept": accept} if accept else {}, opener)


def fetch_part(
    url: str,
    domains: Collection[str],
    limits: Limits,
    part: range,
    opener: Connect = connect,
) -> bytes:
    """Fetch a part of a file, by the rules of fetch: the bytes at the positions of a range.

    Raises:
        FetchError: as for fetch, or the answer is not that part.
    """
    headers = {"Range": f"bytes={part.start}-{part.stop - 1}"}
    data = _get(url, domains, limits, headers, opener).data
    if len(data) != len(part):
        message = f"{url}: {len(data)} bytes came of the {len(part)} from byte {part.start}"
        raise FetchError(message)
    return data


def _get(
    url: str,
    domains: Collection[str] | None,
    limits: Limits,
    headers: Mapping[str, str],
    opener: Connect,
) -> Page:
    """Send a GET request, follow its redirects, and return what comes, as fetch says."""
    wanted = http.HTTPStatus.PARTIAL_CONTENT if "Range" in headers else http.HTTPStatus.OK
    deadline = time.monotonic() + limits.timeout
    current = url
    for _ in range(limits.max_redirects + 1):
        host = registry.host_of(current)
        if host is None or (domains is not None and host not in domains):
            approved = (
                "" if domains is None else f" on an approved domain ({', '.join(sorted(domains))})"
            )
            message = f"{current}: not an https link{approved}"
            raise FetchError(message)
        parts = urlsplit(current)
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        try:
            connection = opener(host, limits.timeout)
        except OSError as error:
            message = f"{current}: {error}"
            raise FetchError(message) from error
        try:
            connection.request("GET", target, headers=headers)
            response = connection.getresponse()
            if response.status in REDIRECTS:
                location = response.getheader("Location")
                if not location:
                    message = f"{current}: a redirect that says nowhere to go"
                    raise FetchError(message)
                current = urljoin(current, location.strip())
                continue
            if response.status != wanted:
                message = f"{current}: the site answered {response.status}"
                raise FetchError(message)
            coding = _coding(response, current, limits.codings)
            data = _body(response, current, limits, deadline)
            return Page(
                current,
                data,
                response.getheader("Content-Type"),
                now().strftime(TIME_FORMAT),
                coding,
            )
        except (OSError, http.client.HTTPException) as error:
            message = f"{current}: {error}"
            raise FetchError(message) from error
        finally:
            connection.close()
    message = f"{url}: more than {limits.max_redirects} redirects"
    raise FetchError(message)

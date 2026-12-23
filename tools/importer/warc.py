"""Read a capture's original bytes out of its record in a WARC file.

WARC, ISO 28500, is the form in which web archives such as Common Crawl keep
what they captured. A file holds one record after another, each compressed on
its own with gzip, so that the bytes of one record can be fetched and read
alone. The record of a capture, of type response, holds the answer of the
page's server: its head, an empty line, and its body. The body is the payload:
the original bytes of the page.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass

GZIP = 31
"""What tells zlib that the data is in the form of gzip."""
END = b"\r\n\r\n"
"""The end of a head, the record's own or the one of the answer in it, and of a whole record."""


class WarcError(ValueError):
    """Bytes that are not one whole record of a capture."""


@dataclass(frozen=True)
class Record:
    """What the record of a capture says of it, and the payload it holds."""

    page: str | None
    """The page's link, as the record gives it."""
    time: str | None
    """When the capture was made, as the record gives it: YYYY-MM-DDTHH:MM:SSZ."""
    status: str
    """The status that the page's server answered with, such as 200."""
    truncated: str | None
    """Why the crawler kept a part of the answer only, such as length; None when it kept all."""
    payload: bytes


def read(data: bytes, max_bytes: int) -> Record:
    """Return the one record of a capture that some bytes of a WARC file hold.

    Args:
        data: the record as the file holds it, compressed.
        max_bytes: the most bytes the record may have once decompressed.

    Raises:
        WarcError: the bytes are not one whole record of type response.
    """
    gunzip = zlib.decompressobj(wbits=GZIP)
    try:
        record = gunzip.decompress(data, max_bytes)
    except zlib.error as error:
        message = f"not a record compressed with gzip: {error}"
        raise WarcError(message) from error
    if not gunzip.eof or gunzip.unused_data:
        message = f"not one whole record compressed with gzip, of at most {max_bytes} bytes"
        raise WarcError(message)
    head, _, rest = record.partition(END)
    version, *lines = head.decode("utf-8", "replace").split("\r\n")
    pairs = (line.partition(":") for line in lines)
    fields = {name.lower(): value.strip() for name, _, value in pairs}
    length = fields.get("content-length", "")
    if not (version.startswith("WARC/") and length.isdecimal() and rest[int(length) :] == END):
        message = "not one whole WARC record"
        raise WarcError(message)
    answer, end, body = rest[: int(length)].partition(END)
    if fields.get("warc-type") != "response" or not end:
        message = f"a WARC record of type {fields.get('warc-type')}, with no server's answer in it"
        raise WarcError(message)
    _, _, status = answer.partition(b"\r\n")[0].partition(b" ")
    return Record(
        fields.get("warc-target-uri"),
        fields.get("warc-date"),
        status[:3].decode("ascii", "replace"),
        fields.get("warc-truncated"),
        body,
    )

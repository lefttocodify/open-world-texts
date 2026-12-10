"""Text normalisation, version 1: the stored form of a text, and the form quotes are matched in.

The specification is README.md, beside this file. This module follows it step
by step, and the test vectors in tests/vectors/ hold what it must give. The
same input always gives the same bytes.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

VERSION = 1
UNICODE_VERSION = "15.0.0"
"""The Unicode version of the NFC tables: the one Python 3.12 carries."""

BOM = "\ufeff"
WHITE_SPACE = frozenset(
    map(
        chr,
        [
            *range(0x09, 0x0E),
            0x20,
            0x85,
            0xA0,
            0x1680,
            *range(0x2000, 0x200B),
            0x2028,
            0x2029,
            0x202F,
            0x205F,
            0x3000,
        ],
    )
)
"""The 25 characters with the Unicode property White_Space."""

BLANK = WHITE_SPACE | frozenset(map(chr, range(0x1C, 0x20)))
"""The characters a text may hold and still be empty: those Python's str.isspace accepts."""

WHITE_SPACE_RUN_RE = re.compile("[" + "".join(sorted(WHITE_SPACE)) + "]+")


class NormalisationError(ValueError):
    """A text that has no stored form, or tables that are not the pinned ones."""


def _check_tables() -> None:
    """Refuse to run on Unicode tables other than the pinned ones.

    Raises:
        NormalisationError: this Python carries another Unicode version.
    """
    if unicodedata.unidata_version != UNICODE_VERSION:
        message = (
            f"normalisation version {VERSION} uses the Unicode {UNICODE_VERSION} tables, "
            f"and this Python has {unicodedata.unidata_version}; run it with Python 3.12"
        )
        raise NormalisationError(message)


def _composed(text: str) -> str:
    """Apply the first three steps: byte-order marks at the start, line ends, NFC.

    Raises:
        NormalisationError: the text holds a surrogate, or the Unicode tables
            are not the pinned ones.
    """
    _check_tables()
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as error:
        message = "the text holds a surrogate code point, which UTF-8 cannot encode"
        raise NormalisationError(message) from error
    text = text.lstrip(BOM)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", text)


def normalise(text: str) -> str:
    """Return the stored form of a text.

    The steps of README.md, in order: drop the byte-order marks at the start;
    make every carriage return a line feed; apply NFC; drop spaces and tabs at
    the end of each line; end with exactly one line feed.

    Raises:
        NormalisationError: the text is empty, holds a surrogate, or the
            Unicode tables are not the pinned ones.
    """
    lines = [line.rstrip(" \t") for line in _composed(text).split("\n")]
    stored = "\n".join(lines).rstrip("\n") + "\n"
    if all(character in BLANK for character in stored):
        message = "the text is empty"
        raise NormalisationError(message)
    return stored


def stored_bytes(text: str) -> bytes:
    """Return the bytes a snapshot stores for a text: its stored form in UTF-8.

    Raises:
        NormalisationError: the text has no stored form.
    """
    return normalise(text).encode("utf-8")


def text_sha256(text: str) -> str:
    """Return the SHA-256 of a text's stored bytes, as 64 lowercase hexadecimal characters.

    Raises:
        NormalisationError: the text has no stored form.
    """
    return hashlib.sha256(stored_bytes(text)).hexdigest()


def is_stored_form(data: bytes) -> bool:
    """Say whether bytes are a stored text already, so that normalising leaves them as they are."""
    try:
        return stored_bytes(data.decode("utf-8")) == data
    except (UnicodeDecodeError, NormalisationError):
        return False


def match_form(text: str) -> str:
    """Return a text in the form quotes are matched in.

    The text loses its byte-order marks at the start and is put in NFC, as
    for storing; then every run of white space becomes one space, and none is
    left at either end. A text of white space only gives the empty string.

    Raises:
        NormalisationError: the text holds a surrogate, or the Unicode tables
            are not the pinned ones.
    """
    return WHITE_SPACE_RUN_RE.sub(" ", _composed(text)).strip(" ")


def contains(text: str, quote: str) -> bool:
    """Say whether a quote occurs in a text, comparing both in the form quotes are matched in.

    A quote that is empty in that form occurs nowhere.

    Raises:
        NormalisationError: either holds a surrogate, or the Unicode tables
            are not the pinned ones.
    """
    wanted = match_form(quote)
    return bool(wanted) and wanted in match_form(text)

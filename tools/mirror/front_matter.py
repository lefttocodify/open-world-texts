"""Read and write the front matter of a snapshot file.

A snapshot file is the line "---", the front matter, the line "---", and the
text. The front matter is a strict, flat subset of YAML: one "key: value" line
per field, every field present, in a fixed order, then the optional fields
that a snapshot gives, in their order. Free-text fields are written as JSON
strings; every other value is written bare; an empty value is nothing after
the colon. The rules are in schemas/README.md.
"""

from __future__ import annotations

import enum
import json
import re
import unicodedata
from dataclasses import dataclass

OPEN = b"---\n"
CLOSE = b"\n---\n"
LINE_RE = re.compile(r"(?P<key>[a-z][a-z0-9_]*):(?: (?P<value>.*))?")
INTEGER_RE = re.compile(r"0|[1-9][0-9]*")
BOM = chr(0xFEFF)

type Value = str | bool | int | None


class Kind(enum.Enum):
    """How a field's value is written."""

    BARE = "bare"
    QUOTED = "quoted"
    BOOLEAN = "boolean"
    INTEGER = "integer"


FIELDS: tuple[tuple[str, Kind], ...] = (
    ("provision", Kind.BARE),
    ("version", Kind.BARE),
    ("language", Kind.BARE),
    ("authentic", Kind.BOOLEAN),
    ("gazette", Kind.BARE),
    ("act", Kind.QUOTED),
    ("status", Kind.BARE),
    ("requested_by", Kind.QUOTED),
    ("title", Kind.QUOTED),
    ("publisher", Kind.QUOTED),
    ("url", Kind.BARE),
    ("retrieved", Kind.BARE),
    ("tier", Kind.BARE),
    ("licence", Kind.BARE),
    ("verification", Kind.BARE),
    ("norm", Kind.INTEGER),
    ("extract", Kind.INTEGER),
    ("rank", Kind.BARE),
    ("raw_sha256", Kind.BARE),
    ("fetched_at", Kind.BARE),
    ("capture", Kind.BARE),
    ("capture_url", Kind.BARE),
    ("sha256", Kind.BARE),
)
OPTIONAL: tuple[tuple[str, Kind], ...] = (
    ("first_published", Kind.BOOLEAN),
    ("requested_by_id", Kind.INTEGER),
)
"""Fields that come after every other, in this order, only in a snapshot that gives them:
first_published, in a snapshot cut from a norm as its gazette first published it, and
requested_by_id, in a snapshot that names the account that asked for it."""
KINDS = dict(FIELDS + OPTIONAL)
OPTIONAL_NAMES = tuple(name for name, _ in OPTIONAL)


class FrontMatterError(ValueError):
    """A snapshot file whose front matter cannot be read."""


@dataclass(frozen=True)
class Parts:
    """A snapshot file cut into its front matter and its text."""

    front_matter: bytes
    text: bytes
    text_line: int
    """The line of the file on which the text starts."""


def split(data: bytes) -> Parts:
    """Cut a snapshot file's bytes into the front matter and the text.

    The file opens with the line "---". The front matter runs to the next line
    that is exactly "---", and the text is every byte after that line.

    Raises:
        FrontMatterError: the file does not open with "---", or nothing closes
            the front matter.
    """
    if not data.startswith(OPEN):
        raise FrontMatterError("the file does not start with a line '---'")
    end = data.find(CLOSE, len(OPEN) - 1)
    if end < 0:
        raise FrontMatterError("no line '---' closes the front matter")
    front = data[len(OPEN) : end + 1]
    return Parts(front, data[end + len(CLOSE) :], front.count(b"\n") + 3)


def _quoted(raw: str) -> tuple[Value, str | None]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    if not isinstance(parsed, str):
        return None, "is not written as a JSON string in double quotes"
    standard = json.dumps(parsed, ensure_ascii=False)
    if standard != raw:
        return None, f"is not written the one standard way; write it as {standard}"
    if not parsed:
        return None, "is an empty string; leave nothing after the colon instead"
    return parsed, None


def _boolean(raw: str) -> tuple[Value, str | None]:
    if raw in ("true", "false"):
        return raw == "true", None
    return None, "must be true or false"


def _integer(raw: str) -> tuple[Value, str | None]:
    if INTEGER_RE.fullmatch(raw):
        return int(raw), None
    return None, "must be a whole number written in digits"


def _bare(raw: str) -> tuple[Value, str | None]:
    if raw.startswith('"'):
        return None, "is written bare, without quotes"
    if raw != raw.strip() or not raw.isprintable():
        return None, "has a space at an end, or a character that cannot be printed"
    return raw, None


READERS = {Kind.QUOTED: _quoted, Kind.BOOLEAN: _boolean, Kind.INTEGER: _integer, Kind.BARE: _bare}


def parse(front: bytes) -> tuple[dict[str, Value], list[str]]:
    """Parse front matter into its fields.

    Args:
        front: the front matter's bytes, each line ending in a line feed.

    Returns:
        The fields that could be read, and a list of problems, each naming the
        line of the file it is on. The fields are complete only when the list
        is empty.
    """
    try:
        text = front.decode("utf-8")
    except UnicodeDecodeError:
        return {}, ["line 2: the front matter is not UTF-8"]
    lines = text.split("\n")[:-1]
    fields: dict[str, Value] = {}
    seen: set[str] = set()
    problems: list[str] = []
    for index, line in enumerate(lines):
        number = index + 2
        match = LINE_RE.fullmatch(line)
        if match is None:
            problems.append(f"line {number}: not a line of the form 'key: value' or 'key:'")
            continue
        key = match["key"]
        expected = FIELDS[index][0] if index < len(FIELDS) else _optional(key, lines[index - 1])
        if key not in KINDS:
            problems.append(f"line {number}: '{key}' is not a front matter field")
            continue
        if key in seen:
            problems.append(f"line {number}: '{key}' appears twice")
            continue
        seen.add(key)
        if key != expected:
            wanted = f"'{expected}'" if expected is not None else "no further field"
            problems.append(f"line {number}: expected {wanted} here, found '{key}'")
        raw = match["value"]
        if raw is None:
            fields[key] = None
            continue
        if not raw:
            problems.append(f"line {number}: '{key}' has a space after the colon but no value")
            continue
        value, problem = READERS[KINDS[key]](raw)
        if problem is not None:
            problems.append(f"line {number}: '{key}' {problem}")
            continue
        fields[key] = value
    problems.extend(
        f"line {len(lines) + 2}: '{name}' is missing" for name, _ in FIELDS if name not in seen
    )
    return fields, problems


def _optional(key: str, before: str) -> str | None:
    """Return the field expected on a line after the 23 fields: the next optional one, or None.

    Args:
        key: the line's key, when it is one of the optional fields still to come.
        before: the line before it.
    """
    previous = before.split(":", 1)[0]
    later = (
        OPTIONAL_NAMES[OPTIONAL_NAMES.index(previous) + 1 :]
        if previous in OPTIONAL_NAMES
        else OPTIONAL_NAMES
    )
    if key in later:
        return key
    return later[0] if later else None


def render(fields: dict[str, Value]) -> bytes:
    """Write fields as front matter, the inverse of parse.

    Args:
        fields: a value, or None for empty, for every front matter field; an
            optional field is written only when it is given and not None.

    Raises:
        KeyError: a field is missing.
    """
    lines: list[str] = []
    given = FIELDS + tuple((name, kind) for name, kind in OPTIONAL if fields.get(name) is not None)
    for name, kind in given:
        value = fields[name]
        if value is None:
            lines.append(f"{name}:")
        elif kind is Kind.QUOTED:
            lines.append(f"{name}: {json.dumps(value, ensure_ascii=False)}")
        elif kind is Kind.BOOLEAN:
            lines.append(f"{name}: {'true' if value else 'false'}")
        else:
            lines.append(f"{name}: {value}")
    return "".join(line + "\n" for line in lines).encode("utf-8")


def text_problems(text: bytes, normalisation: int, first_line: int = 1) -> list[str]:
    """Say how a snapshot's text breaks the stored form of its normalisation version.

    Version 1 stores UTF-8 in Unicode NFC, with line feeds only, no byte-order
    mark, no space or tab at the end of a line, and one line feed at the end.
    The normaliser that produces this form belongs to the import; this check
    only tests the result, and never changes the text.

    Args:
        text: the text's bytes.
        normalisation: the version named in the front matter's norm field.
        first_line: the line of the file the text starts on, for messages.
    """
    if normalisation != 1:
        return [f"normalisation version {normalisation} is not defined"]
    try:
        decoded = text.decode("utf-8")
    except UnicodeDecodeError:
        return ["the text is not UTF-8"]
    problems: list[str] = []
    if not decoded.strip():
        problems.append("the text is empty")
    if decoded.startswith(BOM):
        problems.append("the text starts with a byte-order mark")
    if "\r" in decoded:
        problems.append("the text has a carriage return; use line feeds only")
    if not decoded.endswith("\n") or decoded.endswith("\n\n"):
        problems.append("the text does not end with exactly one line feed")
    problems.extend(
        f"line {first_line + index}: ends with a space or a tab"
        for index, line in enumerate(decoded.split("\n"))
        if line.endswith((" ", "\t"))
    )
    if not unicodedata.is_normalized("NFC", decoded):
        problems.append("the text is not in Unicode normal form NFC")
    return problems

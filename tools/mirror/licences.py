"""Read the list of accepted licences from tools/licences.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

LICENCES_FILE = "tools/licences.toml"
CLASSES = ("open", "restricted")


class LicenceError(ValueError):
    """A licences file that cannot be used."""


@dataclass(frozen=True)
class Licence:
    """One accepted licence for law text."""

    licence: str
    name: str
    url: str
    licence_class: str


def load(root: Path) -> dict[str, Licence]:
    """Read the accepted licences, by id.

    Raises:
        LicenceError: the file is missing, malformed, or names an id twice.
    """
    path = root / LICENCES_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise LicenceError(f"{LICENCES_FILE}: {error}") from error
    entries = data.get("licences")
    if not isinstance(entries, list):
        raise LicenceError(f"{LICENCES_FILE}: no [[licences]] tables")
    licences: dict[str, Licence] = {}
    fields = ("licence", "name", "url", "licence_class")
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != set(fields):
            raise LicenceError(f"{LICENCES_FILE}: each licence has exactly {', '.join(fields)}")
        values = [entry[field] for field in fields]
        if not all(isinstance(value, str) and value for value in values):
            raise LicenceError(f"{LICENCES_FILE}: every field of a licence is a non-empty string")
        licence = Licence(*values)
        if licence.licence_class not in CLASSES:
            raise LicenceError(f"{LICENCES_FILE}: class '{licence.licence_class}' is not known")
        if licence.licence in licences:
            raise LicenceError(f"{LICENCES_FILE}: licence '{licence.licence}' appears twice")
        licences[licence.licence] = licence
    return licences

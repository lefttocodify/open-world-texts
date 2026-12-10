"""Read the takedown list: the snapshot files whose text the mirror stopped holding.

takedowns.json, at the top of the repository, lists each takedown with the
file, the day and the reason, oldest first. A file on the list keeps its front
matter, with its link, its version and the hash of its text, and holds no
text. The snapshot check accepts a file with no text only when the list names
it, and the append-only check accepts the change that removes the text only in
the commit that adds the file to the list.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import json_schema
import layout

TAKEDOWNS_FILE = "takedowns.json"
SCHEMA_FILE = "schemas/texts-takedowns.schema.json"


@dataclass(frozen=True)
class Takedown:
    """One snapshot file whose text was taken down: which, when and why."""

    path: str
    date: str
    reason: str


def parse(data: bytes | None) -> list[Takedown]:
    """Read the list from the bytes of takedowns.json, oldest first, without checking it.

    No file is an empty list.

    Raises:
        ValueError: the bytes do not hold a list of takedowns.
    """
    if data is None:
        return []
    try:
        document = json.loads(data.decode("utf-8"))
        return [
            Takedown(str(item["path"]), str(item["date"]), str(item["reason"]))
            for item in document["takedowns"]
        ]
    except (UnicodeDecodeError, KeyError, TypeError) as error:
        message = f"not a list of takedowns ({error})"
        raise ValueError(message) from error


def load(root: Path, paths: Iterable[str]) -> tuple[dict[str, Takedown], list[str]]:
    """Read and check takedowns.json.

    Args:
        root: the repository.
        paths: the repository's files.

    Returns:
        The takedowns that passed, by path, and the problems found.
    """
    target = root / TAKEDOWNS_FILE
    if not target.is_file():
        return {}, []
    try:
        document = json.loads(target.read_bytes().decode("utf-8"))
    except ValueError as error:
        return {}, [f"{TAKEDOWNS_FILE}: not JSON ({error})"]
    validator = json_schema.Validator(json_schema.load(root / SCHEMA_FILE))
    problems = [f"{TAKEDOWNS_FILE}: {problem}" for problem in validator.errors(document)]
    if problems:
        return {}, problems
    present = set(paths)
    listed: dict[str, Takedown] = {}
    for number, item in enumerate(document["takedowns"], start=1):
        takedown = Takedown(item["path"], item["date"], item["reason"])
        where = f"{TAKEDOWNS_FILE}: takedown {number}"
        if takedown.path in listed:
            problems.append(f"{where}: {takedown.path} is already on the list")
        elif takedown.path not in present:
            problems.append(f"{where}: {takedown.path} is not a file of the mirror")
        elif not layout.is_date(takedown.date):
            problems.append(f"{where}: date '{takedown.date}' is not a real date")
        else:
            listed[takedown.path] = takedown
    return listed, problems

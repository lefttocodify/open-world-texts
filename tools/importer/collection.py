"""Which norms of a collection to record, and which batch of them a run takes.

A run of the collection records the norms of a jurisdiction's collection
whose current raw copy the mirror has no norm entry for, without cutting
them. It takes them in batches of whole norm files, so that no two batches
write to the same file of norm entries. README.md, "The collection", gives
the rules in words; importer.py does the recording.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))

import adapter
import layout

SHARDS = tuple(f"{number:02x}" for number in range(256))
"""Every file of norm entries a jurisdiction can have, by its two hexadecimal characters."""

COLLECTION_BRANCH_RE = re.compile(
    r"collection/(?P<folder>[A-Za-z0-9-]+)/(?P<first>[0-9a-f]{2})-(?P<last>[0-9a-f]{2})"
    r"-[0-9]{8}T[0-9]{6}Z"
)
IMPORT_BRANCH_RE = re.compile(
    r"import/(?P<folder>[A-Za-z0-9-]+)/(?P<norm>[A-Za-z0-9-]+)-[0-9a-f]{12}"
)

Entry = Mapping[str, object]


@dataclass(frozen=True)
class Plan:
    """The batch a run takes: whole norm files, in order, and the norms to fetch in them."""

    shards: tuple[str, ...]
    """The norm files of the batch, by their two hexadecimal characters."""
    norms: tuple[str, ...]
    """The norms to fetch, file by file, each file's norms sorted."""
    due: int
    """How many norms of the list are to be fetched, in this batch or a later one."""
    held: int
    """Of those, how many are in norm files that are held, which wait."""


def current_entries(mirror: Path, jurisdiction: str) -> dict[str, Entry]:
    """Return each norm's current entry in a jurisdiction: of its entries, the latest fetched."""
    folder = mirror / layout.MANIFEST_FOLDER / layout.folder_of(jurisdiction) / "norms"
    current: dict[str, Entry] = {}
    for path in sorted(folder.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            entry: dict[str, object] = json.loads(line)
            norm = str(entry.get("norm"))
            known = current.get(norm)
            if known is None or str(entry.get("fetched_at")) > str(known.get("fetched_at")):
                current[norm] = entry
    return current


def norms_with_texts(mirror: Path, jurisdiction: str) -> set[str]:
    """Return the norms of a jurisdiction whose texts the mirror holds, by its snapshot entries."""
    folder = mirror / layout.MANIFEST_FOLDER / layout.folder_of(jurisdiction) / "snapshots"
    norms: set[str] = set()
    for path in sorted(folder.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            entry: dict[str, object] = json.loads(line)
            norms.add(str(entry.get("norm")))
    return norms


def is_due(listed: adapter.Listed, current: Entry | None) -> bool:
    """Say whether a norm on the list is to be fetched.

    It is, unless its current entry shows the same day of the publisher's last
    update as the list does, and was fetched after the time the list gives.
    A norm the list gives no time for is always fetched.
    """
    if current is None or listed.updated_at is None:
        return True
    same_day = listed.updated_at[:10] == current.get("updated")
    return not same_day or listed.updated_at >= str(current.get("fetched_at"))


def held_shards(branches: Iterable[str], jurisdiction: str) -> set[str]:
    """Return the norm files of a jurisdiction that open branches may change.

    A branch of the collection holds the norm files its name gives, from the
    first to the last; a branch of the import holds the norm file of its norm.
    Any other branch holds none.
    """
    folder = layout.folder_of(jurisdiction)
    held: set[str] = set()
    for name in branches:
        batch = COLLECTION_BRANCH_RE.fullmatch(name)
        if batch is not None and batch["folder"] == folder:
            held.update(shard for shard in SHARDS if batch["first"] <= shard <= batch["last"])
        one = IMPORT_BRANCH_RE.fullmatch(name)
        if one is not None and one["folder"] == folder:
            held.add(layout.shard(one["norm"]))
    return held


def plan(
    listed: Iterable[adapter.Listed], current: Mapping[str, Entry], held: set[str], limit: int
) -> Plan:
    """Choose the batch: the first norm files in order, that are not held, with norms to fetch.

    The held files are those open branches may change, as held_shards gives
    them, and those main has changed since the run's checkout. It takes whole
    files while the norms to fetch stay within the limit, and at least one file.
    """
    due: defaultdict[str, list[str]] = defaultdict(list)
    for item in listed:
        if is_due(item, current.get(item.norm)):
            due[layout.shard(item.norm)].append(item.norm)
    shards: list[str] = []
    norms: list[str] = []
    for shard in sorted(due):
        if shard in held:
            continue
        if shards and len(norms) + len(due[shard]) > limit:
            break
        shards.append(shard)
        norms.extend(sorted(due[shard]))
    return Plan(
        tuple(shards),
        tuple(norms),
        sum(len(norms) for norms in due.values()),
        sum(len(due[shard]) for shard in held if shard in due),
    )


def branch_name(jurisdiction: str, shards: Iterable[str], started_at: str) -> str:
    """Return the branch of a batch's pull request, named for the norm files it writes.

    Args:
        jurisdiction: the jurisdiction id.
        shards: the norm files the batch writes, at least one.
        started_at: when the run started, YYYY-MM-DDTHH:MM:SSZ.
    """
    written = sorted(shards)
    stamp = started_at.replace("-", "").replace(":", "")
    return f"collection/{layout.folder_of(jurisdiction)}/{written[0]}-{written[-1]}-{stamp}"

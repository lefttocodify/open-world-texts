"""Build the text mirror's manifest from its snapshot files and its norm entries.

The manifest is manifest.json, which lists every jurisdiction's part with its
hash, and under manifest/ one part per jurisdiction and the files of entries
the parts list. Snapshot entries are generated from the front matter of the
snapshot files. Norm entries have no file of their own: the import adds them
to the norm files, and this module keeps those files in their one standard
form. The same inputs always give the same bytes.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

import json_schema
import layout
import licences
from snapshots import Snapshot

MANIFEST_SCHEMA = "schemas/texts-manifest.schema.json"
PART_SCHEMA = "schemas/texts-manifest-jurisdiction.schema.json"
SNAPSHOT_ENTRY_SCHEMA = "schemas/texts-snapshot-entry.schema.json"
NORM_ENTRY_SCHEMA = "schemas/texts-norm-entry.schema.json"
GENERATED_RE = re.compile(r"manifest/[^/]+\.json|manifest/[^/]+/(?:snapshots|norms)/[^/]+\.jsonl")
NORM_DATES = ("dated", "published", "in_force_from", "ended", "updated")

type Entry = dict[str, object]


def line(entry: Entry) -> str:
    """Write one entry as one line: compact JSON, keys sorted, UTF-8 as is."""
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def document(value: Entry) -> bytes:
    """Write a JSON document: two-space indentation, keys in the order given."""
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def snapshot_entry(snapshot: Snapshot, accepted: dict[str, licences.Licence]) -> Entry:
    """Return the manifest entry for a snapshot file.

    It holds every front matter field. Three are renamed, because "norm" means
    the norm in every contract: act becomes norm, norm becomes normalisation,
    and sha256 becomes text_sha256.
    """
    renamed = {"act": "norm", "norm": "normalisation", "sha256": "text_sha256"}
    entry: Entry = {"path": snapshot.path, "jurisdiction": snapshot.key.jurisdiction}
    for name, value in snapshot.fields.items():
        entry[renamed.get(name, name)] = value
    entry["licence_class"] = accepted[str(snapshot.fields["licence"])].licence_class
    entry["file_sha256"] = snapshot.file_sha256
    return entry


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> Entry:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        message = "a key appears twice"
        raise ValueError(message)
    return dict(pairs)


def _norm_problems(entry: Entry, folder: str, accepted: dict[str, licences.Licence]) -> list[str]:
    """Check what the norm entry schema cannot."""
    problems: list[str] = []
    if entry["jurisdiction"] != layout.jurisdiction_of(folder):
        problems.append(f"jurisdiction '{entry['jurisdiction']}' does not own folder {folder}")
    for name in NORM_DATES:
        value = entry[name]
        if isinstance(value, str) and not layout.is_date(value):
            problems.append(f"{name} '{value}' is not a real date")
    try:
        datetime.datetime.strptime(str(entry["fetched_at"]), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        problems.append(f"fetched_at '{entry['fetched_at']}' is not a real time")
    licence = accepted.get(str(entry["licence"]))
    if licence is None:
        problems.append(f"licence '{entry['licence']}' is not in {licences.LICENCES_FILE}")
    elif licence.licence_class != entry["licence_class"]:
        problems.append(
            f"licence_class is '{entry['licence_class']}' but {licences.LICENCES_FILE} "
            f"gives '{licence.licence_class}'"
        )
    return problems


def read_norm_entries(
    root: Path, paths: Iterable[str], accepted: dict[str, licences.Licence]
) -> tuple[list[Entry], list[str]]:
    """Read and check every norm entry in the norm files.

    Returns:
        The entries that passed, and the problems found, each naming its file
        and line.
    """
    validator = json_schema.Validator(json_schema.load(root / NORM_ENTRY_SCHEMA))
    entries: list[Entry] = []
    problems: list[str] = []
    seen: dict[tuple[object, ...], str] = {}
    for path in sorted(paths):
        match = layout.NORM_FILE_RE.fullmatch(path)
        if match is None:
            continue
        folder = match["folder"]
        if layout.FOLDER_RE.fullmatch(folder) is None:
            problems.append(f"{path}: '{folder}' is not a jurisdiction folder name")
            continue
        try:
            text = (root / path).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            problems.append(f"{path}: not UTF-8")
            continue
        lines = text.split("\n")
        if lines[-1]:
            problems.append(f"{path}: does not end with a line feed")
        for number, raw in enumerate(lines[:-1], start=1):
            where = f"{path}:{number}"
            try:
                entry = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
            except ValueError as error:
                problems.append(f"{where}: not a JSON object on one line ({error})")
                continue
            found = validator.errors(entry)
            if not found and isinstance(entry, dict):
                found = _norm_problems(entry, folder, accepted)
            if found or not isinstance(entry, dict):
                problems += [f"{where}: {problem}" for problem in found]
                continue
            key = (entry["jurisdiction"], entry["norm"], entry["fetched_at"])
            if key in seen:
                problems.append(f"{where}: the same norm and fetch time as {seen[key]}")
                continue
            seen[key] = where
            entries.append(entry)
    return entries, problems


def _entry_files(
    folder: str, kind: str, entries: list[Entry], key: str, order: tuple[str, ...]
) -> dict[str, bytes]:
    """Split entries into files by shard, each sorted, one line per entry."""
    shards: defaultdict[str, list[Entry]] = defaultdict(list)
    for entry in entries:
        shards[layout.shard(str(entry[key]))].append(entry)
    return {
        f"manifest/{folder}/{kind}/{name}.jsonl": "".join(
            line(entry)
            for entry in sorted(shards[name], key=lambda e: tuple(str(e[k]) for k in order))
        ).encode("utf-8")
        for name in sorted(shards)
    }


def _listing(files: dict[str, bytes]) -> list[Entry]:
    return [
        {
            "path": path,
            "file_sha256": hashlib.sha256(data).hexdigest(),
            "entries": data.count(b"\n"),
        }
        for path, data in sorted(files.items())
    ]


def build(
    snapshots: list[Snapshot], norms: list[Entry], accepted: dict[str, licences.Licence]
) -> dict[str, bytes]:
    """Return every manifest file, by path, as the snapshots and norm entries give it."""
    snapshot_entries: defaultdict[str, list[Entry]] = defaultdict(list)
    for snapshot in snapshots:
        snapshot_entries[snapshot.key.jurisdiction].append(snapshot_entry(snapshot, accepted))
    norm_entries: defaultdict[str, list[Entry]] = defaultdict(list)
    for entry in norms:
        norm_entries[str(entry["jurisdiction"])].append(entry)
    files: dict[str, bytes] = {}
    parts: list[Entry] = []
    for jurisdiction in sorted(set(snapshot_entries) | set(norm_entries)):
        folder = layout.folder_of(jurisdiction)
        snapshot_files = _entry_files(
            folder, "snapshots", snapshot_entries[jurisdiction], "provision", ("path",)
        )
        norm_files = _entry_files(
            folder, "norms", norm_entries[jurisdiction], "norm", ("norm", "fetched_at")
        )
        files |= snapshot_files | norm_files
        part = document(
            {
                "schema": "texts-manifest-jurisdiction/1",
                "jurisdiction": jurisdiction,
                "folder": folder,
                "snapshot_files": _listing(snapshot_files),
                "norm_files": _listing(norm_files),
            }
        )
        path = f"manifest/{folder}.json"
        files[path] = part
        parts.append(
            {
                "jurisdiction": jurisdiction,
                "folder": folder,
                "path": path,
                "file_sha256": hashlib.sha256(part).hexdigest(),
                "snapshots": len(snapshot_entries[jurisdiction]),
                "norms": len(norm_entries[jurisdiction]),
            }
        )
    listed = [
        {
            "licence": licence.licence,
            "name": licence.name,
            "url": licence.url,
            "licence_class": licence.licence_class,
        }
        for licence in sorted(accepted.values(), key=lambda licence: licence.licence)
    ]
    files[layout.MANIFEST_FILE] = document(
        {"schema": "texts-manifest/1", "licences": listed, "jurisdictions": parts}
    )
    return files


def self_check(root: Path, files: dict[str, bytes]) -> list[str]:
    """Validate built manifest files against their schemas; a failure is a bug here."""
    validators = {
        name: json_schema.Validator(json_schema.load(root / name))
        for name in (MANIFEST_SCHEMA, PART_SCHEMA, SNAPSHOT_ENTRY_SCHEMA)
    }
    problems: list[str] = []
    for path, data in sorted(files.items()):
        if path == layout.MANIFEST_FILE:
            found = validators[MANIFEST_SCHEMA].errors(json.loads(data))
        elif path.endswith(".json"):
            found = validators[PART_SCHEMA].errors(json.loads(data))
        elif "/snapshots/" in path:
            found = [
                error
                for raw in data.decode("utf-8").split("\n")[:-1]
                for error in validators[SNAPSHOT_ENTRY_SCHEMA].errors(json.loads(raw))
            ]
        else:
            found = []
        problems += [f"{path}: {problem}" for problem in found]
    return problems


def manifest_paths(paths: Iterable[str]) -> list[str]:
    """Return the paths that belong to the manifest."""
    return sorted(
        path for path in paths if path == layout.MANIFEST_FILE or path.startswith("manifest/")
    )


def compare(root: Path, expected: dict[str, bytes], paths: Iterable[str]) -> list[str]:
    """Say how the committed manifest differs from a fresh build."""
    present = manifest_paths(paths)
    problems = [
        f"{path}: missing; run 'python tools/mirror manifest'"
        for path in sorted(expected)
        if path not in present
    ]
    for path in present:
        if path not in expected:
            if GENERATED_RE.fullmatch(path):
                problems.append(
                    f"{path}: not part of the manifest; run 'python tools/mirror manifest'"
                )
            else:
                problems.append(f"{path}: the manifest folder holds only manifest files")
        elif (root / path).read_bytes() != expected[path]:
            problems.append(f"{path}: out of date; run 'python tools/mirror manifest'")
    return problems


def write(root: Path, expected: dict[str, bytes], paths: Iterable[str]) -> list[str]:
    """Bring the manifest on disk in line with a fresh build.

    Returns:
        What was written or removed. Files under manifest/ that the manifest
        does not own are left alone.
    """
    done: list[str] = []
    for path, data in sorted(expected.items()):
        target = root / path
        if not target.is_file() or target.read_bytes() != data:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            done.append(f"wrote {path}")
    for path in manifest_paths(paths):
        if path not in expected and GENERATED_RE.fullmatch(path):
            (root / path).unlink()
            done.append(f"removed {path}")
    return done

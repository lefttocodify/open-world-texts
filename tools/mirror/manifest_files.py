"""Build the text mirror's manifest from its snapshot files and its entries.

The manifest is manifest.json, which lists every jurisdiction's part with its
hash, and under manifest/ one part per jurisdiction and the files of entries
the parts list. Snapshot entries are generated from the front matter of the
snapshot files. Norm entries, capture entries, cut entries and note entries
have no file of their own: the import adds them to the norm files, the
capture files, the cut files and the note files, and this module keeps those
files in their one standard form. The same inputs always give the same bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import json_schema
import layout
import licences
from snapshots import Snapshot

MANIFEST_SCHEMA = "schemas/texts-manifest.schema.json"
PART_SCHEMA = "schemas/texts-manifest-jurisdiction.schema.json"
SNAPSHOT_ENTRY_SCHEMA = "schemas/texts-snapshot-entry.schema.json"
NORM_ENTRY_SCHEMA = "schemas/texts-norm-entry.schema.json"
CAPTURE_ENTRY_SCHEMA = "schemas/texts-capture-entry.schema.json"
CUT_ENTRY_SCHEMA = "schemas/texts-cut-entry.schema.json"
NOTE_ENTRY_SCHEMA = "schemas/texts-note-entry.schema.json"
PART = "texts-manifest-jurisdiction/6"
GENERATED_RE = re.compile(
    r"manifest/[^/]+\.json|manifest/[^/]+/(?:snapshots|norms|captures|cuts|notes)/[^/]+\.jsonl"
)
NORM_DATES = ("dated", "published", "in_force_from", "ended", "updated")

type Entry = dict[str, object]
# When each raw copy was first fetched, by jurisdiction and raw_sha256.
type RawCopies = dict[tuple[str, str], str]


@dataclass(frozen=True)
class Entries:
    """The entries the manifest lists beside the snapshot entries, as read and checked."""

    norms: Iterable[Entry] = ()
    captures: Iterable[Entry] = ()
    cuts: Iterable[Entry] = ()
    notes: Iterable[Entry] = ()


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
    and sha256 becomes text_sha256. Five facts about the file follow: its path,
    its jurisdiction, its licence's class, its hash, and the day its text was
    taken down, if it was.
    """
    renamed = {"act": "norm", "norm": "normalisation", "sha256": "text_sha256"}
    entry: Entry = {"path": snapshot.path, "jurisdiction": snapshot.key.jurisdiction}
    for name, value in snapshot.fields.items():
        entry[renamed.get(name, name)] = value
    entry["licence_class"] = accepted[str(snapshot.fields["licence"])].licence_class
    entry["file_sha256"] = snapshot.file_sha256
    entry["taken_down"] = snapshot.taken_down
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
    if not layout.is_time(str(entry["fetched_at"])):
        problems.append(f"fetched_at '{entry['fetched_at']}' is not a real time")
    related = entry.get("related")
    for other in related if isinstance(related, list) else []:
        fetched_at = other.get("fetched_at") if isinstance(other, dict) else None
        if isinstance(fetched_at, str) and not layout.is_time(fetched_at):
            problems.append(f"related: fetched_at '{fetched_at}' is not a real time")
    licence = accepted.get(str(entry["licence"]))
    if licence is None:
        problems.append(f"licence '{entry['licence']}' is not in {licences.LICENCES_FILE}")
    elif licence.licence_class != entry["licence_class"]:
        problems.append(
            f"licence_class is '{entry['licence_class']}' but {licences.LICENCES_FILE} "
            f"gives '{licence.licence_class}'"
        )
    return problems


def _capture_problems(entry: Entry, folder: str, fetched: RawCopies) -> list[str]:
    """Check what the capture entry schema cannot."""
    problems: list[str] = []
    jurisdiction, raw_sha256 = str(entry["jurisdiction"]), str(entry["raw_sha256"])
    captured_at = str(entry["captured_at"])
    if jurisdiction != layout.jurisdiction_of(folder):
        problems.append(f"jurisdiction '{jurisdiction}' does not own folder {folder}")
    if not layout.is_time(captured_at):
        problems.append(f"captured_at '{captured_at}' is not a real time")
    first = fetched.get((jurisdiction, raw_sha256))
    if first is None:
        problems.append(
            f"raw_sha256 {raw_sha256} is the raw copy of no snapshot or norm entry "
            f"of {jurisdiction}"
        )
    elif captured_at < first:
        problems.append(f"captured_at {captured_at} is before the raw copy was fetched, {first}")
    return problems


def _read_entries(
    root: Path, paths: Iterable[str], pattern: re.Pattern[str], schema: str
) -> tuple[list[tuple[str, str, Entry]], list[str]]:
    """Read every line of the entry files that a pattern matches, against their schema.

    Returns:
        Each entry the schema accepts, with where it is, as <path>:<line>, and
        the folder its file belongs to; and the problems found, each naming its
        file and line.
    """
    validator = json_schema.Validator(json_schema.load(root / schema))
    read: list[tuple[str, str, Entry]] = []
    problems: list[str] = []
    for path in sorted(paths):
        match = pattern.fullmatch(path)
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
            if found or not isinstance(entry, dict):
                problems += [f"{where}: {problem}" for problem in found]
                continue
            read.append((where, folder, entry))
    return read, problems


def read_norm_entries(
    root: Path, paths: Iterable[str], accepted: dict[str, licences.Licence]
) -> tuple[list[Entry], list[str]]:
    """Read and check every norm entry in the norm files.

    Returns:
        The entries that passed, and the problems found, each naming its file
        and line.
    """
    read, problems = _read_entries(root, paths, layout.NORM_FILE_RE, NORM_ENTRY_SCHEMA)
    entries: list[Entry] = []
    seen: dict[tuple[object, ...], str] = {}
    for where, folder, entry in read:
        found = _norm_problems(entry, folder, accepted)
        key = (entry["jurisdiction"], entry["norm"], entry["fetched_at"])
        if not found and key in seen:
            found = [f"the same norm and fetch time as {seen[key]}"]
        if found:
            problems += [f"{where}: {problem}" for problem in found]
            continue
        seen[key] = where
        entries.append(entry)
    return entries, problems


def raw_copies(snapshots: Iterable[Snapshot], norms: Iterable[Entry]) -> RawCopies:
    """Return when each raw copy that a snapshot or a norm entry names was first fetched."""
    named: list[tuple[object, object, object]] = [
        (snapshot.key.jurisdiction, snapshot.fields["raw_sha256"], snapshot.fields["fetched_at"])
        for snapshot in snapshots
    ]
    named += [(entry["jurisdiction"], entry["raw_sha256"], entry["fetched_at"]) for entry in norms]
    fetched: RawCopies = {}
    for jurisdiction, raw_sha256, fetched_at in named:
        if isinstance(raw_sha256, str) and isinstance(fetched_at, str):
            key = (str(jurisdiction), raw_sha256)
            fetched[key] = min(fetched.get(key, fetched_at), fetched_at)
    return fetched


def first_published_problems(snapshots: Iterable[Snapshot], norms: Iterable[Entry]) -> list[str]:
    """Return a problem for each snapshot that gives first_published where its norm entry does not.

    A snapshot cut from a norm as its gazette first published it gives
    first_published, and so does each norm entry that names its raw copy; a
    snapshot cut from any other page gives it nowhere. A snapshot whose raw
    copy no norm entry names is not judged here.
    """
    said: defaultdict[tuple[str, str], set[bool]] = defaultdict(set)
    for entry in norms:
        key = (str(entry["jurisdiction"]), str(entry["raw_sha256"]))
        said[key].add(entry.get("first_published") is True)
    problems: list[str] = []
    for snapshot in snapshots:
        raw_sha256 = snapshot.fields.get("raw_sha256")
        flags = said.get((snapshot.key.jurisdiction, str(raw_sha256)))
        if raw_sha256 is None or not flags:
            continue
        given = snapshot.fields.get("first_published") is True
        if flags != {given}:
            gives = "gives first_published" if given else "does not give first_published"
            problems.append(
                f"{snapshot.path}: {gives}, but a norm entry of its raw copy {raw_sha256} "
                f"{'does not' if given else 'does'}"
            )
    return problems


def read_capture_entries(
    root: Path, paths: Iterable[str], fetched: RawCopies
) -> tuple[list[Entry], list[str]]:
    """Read and check every capture entry in the capture files.

    Args:
        root: the repository.
        paths: the repository's files.
        fetched: the raw copies that snapshots and norm entries name, from raw_copies.

    Returns:
        The entries that passed, and the problems found, each naming its file
        and line.
    """
    read, problems = _read_entries(root, paths, layout.CAPTURE_FILE_RE, CAPTURE_ENTRY_SCHEMA)
    entries: list[Entry] = []
    seen: dict[tuple[object, ...], str] = {}
    for where, folder, entry in read:
        found = _capture_problems(entry, folder, fetched)
        key = (entry["jurisdiction"], entry["raw_sha256"], entry["capture_url"])
        if not found and key in seen:
            found = [f"the same raw copy and capture as {seen[key]}"]
        if found:
            problems += [f"{where}: {problem}" for problem in found]
            continue
        seen[key] = where
        entries.append(entry)
    return entries, problems


def _cut_problems(entry: Entry, folder: str, fetched: dict[tuple[str, str, str], str]) -> list[str]:
    """Check what the cut entry schema cannot."""
    problems: list[str] = []
    jurisdiction, norm = str(entry["jurisdiction"]), str(entry["norm"])
    raw_sha256, cut_at = str(entry["raw_sha256"]), str(entry["cut_at"])
    if jurisdiction != layout.jurisdiction_of(folder):
        problems.append(f"jurisdiction '{jurisdiction}' does not own folder {folder}")
    if not layout.is_time(cut_at):
        problems.append(f"cut_at '{cut_at}' is not a real time")
    first = fetched.get((jurisdiction, norm, raw_sha256))
    if first is None:
        problems.append(f"raw_sha256 {raw_sha256} is the raw copy of no norm entry of {norm}")
    elif cut_at < first:
        problems.append(f"cut_at {cut_at} is before the raw copy was fetched, {first}")
    left_out = entry["left_out"]
    items = left_out if isinstance(left_out, list) else []
    for item in items:
        version = item.get("version") if isinstance(item, dict) else None
        if isinstance(version, str) and not layout.is_date(version):
            problems.append(f"left_out: version '{version}' is not a real date")
    return problems


def read_cut_entries(
    root: Path, paths: Iterable[str], norms: Iterable[Entry]
) -> tuple[list[Entry], list[str]]:
    """Read and check every cut entry in the cut files.

    Args:
        root: the repository.
        paths: the repository's files.
        norms: the norm entries, whose raw copies cut entries name.

    Returns:
        The entries that passed, and the problems found, each naming its file
        and line.
    """
    fetched: dict[tuple[str, str, str], str] = {}
    for norm in norms:
        key = (str(norm["jurisdiction"]), str(norm["norm"]), str(norm["raw_sha256"]))
        fetched[key] = min(fetched.get(key, str(norm["fetched_at"])), str(norm["fetched_at"]))
    read, problems = _read_entries(root, paths, layout.CUT_FILE_RE, CUT_ENTRY_SCHEMA)
    entries: list[Entry] = []
    seen: dict[tuple[object, ...], str] = {}
    for where, folder, entry in read:
        found = _cut_problems(entry, folder, fetched)
        unique = (entry["jurisdiction"], entry["norm"], entry["raw_sha256"], entry["cut_at"])
        if not found and unique in seen:
            found = [f"the same norm, raw copy and cut time as {seen[unique]}"]
        if found:
            problems += [f"{where}: {problem}" for problem in found]
            continue
        seen[unique] = where
        entries.append(entry)
    return entries, problems


def first_publication_entry_problems(
    snapshots: Iterable[Snapshot], norms: Iterable[Entry], cuts: Iterable[Entry]
) -> list[str]:
    """Return a problem for each entry that a norm held as first published lacks.

    A norm with a snapshot that gives first_published has a norm entry, and its
    cut entries list each of its markers, by provision and version. The markers
    of other norms are not judged here: the item of a marker of a consolidated
    text can name another day.
    """
    entered = {(entry["jurisdiction"], entry["norm"]) for entry in norms}
    listed: set[tuple[object, ...]] = set()
    for entry in cuts:
        left_out = entry["left_out"]
        for item in left_out if isinstance(left_out, list) else []:
            listed.add((entry["jurisdiction"], entry["norm"], item["provision"], item["version"]))
    held: defaultdict[tuple[str, str], list[Snapshot]] = defaultdict(list)
    for snapshot in snapshots:
        held[snapshot.key.jurisdiction, str(snapshot.fields["act"])].append(snapshot)
    problems: list[str] = []
    for norm, files in sorted(held.items()):
        first = [file for file in files if file.fields.get("first_published") is True]
        if not first:
            continue
        if norm not in entered:
            problems.append(
                f"{first[0].path}: gives first_published, but {norm[1]} has no norm entry"
            )
        problems += [
            f"{file.path}: no cut entry of {norm[1]} lists this marker"
            for file in files
            if file.fields["status"] == "not-held"
            and (*norm, file.key.provision, file.key.version) not in listed
        ]
    return problems


def _note_problems(
    entry: Entry,
    folder: str,
    held: dict[str, Snapshot],
    fetched: dict[tuple[str, str, str], str],
    withdrawn: set[tuple[str, str]],
) -> list[str]:
    """Check what the note entry schema cannot."""
    problems: list[str] = []
    jurisdiction, path = str(entry["jurisdiction"]), str(entry["path"])
    norm, raw_sha256, read_at = str(entry["norm"]), str(entry["raw_sha256"]), str(entry["read_at"])
    if jurisdiction != layout.jurisdiction_of(folder):
        problems.append(f"jurisdiction '{jurisdiction}' does not own folder {folder}")
    if not layout.is_time(read_at):
        problems.append(f"read_at '{read_at}' is not a real time")
    snapshot = held.get(path)
    if snapshot is None:
        problems.append(f"path {path} names no snapshot file")
    elif snapshot.fields.get("status") == layout.NOT_HELD:
        problems.append(f"path {path} names a marker, which holds no wording")
    else:
        named = (
            snapshot.key.jurisdiction,
            str(snapshot.fields.get("act")),
            snapshot.key.provision,
            snapshot.key.version,
        )
        if (jurisdiction, norm, str(entry["provision"]), str(entry["version"])) != named:
            problems.append(
                f"jurisdiction, norm, provision and version are not those of {path}: "
                f"{', '.join(str(value) for value in named)}"
            )
    first = fetched.get((jurisdiction, norm, raw_sha256))
    if first is None:
        problems.append(f"raw_sha256 {raw_sha256} is the raw copy of no norm entry of {norm}")
    elif read_at < first:
        problems.append(f"read_at {read_at} is before the raw copy was fetched, {first}")
    days = [entry["page_day"]]
    notes = entry["notes"] if isinstance(entry["notes"], list) else []
    for note in notes:
        days += [note.get("class_day"), *(note.get("word_days") or [])]
    problems += [
        f"'{day}' is not a real date"
        for day in days
        if isinstance(day, str) and not layout.is_date(day)
    ]
    taken = (jurisdiction, str(entry["provision"])) in withdrawn
    texts = [note.get("text") for note in notes]
    if taken and any(text is not None for text in texts):
        problems.append(
            "a note gives its text, but the provision was taken down, so its notes give none"
        )
    if not taken and any(text is None for text in texts):
        problems.append("a note gives no text, which only a provision taken down may do")
    return problems


def read_note_entries(
    root: Path,
    paths: Iterable[str],
    snapshots: Iterable[Snapshot],
    norms: Iterable[Entry],
    taken_down: Iterable[str] = (),
) -> tuple[list[Entry], list[str]]:
    """Read and check every note entry in the note files.

    Args:
        root: the repository.
        paths: the repository's files.
        snapshots: the snapshot files that passed their checks, whose wordings
            note entries name.
        norms: the norm entries, whose raw copies note entries name.
        taken_down: the snapshot files whose text was taken down.

    Returns:
        The entries that passed, and the problems found, each naming its file
        and line.
    """
    held = {snapshot.path: snapshot for snapshot in snapshots}
    fetched: dict[tuple[str, str, str], str] = {}
    for norm in norms:
        key = (str(norm["jurisdiction"]), str(norm["norm"]), str(norm["raw_sha256"]))
        fetched[key] = min(fetched.get(key, str(norm["fetched_at"])), str(norm["fetched_at"]))
    withdrawn: set[tuple[str, str]] = set()
    for path in taken_down:
        try:
            gone = layout.parse_snapshot_path(path)
        except layout.LayoutError:
            continue
        withdrawn.add((gone.jurisdiction, gone.provision))
    read, problems = _read_entries(root, paths, layout.NOTE_FILE_RE, NOTE_ENTRY_SCHEMA)
    entries: list[Entry] = []
    seen: dict[tuple[object, ...], str] = {}
    for where, folder, entry in read:
        found = _note_problems(entry, folder, held, fetched, withdrawn)
        unique = (entry["jurisdiction"], entry["path"], entry["read_at"])
        if not found and unique in seen:
            found = [f"the same wording and read time as {seen[unique]}"]
        if found:
            problems += [f"{where}: {problem}" for problem in found]
            continue
        seen[unique] = where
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


def _by_jurisdiction(entries: Iterable[Entry]) -> defaultdict[str, list[Entry]]:
    """Group entries by their jurisdiction, each group in the order given."""
    grouped: defaultdict[str, list[Entry]] = defaultdict(list)
    for entry in entries:
        grouped[str(entry["jurisdiction"])].append(entry)
    return grouped


def build(
    snapshots: list[Snapshot], entries: Entries, accepted: dict[str, licences.Licence]
) -> dict[str, bytes]:
    """Return every manifest file, by path, as the snapshots and the entries give it."""
    snapshot_entries: defaultdict[str, list[Entry]] = defaultdict(list)
    for snapshot in snapshots:
        snapshot_entries[snapshot.key.jurisdiction].append(snapshot_entry(snapshot, accepted))
    norm_entries = _by_jurisdiction(entries.norms)
    capture_entries = _by_jurisdiction(entries.captures)
    cut_entries = _by_jurisdiction(entries.cuts)
    note_entries = _by_jurisdiction(entries.notes)
    files: dict[str, bytes] = {}
    parts: list[Entry] = []
    for jurisdiction in sorted(set(snapshot_entries) | set(norm_entries) | set(capture_entries)):
        folder = layout.folder_of(jurisdiction)
        snapshot_files = _entry_files(
            folder, "snapshots", snapshot_entries[jurisdiction], "provision", ("path",)
        )
        norm_files = _entry_files(
            folder, "norms", norm_entries[jurisdiction], "norm", ("norm", "fetched_at")
        )
        capture_files = _entry_files(
            folder,
            "captures",
            capture_entries[jurisdiction],
            "raw_sha256",
            ("raw_sha256", "captured_at", "capture_url"),
        )
        cut_files = _entry_files(
            folder, "cuts", cut_entries[jurisdiction], "norm", ("norm", "cut_at", "raw_sha256")
        )
        note_files = _entry_files(
            folder, "notes", note_entries[jurisdiction], "provision", ("path", "read_at")
        )
        files |= snapshot_files | norm_files | capture_files | cut_files | note_files
        part = document(
            {
                "schema": PART,
                "jurisdiction": jurisdiction,
                "folder": folder,
                "snapshot_files": _listing(snapshot_files),
                "norm_files": _listing(norm_files),
                "capture_files": _listing(capture_files),
                "cut_files": _listing(cut_files),
                "note_files": _listing(note_files),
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

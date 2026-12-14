"""Invented snapshots, norm entries and throwaway repositories for the tests."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import front_matter

ROOT = Path(__file__).resolve().parents[3]
TEXT = b"1. Example\n\nAn invented text for a test.\n"
PATH = "ZZ/example-act/1@2026-01-01.en.md"
RAW = "0" * 64


def fields(text: bytes = TEXT, **overrides: front_matter.Value) -> dict[str, front_matter.Value]:
    """Return the front matter of a valid snapshot of example-act/1, with some fields changed."""
    values: dict[str, front_matter.Value] = {
        "provision": "example-act/1",
        "version": "2026-01-01",
        "language": "en",
        "authentic": True,
        "gazette": None,
        "act": "ZZ-A-2026-1",
        "status": "in-force",
        "requested_by": None,
        "title": "Example",
        "publisher": "Zedland Office of Legislation",
        "url": "https://laws.zz.example/acts/2026/1/en",
        "retrieved": "2026-12-09",
        "tier": "official",
        "licence": "cc-by-4.0",
        "verification": "fetched",
        "norm": 1,
        "extract": 1,
        "rank": "statute",
        "raw_sha256": RAW,
        "fetched_at": "2026-12-09T09:00:00Z",
        "capture": "none",
        "capture_url": None,
        "sha256": hashlib.sha256(text).hexdigest(),
    }
    values.update(overrides)
    return values


def snapshot(text: bytes = TEXT, **overrides: front_matter.Value) -> bytes:
    """Return the bytes of a snapshot file holding a text."""
    return b"---\n" + front_matter.render(fields(text, **overrides)) + b"---\n" + text


def takedown_list(*paths: str, date: str = "2026-12-10") -> str:
    """Return a takedowns.json that lists some files, in order."""
    items = [{"path": path, "date": date, "reason": "An invented request."} for path in paths]
    return json.dumps({"schema": "texts-takedowns/1", "takedowns": items}, indent=2) + "\n"


def norm_entry(**overrides: object) -> dict[str, object]:
    """Return a valid norm entry, with some fields changed."""
    entry: dict[str, object] = {
        "jurisdiction": "ZZ",
        "norm": "ZZ-A-2026-1",
        "title": "Example Act 2026",
        "rank": "statute",
        "dated": "2026-01-10",
        "published": "2026-01-15",
        "in_force_from": "2026-02-01",
        "ended": None,
        "updated": None,
        "status": "in-force",
        "publisher": "Zedland Office of Legislation",
        "url": "https://laws.zz.example/consolidated/example-act",
        "raw_sha256": RAW,
        "fetched_at": "2026-12-09T09:00:00Z",
        "licence": "cc-by-4.0",
        "licence_class": "open",
    }
    entry.update(overrides)
    return entry


def norm_line(**overrides: object) -> str:
    """Return a norm entry as one line of a norm file."""
    entry = norm_entry(**overrides)
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def capture_entry(**overrides: object) -> dict[str, object]:
    """Return a valid capture entry for the raw copy RAW, with some fields changed."""
    entry: dict[str, object] = {
        "jurisdiction": "ZZ",
        "raw_sha256": RAW,
        "url": "https://laws.zz.example/acts/2026/1/en",
        "capture_url": "https://web.archive.org/web/20261210060000/https://laws.zz.example/acts/2026/1/en",
        "captured_at": "2026-12-10T06:00:00Z",
    }
    entry.update(overrides)
    return entry


def capture_line(**overrides: object) -> str:
    """Return a capture entry as one line of a capture file."""
    entry = capture_entry(**overrides)
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def left_out_item(**overrides: object) -> dict[str, object]:
    """Return a valid item of a cut entry's left_out, with some fields changed."""
    item: dict[str, object] = {
        "block": "a2",
        "title": "Section 2",
        "provision": "example-act/2",
        "version": "2026-06-01",
        "reason": "cannot-cut",
        "remark": "a2 (Section 2): version 2026-06-01 holds an image; left out",
    }
    item.update(overrides)
    return item


def cut_entry(**overrides: object) -> dict[str, object]:
    """Return a valid cut entry of the norm entry's raw copy RAW, with some fields changed."""
    entry: dict[str, object] = {
        "jurisdiction": "ZZ",
        "norm": "ZZ-A-2026-1",
        "raw_sha256": RAW,
        "cut_at": "2026-12-09T09:05:00Z",
        "left_out": [left_out_item()],
    }
    entry.update(overrides)
    return entry


def cut_line(**overrides: object) -> str:
    """Return a cut entry as one line of a cut file."""
    entry = cut_entry(**overrides)
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def note(**overrides: object) -> dict[str, object]:
    """Return a valid note of a note entry, with some fields changed."""
    item: dict[str, object] = {
        "class": "nota_pie",
        "text": "Section 1 is amended, with effect from 1 January 2026. Ref. ZZ-A-2026-1.",
        "quotes_earlier": False,
        "class_day": None,
        "word_days": ["2026-01-01"],
    }
    item.update(overrides)
    return item


def note_entry(**overrides: object) -> dict[str, object]:
    """Return a valid note entry of the snapshot PATH, read from RAW, with some fields changed."""
    entry: dict[str, object] = {
        "jurisdiction": "ZZ",
        "path": PATH,
        "norm": "ZZ-A-2026-1",
        "provision": "example-act/1",
        "version": "2026-01-01",
        "raw_sha256": RAW,
        "read_at": "2026-12-09T09:05:00Z",
        "block": "a1",
        "written_by": "ZZ-A-2026-1",
        "page_day": "2026-01-01",
        "notes": [note()],
    }
    entry.update(overrides)
    return entry


def note_line(**overrides: object) -> str:
    """Return a note entry as one line of a note file."""
    entry = note_entry(**overrides)
    return json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def git(root: Path, *arguments: str) -> str:
    """Run git in a test repository, untouched by the user's hooks and signing setup."""
    command = [
        "git",
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "-c",
        "commit.gpgsign=false",
        "-c",
        "core.hooksPath=/dev/null",
        "-C",
        str(root),
        *arguments,
    ]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def make_repo(folder: Path) -> Path:
    """Make a git repository holding the real schemas, licence list and settings of the import."""
    shutil.copytree(ROOT / "schemas", folder / "schemas")
    (folder / "tools").mkdir()
    for name in ("licences.toml", "import.toml"):
        shutil.copy(ROOT / "tools" / name, folder / "tools" / name)
    git(folder, "init", "-q", "-b", "main")
    return folder


def write(root: Path, path: str, data: bytes | str) -> Path:
    """Write a file in a test repository, making its folders."""
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return target


def commit(root: Path, message: str) -> str:
    """Commit everything in a test repository and return the commit."""
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", message)
    return git(root, "rev-parse", "HEAD")

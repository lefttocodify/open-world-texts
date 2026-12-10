"""The evidence store: a raw copy of every fetched page, kept under its SHA-256.

One interface, Store, and two backends: LocalStore here, a folder for tests
and dry runs, and R2Store in r2.py, the bucket the import writes to. Both
keep a copy at the key sha256/<raw_sha256>, never overwrite one, and check
the hash of every copy they hand back. README.md, beside this file, says how
a command chooses its backend.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

SHA256_RE = re.compile(r"[0-9a-f]{64}")
BUCKET_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")
SETTINGS = Path("tools/import.toml")
"""The import's settings, relative to the repository's root."""


class StoreError(Exception):
    """The store cannot do what was asked: it is out of reach, refuses, or holds wrong bytes."""


def digest(data: bytes) -> str:
    """Return the SHA-256 of bytes, as 64 lowercase hexadecimal characters."""
    return hashlib.sha256(data).hexdigest()


def object_key(raw_sha256: str) -> str:
    """Return where the copy with a hash lives in a store: sha256/<raw_sha256>.

    Raises:
        StoreError: the hash is not 64 lowercase hexadecimal characters.
    """
    if not SHA256_RE.fullmatch(raw_sha256):
        message = f"not a SHA-256 in lowercase hexadecimal: {raw_sha256!r}"
        raise StoreError(message)
    return f"sha256/{raw_sha256}"


@dataclass(frozen=True)
class Settings:
    """Where the evidence store is: the R2 bucket, and the public address of its copies."""

    bucket: str
    public_url: str

    def public_address(self, raw_sha256: str) -> str:
        """Return the address at which anyone can read the copy with a hash."""
        return self.public_url + object_key(raw_sha256)


def load_settings(root: Path) -> Settings:
    """Read the [evidence] table of the import's settings.

    Raises:
        StoreError: the file is missing, or the table is not as README.md says.
    """
    path = root / SETTINGS
    try:
        with path.open("rb") as handle:
            table = tomllib.load(handle).get("evidence")
    except (OSError, tomllib.TOMLDecodeError) as error:
        message = f"{SETTINGS}: {error}"
        raise StoreError(message) from error
    if not isinstance(table, dict) or set(table) != {"bucket", "public_url"}:
        message = f"{SETTINGS}: [evidence] must hold bucket and public_url, and nothing else"
        raise StoreError(message)
    bucket, public_url = table["bucket"], table["public_url"]
    if not isinstance(bucket, str) or not BUCKET_RE.fullmatch(bucket):
        message = f"{SETTINGS}: bucket must be a bucket name such as owl-evidence"
        raise StoreError(message)
    if not (
        isinstance(public_url, str)
        and public_url.startswith("https://")
        and public_url.endswith("/")
    ):
        message = f"{SETTINGS}: public_url must start with https:// and end with /"
        raise StoreError(message)
    return Settings(bucket, public_url)


class Store(Protocol):
    """What the import needs from the evidence store."""

    @property
    def name(self) -> str:
        """Say which store this is, for messages."""
        ...

    def has(self, raw_sha256: str) -> bool:
        """Say whether the store holds the copy with a hash."""
        ...

    def put(self, data: bytes) -> str:
        """Keep a copy of bytes, unless the store has it already, and return its hash."""
        ...

    def get(self, raw_sha256: str) -> bytes:
        """Return the copy with a hash, after checking that its bytes have that hash."""
        ...


class LocalStore:
    """The evidence store as a folder: the copy with a hash is the file sha256/<raw_sha256>."""

    def __init__(self, folder: Path) -> None:
        """Use a folder, which is made when the first copy is kept."""
        self.folder = folder

    @property
    def name(self) -> str:
        """Say which store this is, for messages."""
        return f"the local store in {self.folder}"

    def _path(self, raw_sha256: str) -> Path:
        return self.folder / object_key(raw_sha256)

    def has(self, raw_sha256: str) -> bool:
        """Say whether the folder holds the copy with a hash."""
        return self._path(raw_sha256).is_file()

    def put(self, data: bytes) -> str:
        """Keep a copy of bytes, written whole or not at all, and return its hash.

        Raises:
            StoreError: a file with the hash's name holds other bytes, or the
                folder cannot be written.
        """
        raw_sha256 = digest(data)
        path = self._path(raw_sha256)
        if path.is_file():
            self.get(raw_sha256)
            return raw_sha256
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                handle.write(data)
            Path(handle.name).replace(path)
        except OSError as error:
            message = f"{self.name}: cannot keep {raw_sha256}: {error}"
            raise StoreError(message) from error
        return raw_sha256

    def get(self, raw_sha256: str) -> bytes:
        """Return the copy with a hash.

        Raises:
            StoreError: there is no such copy, or its bytes have another hash.
        """
        path = self._path(raw_sha256)
        try:
            data = path.read_bytes()
        except FileNotFoundError as error:
            message = f"{self.name} has no copy {raw_sha256}"
            raise StoreError(message) from error
        except OSError as error:
            message = f"{self.name}: cannot read {raw_sha256}: {error}"
            raise StoreError(message) from error
        if digest(data) != raw_sha256:
            message = f"{self.name}: {path} does not hold the bytes its name says"
            raise StoreError(message)
        return data

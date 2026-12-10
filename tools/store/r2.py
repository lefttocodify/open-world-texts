"""The evidence store in Cloudflare R2, through R2's S3 interface, with the standard library only.

The account and the key come from the environment, the bucket from the
import's settings. Requests are signed with AWS Signature Version 4
(sigv4.py) for the region auto, as R2 asks. Every copy is stored as
application/octet-stream, so that the public address of a fetched page
never serves it as a page.
"""

from __future__ import annotations

import http.client
import re
import ssl
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Protocol

import sigv4
import store

ENVIRONMENT = ("CLOUDFLARE_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
"""The environment variables the R2 store reads. Their values are never shown."""

REGION = "auto"
SERVICE = "s3"
ACCOUNT_RE = re.compile(r"[0-9a-f]{32}")
ERROR_CODE_RE = re.compile(rb"<Code>([A-Za-z0-9.]{1,64})</Code>")
MAX_BYTES = 64 * 1024 * 1024
"""The largest copy the store reads back."""

TIMEOUT = 60.0
"""Seconds to wait for R2 at each step of a request."""


class Response(Protocol):
    """The part of an HTTP response the store reads."""

    status: int

    def read(self, amt: int | None = None, /) -> bytes:
        """Read the body, or at most amt bytes of it."""
        ...


class Connection(Protocol):
    """The part of an HTTP connection the store uses."""

    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: Mapping[str, str] = ...,
    ) -> None:
        """Send a request."""
        ...

    def getresponse(self) -> Response:
        """Wait for the response."""
        ...

    def close(self) -> None:
        """Close the connection."""
        ...


def connect(host: str, timeout: float) -> Connection:
    """Open an HTTPS connection that checks the server's certificate."""
    return http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())


def now() -> datetime:
    """Return the current time in UTC."""
    return datetime.now(UTC)


class R2Store:
    """The evidence store as an R2 bucket, the copy with a hash being the object sha256/<hash>."""

    def __init__(
        self,
        account_id: str,
        credentials: sigv4.Credentials,
        settings: store.Settings,
        *,
        opener: Callable[[str, float], Connection] = connect,
        clock: Callable[[], datetime] = now,
    ) -> None:
        """Use a bucket of an account, with a key.

        Raises:
            store.StoreError: the account id is not 32 lowercase hexadecimal
                characters.
        """
        if not ACCOUNT_RE.fullmatch(account_id):
            message = "CLOUDFLARE_ACCOUNT_ID is not 32 lowercase hexadecimal characters"
            raise store.StoreError(message)
        self.host = f"{account_id}.r2.cloudflarestorage.com"
        self.credentials = credentials
        self.bucket = settings.bucket
        self.opener = opener
        self.clock = clock

    @classmethod
    def from_environment(cls, settings: store.Settings, environ: Mapping[str, str]) -> R2Store:
        """Use the account and key the environment names.

        Raises:
            store.StoreError: a variable is missing or empty, or the account
                id is malformed. The message names variables, never values.
        """
        missing = [name for name in ENVIRONMENT if not environ.get(name)]
        if missing:
            message = f"the R2 store needs {', '.join(missing)} in the environment"
            raise store.StoreError(message)
        credentials = sigv4.Credentials(
            environ["R2_ACCESS_KEY_ID"], environ["R2_SECRET_ACCESS_KEY"]
        )
        return cls(environ["CLOUDFLARE_ACCOUNT_ID"], credentials, settings)

    @property
    def name(self) -> str:
        """Say which store this is, for messages."""
        return f"the R2 bucket {self.bucket}"

    def __repr__(self) -> str:
        """Show the bucket, never the key."""
        return f"R2Store(bucket={self.bucket!r})"

    def _send(
        self,
        method: str,
        raw_sha256: str,
        body: bytes = b"",
        extra: tuple[tuple[str, str], ...] = (),
    ) -> tuple[int, bytes]:
        """Send one signed request about one object, and return the status and the body."""
        path = f"/{self.bucket}/{store.object_key(raw_sha256)}"
        request = sigv4.Request(
            method, path, headers=(("Host", self.host), *extra), payload_sha256=store.digest(body)
        )
        signed = sigv4.sign(request, self.credentials, (REGION, SERVICE), self.clock())
        headers = sigv4.header_pairs((*request.headers, *signed.headers))
        connection = self.opener(self.host, TIMEOUT)
        try:
            connection.request(
                method,
                sigv4.encode(path, keep_slash=True),
                body if method == "PUT" else None,
                headers,
            )
            response = connection.getresponse()
            data = response.read(MAX_BYTES + 1)
        except (OSError, http.client.HTTPException) as error:
            message = f"{self.name}: {method} {raw_sha256} failed: {error}"
            raise store.StoreError(message) from error
        finally:
            connection.close()
        if len(data) > MAX_BYTES:
            message = f"{self.name}: {raw_sha256} is larger than {MAX_BYTES} bytes"
            raise store.StoreError(message)
        return response.status, data

    def _refused(self, method: str, raw_sha256: str, status: int, body: bytes) -> store.StoreError:
        code = ERROR_CODE_RE.search(body)
        reason = f" ({code[1].decode('ascii')})" if code else ""
        return store.StoreError(f"{self.name}: {method} {raw_sha256} answered {status}{reason}")

    def has(self, raw_sha256: str) -> bool:
        """Say whether the bucket holds the copy with a hash.

        Raises:
            store.StoreError: R2 cannot be reached or refuses.
        """
        status, body = self._send("HEAD", raw_sha256)
        if status == http.HTTPStatus.OK:
            return True
        if status == http.HTTPStatus.NOT_FOUND:
            return False
        raise self._refused("HEAD", raw_sha256, status, body)

    def put(self, data: bytes) -> str:
        """Keep a copy of bytes, unless the bucket has it already, and return its hash.

        R2 checks the bytes it receives against the signed hash of the body.

        Raises:
            store.StoreError: R2 cannot be reached or refuses.
        """
        raw_sha256 = store.digest(data)
        if self.has(raw_sha256):
            return raw_sha256
        extra = (("Content-Type", "application/octet-stream"),)
        status, body = self._send("PUT", raw_sha256, data, extra)
        if status != http.HTTPStatus.OK:
            raise self._refused("PUT", raw_sha256, status, body)
        return raw_sha256

    def get(self, raw_sha256: str) -> bytes:
        """Return the copy with a hash, after checking its hash.

        Raises:
            store.StoreError: there is no such copy, R2 cannot be reached or
                refuses, or the bytes have another hash.
        """
        status, body = self._send("GET", raw_sha256)
        if status != http.HTTPStatus.OK:
            raise self._refused("GET", raw_sha256, status, body)
        if store.digest(body) != raw_sha256:
            message = f"{self.name}: the object {raw_sha256} holds other bytes"
            raise store.StoreError(message)
        return body

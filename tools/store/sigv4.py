"""AWS Signature Version 4, as Amazon S3 and Cloudflare R2 use it.

A pure function from a request to its signature: no clock, no network and no
environment are read here. Only what the evidence store needs is covered:
signing in the Authorization header, with the request's payload hashed in
full. The path follows the S3 rules: each byte outside the unreserved set is
percent-encoded once, slashes are kept, and the path is never normalised.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

ALGORITHM = "AWS4-HMAC-SHA256"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
UNRESERVED = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
SPACES_RE = re.compile(r"[ \t]+")


@dataclass(frozen=True)
class Credentials:
    """An access key: its id, and the secret, which is never shown."""

    access_key_id: str
    secret_access_key: str = field(repr=False)


@dataclass(frozen=True)
class Request:
    """What a signature covers: the method, the path and query before encoding, and the headers."""

    method: str
    path: str
    query: tuple[tuple[str, str], ...] = ()
    headers: tuple[tuple[str, str], ...] = ()
    payload_sha256: str = EMPTY_SHA256


@dataclass(frozen=True)
class Signed:
    """A signature, the two texts it is computed from, and the headers to send with the request."""

    canonical_request: str
    string_to_sign: str
    signature: str
    headers: tuple[tuple[str, str], ...]


def encode(text: str, *, keep_slash: bool = False) -> str:
    """Percent-encode every UTF-8 byte of a text outside the unreserved set, in uppercase hex."""
    return "".join(
        chr(byte) if byte in UNRESERVED or (keep_slash and byte == ord("/")) else f"%{byte:02X}"
        for byte in text.encode("utf-8")
    )


def canonical_request(request: Request) -> tuple[str, str]:
    """Return a request's canonical form and the list of its signed headers."""
    query = "&".join(
        f"{name}={value}"
        for name, value in sorted((encode(name), encode(value)) for name, value in request.query)
    )
    grouped: dict[str, list[str]] = {}
    for name, value in request.headers:
        grouped.setdefault(name.strip().lower(), []).append(SPACES_RE.sub(" ", value).strip(" "))
    names = sorted(grouped)
    headers = "".join(f"{name}:{','.join(grouped[name])}\n" for name in names)
    signed_headers = ";".join(names)
    lines = [
        request.method,
        encode(request.path, keep_slash=True),
        query,
        headers,
        signed_headers,
        request.payload_sha256,
    ]
    return "\n".join(lines), signed_headers


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest()


def sign(
    request: Request,
    credentials: Credentials,
    scope: tuple[str, str],
    when: datetime,
    *,
    sign_payload: bool = True,
) -> Signed:
    """Sign a request, adding X-Amz-Date and, when asked, x-amz-content-sha256 to what is signed.

    Args:
        request: what to sign.
        credentials: the key.
        scope: the region and the service, such as ("auto", "s3").
        when: the time of the signature, in any time zone.
        sign_payload: whether to sign x-amz-content-sha256, which S3 and R2
            require.

    The headers returned are those to send besides the request's own:
    X-Amz-Date, x-amz-content-sha256 if signed, and Authorization.
    """
    region, service = scope
    stamp = when.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    added = [("X-Amz-Date", stamp)]
    if sign_payload:
        added.append(("x-amz-content-sha256", request.payload_sha256))
    full = Request(
        request.method,
        request.path,
        request.query,
        (*request.headers, *added),
        request.payload_sha256,
    )
    canonical, signed_headers = canonical_request(full)
    credential_scope = f"{stamp[:8]}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [ALGORITHM, stamp, credential_scope, hashlib.sha256(canonical.encode("utf-8")).hexdigest()]
    )
    key = _hmac(("AWS4" + credentials.secret_access_key).encode("utf-8"), stamp[:8])
    for part in (region, service, "aws4_request"):
        key = _hmac(key, part)
    signature = hmac.new(key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    authorization = (
        f"{ALGORITHM} Credential={credentials.access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return Signed(canonical, string_to_sign, signature, (*added, ("Authorization", authorization)))


def header_pairs(headers: Sequence[tuple[str, str]]) -> dict[str, str]:
    """Return headers as a dictionary for sending, refusing a name given twice."""
    result: dict[str, str] = {}
    for name, value in headers:
        if name.lower() in {key.lower() for key in result}:
            message = f"the header {name} is given twice"
            raise ValueError(message)
        result[name] = value
    return result

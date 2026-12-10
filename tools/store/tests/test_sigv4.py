"""Tests for the request signer, against published test vectors."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
import urllib.parse
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sigv4

VECTORS = Path(__file__).resolve().parent / "vectors" / "sigv4.json"


def vectors() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(VECTORS.read_text(encoding="utf-8"))
    return document


def parse(raw: str) -> tuple[sigv4.Request, bytes]:
    """Read a request as the suite writes it: request line, headers, empty line, body."""
    head, _, body = raw.partition("\n\n")
    first, *lines = head.rstrip("\n").split("\n")
    method, rest = first.split(" ", 1)
    target = rest.rsplit(" ", 1)[0]
    path, _, query = target.partition("?")
    pairs = tuple(
        (urllib.parse.unquote(name), urllib.parse.unquote(value))
        for name, _, value in (part.partition("=") for part in query.split("&") if part)
    )
    headers: list[tuple[str, str]] = []
    for line in lines:
        if line[:1] in {" ", "\t"}:
            name, value = headers.pop()
            headers.append((name, f"{value} {line.strip()}"))
        else:
            name, _, value = line.partition(":")
            headers.append((name, value))
    data = body.encode("utf-8")
    request = sigv4.Request(
        method,
        urllib.parse.unquote(path),
        pairs,
        tuple(headers),
        hashlib.sha256(data).hexdigest(),
    )
    return request, data


def when(timestamp: str) -> datetime:
    return datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


class Suite(unittest.TestCase):
    """The AWS C Auth signing test suite, without the cases S3 does not need."""

    def test_the_suite_is_there(self) -> None:
        self.assertGreaterEqual(len(vectors()["suite"]), 25)

    def test_each_case(self) -> None:
        for case in vectors()["suite"]:
            with self.subTest(case["name"]):
                context = case["context"]
                request, _ = parse(case["request"])
                signed = sigv4.sign(
                    request,
                    sigv4.Credentials(
                        context["credentials"]["access_key_id"],
                        context["credentials"]["secret_access_key"],
                    ),
                    (context["region"], context["service"]),
                    when(context["timestamp"]),
                    sign_payload=context["sign_body"],
                )
                self.assertEqual(signed.canonical_request, case["canonical_request"])
                self.assertEqual(signed.string_to_sign, case["string_to_sign"])
                self.assertEqual(signed.signature, case["signature"])
                expected = dict(
                    line.split(":", 1)
                    for line in case["signed_request"].partition("\n\n")[0].split("\n")[1:]
                    if line[:1] not in {" ", "\t"}
                )
                for name, value in signed.headers:
                    self.assertEqual(expected[name], value)


class S3Examples(unittest.TestCase):
    """The worked examples of the Amazon S3 API Reference."""

    def test_each_example(self) -> None:
        examples = vectors()["s3_examples"]
        credentials = sigv4.Credentials(
            examples["credentials"]["access_key_id"], examples["credentials"]["secret_access_key"]
        )
        for case in examples["cases"]:
            with self.subTest(case["name"]):
                request = sigv4.Request(
                    case["method"],
                    case["path"],
                    tuple((name, value) for name, value in case["query"]),
                    tuple((name, value) for name, value in case["headers"]),
                    hashlib.sha256(case["payload"].encode("utf-8")).hexdigest(),
                )
                signed = sigv4.sign(
                    request, credentials, ("us-east-1", "s3"), when(examples["timestamp"])
                )
                self.assertEqual(signed.signature, case["signature"])


class Details(unittest.TestCase):
    def test_the_path_is_encoded_once_and_keeps_its_slashes(self) -> None:
        self.assertEqual(sigv4.encode("/a b/%/~x", keep_slash=True), "/a%20b/%25/~x")
        self.assertEqual(sigv4.encode("a/b"), "a%2Fb")

    def test_a_time_in_another_zone_is_signed_in_utc(self) -> None:
        request = sigv4.Request("GET", "/", headers=(("Host", "example.com"),))
        credentials = sigv4.Credentials("id", "secret")
        utc = datetime(2026, 12, 9, 23, 30, tzinfo=UTC)
        madrid = utc.astimezone(timezone(timedelta(hours=1)))
        first = sigv4.sign(request, credentials, ("auto", "s3"), utc)
        second = sigv4.sign(request, credentials, ("auto", "s3"), madrid)
        self.assertEqual(first, second)
        self.assertIn(("X-Amz-Date", "20261209T233000Z"), first.headers)

    def test_the_secret_is_never_shown(self) -> None:
        credentials = sigv4.Credentials("id", "very-secret")
        self.assertNotIn("very-secret", repr(credentials))

    def test_a_header_given_twice_is_refused_when_sending(self) -> None:
        with self.assertRaises(ValueError):
            sigv4.header_pairs([("Host", "a"), ("host", "b")])


if __name__ == "__main__":
    unittest.main()

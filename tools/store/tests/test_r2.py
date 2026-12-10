"""Tests for the R2 backend of the evidence store, against a fake server: no network, no secret."""

from __future__ import annotations

import hashlib
import sys
import unittest
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import r2
import sigv4
import store

ACCOUNT = "0123456789abcdef0123456789abcdef"
HOST = f"{ACCOUNT}.r2.cloudflarestorage.com"
CREDENTIALS = sigv4.Credentials("key-id", "very-secret")
SETTINGS = store.Settings("owl-evidence", "https://evidence.lefttocodify.com/")
WHEN = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
PAGE = b"<documento>raw bytes</documento>"
PAGE_SHA256 = hashlib.sha256(PAGE).hexdigest()
NO_SUCH_KEY = b"<?xml version='1.0'?><Error><Code>NoSuchKey</Code></Error>"
ACCESS_DENIED = b"<?xml version='1.0'?><Error><Code>AccessDenied</Code></Error>"


@dataclass
class Answer:
    status: int
    body: bytes = b""

    def read(self, amt: int | None = None, /) -> bytes:
        return self.body if amt is None else self.body[:amt]


@dataclass
class Sent:
    method: str
    url: str
    body: bytes | None
    headers: dict[str, str]


@dataclass
class Server:
    """Gives the answers in order, records each request, and counts the connections closed."""

    answers: list[Answer | OSError]
    sent: list[Sent] = field(default_factory=list)
    opened: list[tuple[str, float]] = field(default_factory=list)
    closed: int = 0

    def open(self, host: str, timeout: float) -> Server.Connection:
        self.opened.append((host, timeout))
        return Server.Connection(self)

    @dataclass
    class Connection:
        server: Server

        def request(
            self,
            method: str,
            url: str,
            body: bytes | None = None,
            headers: Mapping[str, str] = {},
        ) -> None:
            self.server.sent.append(Sent(method, url, body, dict(headers)))
            answer = self.server.answers[0]
            if isinstance(answer, OSError):
                self.server.answers.pop(0)
                raise answer

        def getresponse(self) -> Answer:
            answer = self.server.answers.pop(0)
            assert isinstance(answer, Answer)
            return answer

        def close(self) -> None:
            self.server.closed += 1


def bucket(server: Server) -> r2.R2Store:
    return r2.R2Store(ACCOUNT, CREDENTIALS, SETTINGS, opener=server.open, clock=lambda: WHEN)


class Requests(unittest.TestCase):
    def test_a_new_copy_is_checked_for_then_put_signed_for_r2(self) -> None:
        server = Server([Answer(404), Answer(200)])
        self.assertEqual(bucket(server).put(PAGE), PAGE_SHA256)
        head, put = server.sent
        path = f"/owl-evidence/sha256/{PAGE_SHA256}"
        self.assertEqual((head.method, head.url, head.body), ("HEAD", path, None))
        self.assertEqual((put.method, put.url, put.body), ("PUT", path, PAGE))
        self.assertEqual(put.headers["Host"], HOST)
        self.assertEqual(put.headers["Content-Type"], "application/octet-stream")
        self.assertEqual(put.headers["x-amz-content-sha256"], PAGE_SHA256)
        self.assertEqual(put.headers["X-Amz-Date"], "20261209T090000Z")
        expected = sigv4.sign(
            sigv4.Request(
                "PUT",
                path,
                headers=(("Host", HOST), ("Content-Type", "application/octet-stream")),
                payload_sha256=PAGE_SHA256,
            ),
            CREDENTIALS,
            ("auto", "s3"),
            WHEN,
        )
        self.assertEqual(put.headers["Authorization"], dict(expected.headers)["Authorization"])
        self.assertTrue(
            put.headers["Authorization"].startswith(
                "AWS4-HMAC-SHA256 Credential=key-id/20261209/auto/s3/aws4_request, "
                "SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date, Signature="
            )
        )
        self.assertEqual(server.opened, [(HOST, r2.TIMEOUT), (HOST, r2.TIMEOUT)])
        self.assertEqual(server.closed, 2)

    def test_a_copy_the_bucket_has_is_not_sent_again(self) -> None:
        server = Server([Answer(200)])
        self.assertEqual(bucket(server).put(PAGE), PAGE_SHA256)
        self.assertEqual([sent.method for sent in server.sent], ["HEAD"])

    def test_a_copy_is_read_back_and_checked(self) -> None:
        self.assertEqual(bucket(Server([Answer(200, PAGE)])).get(PAGE_SHA256), PAGE)
        with self.assertRaisesRegex(store.StoreError, "holds other bytes"):
            bucket(Server([Answer(200, PAGE + b"!")])).get(PAGE_SHA256)

    def test_a_missing_copy_says_so(self) -> None:
        with self.assertRaisesRegex(store.StoreError, r"answered 404 \(NoSuchKey\)"):
            bucket(Server([Answer(404, NO_SUCH_KEY)])).get(PAGE_SHA256)
        self.assertFalse(bucket(Server([Answer(404)])).has(PAGE_SHA256))


class Failures(unittest.TestCase):
    def test_a_refusal_names_the_code_and_never_the_secret(self) -> None:
        for answers in ([Answer(403, ACCESS_DENIED)], [Answer(404), Answer(403, ACCESS_DENIED)]):
            with self.subTest(answers=len(answers)):
                with self.assertRaisesRegex(store.StoreError, "AccessDenied") as caught:
                    bucket(Server(list(answers))).put(PAGE)
                self.assertNotIn("very-secret", str(caught.exception))

    def test_a_network_failure_is_a_store_error_and_the_connection_is_closed(self) -> None:
        server = Server([OSError("connection refused")])
        with self.assertRaisesRegex(store.StoreError, "connection refused"):
            bucket(server).has(PAGE_SHA256)
        self.assertEqual(server.closed, 1)

    def test_an_answer_larger_than_the_limit_is_refused(self) -> None:
        server = Server([Answer(200, b"x" * (r2.MAX_BYTES + 1))])
        with self.assertRaisesRegex(store.StoreError, "larger than"):
            bucket(server).get(PAGE_SHA256)

    def test_a_malformed_account_id_is_refused(self) -> None:
        for account in ("", "0123", ACCOUNT.upper(), "example.com/x" + "0" * 19):
            with self.subTest(account=account), self.assertRaises(store.StoreError):
                r2.R2Store(account, CREDENTIALS, SETTINGS)

    def test_the_key_is_never_shown(self) -> None:
        self.assertNotIn("very-secret", repr(bucket(Server([]))))


if __name__ == "__main__":
    unittest.main()

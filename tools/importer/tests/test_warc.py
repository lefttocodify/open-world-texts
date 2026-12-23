"""Tests for reading a capture's original bytes out of its record in a WARC file."""

from __future__ import annotations

import gzip
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import warc
from importer_fixtures import warc_record

PDF = b"%PDF-1.7 made up\r\n\r\nstream \x00\xff\r\n%%EOF\r\n"
LIMIT = 4096


class Payload(unittest.TestCase):
    def test_the_payload_is_the_body_of_the_answer_byte_for_byte(self) -> None:
        for body in (PDF, b"\r\n\r\n", b""):
            with self.subTest(body):
                self.assertEqual(warc.read(warc_record(body), LIMIT).payload, body)

    def test_a_record_says_which_capture_it_is_of_and_what_it_holds(self) -> None:
        page, time = "https://laws.zz.example/acts/1", "2026-12-08T07:06:05Z"
        cut = "WARC-Truncated: length\r\n"
        record = warc.read(warc_record(PDF, page=page, time=time, status=403, more=cut), LIMIT)
        self.assertEqual(record, warc.Record(page, time, "403", "length", PDF))
        whole = warc.read(warc_record(PDF), LIMIT)
        self.assertEqual((whole.status, whole.truncated), ("200", None))
        plain = gzip.decompress(warc_record(PDF)).replace(b"WARC-Target-URI", b"X")
        self.assertIsNone(warc.read(gzip.compress(plain), LIMIT).page)

    def test_anything_but_one_whole_record_is_refused(self) -> None:
        record = warc_record(PDF)
        plain = gzip.decompress(record)
        length = b"Content-Length: "
        cases = {
            "not compressed": (plain, "not a record compressed with gzip"),
            "cut short": (record[:-9], "not one whole record compressed"),
            "a second record": (record + record, "not one whole record compressed"),
            "bytes after it": (record + b"\x00", "not one whole record compressed"),
            "not WARC": (gzip.compress(plain[1:]), "not one whole WARC record"),
            "no length": (gzip.compress(plain.replace(length, b"X: ")), "not one whole WARC"),
            "a longer length": (
                gzip.compress(plain.replace(length, length + b"1")),
                "not one whole WARC record",
            ),
            "no end": (gzip.compress(plain[:-1]), "not one whole WARC record"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name), self.assertRaisesRegex(warc.WarcError, message):
                warc.read(data, LIMIT)

    def test_a_record_larger_than_the_limit_is_refused(self) -> None:
        with self.assertRaisesRegex(warc.WarcError, "of at most 4096 bytes"):
            warc.read(warc_record(b"a" * LIMIT), LIMIT)

    def test_a_record_that_holds_no_answer_is_refused(self) -> None:
        for kind in ("request", "revisit", "metadata"):
            with self.subTest(kind), self.assertRaisesRegex(warc.WarcError, f"of type {kind}"):
                warc.read(warc_record(PDF, kind), LIMIT)
        headless = b"WARC/1.0\r\nWARC-Type: response\r\nContent-Length: 3\r\n\r\nabc\r\n\r\n"
        with self.assertRaisesRegex(warc.WarcError, "no server's answer"):
            warc.read(gzip.compress(headless), LIMIT)


if __name__ == "__main__":
    unittest.main()

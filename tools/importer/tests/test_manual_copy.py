"""Tests for taking the raw copy of a manual import from its capture."""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "store"))

import fetch
import importer_fixtures
import manual_copy
import raw_copy
import registry
import store
import warc
from importer_fixtures import CRAWLED_AT, CRAWLED_PAGE, Response, Site
from manual_copy import Request

RAW = b"%PDF-1.7 made up\n%%EOF\n"
WAYBACK = f"https://web.archive.org/web/20261209090000/{CRAWLED_PAGE}"
WAYBACK_BYTES = f"https://web.archive.org/web/20261209090000id_/{CRAWLED_PAGE}"
CRAWL = (
    "https://index.commoncrawl.org/CC-MAIN-2026-50-index"
    f"?output=json&from=20261209090000&to=20261209090000&url={CRAWLED_PAGE}"
)
WARC = "crawl-data/CC-MAIN-2026-50/a-00001.warc.gz"
WARC_LINK = f"https://data.commoncrawl.org/{WARC}"
ASKED = Request("ZZ", CRAWLED_PAGE, WAYBACK)


class Take(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.mirror = importer_fixtures.mirror(folder / "mirror")
        self.laws = importer_fixtures.laws(folder / "laws")
        self.evidence = folder / "evidence"
        self.site = Site({})

    def take(self, request: Request, pages: dict[str, Response]) -> dict[str, object]:
        """Take a raw copy from a web that holds some pages, and answers 404 for any other."""
        self.site = Site(pages)
        into = store.LocalStore(self.evidence)
        return manual_copy.take(request, self.laws, self.mirror, into, self.site.open)

    def refuse(
        self,
        request: Request,
        pages: dict[str, Response],
        said: str,
        error: type[Exception] = manual_copy.ManualCopyError,
    ) -> None:
        """Check that a request is refused with a message, and that nothing is kept."""
        with self.assertRaisesRegex(error, said):
            self.take(request, pages)
        self.assertFalse(self.evidence.exists())

    def test_the_file_of_a_capture_is_kept_with_what_the_front_matter_says(self) -> None:
        taken = self.take(ASKED, {WAYBACK_BYTES: Response(body=RAW)})
        digest = store.digest(RAW)
        self.assertEqual(
            taken,
            {
                "publisher": "Zedland Office of Legislation",
                "url": CRAWLED_PAGE,
                "retrieved": "2026-12-09",
                "tier": "official",
                "licence": "cc-by-4.0",
                "verification": "manual",
                "raw_sha256": digest,
                "fetched_at": CRAWLED_AT,
                "capture": "captured",
                "capture_url": WAYBACK,
                "taken_from": WAYBACK_BYTES,
                "bytes": len(RAW),
                "evidence_key": f"sha256/{digest}",
            },
        )
        self.assertEqual(store.LocalStore(self.evidence).get(digest), RAW)
        self.assertEqual(self.site.requests, [("GET", WAYBACK_BYTES, {})])

    def test_a_capture_in_the_gzip_coding_is_kept_as_its_file(self) -> None:
        coded = Response(body=gzip.compress(RAW), head={"Content-Encoding": "gzip"})
        taken = self.take(ASKED, {WAYBACK_BYTES: coded})
        self.assertEqual(taken["raw_sha256"], store.digest(RAW))

    def test_a_capture_in_common_crawl_is_taken_from_its_record(self) -> None:
        record = importer_fixtures.warc_record(RAW)
        place = raw_copy.Place(WARC, range(7, 7 + len(record)))
        request = Request("ZZ", CRAWLED_PAGE, CRAWL, place)
        taken = self.take(request, {WARC_LINK: Response(206, record)})
        self.assertEqual((taken["capture_url"], taken["fetched_at"]), (CRAWL, CRAWLED_AT))
        self.assertEqual(taken["raw_sha256"], store.digest(RAW))

    def test_a_request_that_the_rules_do_not_take_sends_nothing(self) -> None:
        elsewhere = WAYBACK.replace("web.archive.org", "archive.example")
        off = CRAWLED_PAGE.replace("laws.", "www.")
        place = raw_copy.Place(WARC, range(7, 9))
        cases: dict[str, tuple[Request, type[Exception]]] = {
            "approved publisher of ZZ": (
                Request("ZZ", off, WAYBACK),
                manual_copy.ManualCopyError,
            ),
            "no entry for QQ": (Request("QQ", CRAWLED_PAGE, WAYBACK), registry.RegistryError),
            "lists for manual imports": (
                Request("ZZ", CRAWLED_PAGE, elsewhere),
                manual_copy.ManualCopyError,
            ),
            "not a link to a capture of": (
                Request("ZZ", CRAWLED_PAGE + "/2", WAYBACK),
                manual_copy.ManualCopyError,
            ),
            "in a WARC file: give": (Request("ZZ", CRAWLED_PAGE, CRAWL), raw_copy.RawCopyError),
            "in no WARC file": (
                Request("ZZ", CRAWLED_PAGE, WAYBACK, place),
                raw_copy.RawCopyError,
            ),
        }
        for said, (request, error) in cases.items():
            with self.subTest(said):
                self.refuse(request, {}, said, error)
                self.assertEqual(self.site.requests, [])

    def test_a_licence_that_is_not_open_is_refused(self) -> None:
        path = self.mirror / "tools" / "licences.toml"
        path.write_text(path.read_text(encoding="utf-8").replace('"cc-by-4.0"', '"cc-by-9.0"'))
        self.refuse(ASKED, {}, "cc-by-4.0 is not accepted as open")

    def test_what_is_not_the_capture_asked_for_is_never_kept(self) -> None:
        nearest = WAYBACK_BYTES.replace("20261209", "20261210")
        moved = Response(302, head={"Location": nearest})
        self.refuse(
            ASKED,
            {WAYBACK_BYTES: moved, nearest: Response(body=RAW)},
            "another capture, .*20261210",
        )
        self.refuse(ASKED, {WAYBACK_BYTES: Response()}, "the capture is empty")
        self.refuse(ASKED, {}, "answered 404", fetch.FetchError)
        place = raw_copy.Place(WARC, range(7, 10))
        request = Request("ZZ", CRAWLED_PAGE, CRAWL, place)
        self.refuse(request, {WARC_LINK: Response(206, b"abc")}, "not a record", warc.WarcError)

    def main(self, *options: str) -> tuple[int, str, str]:
        """Run the command line against the site, and return its status and what it printed."""
        out, err = io.StringIO(), io.StringIO()
        given = ["ZZ", CRAWLED_PAGE, *options, "--laws", str(self.laws)]
        with (
            mock.patch.object(fetch, "connect", self.site.open),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            status = manual_copy.main([*given, "--store", f"local:{self.evidence}"], {})
        return status, out.getvalue(), err.getvalue()

    def test_the_command_prints_json_or_why_it_refuses(self) -> None:
        record = importer_fixtures.warc_record(RAW)
        self.site = Site({WARC_LINK: Response(206, record)})
        place = ("--warc-file", WARC, "--warc-offset", "7", "--warc-length", str(len(record)))
        status, out, err = self.main("--capture", CRAWL, *place)
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(json.loads(out)["raw_sha256"], store.digest(RAW))
        for some in (place[:2], place[:4], (*place[:4], "--warc-length", "0")):
            status, out, err = self.main("--capture", CRAWL, *some)
            with self.subTest(some):
                self.assertEqual((status, out), (1, ""))
                self.assertRegex(err, "^refused: the place of a record is")


if __name__ == "__main__":
    unittest.main()

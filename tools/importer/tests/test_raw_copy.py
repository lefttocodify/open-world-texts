"""Tests for keeping a manual import's raw copy, taken from its capture, in the evidence store."""

from __future__ import annotations

import gzip
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "store"))

import fetch
import importer_fixtures
import raw_copy
import store
from importer_fixtures import Response, Site

RAW = b"%PDF-1.7 made up\r\n\r\n%%EOF\r\n"
RAW_SHA256 = store.digest(RAW)
OTHER = RAW + b"\n"
"""What an archive could give in the place of RAW: the same page with one more byte."""
CODED = gzip.compress(RAW, mtime=0)
"""RAW in the gzip content coding, as the Wayback Machine gives a capture made in it."""
GZIP = {"Content-Encoding": "gzip"}
CRAWLED = "content-type: application/pdf\r\nX-Crawler-content-encoding: gzip"
"""The head of an answer in gzip, as Common Crawl writes it, having undone the coding."""
PAGE = "https://laws.zz.example/acts/2025/7/en"
WAYBACK = f"https://web.archive.org/web/20261209090000/{PAGE}"
WAYBACK_BYTES = f"https://web.archive.org/web/20261209090000id_/{PAGE}"
CRAWL = (
    "https://index.commoncrawl.org/CC-MAIN-2026-50-index"
    f"?output=json&from=20261209090000&to=20261209090000&url={PAGE}"
)
CUT_SHA256 = store.digest(b"the raw copy that the import was cut from")
COPY = "https://news.example/a.pdf"
"""A copy at an address that a maintainer gives by hand."""
WARC = "crawl-data/CC-MAIN-2026-50/segments/1/warc/a-00001.warc.gz"
WARC_LINK = f"https://data.commoncrawl.org/{WARC}"
READ_BACK = f"  read back: key sha256/{RAW_SHA256}, {len(RAW)} bytes, SHA-256 {RAW_SHA256}"


class Keep(unittest.TestCase):
    """A run's folder: a mirror whose manifest names RAW, an evidence store and two archives."""

    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.mirror = importer_fixtures.mirror(folder / "mirror")
        self.evidence = folder / "evidence"
        self.store = store.LocalStore(self.evidence)
        self.serve(RAW)

    def serve(self, page: bytes) -> None:
        """Have both archives give a page as the bytes of their capture."""
        record = importer_fixtures.warc_record(page)
        self.place = raw_copy.Place(WARC, range(700, 700 + len(record)))
        self.site = Site({WAYBACK_BYTES: Response(body=page), WARC_LINK: Response(206, record)})

    def name(self, **fields: object) -> None:
        """Name RAW in the manifest, in a snapshot of a manual import, or with other values."""
        manual = {"verification": "manual", "raw_sha256": RAW_SHA256, "capture_url": WAYBACK}
        importer_fixtures.write_entries(self.mirror, {}, {**manual, **fields})

    def keep(
        self, place: raw_copy.Place | None = None, raw_sha256: str = RAW_SHA256
    ) -> raw_copy.Kept:
        return raw_copy.keep(self.mirror, raw_sha256, place, self.store, self.site.open)

    def assert_nothing_done(self) -> None:
        self.assertEqual(self.site.requests, [])
        self.assertFalse(self.evidence.exists())

    def test_a_capture_in_the_wayback_machine_is_kept_and_read_back(self) -> None:
        self.name()
        kept = self.keep()
        self.assertEqual(self.store.get(RAW_SHA256), RAW)
        self.assertEqual(self.site.requests, [("GET", WAYBACK_BYTES, {})])
        self.assertEqual(
            raw_copy.summary(kept),
            [
                f"raw copy of the capture {WAYBACK}",
                f"  taken from {WAYBACK_BYTES}",
                f"  stored in {self.store.name}",
                READ_BACK,
            ],
        )

    def test_the_payload_of_a_record_in_common_crawl_is_kept_and_read_back(self) -> None:
        self.name(capture_url=CRAWL)
        kept = self.keep(self.place)
        self.assertEqual(self.store.get(RAW_SHA256), RAW)
        size = len(self.place.part)
        asked = {"Range": f"bytes=700-{699 + size}"}
        self.assertEqual(self.site.requests, [("GET", WARC_LINK, asked)])
        self.assertEqual(
            raw_copy.summary(kept),
            [
                f"raw copy of the capture {CRAWL}",
                f"  taken from {WARC_LINK}, {size} bytes from byte 700",
                f"  stored in {self.store.name}",
                READ_BACK,
            ],
        )

    def test_a_raw_copy_that_no_manual_import_names_is_refused(self) -> None:
        cases: dict[str, tuple[dict[str, object], str]] = {
            "another digest": ({}, store.digest(OTHER)),
            "no digest": ({}, ""),
            "a fetched snapshot": ({"verification": "fetched"}, RAW_SHA256),
            "a snapshot without a raw copy": ({"raw_sha256": None}, RAW_SHA256),
        }
        for name, (fields, asked) in cases.items():
            self.name(**fields)
            with self.subTest(name), self.assertRaisesRegex(raw_copy.RawCopyError, "manual names"):
                self.keep(raw_sha256=asked)
        self.assert_nothing_done()

    def test_a_capture_that_is_in_no_listed_archive_is_refused(self) -> None:
        elsewhere = f"https://archive.example/web/20261209090000/{PAGE}"
        self.site = Site({elsewhere: Response(body=RAW)})
        for link in (elsewhere, f"{WAYBACK}/2", None):
            self.name(capture_url=link)
            with self.subTest(link), self.assertRaisesRegex(raw_copy.RawCopyError, "toml lists"):
                self.keep()
        self.assert_nothing_done()

    def test_bytes_with_another_digest_are_never_stored(self) -> None:
        self.serve(OTHER)
        for link, place in ((WAYBACK, None), (CRAWL, self.place)):
            self.name(capture_url=link)
            with self.subTest(link), self.assertRaisesRegex(raw_copy.RawCopyError, "nothing is"):
                self.keep(place)
        self.assertEqual(len(self.site.requests), 2)
        self.assertFalse(self.evidence.exists())

    def test_a_capture_in_the_gzip_coding_is_kept_as_the_file_it_holds(self) -> None:
        self.name()
        for coding in raw_copy.CODINGS:
            coded = Response(body=CODED, head={"Content-Encoding": coding})
            self.site = Site({WAYBACK_BYTES: coded})
            self.store = store.LocalStore(self.evidence / coding)
            with self.subTest(coding):
                kept = self.keep()
                self.assertEqual(self.store.get(RAW_SHA256), RAW)
                self.assertEqual(
                    raw_copy.summary(kept),
                    [
                        f"raw copy of the capture {WAYBACK}",
                        f"  taken from {WAYBACK_BYTES}, {len(CODED)} bytes in the {coding} "
                        "coding, unpacked",
                        f"  stored in {self.store.name}",
                        READ_BACK,
                    ],
                )

    def test_a_record_that_is_not_the_whole_page_of_the_capture_is_refused(self) -> None:
        self.name(capture_url=CRAWL)
        cases = {
            "record is of .*/7/en/2 at": importer_fixtures.warc_record(RAW, page=f"{PAGE}/2"),
            "at 2026-12-09T09:00:01Z, not of": importer_fixtures.warc_record(
                RAW, time="2026-12-09T09:00:01Z"
            ),
            "holds an answer 403": importer_fixtures.warc_record(RAW, status=403),
            "holds a part of the page": importer_fixtures.warc_record(
                RAW, more="WARC-Truncated: length\r\n"
            ),
        }
        for said, record in cases.items():
            self.site = Site({WARC_LINK: Response(206, record)})
            place = raw_copy.Place(WARC, range(700, 700 + len(record)))
            with self.subTest(said), self.assertRaisesRegex(raw_copy.RawCopyError, said):
                self.keep(place)
        self.assertFalse(self.evidence.exists())

    def test_common_crawl_s_record_of_a_capture_in_gzip_holds_the_file(self) -> None:
        self.name(capture_url=CRAWL)
        record = importer_fixtures.warc_record(RAW, answer=CRAWLED)
        self.site = Site({WARC_LINK: Response(206, record)})
        self.keep(raw_copy.Place(WARC, range(700, 700 + len(record))))
        self.assertEqual(self.store.get(RAW_SHA256), RAW)

    def test_a_capture_in_the_gzip_coding_that_holds_another_file_is_never_stored(self) -> None:
        cases = {
            "another file": (gzip.compress(OTHER), RAW_SHA256, "nothing is stored"),
            "the digest of the coded bytes": (CODED, store.digest(CODED), "nothing is stored"),
            "bytes not in the coding": (RAW, RAW_SHA256, "not in the gzip coding"),
            "cut short": (CODED[:-4], RAW_SHA256, "not one whole file"),
            "bytes after the file": (CODED + b"\x00", RAW_SHA256, "not one whole file"),
        }
        for name, (body, named, message) in cases.items():
            self.name(raw_sha256=named)
            self.site = Site({WAYBACK_BYTES: Response(body=body, head=GZIP)})
            with self.subTest(name), self.assertRaisesRegex(raw_copy.RawCopyError, message):
                self.keep(raw_sha256=named)
        self.assertFalse(self.evidence.exists())

    def test_a_capture_that_unpacks_past_the_size_limit_is_refused(self) -> None:
        pdf = b"%PDF-1.7 " + b"0" * 4087
        digest = store.digest(pdf)
        self.name(raw_sha256=digest)
        self.site = Site({WAYBACK_BYTES: Response(body=gzip.compress(pdf), head=GZIP)})
        small = fetch.Limits(max_bytes=len(pdf) - 1, timeout=60.0, max_redirects=5)
        with (
            mock.patch.object(fetch, "load_limits", return_value=small),
            self.assertRaisesRegex(raw_copy.RawCopyError, "larger than the limit of 4095 bytes"),
        ):
            self.keep(raw_sha256=digest)
        self.assertFalse(self.evidence.exists())
        exact = fetch.Limits(max_bytes=len(pdf), timeout=60.0, max_redirects=5)
        with mock.patch.object(fetch, "load_limits", return_value=exact):
            self.keep(raw_sha256=digest)
        self.assertEqual(self.store.get(digest), pdf)

    def test_the_place_of_a_record_goes_with_a_capture_in_a_warc_file_only(self) -> None:
        for link, place, message in (
            (CRAWL, None, "in a WARC file: give the file"),
            (WAYBACK, self.place, "in no WARC file, so give no place"),
        ):
            self.name(capture_url=link)
            with self.subTest(link), self.assertRaisesRegex(raw_copy.RawCopyError, message):
                self.keep(place)
        self.assert_nothing_done()

    def test_a_copy_that_the_store_holds_is_left_as_it_is(self) -> None:
        self.store.put(RAW)
        for link in (WAYBACK, CRAWL):
            self.name(capture_url=link)
            with (
                self.subTest(link),
                mock.patch.object(store.LocalStore, "put", side_effect=AssertionError),
            ):
                self.assertEqual(
                    raw_copy.summary(self.keep()),
                    [
                        f"raw copy of the capture {link}",
                        f"  {self.store.name} holds it already, so nothing was fetched or stored",
                        READ_BACK,
                    ],
                )
        self.assertEqual(self.site.requests, [])

    def give(self, address: str = COPY, raw_sha256: str = RAW_SHA256) -> raw_copy.Kept:
        return raw_copy.keep_from(self.mirror, raw_sha256, address, self.store, self.site.open)

    def test_a_copy_at_an_address_is_kept_where_no_snapshot_links_a_capture(self) -> None:
        self.name(capture_url=None)
        moved = Response(302, head={"Location": "https://files.example/b.pdf"})
        self.site = Site({COPY: moved, "https://files.example/b.pdf": Response(body=RAW)})
        kept = self.give()
        self.assertEqual(self.store.get(RAW_SHA256), RAW)
        self.assertEqual([headers for _, _, headers in self.site.requests], [{}, {}])
        self.assertEqual(
            raw_copy.summary(kept),
            [
                "raw copy whose snapshots link no capture",
                "  taken from https://files.example/b.pdf, an address given by hand",
                f"  stored in {self.store.name}",
                READ_BACK,
            ],
        )
        with mock.patch.object(store.LocalStore, "put", side_effect=AssertionError):
            held = raw_copy.summary(self.give())
        self.assertIn(f"  {self.store.name} holds it already, so nothing was stored", held)

    def test_an_address_is_refused_before_the_store_is_asked_anything(self) -> None:
        self.name(capture_url=None)
        to_http = Response(302, head={"Location": "http://news.example/a.pdf"})
        small = fetch.Limits(max_bytes=len(RAW) - 1, timeout=60.0, max_redirects=5)
        self.store = mock.Mock(spec=store.LocalStore)
        for name, address, answer, limits, message in (
            ("wrong hash", COPY, Response(body=OTHER), importer_fixtures.LIMITS, "nothing is"),
            ("http", "http://news.example/a.pdf", None, importer_fixtures.LIMITS, "not an https"),
            ("credentials", "https://a:b@news.example/", None, importer_fixtures.LIMITS, "not an"),
            ("redirect to http", COPY, to_http, importer_fixtures.LIMITS, "not an https"),
            ("too large", COPY, Response(body=RAW), small, "larger than the limit"),
            ("in gzip", COPY, Response(body=CODED, head=GZIP), importer_fixtures.LIMITS, "compr"),
        ):
            self.site = Site({} if answer is None else {COPY: answer})
            with (
                self.subTest(name),
                mock.patch.object(fetch, "load_limits", return_value=limits),
                self.assertRaisesRegex((raw_copy.RawCopyError, fetch.FetchError), message),
            ):
                self.give(address)
            self.assertEqual(len(self.site.requests), 0 if answer is None else 1)
        self.assertEqual(self.store.mock_calls, [])

    def test_an_address_goes_with_a_manual_import_that_links_no_capture_only(self) -> None:
        self.site = Site({COPY: Response(body=RAW)})
        for name, fields, asked, message in (
            ("a capture", {}, RAW_SHA256, "links a capture, so give no address"),
            ("a hash that main does not name", {"capture_url": None}, "0" * 64, "manual names"),
            (
                "a fetched snapshot",
                {"capture_url": None, "verification": "fetched"},
                RAW_SHA256,
                "manual names",
            ),
        ):
            self.name(**fields)
            with self.subTest(name), self.assertRaisesRegex(raw_copy.RawCopyError, message):
                self.give(raw_sha256=asked)
        self.assert_nothing_done()

    def relate(self, related: str = RAW_SHA256, **fields: object) -> None:
        """Name a file in related only, in the norm entry of an import by hand, or otherwise."""
        cut = {"verification": "manual", "raw_sha256": CUT_SHA256, "norm": "ZZ-ACT-2025-7"}
        importer_fixtures.write_entries(self.mirror, {**cut, **fields})
        record = {
            "norm": "ZZ-CORRECTION-2025-9",
            "url": PAGE,
            "raw_sha256": related,
            "fetched_at": "2026-12-09T09:00:00Z",
        }
        entry = {"norm": "ZZ-ACT-2025-7", "raw_sha256": CUT_SHA256, "first_published": True}
        importer_fixtures.write_norms(self.mirror, {}, {**entry, "related": [record]})

    def test_a_file_that_only_related_names_is_kept_from_an_address(self) -> None:
        self.relate()
        self.site = Site({COPY: Response(body=RAW)})
        self.assertEqual(
            raw_copy.summary(self.give()),
            [
                "raw copy that the entry of ZZ-ACT-2025-7 names in related",
                f"  taken from {COPY}, an address given by hand",
                f"  stored in {self.store.name}",
                READ_BACK,
            ],
        )
        self.assertEqual(self.store.get(RAW_SHA256), RAW)
        with mock.patch.object(store.LocalStore, "put", side_effect=AssertionError):
            held = raw_copy.summary(self.give())
        self.assertIn(f"  {self.store.name} holds it already, so nothing was stored", held)

    def test_a_file_that_only_related_names_is_refused_without_an_address(self) -> None:
        self.relate()
        for place in (None, self.place):
            with (
                self.subTest(place),
                self.assertRaisesRegex(raw_copy.RawCopyError, "give the address of a copy"),
            ):
                self.keep(place)
        self.assert_nothing_done()

    def test_a_file_at_an_address_with_another_hash_than_related_names_is_refused(self) -> None:
        self.relate()
        self.site = Site({COPY: Response(body=OTHER)})
        with self.assertRaisesRegex(raw_copy.RawCopyError, "so nothing is stored"):
            self.give()
        self.assertFalse(self.evidence.exists())

    def test_a_file_that_no_manual_import_on_main_names_in_related_is_refused(self) -> None:
        self.site = Site({COPY: Response(body=RAW)})
        for name, related, fields in (
            ("named nowhere", store.digest(OTHER), {}),
            ("the norm's snapshots were fetched", RAW_SHA256, {"verification": "fetched"}),
            ("the snapshot is of another norm", RAW_SHA256, {"norm": "ZZ-ACT-2025-8"}),
            ("the snapshot is of another raw copy", RAW_SHA256, {"raw_sha256": "0" * 64}),
        ):
            self.relate(related, **fields)
            for run in (self.keep, self.give):
                with (
                    self.subTest(name, run=run.__name__),
                    self.assertRaisesRegex(raw_copy.RawCopyError, "names it in related"),
                ):
                    run()
        self.assert_nothing_done()

    def test_a_file_that_only_an_open_pull_request_names_in_related_is_refused(self) -> None:
        main = self.mirror
        self.mirror = importer_fixtures.mirror(main.parent / "branch")
        self.relate()
        self.mirror = main
        self.site = Site({COPY: Response(body=RAW)})
        for run in (self.keep, self.give):
            with (
                self.subTest(run.__name__),
                self.assertRaisesRegex(raw_copy.RawCopyError, "names it in related"),
            ):
                run()
        self.assert_nothing_done()
        workflow = (importer_fixtures.ROOT / ".github/workflows/raw-copy.yml").read_text("utf-8")
        self.assertIn("if: github.ref == 'refs/heads/main'", workflow)
        self.assertNotIn(" ref:", workflow)

    def test_a_held_copy_with_other_bytes_fails_the_run_and_is_not_replaced(self) -> None:
        self.name()
        self.store.put(RAW)
        path = self.evidence / store.object_key(RAW_SHA256)
        path.write_bytes(OTHER)
        with self.assertRaisesRegex(store.StoreError, "does not hold the bytes"):
            self.keep()
        self.assertEqual(path.read_bytes(), OTHER)
        self.assertEqual(self.site.requests, [])


if __name__ == "__main__":
    unittest.main()

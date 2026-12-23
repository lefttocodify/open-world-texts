"""Tests for fetching a page within the approved domains and the limits."""

from __future__ import annotations

import dataclasses
import gzip
import http.client
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fetch
import importer_fixtures
from importer_fixtures import LIMITS, Response, Site

DOMAINS = frozenset({"www.boe.es", "boe.es"})
PAGE = "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/BOE-A-2018-16672"
BODY = b"<response>the page</response>\n"


class Fetch(unittest.TestCase):
    def test_a_page_on_the_list_is_fetched_byte_for_byte(self) -> None:
        site = Site({PAGE: Response(body=BODY, head={"Content-Type": "application/xml"})})
        page = fetch.fetch(PAGE, DOMAINS, LIMITS, "application/xml", site.open)
        self.assertEqual(page.data, BODY)
        self.assertEqual(page.url, PAGE)
        self.assertEqual(page.content_type, "application/xml")
        self.assertRegex(page.fetched_at, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(site.requests, [("GET", PAGE, {"Accept": "application/xml"})])

    def test_a_fragment_is_not_sent(self) -> None:
        site = Site({PAGE: Response(body=BODY)})
        fetch.fetch(PAGE + "#a1", DOMAINS, LIMITS, None, site.open)
        self.assertEqual(site.requests, [("GET", PAGE, {})])

    def test_a_link_off_the_list_is_refused_before_any_request(self) -> None:
        site = Site({})
        for url in ("https://example.com/", "http://www.boe.es/x", "https://www.boe.es:8443/x"):
            with self.subTest(url), self.assertRaisesRegex(fetch.FetchError, "approved domain"):
                fetch.fetch(url, DOMAINS, LIMITS, None, site.open)
        self.assertEqual(site.requests, [])

    def test_a_redirect_on_the_list_is_followed(self) -> None:
        moved = "https://boe.es/elsewhere"
        site = Site({PAGE: Response(301, head={"Location": moved}), moved: Response(body=BODY)})
        page = fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)
        self.assertEqual(page.url, moved)
        self.assertEqual(page.data, BODY)

    def test_a_relative_redirect_stays_on_its_host(self) -> None:
        site = Site(
            {
                PAGE: Response(302, head={"Location": "/other?id=1"}),
                "https://www.boe.es/other?id=1": Response(body=BODY),
            }
        )
        page = fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)
        self.assertEqual(page.url, "https://www.boe.es/other?id=1")

    def test_a_redirect_off_the_list_is_refused_and_not_followed(self) -> None:
        for location in ("https://evil.example/page", "http://www.boe.es/page"):
            site = Site({PAGE: Response(302, head={"Location": location})})
            with self.subTest(location), self.assertRaisesRegex(fetch.FetchError, location):
                fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)
            self.assertEqual([url for _, url, _ in site.requests], [PAGE])

    def test_too_many_redirects_are_refused(self) -> None:
        site = Site({PAGE: Response(302, head={"Location": PAGE})})
        with self.assertRaisesRegex(fetch.FetchError, "more than 5 redirects"):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)
        self.assertEqual(len(site.requests), 6)

    def test_a_redirect_without_a_location_is_refused(self) -> None:
        site = Site({PAGE: Response(302)})
        with self.assertRaisesRegex(fetch.FetchError, "nowhere"):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)

    def test_an_oversized_response_is_refused(self) -> None:
        small = fetch.Limits(max_bytes=10, timeout=60.0, max_redirects=5)
        cases = {
            "said": Response(body=BODY, head={"Content-Length": str(len(BODY))}),
            "unsaid": Response(body=BODY),
            "understated": Response(body=BODY, head={"Content-Length": "5"}),
        }
        for name, response in cases.items():
            site = Site({PAGE: response})
            with self.subTest(name), self.assertRaisesRegex(fetch.FetchError, "limit of 10"):
                fetch.fetch(PAGE, DOMAINS, small, None, site.open)

    def test_a_page_of_exactly_the_limit_is_kept(self) -> None:
        exact = fetch.Limits(max_bytes=len(BODY), timeout=60.0, max_redirects=5)
        site = Site({PAGE: Response(body=BODY, head={"Content-Length": str(len(BODY))})})
        self.assertEqual(fetch.fetch(PAGE, DOMAINS, exact, None, site.open).data, BODY)

    def test_a_body_cut_short_is_refused(self) -> None:
        cut = Response(body=BODY[:-1], head={"Content-Length": str(len(BODY))})
        site = Site({PAGE: cut})
        said = f"cut short: {len(BODY) - 1} bytes came of {len(BODY)}"
        with self.assertRaisesRegex(fetch.FetchError, said):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)

    def test_a_connection_that_closes_early_is_a_body_cut_short(self) -> None:
        """The standard library's own response gives the bytes that came, and no error."""
        near, far = socket.socketpair()
        self.addCleanup(near.close)
        with far:
            far.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nshort")
        response = http.client.HTTPResponse(near)
        self.addCleanup(response.close)
        response.begin()

        class Closing:
            def request(self, *_: object, **__: object) -> None: ...
            def getresponse(self) -> fetch.Response:
                return response

            def close(self) -> None: ...

        with self.assertRaisesRegex(fetch.FetchError, "5 bytes came of 9"):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, lambda *_: Closing())

    def test_a_compressed_body_is_refused(self) -> None:
        coded = gzip.compress(BODY)
        for coding in ("gzip", "x-gzip", "br", "deflate", "zstd", "gzip, br"):
            site = Site({PAGE: Response(body=coded, head={"Content-Encoding": coding})})
            with self.subTest(coding), self.assertRaisesRegex(fetch.FetchError, "compressed"):
                fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)

    def test_a_body_in_a_coding_the_caller_undoes_comes_as_it_is(self) -> None:
        coded = gzip.compress(BODY)
        taken = dataclasses.replace(LIMITS, codings=("gzip",))
        for given in ("gzip", "GZIP"):
            site = Site({PAGE: Response(body=coded, head={"Content-Encoding": given})})
            page = fetch.fetch(PAGE, DOMAINS, taken, None, site.open)
            self.assertEqual((page.data, page.coding), (coded, "gzip"))
        site = Site({PAGE: Response(body=BODY)})
        page = fetch.fetch(PAGE, DOMAINS, taken, None, site.open)
        self.assertEqual((page.data, page.coding), (BODY, None))
        for other in ("br", "gzip, br"):
            site = Site({PAGE: Response(body=coded, head={"Content-Encoding": other})})
            with self.subTest(other), self.assertRaisesRegex(fetch.FetchError, "compressed"):
                fetch.fetch(PAGE, DOMAINS, taken, None, site.open)

    def test_an_error_from_the_publisher_is_refused(self) -> None:
        site = Site({PAGE: Response(500)})
        with self.assertRaisesRegex(fetch.FetchError, "answered 500"):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)
        with self.assertRaisesRegex(fetch.FetchError, "answered 404"):
            fetch.fetch(PAGE + "/missing", DOMAINS, LIMITS, None, site.open)

    def test_a_fetch_slower_than_the_time_limit_is_refused(self) -> None:
        site = Site({PAGE: Response(body=BODY)})
        clock = iter([0.0, 61.0])
        with (
            mock.patch.object(time, "monotonic", lambda: next(clock)),
            self.assertRaisesRegex(fetch.FetchError, "longer than 60 seconds"),
        ):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)

    def test_a_connection_that_fails_is_a_fetch_error(self) -> None:
        def refuse(host: str, timeout: float) -> fetch.Connection:
            raise ConnectionRefusedError(host)

        with self.assertRaisesRegex(fetch.FetchError, "www.boe.es"):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, refuse)


class FetchPart(unittest.TestCase):
    def test_a_part_is_asked_for_by_the_positions_of_its_bytes(self) -> None:
        moved = "https://boe.es/elsewhere"
        site = Site({PAGE: Response(302, head={"Location": moved}), moved: Response(206, BODY)})
        part = range(700, 700 + len(BODY))
        self.assertEqual(fetch.fetch_part(PAGE, DOMAINS, LIMITS, part, site.open), BODY)
        asked = {"Range": f"bytes=700-{699 + len(BODY)}"}
        self.assertEqual(site.requests, [("GET", PAGE, asked), ("GET", moved, asked)])

    def test_an_answer_that_is_not_the_part_is_refused(self) -> None:
        cases = {
            "answered 200": Response(body=BODY),
            "answered 416": Response(416),
            f"{len(BODY) - 1} bytes came of the {len(BODY)} from byte 700": Response(206, BODY[1:]),
        }
        for said, response in cases.items():
            site = Site({PAGE: response})
            part = range(700, 700 + len(BODY))
            with self.subTest(said), self.assertRaisesRegex(fetch.FetchError, said):
                fetch.fetch_part(PAGE, DOMAINS, LIMITS, part, site.open)

    def test_a_part_is_no_whole_page(self) -> None:
        site = Site({PAGE: Response(206, BODY)})
        with self.assertRaisesRegex(fetch.FetchError, "answered 206"):
            fetch.fetch(PAGE, DOMAINS, LIMITS, None, site.open)

    def test_a_part_is_fetched_by_the_rules_of_a_page(self) -> None:
        site = Site({PAGE: Response(206, BODY)})
        with self.assertRaisesRegex(fetch.FetchError, "approved domain"):
            fetch.fetch_part("https://example.com/", DOMAINS, LIMITS, range(5), site.open)
        self.assertEqual(site.requests, [])
        small = fetch.Limits(max_bytes=10, timeout=60.0, max_redirects=5)
        with self.assertRaisesRegex(fetch.FetchError, "limit of 10"):
            fetch.fetch_part(PAGE, DOMAINS, small, range(len(BODY)), site.open)


class Settings(unittest.TestCase):
    def test_the_repository_settings_hold_the_limits(self) -> None:
        limits = fetch.load_limits(importer_fixtures.ROOT)
        self.assertGreater(limits.max_bytes, 1024 * 1024)
        self.assertGreater(limits.timeout, 0)
        self.assertGreater(limits.max_redirects, 0)

    def test_limits_that_are_not_positive_whole_numbers_are_refused(self) -> None:
        cases = (
            "[fetch]\nmax_bytes = 0\ntimeout = 1\nmax_redirects = 1\n",
            "[fetch]\nmax_bytes = 1\ntimeout = 1.5\nmax_redirects = 1\n",
            "[fetch]\nmax_bytes = 1\ntimeout = 1\n",
            "[fetch]\nmax_bytes = true\ntimeout = 1\nmax_redirects = 1\n",
            "",
        )
        for text in cases:
            with self.subTest(text), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / fetch.SETTINGS
                path.parent.mkdir(parents=True)
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(fetch.FetchError):
                    fetch.load_limits(Path(folder))


if __name__ == "__main__":
    unittest.main()

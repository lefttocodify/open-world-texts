"""Tests for asking a web archive for a capture of a fetched page."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import capture
import fetch
import importer_fixtures
from importer_fixtures import Response, Site

PAGE = "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/BOE-A-2018-16672"
SETTINGS = capture.Settings(
    "https://web.archive.org/save/", "https://web.archive.org/web/", timeout=5.0
)
ASK = SETTINGS.save_url + PAGE
CAPTURE = f"https://web.archive.org/web/20261210084420/{PAGE}"


class RequestCapture(unittest.TestCase):
    def test_the_capture_the_archive_names_is_returned(self) -> None:
        for head in (
            {"Content-Location": f"/web/20261210084420/{PAGE}"},
            {"Location": CAPTURE},
        ):
            site = Site({ASK: Response(302 if "Location" in head else 200, head=head)})
            with self.subTest(head):
                self.assertEqual(capture.request_capture(PAGE, SETTINGS, site.open), CAPTURE)
                self.assertEqual([url for _, url, _ in site.requests], [ASK])

    def test_no_capture_is_none(self) -> None:
        cases = {
            "an error": Response(429),
            "no link": Response(200),
            "a link elsewhere": Response(302, head={"Location": "https://web.archive.org/login"}),
            "another archive": Response(
                302, head={"Location": f"https://archive.example/web/20261210084420/{PAGE}"}
            ),
        }
        for name, response in cases.items():
            site = Site({ASK: response})
            with self.subTest(name):
                self.assertIsNone(capture.request_capture(PAGE, SETTINGS, site.open))

    def test_an_archive_out_of_reach_is_none(self) -> None:
        def refuse(host: str, timeout: float) -> fetch.Connection:
            raise TimeoutError(host)

        self.assertIsNone(capture.request_capture(PAGE, SETTINGS, refuse))


class TimeOf(unittest.TestCase):
    def test_the_time_of_a_capture_is_in_its_link(self) -> None:
        link = "https://web.archive.org/web/20261210084420/https://www.boe.es/x"
        self.assertEqual(capture.time_of(link), "2026-12-10T08:44:20Z")
        for wrong in (
            "https://web.archive.org/web/2026121008442/https://www.boe.es/x",
            "https://web.archive.org/web/20261310084420/https://www.boe.es/x",
            "https://web.archive.org/web/20261210084420/ftp://www.boe.es/x",
            "https://web.archive.org/web/https://www.boe.es/x",
        ):
            with self.subTest(wrong):
                self.assertIsNone(capture.time_of(wrong))


class Settings(unittest.TestCase):
    def test_the_repository_settings_name_the_archive(self) -> None:
        settings = capture.load_settings(importer_fixtures.ROOT)
        self.assertTrue(settings.save_url.startswith("https://"))
        self.assertTrue(settings.capture_prefix.startswith("https://"))

    def test_wrong_settings_are_refused(self) -> None:
        cases = (
            '[capture]\nsave_url = "http://a/"\ncapture_prefix = "https://b/"\ntimeout = 1\n',
            '[capture]\nsave_url = "https://a/"\ncapture_prefix = "https://b/"\ntimeout = 0\n',
            '[capture]\nsave_url = "https://a/"\ntimeout = 1\n',
            "",
        )
        for text in cases:
            with self.subTest(text), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / fetch.SETTINGS
                path.parent.mkdir(parents=True)
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(capture.CaptureError):
                    capture.load_settings(Path(folder))


if __name__ == "__main__":
    unittest.main()

"""Tests for the web archives that a manual import can take its raw copy from."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import archives
import fixtures

PAGE = "https://laws.zz.example/acts/2026/1/en"
WAYBACK = "https://web.archive.org/web/"
INDEX = "https://index.commoncrawl.org/CC-MAIN-2026-50-index?output=json"


class CaptureTimes(unittest.TestCase):
    def setUp(self) -> None:
        self.known = archives.load(fixtures.ROOT)

    def time(self, link: str, page: str = PAGE) -> str | None:
        return archives.capture_time(self.known, link, page)

    def test_each_archive_has_its_own_form(self) -> None:
        self.assertEqual(
            [archive.name for archive in self.known], ["Wayback Machine", "Common Crawl"]
        )
        for link in (
            f"{WAYBACK}20261210084420/{PAGE}",
            f"{INDEX}&from=20261210084420&to=20261210084420&url={PAGE}",
        ):
            with self.subTest(link):
                self.assertEqual(self.time(link), "2026-12-10T08:44:20Z")

    def test_a_link_of_another_form_gives_no_time(self) -> None:
        for link in (
            f"{WAYBACK}20261210084420id_/{PAGE}",
            f"{WAYBACK}20261310084420/{PAGE}",
            f"{WAYBACK}20261210084420/{PAGE}/2",
            f"https://archive.example/web/20261210084420/{PAGE}",
            f"{INDEX}&from=20261210084420&to=20261210084421&url={PAGE}",
            f"{INDEX}&from=20261210084420&to=20261210084420&url={PAGE}/2",
            f"{INDEX}&url={PAGE}",
            f"{INDEX.replace('CC-MAIN-2026-50', 'x/y')}"
            f"&from=20261210084420&to=20261210084420&url={PAGE}",
        ):
            with self.subTest(link):
                self.assertIsNone(self.time(link))

    def test_a_query_gives_the_page_percent_encoded(self) -> None:
        page = "https://laws.zz.example/act?id=1&lang=en"
        times = "&from=20261210084420&to=20261210084420&url="
        self.assertEqual(self.time(f"{WAYBACK}20261210084420/{page}", page), "2026-12-10T08:44:20Z")
        self.assertEqual(
            self.time(f"{INDEX}{times}https://laws.zz.example/act%3Fid%3D1%26lang%3Den", page),
            "2026-12-10T08:44:20Z",
        )
        self.assertIsNone(self.time(f"{INDEX}{times}{page}", page))


class BytesLinks(unittest.TestCase):
    def link(self, link: str, page: str = PAGE) -> str | None:
        return archives.bytes_link(archives.load(fixtures.ROOT), link, page)

    def test_each_archive_links_the_original_bytes_of_a_capture(self) -> None:
        times = "&from=20261210084420&to=20261210084420&url="
        self.assertEqual(
            self.link(f"{WAYBACK}20261210084420/{PAGE}"), f"{WAYBACK}20261210084420id_/{PAGE}"
        )
        self.assertEqual(
            self.link(f"{INDEX}{times}{PAGE}"),
            "https://data.commoncrawl.org/{file}",
        )
        page = "https://laws.zz.example/act?id=1&lang=en"
        self.assertEqual(
            self.link(f"{WAYBACK}20261210084420/{page}", page),
            f"{WAYBACK}20261210084420id_/{page}",
        )

    def test_a_link_to_no_capture_of_the_page_in_a_listed_archive_gives_none(self) -> None:
        for link in (
            f"{WAYBACK}20261210084420/{PAGE}/2",
            f"{WAYBACK}20261210084420id_/{PAGE}",
            f"https://archive.example/web/20261210084420/{PAGE}",
            f"{INDEX}&url={PAGE}",
        ):
            with self.subTest(link):
                self.assertIsNone(self.link(link))


class Settings(unittest.TestCase):
    def test_a_list_that_cannot_be_used_is_refused(self) -> None:
        def archive(form: str, bytes_form: str = "https://b/{file}") -> str:
            links = f'capture_url = "{form}"\nbytes_url = "{bytes_form}"\n'
            return f'[[manual.archives]]\nname = "A"\n{links}'

        form = "https://a/{time}/{page}"
        numbers = "name = 1\ncapture_url = 2\nbytes_url = 3\n"
        cases = {
            "no file": (None, "tools/import.toml"),
            "not TOML": ("[[manual", "tools/import.toml"),
            "no list": ("[capture]\ntimeout = 1\n", "no [[manual.archives]] tables"),
            "another key": (archive(form) + "x = 1\n", "has exactly"),
            "a missing key": (archive(form).replace("bytes_url", "# "), "has exactly"),
            "a number": (f"[[manual.archives]]\n{numbers}", "are strings"),
            "not https": (archive("http://a/{time}/{page}"), "capture_url of A must be"),
            "no time": (archive("https://a/{page}"), "capture_url of A must be"),
            "no page": (archive("https://a/{time}"), "capture_url of A must be"),
            "another part": (archive("https://a/{time}/{page}{x}"), "capture_url of A must be"),
            "bytes, not https": (archive(form, "http://b/{file}"), "bytes_url of A must be"),
            "bytes, no part": (archive(form, "https://b/"), "bytes_url of A must be"),
            "bytes, no page": (archive(form, "https://b/{time}"), "bytes_url of A must be"),
            "bytes, another part": (archive(form, "https://b/{file}{x}"), "bytes_url of A must be"),
        }
        for name, (text, message) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                if text is not None:
                    fixtures.write(Path(folder), archives.SETTINGS_FILE, text)
                with self.assertRaises(archives.ArchiveError) as refused:
                    archives.load(Path(folder))
                self.assertIn(message, str(refused.exception))


if __name__ == "__main__":
    unittest.main()

"""Tests for the snapshot check: one file at a time, and the rules across files."""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixtures
import snapshots

RESTRICTED = """
[[licences]]
licence = "zz-restricted"
name = "Invented restricted terms"
url = "https://laws.zz.example/terms"
licence_class = "restricted"
"""


class SnapshotCheck(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = fixtures.make_repo(Path(self.folder.name))

    def tearDown(self) -> None:
        self.folder.cleanup()

    def check(self, files: dict[str, bytes]) -> tuple[list[snapshots.Snapshot], list[str]]:
        for path, data in files.items():
            fixtures.write(self.root, path, data)
        return snapshots.check_all(self.root, sorted(files))

    def problems(self, data: bytes, path: str = fixtures.PATH) -> list[str]:
        return self.check({path: data})[1]

    def assert_problem(self, data: bytes, message: str, path: str = fixtures.PATH) -> None:
        problems = self.problems(data, path)
        self.assertTrue(any(message in problem for problem in problems), problems)

    def test_a_valid_snapshot(self) -> None:
        data = fixtures.snapshot()
        found, problems = self.check({fixtures.PATH: data})
        self.assertEqual(problems, [])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].path, fixtures.PATH)
        self.assertEqual(found[0].text_sha256, hashlib.sha256(fixtures.TEXT).hexdigest())
        self.assertEqual(found[0].file_sha256, hashlib.sha256(data).hexdigest())
        self.assertEqual(found[0].key.jurisdiction, "ZZ")

    def test_valid_variants(self) -> None:
        variants = {
            "a manual import": fixtures.snapshot(
                verification="manual", raw_sha256=None, fetched_at=None
            ),
            "a consolidated text": fixtures.snapshot(
                authentic=False, gazette="https://laws.zz.example/gazette/2026/4"
            ),
            "a secondary source": fixtures.snapshot(authentic=False, tier="secondary"),
            "a capture": fixtures.snapshot(
                capture="captured",
                capture_url="https://web.archive.org/web/20261209090000/https://laws.zz.example/",
            ),
            "a requested import": fixtures.snapshot(
                requested_by="ada-example", requested_by_id=1234567
            ),
            "a requested first-published wording": fixtures.snapshot(
                authentic=False,
                gazette="https://laws.zz.example/gazette/2026/4",
                first_published=True,
                requested_by="ada-example",
                requested_by_id=1234567,
            ),
            "a first-published wording": fixtures.snapshot(
                authentic=False,
                gazette="https://laws.zz.example/gazette/2026/4",
                first_published=True,
            ),
            "no act": fixtures.snapshot(act=None),
        }
        for name, data in variants.items():
            with self.subTest(name):
                self.assertEqual(self.problems(data), [])

    def test_the_front_matter_must_agree_with_the_path(self) -> None:
        cases = {
            "ZZ/example-act/2@2026-01-01.en.md": "the file name says 'example-act/2'",
            "ZZ/example-act/1@2026-02-01.en.md": "the file name says '2026-02-01'",
            "ZZ/example-act/1@2026-01-01.fr.md": "the file name says 'fr'",
        }
        for path, message in cases.items():
            with self.subTest(path=path):
                self.assert_problem(fixtures.snapshot(), message, path)
                (self.root / path).unlink()

    def test_the_hash_must_be_the_hash_of_the_text(self) -> None:
        self.assert_problem(fixtures.snapshot(sha256="1" * 64), "but the text hashes to")

    def test_the_text_must_be_in_stored_form(self) -> None:
        self.assert_problem(fixtures.snapshot(b"Line.\r\n"), "carriage return")
        self.assert_problem(fixtures.snapshot(b"One.\nTwo. \n"), "line 27: ends with a space")

    def test_the_schema_rules(self) -> None:
        cases = {
            "status": (fixtures.snapshot(status="in force"), "status:"),
            "fetched without raw copy": (
                fixtures.snapshot(raw_sha256=None, fetched_at=None),
                "raw_sha256: must not be empty",
            ),
            "fetch time without raw copy": (
                fixtures.snapshot(verification="manual", raw_sha256=None),
                "fetched_at: must be empty",
            ),
            "raw copy without fetch time": (
                fixtures.snapshot(fetched_at=None),
                "fetched_at: must not be empty",
            ),
            "captured without link": (
                fixtures.snapshot(capture="captured"),
                "capture_url: must not be empty",
            ),
            "link without capture": (
                fixtures.snapshot(capture_url="https://web.archive.org/web/2026/x"),
                "capture_url: must be empty",
            ),
            "official consolidated text without gazette": (
                fixtures.snapshot(authentic=False),
                "gazette: must not be empty",
            ),
            "unknown normalisation": (fixtures.snapshot(norm=2), "norm:"),
            "bad login": (
                fixtures.snapshot(requested_by="-ada", requested_by_id=1234567),
                "requested_by:",
            ),
            "a requester without its id": (
                fixtures.snapshot(requested_by="ada-example"),
                "requested_by_id: is missing",
            ),
            "an id without a requester": (
                fixtures.snapshot(requested_by_id=1234567),
                "requested_by: must not be empty",
            ),
            "an id that is no account's": (
                fixtures.snapshot(requested_by="ada-example", requested_by_id=0),
                "requested_by_id: must be at least 1",
            ),
            "bad url": (fixtures.snapshot(url="ftp://laws.zz.example/"), "url:"),
            "first_published false": (
                fixtures.snapshot(first_published=False),
                "first_published:",
            ),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                self.assert_problem(data, message)

    def test_a_capture_is_not_made_before_the_fetch(self) -> None:
        archive = "https://web.archive.org/web/"
        page = "https://laws.zz.example/acts/2026/1/en"
        later = fixtures.snapshot(capture="captured", capture_url=f"{archive}20261209090001/{page}")
        self.assertEqual(self.problems(later), [])
        self.assert_problem(
            fixtures.snapshot(capture="captured", capture_url=f"{archive}20261209085959/{page}"),
            "the capture in capture_url was made at 2026-12-09T08:59:59Z, "
            "before the raw copy was fetched, 2026-12-09T09:00:00Z",
        )
        self.assert_problem(
            fixtures.snapshot(capture="captured", capture_url=f"{archive}{page}"),
            "gives no time the capture was made",
        )

    def test_a_manual_import_links_a_capture_in_either_archive(self) -> None:
        page = "https://laws.zz.example/acts/2026/1/en"
        index = "https://index.commoncrawl.org/CC-MAIN-2026-50-index?output=json"
        links = {
            "the Wayback Machine": "https://web.archive.org/web/{time}/" + page,
            "Common Crawl": index + "&from={time}&to={time}&url=" + page,
        }

        def manual(link: str) -> bytes:
            return fixtures.snapshot(verification="manual", capture="captured", capture_url=link)

        for name, form in links.items():
            with self.subTest(name):
                link = form.format(time="20261209090000")
                self.assertEqual(self.problems(manual(link)), [])
                self.assert_problem(
                    manual(form.format(time="20261209085959")),
                    "the capture in capture_url was made at 2026-12-09T08:59:59Z, "
                    "before the raw copy was fetched, 2026-12-09T09:00:00Z",
                )
                self.assert_problem(
                    manual(link + "/2"),
                    f"is no link to a capture of {page} in an archive that tools/import.toml lists",
                )

    def test_only_a_manual_import_links_a_capture_in_common_crawl(self) -> None:
        link = (
            "https://index.commoncrawl.org/CC-MAIN-2026-50-index?output=json"
            "&from=20261209090000&to=20261209090000&url=https://laws.zz.example/acts/2026/1/en"
        )
        self.assert_problem(
            fixtures.snapshot(capture="captured", capture_url=link),
            f"capture_url {link} gives no time the capture was made",
        )

    def test_dates_must_be_real_and_agree(self) -> None:
        self.assert_problem(
            fixtures.snapshot(retrieved="2026-12-08"),
            "retrieved is 2026-12-08 but fetched_at is on 2026-12-09",
        )
        self.assert_problem(
            fixtures.snapshot(
                verification="manual", raw_sha256=None, fetched_at=None, retrieved="2026-02-30"
            ),
            "retrieved '2026-02-30' is not a real date",
        )

    def test_the_licence_must_be_listed_and_open(self) -> None:
        self.assert_problem(fixtures.snapshot(licence="mit"), "licence 'mit' is not in")
        with (self.root / "tools" / "licences.toml").open("a", encoding="utf-8") as file:
            file.write(RESTRICTED)
        self.assert_problem(fixtures.snapshot(licence="zz-restricted"), "only under an open")

    def test_a_file_that_is_not_a_snapshot(self) -> None:
        self.assert_problem(b"# Notes\n", "not a snapshot file name", "ZZ/README.md")
        self.assert_problem(b"# Notes\n", "does not start with a line '---'")

    def test_a_file_taken_down_keeps_its_front_matter_and_no_text(self) -> None:
        data = fixtures.snapshot()
        front = data[: len(data) - len(fixtures.TEXT)]
        fixtures.write(self.root, fixtures.PATH, front)
        found, problems = snapshots.check_all(
            self.root, [fixtures.PATH], {fixtures.PATH: "2026-12-10"}
        )
        self.assertEqual(problems, [])
        self.assertEqual(found[0].taken_down, "2026-12-10")
        self.assertEqual(found[0].text_sha256, hashlib.sha256(fixtures.TEXT).hexdigest())
        self.assertEqual(found[0].file_sha256, hashlib.sha256(front).hexdigest())

    def test_a_file_taken_down_holds_no_text(self) -> None:
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        problems = snapshots.check_all(self.root, [fixtures.PATH], {fixtures.PATH: "2026-12-10"})[1]
        self.assertEqual(
            problems,
            [f"{fixtures.PATH}: the takedown list names this file, but it still holds text"],
        )

    def test_only_the_takedown_list_may_leave_a_file_without_text(self) -> None:
        data = fixtures.snapshot()
        self.assert_problem(data[: len(data) - len(fixtures.TEXT)], "but the text hashes to")

    def test_a_marker_holds_no_title_and_no_text(self) -> None:
        marker = "ZZ/example-act/1@2026-06-01.en.md"
        found, problems = self.check(
            {
                fixtures.PATH: fixtures.snapshot(),
                marker: fixtures.snapshot(b"", version="2026-06-01", status="not-held", title=None),
            }
        )
        self.assertEqual(problems, [])
        self.assertEqual(found[1].text_sha256, hashlib.sha256(b"").hexdigest())
        cases = {
            "with text": (
                fixtures.snapshot(
                    status="not-held", title=None, sha256=hashlib.sha256().hexdigest()
                ),
                "its status is not-held, a marker, but it holds text",
            ),
            "with the hash of a text": (
                fixtures.snapshot(
                    b"",
                    status="not-held",
                    title=None,
                    sha256=hashlib.sha256(fixtures.TEXT).hexdigest(),
                ),
                "sha256:",
            ),
            "with a title": (fixtures.snapshot(b"", status="not-held"), "title:"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                self.assert_problem(data, message)

    def test_a_marker_is_not_taken_down(self) -> None:
        fixtures.write(
            self.root, fixtures.PATH, fixtures.snapshot(b"", status="not-held", title=None)
        )
        problems = snapshots.check_all(self.root, [fixtures.PATH], {fixtures.PATH: "2026-12-10"})[1]
        self.assertEqual(
            problems,
            [
                f"{fixtures.PATH}: the takedown list names this file, but a marker holds no text "
                "to take down"
            ],
        )

    def test_a_marker_may_not_follow_a_marker(self) -> None:
        first, second = "ZZ/example-act/1@2026-06-01.en.md", "ZZ/example-act/1@2026-09-01.en.md"
        other = b"1. Example\n\nAn amended text for a test.\n"
        unheld = {"status": "not-held", "title": None}
        files = {
            fixtures.PATH: fixtures.snapshot(),
            first: fixtures.snapshot(b"", version="2026-06-01", **unheld),
            second: fixtures.snapshot(b"", version="2026-09-01", **unheld),
        }
        self.assertEqual(
            self.check(files)[1],
            [
                f"{second}: a marker right after {first}, another marker; the first already "
                "says that the mirror holds no wording from its day"
            ],
        )
        files[second] = fixtures.snapshot(other, version="2026-09-01")
        files["ZZ/example-act/1@2027-01-01.en.md"] = fixtures.snapshot(
            b"", version="2027-01-01", **unheld
        )
        self.assertEqual(self.check(files)[1], [])

    def test_files_outside_jurisdiction_folders_are_not_snapshots(self) -> None:
        paths = ["README.md", "docs/a@2026-01-01.en.md", "manifest/ZZ.json", "tools/x.py"]
        self.assertEqual(snapshots.snapshot_paths([*paths, fixtures.PATH]), [fixtures.PATH])

    def test_a_link_is_refused(self) -> None:
        target = fixtures.write(self.root, "elsewhere.md", fixtures.snapshot())
        link = self.root / fixtures.PATH
        link.parent.mkdir(parents=True)
        link.symlink_to(target)
        problems = snapshots.check_all(self.root, [fixtures.PATH])[1]
        self.assertEqual(
            problems,
            [f"{fixtures.PATH}: a jurisdiction folder holds only regular files, not links"],
        )

    def test_a_new_version_needs_new_wording(self) -> None:
        later = "ZZ/example-act/1@2026-06-01.en.md"
        found, problems = self.check(
            {
                fixtures.PATH: fixtures.snapshot(),
                later: fixtures.snapshot(version="2026-06-01"),
            }
        )
        self.assertEqual(
            problems,
            [
                f"{later}: holds the same text as {fixtures.PATH}, the version before it; "
                "a new version needs new wording"
            ],
        )
        self.assertEqual(len(found), 2)

    def test_a_wording_may_return_after_another(self) -> None:
        other = b"1. Example\n\nAn amended text for a test.\n"
        problems = self.check(
            {
                fixtures.PATH: fixtures.snapshot(),
                "ZZ/example-act/1@2026-06-01.en.md": fixtures.snapshot(other, version="2026-06-01"),
                "ZZ/example-act/1@2027-01-01.en.md": fixtures.snapshot(version="2027-01-01"),
            }
        )[1]
        self.assertEqual(problems, [])

    def test_versions_are_compared_in_the_order_of_their_dates(self) -> None:
        other = b"1. Example\n\nAn amended text for a test.\n"
        last = "ZZ/example-act/1@2027-01-01.en.md"
        problems = self.check(
            {
                fixtures.PATH: fixtures.snapshot(),
                "ZZ/example-act/1@2026-06-01.en.md": fixtures.snapshot(other, version="2026-06-01"),
                last: fixtures.snapshot(other, version="2027-01-01"),
            }
        )[1]
        self.assertEqual(
            problems,
            [
                f"{last}: holds the same text as ZZ/example-act/1@2026-06-01.en.md, the version "
                "before it; a new version needs new wording"
            ],
        )

    def test_the_same_wording_elsewhere_is_allowed(self) -> None:
        problems = self.check(
            {
                fixtures.PATH: fixtures.snapshot(),
                "ZZ/example-act/1@2026-01-01.fr.md": fixtures.snapshot(language="fr"),
                "ZZ/example-act/2@2026-01-01.en.md": fixtures.snapshot(provision="example-act/2"),
                "ZZ--harbour/example-act/1@2026-01-01.en.md": fixtures.snapshot(),
            }
        )[1]
        self.assertEqual(problems, [])

    def test_a_provision_may_not_lie_inside_another(self) -> None:
        problems = self.check(
            {
                fixtures.PATH: fixtures.snapshot(),
                "ZZ/example-act@2026-01-01.en.md": fixtures.snapshot(
                    b"The whole act.\n", provision="example-act"
                ),
            }
        )[1]
        self.assertEqual(
            problems,
            [
                "ZZ: provision 'example-act/1' lies inside provision 'example-act'; "
                "one of them must be renamed"
            ],
        )

    def test_a_missing_list_is_reported(self) -> None:
        for name in ("licences.toml", "import.toml"):
            with self.subTest(name):
                (self.root / "tools" / name).rename(self.root / name)
                problems = self.problems(fixtures.snapshot())
                (self.root / name).rename(self.root / "tools" / name)
                self.assertEqual(len(problems), 1)
                self.assertIn(f"tools/{name}", problems[0])


if __name__ == "__main__":
    unittest.main()

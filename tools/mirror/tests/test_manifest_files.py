"""Tests for the manifest: its files, their bytes, the norm entries, and keeping it current."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixtures
import gitrepo
import layout
import licences
import manifest_files
import snapshots
import takedowns

FRENCH = "ZZ/example-act/1@2026-01-01.fr.md"
SNAPSHOT_SHARD = f"manifest/ZZ/snapshots/{layout.shard('example-act/1')}.jsonl"
NORM_SHARD = f"manifest/ZZ/norms/{layout.shard('ZZ-A-2026-1')}.jsonl"
CAPTURE_SHARD = f"manifest/ZZ/captures/{layout.shard(fixtures.RAW)}.jsonl"
CUT_SHARD = f"manifest/ZZ/cuts/{layout.shard('ZZ-A-2026-1')}.jsonl"
NOTE_SHARD = f"manifest/ZZ/notes/{layout.shard('example-act/1')}.jsonl"
LATER = "ZZ/example-act/1@2026-06-01.en.md"


class ManifestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = fixtures.make_repo(Path(self.folder.name))
        self.accepted = licences.load(self.root)

    def tearDown(self) -> None:
        self.folder.cleanup()

    def inputs(
        self,
    ) -> tuple[list[snapshots.Snapshot], list[manifest_files.Entry], list[manifest_files.Entry]]:
        paths = gitrepo.files(self.root)
        listed, problems = takedowns.load(self.root, paths)
        days = {path: takedown.date for path, takedown in listed.items()}
        found, more = snapshots.check_all(self.root, paths, days)
        norms, most = manifest_files.read_norm_entries(self.root, paths, self.accepted)
        fetched = manifest_files.raw_copies(found, norms)
        captures, rest = manifest_files.read_capture_entries(self.root, paths, fetched)
        self.assertEqual(problems + more + most + rest, [])
        return found, norms, captures

    def build(self) -> dict[str, bytes]:
        found, norms, captures = self.inputs()
        paths = gitrepo.files(self.root)
        cuts, problems = manifest_files.read_cut_entries(self.root, paths, norms)
        listed, _ = takedowns.load(self.root, paths)
        notes, more = manifest_files.read_note_entries(self.root, paths, found, norms, listed)
        self.assertEqual(problems + more, [])
        entries = manifest_files.Entries(norms, captures, cuts, notes)
        built = manifest_files.build(found, entries, self.accepted)
        self.assertEqual(manifest_files.self_check(self.root, built), [])
        return built

    def cut_problems(self, path: str, data: bytes | str) -> list[str]:
        fixtures.write(self.root, path, data)
        paths = gitrepo.files(self.root)
        norms = manifest_files.read_norm_entries(self.root, paths, self.accepted)[0]
        return manifest_files.read_cut_entries(self.root, [path], norms)[1]

    def capture_problems(self, path: str, data: bytes | str) -> list[str]:
        fixtures.write(self.root, path, data)
        paths = gitrepo.files(self.root)
        found = snapshots.check_all(self.root, paths)[0]
        norms = manifest_files.read_norm_entries(self.root, paths, self.accepted)[0]
        fetched = manifest_files.raw_copies(found, norms)
        return manifest_files.read_capture_entries(self.root, [path], fetched)[1]

    def note_problems(self, path: str, data: bytes | str) -> list[str]:
        fixtures.write(self.root, path, data)
        paths = gitrepo.files(self.root)
        listed, _ = takedowns.load(self.root, paths)
        days = {held: takedown.date for held, takedown in listed.items()}
        found = snapshots.check_all(self.root, paths, days)[0]
        norms = manifest_files.read_norm_entries(self.root, paths, self.accepted)[0]
        return manifest_files.read_note_entries(self.root, [path], found, norms, listed)[1]

    def norm_problems(self, path: str, data: bytes | str) -> list[str]:
        fixtures.write(self.root, path, data)
        return manifest_files.read_norm_entries(self.root, [path], self.accepted)[1]


class Files(ManifestTest):
    def setUp(self) -> None:
        super().setUp()
        title = "Salaire minimum " + chr(0xE0) + " l" + chr(0x2019) + "heure"
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        fixtures.write(self.root, FRENCH, fixtures.snapshot(language="fr", title=title))
        fixtures.write(self.root, "manifest/ZZ/norms/new.jsonl", fixtures.norm_line())

    def test_the_files_of_the_manifest(self) -> None:
        self.assertEqual(
            sorted(self.build()),
            sorted(["manifest.json", "manifest/ZZ.json", SNAPSHOT_SHARD, NORM_SHARD]),
        )

    def test_each_hash_covers_the_file_it_names(self) -> None:
        built = self.build()
        top = json.loads(built["manifest.json"])
        self.assertEqual(top["schema"], "texts-manifest/1")
        [part_entry] = top["jurisdictions"]
        self.assertEqual(
            part_entry,
            {
                "jurisdiction": "ZZ",
                "folder": "ZZ",
                "path": "manifest/ZZ.json",
                "file_sha256": hashlib.sha256(built["manifest/ZZ.json"]).hexdigest(),
                "snapshots": 2,
                "norms": 1,
            },
        )
        part = json.loads(built["manifest/ZZ.json"])
        self.assertEqual(part["schema"], "texts-manifest-jurisdiction/6")
        self.assertEqual(
            part["snapshot_files"],
            [
                {
                    "path": SNAPSHOT_SHARD,
                    "file_sha256": hashlib.sha256(built[SNAPSHOT_SHARD]).hexdigest(),
                    "entries": 2,
                }
            ],
        )
        self.assertEqual(part["norm_files"][0]["path"], NORM_SHARD)

    def test_a_snapshot_entry_is_its_front_matter_with_the_file_facts(self) -> None:
        built = self.build()
        entry = json.loads(built[SNAPSHOT_SHARD].split(b"\n")[0])
        expected: dict[str, object] = {
            "path": fixtures.PATH,
            "jurisdiction": "ZZ",
            "licence_class": "open",
            "file_sha256": hashlib.sha256((self.root / fixtures.PATH).read_bytes()).hexdigest(),
            "taken_down": None,
        }
        renamed = {"act": "norm", "norm": "normalisation", "sha256": "text_sha256"}
        for name, value in fixtures.fields().items():
            expected[renamed.get(name, name)] = value
        self.assertEqual(entry, expected)
        self.assertEqual(entry["norm"], "ZZ-A-2026-1")
        self.assertEqual(entry["normalisation"], 1)

    def test_the_entry_of_a_requested_import_names_the_account_by_its_id(self) -> None:
        asked = fixtures.snapshot(requested_by="ada-example", requested_by_id=1234567)
        fixtures.write(self.root, fixtures.PATH, asked)
        entry = json.loads(self.build()[SNAPSHOT_SHARD].split(b"\n")[0])
        self.assertEqual(
            (entry["requested_by"], entry["requested_by_id"]), ("ada-example", 1234567)
        )
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        entry = json.loads(self.build()[SNAPSHOT_SHARD].split(b"\n")[0])
        self.assertIsNone(entry["requested_by"])
        self.assertNotIn("requested_by_id", entry)

    def test_the_entry_of_a_text_taken_down_gives_the_day(self) -> None:
        data = fixtures.snapshot()
        fixtures.write(self.root, fixtures.PATH, data[: len(data) - len(fixtures.TEXT)])
        fixtures.write(self.root, "takedowns.json", fixtures.takedown_list(fixtures.PATH))
        entry = json.loads(self.build()[SNAPSHOT_SHARD].split(b"\n")[0])
        self.assertEqual(entry["taken_down"], "2026-12-10")
        self.assertEqual(entry["text_sha256"], hashlib.sha256(fixtures.TEXT).hexdigest())

    def test_lines_are_sorted_compact_and_unescaped(self) -> None:
        lines = self.build()[SNAPSHOT_SHARD].decode("utf-8").split("\n")
        self.assertEqual(lines[-1], "")
        self.assertEqual([json.loads(line)["path"] for line in lines[:-1]], [fixtures.PATH, FRENCH])
        for line in lines[:-1]:
            keys = list(json.loads(line))
            self.assertEqual(keys, sorted(keys))
            self.assertNotIn(": ", line.replace('": "', ""))
        self.assertIn(chr(0x2019), lines[1])

    def test_documents_are_indented_with_a_final_line_feed(self) -> None:
        data = self.build()["manifest.json"]
        self.assertTrue(data.startswith(b'{\n  "schema": "texts-manifest/1",\n  "licences": ['))
        self.assertTrue(data.endswith(b"}\n"))

    def test_the_licences_come_from_the_licence_list(self) -> None:
        listed = json.loads(self.build()["manifest.json"])["licences"]
        self.assertEqual([entry["licence"] for entry in listed], sorted(self.accepted))
        self.assertEqual(
            listed[0]["licence_class"], self.accepted[listed[0]["licence"]].licence_class
        )

    def test_the_same_inputs_give_the_same_bytes_in_any_order(self) -> None:
        found, norms, captures = self.inputs()
        first = manifest_files.build(found, manifest_files.Entries(norms, captures), self.accepted)
        second = manifest_files.build(
            found[::-1], manifest_files.Entries(norms[::-1], captures[::-1]), self.accepted
        )
        self.assertEqual(first, second)


class Jurisdictions(ManifestTest):
    def test_an_empty_mirror_has_a_manifest(self) -> None:
        built = self.build()
        self.assertEqual(list(built), ["manifest.json"])
        self.assertEqual(json.loads(built["manifest.json"])["jurisdictions"], [])

    def test_a_jurisdiction_with_norm_entries_only(self) -> None:
        fixtures.write(self.root, "manifest/ZZ/norms/a.jsonl", fixtures.norm_line())
        part = json.loads(self.build()["manifest/ZZ.json"])
        self.assertEqual(part["snapshot_files"], [])
        self.assertEqual(len(part["norm_files"]), 1)

    def test_jurisdictions_are_sorted_and_children_have_their_own_part(self) -> None:
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        fixtures.write(self.root, "ZZ--harbour/example-act/1@2026-01-01.en.md", fixtures.snapshot())
        built = self.build()
        listed = json.loads(built["manifest.json"])["jurisdictions"]
        self.assertEqual([entry["jurisdiction"] for entry in listed], ["ZZ", "ZZ/harbour"])
        self.assertEqual(listed[1]["path"], "manifest/ZZ--harbour.json")
        self.assertIn(
            "manifest/ZZ--harbour/snapshots/" + layout.shard("example-act/1") + ".jsonl", built
        )


class NormEntries(ManifestTest):
    def test_entries_are_sorted_by_norm_then_fetch_time(self) -> None:
        later = fixtures.norm_line(fetched_at="2027-01-01T00:00:00Z")
        fixtures.write(self.root, "manifest/ZZ/norms/a.jsonl", later + fixtures.norm_line())
        lines = self.build()[NORM_SHARD].decode().split("\n")[:-1]
        self.assertEqual(
            [json.loads(line)["fetched_at"] for line in lines],
            ["2026-12-09T09:00:00Z", "2027-01-01T00:00:00Z"],
        )

    def test_bad_entries(self) -> None:
        path = "manifest/ZZ/norms/aa.jsonl"
        cases: dict[str, tuple[bytes | str, str]] = {
            "not JSON": ("{\n", "not a JSON object on one line"),
            "a blank line": ("\n", "not a JSON object on one line"),
            "a key twice": ('{"norm":"a","norm":"b"}\n', "a key appears twice"),
            "not an object": ("[1]\n", "must be object, not array"),
            "an unknown field": (fixtures.norm_line(colour="blue"), "colour: is not a known field"),
            "a missing field": (
                json.dumps({k: v for k, v in fixtures.norm_entry().items() if k != "title"}) + "\n",
                "title: is missing",
            ),
            "a status": (fixtures.norm_line(status="valid"), "status:"),
            "a date": (fixtures.norm_line(published="2026-02-30"), "published '2026-02-30'"),
            "a time": (fixtures.norm_line(fetched_at="2026-02-30T09:00:00Z"), "not a real time"),
            "a licence": (fixtures.norm_line(licence="mit"), "licence 'mit' is not in"),
            "a licence class": (
                fixtures.norm_line(licence_class="restricted"),
                "licence_class is 'restricted' but tools/licences.toml gives 'open'",
            ),
            "the folder": (fixtures.norm_line(jurisdiction="ZZ/harbour"), "does not own folder ZZ"),
            "no final line feed": (fixtures.norm_line().rstrip("\n"), "does not end with a line"),
            "not UTF-8": (b"\xff\n", "not UTF-8"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                problems = self.norm_problems(path, data)
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_a_first_publication_lists_the_records_its_cut_read(self) -> None:
        path = "manifest/ZZ/norms/aa.jsonl"
        record = {
            "norm": "ZZ-A-2026-2",
            "url": "https://laws.zz.example/gazette/2026/2.xml",
            "raw_sha256": "1" * 64,
            "fetched_at": "2026-12-09T09:00:01Z",
        }
        good = fixtures.norm_line(first_published=True, related=[record])
        self.assertEqual(self.norm_problems(path, good), [])
        self.assertEqual(
            self.norm_problems(path, fixtures.norm_line(first_published=True, related=[])), []
        )
        cases: dict[str, tuple[str, str]] = {
            "no records": (fixtures.norm_line(first_published=True), "related: is missing"),
            "records alone": (fixtures.norm_line(related=[]), "first_published: is missing"),
            "false": (fixtures.norm_line(first_published=False, related=[]), "first_published:"),
            "a record's time": (
                fixtures.norm_line(
                    first_published=True,
                    related=[{**record, "fetched_at": "2026-02-30T09:00:00Z"}],
                ),
                "related: fetched_at '2026-02-30T09:00:00Z' is not a real time",
            ),
            "a record's field": (
                fixtures.norm_line(first_published=True, related=[{**record, "colour": "blue"}]),
                "colour: is not a known field",
            ),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                problems = self.norm_problems(path, data)
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_a_snapshot_and_the_entries_of_its_raw_copy_agree_on_first_published(self) -> None:
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(first_published=True))
        fixtures.write(self.root, NORM_SHARD, fixtures.norm_line())
        paths = gitrepo.files(self.root)
        found = snapshots.check_all(self.root, paths)[0]
        norms = manifest_files.read_norm_entries(self.root, paths, self.accepted)[0]
        self.assertEqual(
            manifest_files.first_published_problems(found, norms),
            [
                f"{fixtures.PATH}: gives first_published, but a norm entry of its raw copy "
                f"{fixtures.RAW} does not"
            ],
        )
        fixtures.write(self.root, NORM_SHARD, fixtures.norm_line(first_published=True, related=[]))
        norms = manifest_files.read_norm_entries(self.root, paths, self.accepted)[0]
        self.assertEqual(manifest_files.first_published_problems(found, norms), [])
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        found = snapshots.check_all(self.root, paths)[0]
        self.assertEqual(
            manifest_files.first_published_problems(found, norms),
            [
                f"{fixtures.PATH}: does not give first_published, but a norm entry of its raw "
                f"copy {fixtures.RAW} does"
            ],
        )
        self.assertEqual(manifest_files.first_published_problems(found, []), [])

    def test_problems_name_the_file_and_line(self) -> None:
        data = fixtures.norm_line() + fixtures.norm_line(status="valid")
        problems = self.norm_problems("manifest/ZZ/norms/aa.jsonl", data)
        self.assertTrue(problems[0].startswith("manifest/ZZ/norms/aa.jsonl:2: status:"), problems)

    def test_one_entry_per_norm_and_fetch_time(self) -> None:
        fixtures.write(self.root, "manifest/ZZ/norms/a.jsonl", fixtures.norm_line())
        fixtures.write(self.root, "manifest/ZZ/norms/b.jsonl", fixtures.norm_line(title="Other"))
        paths = ["manifest/ZZ/norms/a.jsonl", "manifest/ZZ/norms/b.jsonl"]
        problems = manifest_files.read_norm_entries(self.root, paths, self.accepted)[1]
        self.assertEqual(
            problems,
            [
                "manifest/ZZ/norms/b.jsonl:1: the same norm and fetch time as "
                "manifest/ZZ/norms/a.jsonl:1"
            ],
        )

    def test_a_norm_folder_must_be_a_jurisdiction_folder(self) -> None:
        problems = self.norm_problems("manifest/zz/norms/a.jsonl", fixtures.norm_line())
        self.assertEqual(
            problems, ["manifest/zz/norms/a.jsonl: 'zz' is not a jurisdiction folder name"]
        )

    def test_other_files_are_not_norm_files(self) -> None:
        for path in ("manifest/ZZ/norms/a.json", "manifest/ZZ/snapshots/a.jsonl", "norms/a.jsonl"):
            with self.subTest(path=path):
                self.assertEqual(self.norm_problems(path, "not JSON\n"), [])


class CaptureEntries(ManifestTest):
    def setUp(self) -> None:
        super().setUp()
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())

    def test_entries_go_to_the_shard_of_their_raw_copy_in_time_order(self) -> None:
        later = fixtures.capture_line(
            captured_at="2026-12-17T06:00:00Z", capture_url="https://archive.example/2"
        )
        fixtures.write(self.root, "manifest/ZZ/captures/a.jsonl", later + fixtures.capture_line())
        built = self.build()
        lines = built[CAPTURE_SHARD].decode().split("\n")[:-1]
        self.assertEqual(
            [json.loads(line)["captured_at"] for line in lines],
            ["2026-12-10T06:00:00Z", "2026-12-17T06:00:00Z"],
        )
        part = json.loads(built["manifest/ZZ.json"])
        self.assertEqual(
            [(found["path"], found["entries"]) for found in part["capture_files"]],
            [(CAPTURE_SHARD, 2)],
        )

    def test_a_jurisdiction_without_capture_entries_lists_none(self) -> None:
        self.assertEqual(json.loads(self.build()["manifest/ZZ.json"])["capture_files"], [])

    def test_a_raw_copy_that_only_a_norm_entry_names_is_known(self) -> None:
        (self.root / fixtures.PATH).unlink()
        fixtures.write(self.root, "manifest/ZZ/norms/a.jsonl", fixtures.norm_line())
        problems = self.capture_problems("manifest/ZZ/captures/a.jsonl", fixtures.capture_line())
        self.assertEqual(problems, [])

    def test_bad_entries(self) -> None:
        path = "manifest/ZZ/captures/aa.jsonl"
        cases: dict[str, tuple[bytes | str, str]] = {
            "not JSON": ("{\n", "not a JSON object on one line"),
            "an unknown field": (fixtures.capture_line(colour="blue"), "colour: is not a known"),
            "a missing field": (
                json.dumps({k: v for k, v in fixtures.capture_entry().items() if k != "url"})
                + "\n",
                "url: is missing",
            ),
            "a link": (fixtures.capture_line(capture_url="web.archive.org/web/1"), "capture_url:"),
            "a time": (
                fixtures.capture_line(captured_at="2026-02-30T09:00:00Z"),
                "captured_at '2026-02-30T09:00:00Z' is not a real time",
            ),
            "the folder": (
                fixtures.capture_line(jurisdiction="ZZ/harbour"),
                "jurisdiction 'ZZ/harbour' does not own folder ZZ",
            ),
            "an unknown raw copy": (
                fixtures.capture_line(raw_sha256="1" * 64),
                f"raw_sha256 {'1' * 64} is the raw copy of no snapshot or norm entry of ZZ",
            ),
            "a capture before the fetch": (
                fixtures.capture_line(captured_at="2026-12-09T08:59:59Z"),
                "captured_at 2026-12-09T08:59:59Z is before the raw copy was fetched, "
                "2026-12-09T09:00:00Z",
            ),
            "no final line feed": (fixtures.capture_line().rstrip("\n"), "does not end with a"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                problems = self.capture_problems(path, data)
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_a_raw_copy_of_another_jurisdiction_is_unknown(self) -> None:
        line = fixtures.capture_line(jurisdiction="ZZ/harbour")
        problems = self.capture_problems("manifest/ZZ--harbour/captures/a.jsonl", line)
        self.assertEqual(
            problems,
            [
                "manifest/ZZ--harbour/captures/a.jsonl:1: raw_sha256 "
                f"{fixtures.RAW} is the raw copy of no snapshot or norm entry of ZZ/harbour"
            ],
        )

    def test_one_entry_per_raw_copy_and_capture(self) -> None:
        data = fixtures.capture_line() + fixtures.capture_line(captured_at="2026-12-11T00:00:00Z")
        problems = self.capture_problems("manifest/ZZ/captures/a.jsonl", data)
        self.assertEqual(
            problems,
            [
                "manifest/ZZ/captures/a.jsonl:2: the same raw copy and capture as "
                "manifest/ZZ/captures/a.jsonl:1"
            ],
        )


class CutEntries(ManifestTest):
    def setUp(self) -> None:
        super().setUp()
        fixtures.write(self.root, "manifest/ZZ/norms/a.jsonl", fixtures.norm_line())

    def test_entries_go_to_the_shard_of_their_norm_in_time_order(self) -> None:
        later = fixtures.cut_line(cut_at="2026-12-17T06:00:00Z", left_out=[])
        fixtures.write(self.root, "manifest/ZZ/cuts/a.jsonl", later + fixtures.cut_line())
        built = self.build()
        lines = built[CUT_SHARD].decode().split("\n")[:-1]
        self.assertEqual(
            [json.loads(line)["cut_at"] for line in lines],
            ["2026-12-09T09:05:00Z", "2026-12-17T06:00:00Z"],
        )
        self.assertEqual(lines[0], fixtures.cut_line().rstrip("\n"))
        part = json.loads(built["manifest/ZZ.json"])
        self.assertEqual(
            [(found["path"], found["entries"]) for found in part["cut_files"]], [(CUT_SHARD, 2)]
        )

    def test_a_jurisdiction_without_cut_entries_lists_none(self) -> None:
        self.assertEqual(json.loads(self.build()["manifest/ZZ.json"])["cut_files"], [])

    def test_bad_entries(self) -> None:
        path = "manifest/ZZ/cuts/aa.jsonl"
        cases: dict[str, tuple[bytes | str, str]] = {
            "not JSON": ("{\n", "not a JSON object on one line"),
            "an unknown field": (fixtures.cut_line(colour="blue"), "colour: is not a known"),
            "a missing field": (
                json.dumps({k: v for k, v in fixtures.cut_entry().items() if k != "left_out"})
                + "\n",
                "left_out: is missing",
            ),
            "an item's unknown field": (
                fixtures.cut_line(left_out=[fixtures.left_out_item(colour="blue")]),
                "colour: is not a known field",
            ),
            "an item's missing field": (
                fixtures.cut_line(
                    left_out=[{k: v for k, v in fixtures.left_out_item().items() if k != "remark"}]
                ),
                "remark: is missing",
            ),
            "a reason": (
                fixtures.cut_line(left_out=[fixtures.left_out_item(reason="tired")]),
                "reason:",
            ),
            "a provision": (
                fixtures.cut_line(left_out=[fixtures.left_out_item(provision="Example/2")]),
                "provision:",
            ),
            "a date": (
                fixtures.cut_line(left_out=[fixtures.left_out_item(version="2026-02-30")]),
                "left_out: version '2026-02-30' is not a real date",
            ),
            "a time": (
                fixtures.cut_line(cut_at="2026-02-30T09:00:00Z"),
                "cut_at '2026-02-30T09:00:00Z' is not a real time",
            ),
            "the folder": (
                fixtures.cut_line(jurisdiction="ZZ/harbour"),
                "jurisdiction 'ZZ/harbour' does not own folder ZZ",
            ),
            "an unknown raw copy": (
                fixtures.cut_line(raw_sha256="1" * 64),
                f"raw_sha256 {'1' * 64} is the raw copy of no norm entry of ZZ-A-2026-1",
            ),
            "the raw copy of another norm": (
                fixtures.cut_line(norm="ZZ-A-2026-2"),
                f"raw_sha256 {fixtures.RAW} is the raw copy of no norm entry of ZZ-A-2026-2",
            ),
            "a cut before the fetch": (
                fixtures.cut_line(cut_at="2026-12-09T08:59:59Z"),
                "cut_at 2026-12-09T08:59:59Z is before the raw copy was fetched, "
                "2026-12-09T09:00:00Z",
            ),
            "no final line feed": (fixtures.cut_line().rstrip("\n"), "does not end with a"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                problems = self.cut_problems(path, data)
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_a_whole_block_and_a_version_with_no_day_have_no_version(self) -> None:
        item = fixtures.left_out_item(block=None, title=None, provision=None, version=None)
        line = fixtures.cut_line(left_out=[item]) + fixtures.cut_line(
            cut_at="2026-12-10T09:00:00Z", left_out=[]
        )
        self.assertEqual(self.cut_problems("manifest/ZZ/cuts/a.jsonl", line), [])

    def test_a_cut_is_not_before_the_first_fetch_of_its_raw_copy(self) -> None:
        later = fixtures.norm_line(fetched_at="2026-12-20T09:00:00Z", title="Later")
        fixtures.write(self.root, "manifest/ZZ/norms/a.jsonl", fixtures.norm_line() + later)
        self.assertEqual(self.cut_problems("manifest/ZZ/cuts/a.jsonl", fixtures.cut_line()), [])

    def test_a_raw_copy_of_another_jurisdiction_is_unknown(self) -> None:
        line = fixtures.cut_line(jurisdiction="ZZ/harbour")
        problems = self.cut_problems("manifest/ZZ--harbour/cuts/a.jsonl", line)
        self.assertEqual(
            problems,
            [
                "manifest/ZZ--harbour/cuts/a.jsonl:1: raw_sha256 "
                f"{fixtures.RAW} is the raw copy of no norm entry of ZZ-A-2026-1"
            ],
        )

    def test_a_norm_held_as_first_published_has_its_entries(self) -> None:
        marker = {"version": "2026-06-01", "title": None, "status": "not-held"}
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot(first_published=True))
        fixtures.write(self.root, LATER, fixtures.snapshot(b"", **marker, first_published=True))
        found, problems = snapshots.check_all(self.root, gitrepo.files(self.root))
        self.assertEqual(problems, [])
        check = manifest_files.first_publication_entry_problems
        norm = fixtures.norm_entry(first_published=True, related=[])
        item = fixtures.left_out_item(provision="example-act/1", reason="changed")
        cut = fixtures.cut_entry(left_out=[item])
        no_norm = f"{fixtures.PATH}: gives first_published, but ZZ-A-2026-1 has no norm entry"
        no_cut = f"{LATER}: no cut entry of ZZ-A-2026-1 lists this marker"
        self.assertEqual(check(found, [norm], [cut]), [])
        self.assertEqual(check(found, [], [cut]), [no_norm])
        self.assertEqual(check(found, [], []), [no_norm, no_cut])
        others: dict[str, dict[str, object]] = {
            "another norm": fixtures.cut_entry(norm="ZZ-A-2026-2", left_out=[item]),
            "another provision": fixtures.cut_entry(),
            "another day": fixtures.cut_entry(left_out=[{**item, "version": "2026-06-02"}]),
        }
        for name, other in others.items():
            with self.subTest(name):
                self.assertEqual(check(found, [norm], [other]), [no_cut])
        self.assertEqual(check(found, [norm], [*others.values(), cut]), [])

    def test_the_markers_of_a_consolidated_text_need_no_item(self) -> None:
        marker = {"version": "2026-06-01", "title": None, "status": "not-held"}
        fixtures.write(self.root, LATER, fixtures.snapshot(b"", **marker))
        found = snapshots.check_all(self.root, gitrepo.files(self.root))[0]
        self.assertEqual(manifest_files.first_publication_entry_problems(found, [], []), [])

    def test_one_entry_per_norm_raw_copy_and_cut_time(self) -> None:
        data = fixtures.cut_line() + fixtures.cut_line(left_out=[])
        problems = self.cut_problems("manifest/ZZ/cuts/a.jsonl", data)
        self.assertEqual(
            problems,
            [
                "manifest/ZZ/cuts/a.jsonl:2: the same norm, raw copy and cut time as "
                "manifest/ZZ/cuts/a.jsonl:1"
            ],
        )


class NoteEntries(ManifestTest):
    def setUp(self) -> None:
        super().setUp()
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        fixtures.write(self.root, "manifest/ZZ/norms/a.jsonl", fixtures.norm_line())

    def test_entries_go_to_the_shard_of_their_provision_by_path_then_time(self) -> None:
        fixtures.write(self.root, LATER, fixtures.snapshot(b"New wording.\n", version="2026-06-01"))
        lines = [
            fixtures.note_line(path=LATER, version="2026-06-01", page_day="2026-06-01"),
            fixtures.note_line(read_at="2026-12-17T06:00:00Z", notes=[]),
            fixtures.note_line(),
        ]
        fixtures.write(self.root, "manifest/ZZ/notes/a.jsonl", "".join(lines))
        built = self.build()
        found = [json.loads(line) for line in built[NOTE_SHARD].decode().split("\n")[:-1]]
        self.assertEqual(
            [(entry["path"], entry["read_at"]) for entry in found],
            [
                (fixtures.PATH, "2026-12-09T09:05:00Z"),
                (fixtures.PATH, "2026-12-17T06:00:00Z"),
                (LATER, "2026-12-09T09:05:00Z"),
            ],
        )
        part = json.loads(built["manifest/ZZ.json"])
        self.assertEqual(
            [(listed["path"], listed["entries"]) for listed in part["note_files"]],
            [(NOTE_SHARD, 3)],
        )

    def test_a_jurisdiction_without_note_entries_lists_none(self) -> None:
        self.assertEqual(json.loads(self.build()["manifest/ZZ.json"])["note_files"], [])

    def test_an_entry_may_keep_no_note(self) -> None:
        line = fixtures.note_line(notes=[], block=None)
        self.assertEqual(self.note_problems("manifest/ZZ/notes/a.jsonl", line), [])

    def test_bad_entries(self) -> None:
        path = "manifest/ZZ/notes/aa.jsonl"
        without = {k: v for k, v in fixtures.note_entry().items() if k != "page_day"}
        bare = {k: v for k, v in fixtures.note().items() if k != "word_days"}
        cases: dict[str, tuple[bytes | str, str]] = {
            "not JSON": ("{\n", "not a JSON object on one line"),
            "an unknown field": (fixtures.note_line(colour="blue"), "colour: is not a known"),
            "a missing field": (json.dumps(without) + "\n", "page_day: is missing"),
            "a note's unknown field": (
                fixtures.note_line(notes=[fixtures.note(colour="blue")]),
                "colour: is not a known field",
            ),
            "a note's missing field": (
                fixtures.note_line(notes=[bare]),
                "word_days: is missing",
            ),
            "a time": (
                fixtures.note_line(read_at="2026-02-30T09:00:00Z"),
                "read_at '2026-02-30T09:00:00Z' is not a real time",
            ),
            "a page day": (
                fixtures.note_line(page_day="2026-02-30"),
                "'2026-02-30' is not a real date",
            ),
            "a class day": (
                fixtures.note_line(notes=[fixtures.note(class_day="2026-02-30")]),
                "'2026-02-30' is not a real date",
            ),
            "a word day": (
                fixtures.note_line(notes=[fixtures.note(word_days=["2026-01-01", "2026-02-30"])]),
                "'2026-02-30' is not a real date",
            ),
            "the folder": (
                fixtures.note_line(jurisdiction="ZZ/harbour"),
                "jurisdiction 'ZZ/harbour' does not own folder ZZ",
            ),
            "no snapshot file": (
                fixtures.note_line(path="ZZ/example-act/2@2026-01-01.en.md"),
                "path ZZ/example-act/2@2026-01-01.en.md names no snapshot file",
            ),
            "another version": (
                fixtures.note_line(version="2026-02-01"),
                f"jurisdiction, norm, provision and version are not those of {fixtures.PATH}: "
                "ZZ, ZZ-A-2026-1, example-act/1, 2026-01-01",
            ),
            "an unknown raw copy": (
                fixtures.note_line(raw_sha256="1" * 64),
                f"raw_sha256 {'1' * 64} is the raw copy of no norm entry of ZZ-A-2026-1",
            ),
            "a read before the fetch": (
                fixtures.note_line(read_at="2026-12-09T08:59:59Z"),
                "read_at 2026-12-09T08:59:59Z is before the raw copy was fetched, "
                "2026-12-09T09:00:00Z",
            ),
            "a note without text": (
                fixtures.note_line(notes=[fixtures.note(text=None)]),
                "a note gives no text, which only a provision taken down may do",
            ),
            "no final line feed": (fixtures.note_line().rstrip("\n"), "does not end with a"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name):
                problems = self.note_problems(path, data)
                self.assertTrue(any(message in problem for problem in problems), problems)

    def test_a_marker_has_no_note_entry(self) -> None:
        marker = fixtures.snapshot(b"", status="not-held", title=None)
        fixtures.write(self.root, fixtures.PATH, marker)
        problems = self.note_problems("manifest/ZZ/notes/a.jsonl", fixtures.note_line())
        self.assertEqual(
            problems,
            [
                f"manifest/ZZ/notes/a.jsonl:1: path {fixtures.PATH} names a marker, "
                "which holds no wording"
            ],
        )

    def test_one_entry_per_wording_and_read_time(self) -> None:
        data = fixtures.note_line() + fixtures.note_line(notes=[])
        problems = self.note_problems("manifest/ZZ/notes/a.jsonl", data)
        self.assertEqual(
            problems,
            [
                "manifest/ZZ/notes/a.jsonl:2: the same wording and read time as "
                "manifest/ZZ/notes/a.jsonl:1"
            ],
        )

    def test_the_notes_of_a_provision_taken_down_give_no_text(self) -> None:
        fixtures.write(self.root, LATER, fixtures.snapshot(b"New wording.\n", version="2026-06-01"))
        data = fixtures.snapshot()
        fixtures.write(self.root, fixtures.PATH, data[: len(data) - len(fixtures.TEXT)])
        fixtures.write(self.root, "takedowns.json", fixtures.takedown_list(fixtures.PATH))
        later = {"path": LATER, "version": "2026-06-01", "page_day": "2026-06-01"}
        quiet = [fixtures.note(text=None)]
        path = "manifest/ZZ/notes/a.jsonl"
        self.assertEqual(
            self.note_problems(
                path, fixtures.note_line(notes=quiet) + fixtures.note_line(**later, notes=quiet)
            ),
            [],
        )
        message = "a note gives its text, but the provision was taken down, so its notes give none"
        self.assertEqual(
            self.note_problems(path, fixtures.note_line(notes=quiet) + fixtures.note_line(**later)),
            [f"{path}:2: {message}"],
        )


class KeepingCurrent(ManifestTest):
    def setUp(self) -> None:
        super().setUp()
        fixtures.write(self.root, fixtures.PATH, fixtures.snapshot())
        fixtures.write(self.root, "manifest/ZZ/norms/new.jsonl", fixtures.norm_line())

    def write(self) -> list[str]:
        return manifest_files.write(self.root, self.build(), gitrepo.files(self.root))

    def compare(self) -> list[str]:
        return manifest_files.compare(self.root, self.build(), gitrepo.files(self.root))

    def test_writing_puts_norm_entries_in_their_shards(self) -> None:
        done = self.write()
        self.assertIn("removed manifest/ZZ/norms/new.jsonl", done)
        self.assertIn(f"wrote {NORM_SHARD}", done)
        self.assertFalse((self.root / "manifest/ZZ/norms/new.jsonl").exists())
        self.assertEqual((self.root / NORM_SHARD).read_text(encoding="utf-8"), fixtures.norm_line())
        self.assertEqual(self.write(), [])
        self.assertEqual(self.compare(), [])

    def test_a_stale_manifest_is_reported(self) -> None:
        self.write()
        fixtures.write(self.root, FRENCH, fixtures.snapshot(language="fr"))
        self.assertEqual(
            self.compare(),
            [
                "manifest.json: out of date; run 'python tools/mirror manifest'",
                "manifest/ZZ.json: out of date; run 'python tools/mirror manifest'",
                f"{SNAPSHOT_SHARD}: out of date; run 'python tools/mirror manifest'",
            ],
        )

    def test_missing_and_extra_files_are_reported(self) -> None:
        self.write()
        (self.root / "manifest/ZZ.json").unlink()
        fixtures.write(self.root, "manifest/ZZ/snapshots/zz.jsonl", "")
        fixtures.write(self.root, "manifest/README.md", "# Notes\n")
        self.assertEqual(
            self.compare(),
            [
                "manifest/ZZ.json: missing; run 'python tools/mirror manifest'",
                "manifest/README.md: the manifest folder holds only manifest files",
                "manifest/ZZ/snapshots/zz.jsonl: not part of the manifest; "
                "run 'python tools/mirror manifest'",
            ],
        )

    def test_writing_leaves_files_it_does_not_own(self) -> None:
        fixtures.write(self.root, "manifest/README.md", "# Notes\n")
        self.write()
        self.assertTrue((self.root / "manifest/README.md").exists())


if __name__ == "__main__":
    unittest.main()

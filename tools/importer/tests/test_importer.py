"""Tests for the import: what it writes, and what it refuses."""

from __future__ import annotations

import contextlib
import dataclasses
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "store"))

import adapter
import boe
import capture
import fetch
import front_matter
import importer
import importer_fixtures
import layout
import manifest_files
import registry
import store
from importer_fixtures import API, FETCHED_AT, ITEM, LIMITS, RECORDS, Response, Site

NORM = "BOE-A-2018-16672"
URL = f"{API}/id/{NORM}"
ARTICLE = f"ES/{NORM.lower()}/articulo-unico@2018-12-07.es.md"
FINAL = f"ES/{NORM.lower()}/disposicion-final-unica@2018-12-07.es.md"


MARKER = f"ES/{NORM.lower()}/articulo-unico@2019-01-01.es.md"
LATER = f"ES/{NORM.lower()}/articulo-unico@2019-01-01.es.md"
NOTE = adapter.Note(
    "nota_pie",
    "Se modifica, con efectos de 1 de enero de 2019. Ref. BOE-A-2018-16672",
    False,
    None,
    ("2019-01-01",),
)
"""A note beside the article, as a later page of the norm could give it."""
WRITTEN_NOTE = {
    "class": "nota_pie",
    "text": "Se modifica, con efectos de 1 de enero de 2019. Ref. BOE-A-2018-16672",
    "quotes_earlier": False,
    "class_day": None,
    "word_days": ["2019-01-01"],
}

Versions = tuple[adapter.Version, ...]


def answer(link: str | None) -> Callable[[str], str | None]:
    """Return an archive that answers every request for a capture with one link, or none."""
    return lambda url: link


class Changed:
    """The gazette's adapter, with the versions of its cut changed by a function."""

    def __init__(self, change: Callable[[Versions], Versions]) -> None:
        self.change = change

    def __getattr__(self, name: str) -> object:
        return getattr(boe.ADAPTER, name)

    def cut(self, data: bytes, retrieved: str) -> adapter.Cut:
        cut = boe.ADAPTER.cut(data, retrieved)
        return dataclasses.replace(cut, versions=self.change(cut.versions))


class Leaving:
    """The gazette's adapter, with what its cut left out given."""

    def __init__(self, left_out: tuple[adapter.LeftOut, ...]) -> None:
        self.left_out = left_out

    def __getattr__(self, name: str) -> object:
        return getattr(boe.ADAPTER, name)

    def cut(self, data: bytes, retrieved: str) -> adapter.Cut:
        return dataclasses.replace(boe.ADAPTER.cut(data, retrieved), left_out=self.left_out)


def unheld(version: adapter.Version, day: str | None = None) -> adapter.Version:
    """Return a marker in place of a version, on its day or another."""
    return dataclasses.replace(
        version, version=day or version.version, title=None, text="", status="not-held"
    )


def article_unheld(versions: Versions) -> Versions:
    """Turn the article's version into a marker."""
    return tuple(unheld(v) if v.provision.endswith("/articulo-unico") else v for v in versions)


def article_later(versions: Versions) -> Versions:
    """Date the article's wording from 2019 instead."""
    return tuple(
        dataclasses.replace(v, version="2019-01-01")
        if v.provision.endswith("/articulo-unico")
        else v
        for v in versions
    )


def article_noted(versions: Versions) -> Versions:
    """Give the article's wording the note NOTE."""
    return tuple(
        dataclasses.replace(v, notes=(NOTE,)) if v.provision.endswith("/articulo-unico") else v
        for v in versions
    )


def marker_then_wording(versions: Versions) -> Versions:
    """Add to the article a marker of 2019 and a new wording of 2020."""
    [article] = [v for v in versions if v.provision.endswith("/articulo-unico")]
    wording = dataclasses.replace(article, version="2020-01-01", text=article.text + "\nDos.\n")
    return (*versions, unheld(article, "2019-01-01"), wording)


class Import(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.laws = importer_fixtures.laws(self.folder / "laws")
        self.mirror = importer_fixtures.mirror(self.folder / "mirror")
        self.keep = store.LocalStore(self.folder / "evidence")
        self.site = Site({URL: Response(body=importer_fixtures.raw(NORM))})
        self.before = importer_fixtures.files(self.mirror)

    def steps(
        self,
        site: Site | None = None,
        limits: fetch.Limits = LIMITS,
        capture: Callable[[str], str | None] | None = None,
        fetched_at: str = FETCHED_AT,
        cut_at: str | None = None,
    ) -> importer.Steps:
        used = site or self.site

        def page(source: importer.Source, chosen: importer.Format) -> fetch.Page:
            found = fetch.fetch(source.url, source.domains, limits, chosen.accept, used.open)
            return fetch.Page(found.url, found.data, found.content_type, fetched_at)

        return importer.Steps(
            self.keep, page, capture, importer_fixtures.check, lambda: cut_at or fetched_at
        )

    def run_import(
        self,
        target: str = NORM,
        steps: importer.Steps | None = None,
        requester: importer.Requester | None = None,
        jurisdiction: str = "ES",
    ) -> importer.Report:
        request = importer.Request(jurisdiction, target, requester)
        return importer.import_norm(request, self.mirror, self.laws, steps or self.steps())

    def fields(self, path: str) -> dict[str, front_matter.Value]:
        data = (self.mirror / path).read_bytes()
        fields, problems = front_matter.parse(front_matter.split(data).front_matter)
        self.assertEqual(problems, [])
        return fields

    def norm_lines(self) -> list[dict[str, object]]:
        path = self.mirror / importer.norm_file("ES", NORM)
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def cut_lines(self) -> list[dict[str, object]]:
        path = self.mirror / importer.cut_file("ES", NORM)
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def assert_nothing_written(self) -> None:
        self.assertEqual(importer_fixtures.files(self.mirror), self.before)

    def notes_of(self, path: str) -> list[dict[str, object]]:
        """Return the note entries of a wording, in the order of their file."""
        found = self.mirror / importer.note_file("ES", layout.parse_snapshot_path(path).provision)
        lines = found.read_text(encoding="utf-8").splitlines() if found.is_file() else []
        return [entry for entry in map(json.loads, lines) if entry["path"] == path]

    def test_an_import_writes_a_note_entry_for_each_wording_it_reads(self) -> None:
        report = self.run_import()
        self.assertEqual(report.noted, (ARTICLE, FINAL))
        blocks = {provision: block for provision, block, _ in report.cut.blocks}
        provision = f"{NORM.lower()}/articulo-unico"
        self.assertEqual(
            self.notes_of(ARTICLE),
            [
                {
                    "jurisdiction": "ES",
                    "path": ARTICLE,
                    "norm": NORM,
                    "provision": provision,
                    "version": "2018-12-07",
                    "raw_sha256": report.copy.raw_sha256,
                    "read_at": FETCHED_AT,
                    "block": blocks[provision],
                    "written_by": NORM,
                    "page_day": "2018-12-07",
                    "notes": [],
                }
            ],
        )
        self.assertIn(
            "  note entries: 2 added; the page gives 0 notes that name a wording's own norm or "
            "date its version",
            importer.summary(report),
        )
        again = self.run_import(steps=self.steps(cut_at="2026-12-10T10:00:00Z"))
        self.assertEqual(again.noted, ())
        self.assertEqual([len(self.notes_of(path)) for path in (ARTICLE, FINAL)], [1, 1])
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_later_page_s_notes_reach_a_wording_the_mirror_holds(self) -> None:
        first = self.run_import()
        with mock.patch.dict(importer.ADAPTERS, {"ES": Changed(article_noted)}):
            later = self.run_import(steps=self.steps(cut_at="2026-12-11T09:00:00Z"))
            again = self.run_import(steps=self.steps(cut_at="2026-12-12T09:00:00Z"))
        self.assertEqual((later.written, later.unchanged), ((), (ARTICLE, FINAL)))
        self.assertEqual((later.noted, again.noted), ((ARTICLE,), ()))
        entries = self.notes_of(ARTICLE)
        self.assertEqual(
            [(entry["read_at"], entry["notes"]) for entry in entries],
            [(FETCHED_AT, []), ("2026-12-11T09:00:00Z", [WRITTEN_NOTE])],
        )
        self.assertEqual(entries[-1]["raw_sha256"], first.copy.raw_sha256)
        self.assertEqual(len(self.notes_of(FINAL)), 1)
        self.assertIn(
            "  note entries: 1 added; the page gives 1 notes that name a wording's own norm or "
            "date its version",
            importer.summary(later),
        )
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_marker_gets_no_note_entry(self) -> None:
        with mock.patch.dict(importer.ADAPTERS, {"ES": Changed(article_unheld)}):
            report = self.run_import()
        self.assertEqual(report.noted, (FINAL,))
        self.assertEqual(self.notes_of(ARTICLE), [])

    def test_the_notes_of_a_provision_taken_down_keep_no_words(self) -> None:
        self.run_import()
        parts = front_matter.split((self.mirror / ARTICLE).read_bytes())
        (self.mirror / ARTICLE).write_bytes(front_matter.OPEN + parts.front_matter + b"---\n")
        taken = {"path": ARTICLE, "date": "2026-12-10", "reason": "An invented request."}
        listed = {"schema": "texts-takedowns/1", "takedowns": [taken]}
        (self.mirror / "takedowns.json").write_text(json.dumps(listed, indent=2) + "\n")

        def later_and_noted(versions: Versions) -> Versions:
            return tuple(
                dataclasses.replace(
                    v, version="2019-01-01", text=v.text + "\nDos.\n", notes=(NOTE,)
                )
                if v.provision.endswith("/articulo-unico")
                else v
                for v in versions
            )

        with mock.patch.dict(importer.ADAPTERS, {"ES": Changed(later_and_noted)}):
            report = self.run_import(steps=self.steps(cut_at="2026-12-11T09:00:00Z"))
        self.assertEqual((report.written, report.noted), ((LATER,), (LATER,)))
        [entry] = self.notes_of(LATER)
        self.assertEqual(entry["notes"], [{**WRITTEN_NOTE, "text": None}])
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def held_before_notes(self) -> importer.Report:
        """Import the norm, then leave the mirror as it was before note entries began."""
        report = self.run_import()
        for found in (self.mirror / "manifest" / "ES" / "notes").glob("*.jsonl"):
            found.unlink()
        importer_fixtures.write_manifest(self.mirror)
        self.assertEqual(importer_fixtures.check(self.mirror), [])
        return report

    def test_the_notes_command_reads_each_wording_from_its_stored_raw_copy(self) -> None:
        report = self.held_before_notes()
        done = importer.record_notes(
            self.mirror, "ES", self.keep, importer_fixtures.check, lambda: "2026-12-12T09:00:00Z"
        )
        self.assertEqual([entry["path"] for entry in done.entries], [ARTICLE, FINAL])
        self.assertEqual((done.wordings, done.raw_copies, done.unmatched), (2, 1, ()))
        [entry] = self.notes_of(ARTICLE)
        self.assertEqual(
            (entry["raw_sha256"], entry["read_at"], entry["notes"]),
            (report.copy.raw_sha256, "2026-12-12T09:00:00Z", []),
        )
        self.assertEqual(
            importer.noted_summary(done),
            [
                "notes of ES: 2 wordings held, read from 1 raw copies",
                "  note entries: 2 added, in 2 files; 0 of them keep a note",
                "  not given again with the same text, so not read: 0",
            ],
        )
        importer_fixtures.write_manifest(self.mirror)
        again = importer.record_notes(
            self.mirror, "ES", self.keep, importer_fixtures.check, lambda: "2026-12-13T09:00:00Z"
        )
        self.assertEqual(again.entries, ())
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_the_notes_command_reads_no_wording_the_cut_gives_otherwise(self) -> None:
        self.held_before_notes()

        def final_changed(versions: Versions) -> Versions:
            return tuple(
                dataclasses.replace(v, text=v.text + "\nOtro.\n")
                if v.provision.endswith("/disposicion-final-unica")
                else v
                for v in versions
            )

        with mock.patch.dict(
            importer.ADAPTERS, {"ES": Changed(lambda v: article_noted(final_changed(v)))}
        ):
            done = importer.record_notes(
                self.mirror,
                "ES",
                self.keep,
                importer_fixtures.check,
                lambda: "2026-12-12T09:00:00Z",
            )
        self.assertEqual([entry["path"] for entry in done.entries], [ARTICLE])
        self.assertEqual(done.unmatched, (FINAL,))
        self.assertEqual(self.notes_of(ARTICLE)[0]["notes"], [WRITTEN_NOTE])
        self.assertEqual(self.notes_of(FINAL), [])
        self.assertEqual(
            importer.noted_summary(done)[1:],
            [
                "  note entries: 1 added, in 1 files; 1 of them keep a note",
                "  not given again with the same text, so not read: 1",
                f"    {FINAL}",
            ],
        )

    def test_the_notes_command_keeps_nothing_the_checks_refuse(self) -> None:
        self.held_before_notes()
        before = importer_fixtures.files(self.mirror)
        with self.assertRaisesRegex(importer.ImportRefusedError, "refuse the note entries"):
            importer.record_notes(
                self.mirror, "ES", self.keep, lambda _: ["an invented problem"], lambda: "x"
            )
        self.assertEqual(importer_fixtures.files(self.mirror), before)

    def test_an_import_writes_snapshots_and_a_norm_entry_that_pass_the_checks(self) -> None:
        report = self.run_import()
        self.assertEqual(report.written, (ARTICLE, FINAL))
        self.assertEqual((report.unchanged, report.copy.capture), ((), "none"))
        self.assertEqual(importer_fixtures.check(self.mirror), [])
        self.assertTrue(self.keep.has(report.copy.raw_sha256))
        self.assertEqual(self.keep.get(report.copy.raw_sha256), importer_fixtures.raw(NORM))
        fields = self.fields(ARTICLE)
        expected = {
            "provision": f"{NORM.lower()}/articulo-unico",
            "version": "2018-12-07",
            "language": "es",
            "authentic": False,
            "gazette": f"https://www.boe.es/buscar/doc.php?id={NORM}",
            "act": NORM,
            "status": "in-force",
            "requested_by": None,
            "publisher": "Agencia Estatal Boletín Oficial del Estado",
            "url": URL,
            "retrieved": "2026-12-10",
            "tier": "official",
            "licence": "es-boe-2024",
            "verification": "fetched",
            "rank": "statute",
            "raw_sha256": report.copy.raw_sha256,
            "fetched_at": FETCHED_AT,
            "capture": "none",
            "capture_url": None,
        }
        self.assertEqual({name: fields[name] for name in expected}, expected)
        self.assertNotIn("requested_by_id", fields)
        text = front_matter.split((self.mirror / ARTICLE).read_bytes()).text
        self.assertEqual(fields["sha256"], store.digest(text))
        self.assertTrue(
            text.startswith("Artículo único. Modificación de la Ley Orgánica 5/1985".encode())
        )
        [entry] = self.norm_lines()
        self.assertEqual(
            (entry["norm"], entry["status"], entry["updated"], entry["raw_sha256"]),
            (NORM, "in-force", "2025-12-20", report.copy.raw_sha256),
        )
        self.assertEqual(report.cut_file, importer.cut_file("ES", NORM))
        cut_entry = {
            "jurisdiction": "ES",
            "norm": NORM,
            "raw_sha256": report.copy.raw_sha256,
            "cut_at": FETCHED_AT,
            "left_out": [],
        }
        self.assertEqual(self.cut_lines(), [cut_entry])
        lines = importer.summary(report)
        self.assertIn("  2 provisions, 2 versions: 2 files written, 0 already in the mirror", lines)
        self.assertIn(f"  cut entry: added to {importer.cut_file('ES', NORM)}", lines)
        self.assertIn("  cut cleanly: yes", lines)
        remarks = ("a37: two versions from 2026-10-23", "rank code '9999' is not in the table")
        for count, ending in ((1, "1 remark"), (2, "2 remarks")):
            cut = dataclasses.replace(report.cut, problems=remarks[:count])
            lines = importer.summary(dataclasses.replace(report, cut=cut))
            self.assertIn(f"  cut cleanly: no, {ending}", lines)
            self.assertEqual(lines[-count:], [f"    {remark}" for remark in remarks[:count]])

    def test_an_official_link_names_the_norm_to_import(self) -> None:
        report = self.run_import(f"https://www.boe.es/buscar/act.php?id={NORM}")
        self.assertEqual(report.written, (ARTICLE, FINAL))
        self.assertEqual([url for _, url, _ in self.site.requests], [URL])

    def test_a_link_off_the_approved_list_is_refused_before_any_fetch(self) -> None:
        for link in (
            f"https://www.boe.es.example/buscar/act.php?id={NORM}",
            f"http://www.boe.es/buscar/act.php?id={NORM}",
            f"https://boe.example/buscar/act.php?id={NORM}",
        ):
            with (
                self.subTest(link),
                self.assertRaisesRegex(importer.ImportRefusedError, "approved"),
            ):
                self.run_import(link)
        self.assertEqual(self.site.requests, [])
        self.assert_nothing_written()

    def test_a_redirect_off_the_list_is_refused(self) -> None:
        elsewhere = f"https://copies.example/{NORM}.xml"
        site = Site(
            {
                URL: Response(302, head={"Location": elsewhere}),
                elsewhere: Response(body=importer_fixtures.raw(NORM)),
            }
        )
        with self.assertRaisesRegex(fetch.FetchError, "copies.example"):
            self.run_import(steps=self.steps(site))
        self.assertEqual([url for _, url, _ in site.requests], [URL])
        self.assert_nothing_written()
        self.assertFalse((self.folder / "evidence").exists())

    def test_an_oversized_response_is_refused(self) -> None:
        small = fetch.Limits(max_bytes=1000, timeout=60.0, max_redirects=5)
        with self.assertRaisesRegex(fetch.FetchError, "limit of 1000 bytes"):
            self.run_import(steps=self.steps(limits=small))
        self.assert_nothing_written()
        self.assertFalse((self.folder / "evidence").exists())

    def test_a_page_in_the_gzip_coding_is_refused(self) -> None:
        coded = gzip.compress(importer_fixtures.raw(NORM))
        site = Site({URL: Response(body=coded, head={"Content-Encoding": "gzip"})})
        with self.assertRaisesRegex(fetch.FetchError, r"compressed \(gzip\)"):
            self.run_import(steps=self.steps(site))
        self.assert_nothing_written()
        self.assertFalse((self.folder / "evidence").exists())

    def test_a_second_import_of_a_version_with_different_text_is_refused(self) -> None:
        self.run_import()
        written = {path: (self.mirror / path).read_bytes() for path in (ARTICLE, FINAL)}
        changed = importer_fixtures.raw(NORM).replace(b"queda modificada", b"queda cambiada")
        site = Site({URL: Response(body=changed)})
        with self.assertRaisesRegex(importer.ImportRefusedError, "another text") as caught:
            self.run_import(steps=self.steps(site, fetched_at="2026-12-11T09:00:00Z"))
        self.assertIn(ARTICLE, str(caught.exception))
        self.assertNotIn(FINAL, str(caught.exception))
        for path, data in written.items():
            self.assertEqual((self.mirror / path).read_bytes(), data)
        self.assertEqual(len(self.norm_lines()), 1)

    def test_a_marker_is_written_without_title_or_text_and_passes_the_checks(self) -> None:
        with mock.patch.dict(importer.ADAPTERS, {"ES": Changed(marker_then_wording)}):
            report = self.run_import()
        self.assertIn(MARKER, report.written)
        fields = self.fields(MARKER)
        self.assertEqual(
            (fields["status"], fields["title"], fields["sha256"]),
            ("not-held", None, store.digest(b"")),
        )
        self.assertEqual(front_matter.split((self.mirror / MARKER).read_bytes()).text, b"")
        self.assertEqual(importer_fixtures.check(self.mirror), [])
        self.assertIn(
            "  2 provisions, 4 versions, 1 of them markers: 4 files written, "
            "0 already in the mirror",
            importer.summary(report),
        )

    def test_a_marker_and_a_wording_of_one_version_are_never_the_same(self) -> None:
        later = self.steps(fetched_at="2026-12-11T09:00:00Z")
        for first, then, held in (
            (None, article_unheld, "a wording"),
            (article_unheld, None, "a marker"),
        ):
            with self.subTest(held):
                self.mirror = importer_fixtures.mirror(self.folder / f"mirror {held}")
                if first is not None:
                    with mock.patch.dict(importer.ADAPTERS, {"ES": Changed(first)}):
                        self.run_import()
                else:
                    self.run_import()
                before = importer_fixtures.files(self.mirror)
                written = {path: (self.mirror / path).read_bytes() for path in (ARTICLE, FINAL)}
                expected = f"{ARTICLE}: the mirror holds this version as {held}"
                with (
                    mock.patch.dict(importer.ADAPTERS, {"ES": Changed(then or (lambda v: v))}),
                    self.assertRaisesRegex(importer.ImportRefusedError, expected),
                ):
                    self.run_import(steps=later)
                self.assertEqual(importer_fixtures.files(self.mirror), before)
                for path, data in written.items():
                    self.assertEqual((self.mirror / path).read_bytes(), data)

    def test_a_marker_is_not_the_same_as_a_wording_taken_down(self) -> None:
        self.run_import()
        parts = front_matter.split((self.mirror / ARTICLE).read_bytes())
        (self.mirror / ARTICLE).write_bytes(front_matter.OPEN + parts.front_matter + b"---\n")
        fields, _ = front_matter.parse(parts.front_matter)
        fields.update(status="not-held", title=None, sha256=store.digest(b""))
        marker = front_matter.OPEN + front_matter.render(fields) + b"---\n"
        expected = f"{ARTICLE}: the mirror holds this version as a wording"
        with self.assertRaisesRegex(importer.ImportRefusedError, expected):
            importer.compare(self.mirror, {ARTICLE: marker})

    def test_a_second_import_of_the_same_text_adds_only_a_new_norm_entry(self) -> None:
        first = self.run_import()
        again = self.run_import(steps=self.steps(cut_at="2026-12-10T10:00:00Z"))
        self.assertEqual((again.written, again.unchanged), ((), (ARTICLE, FINAL)))
        self.assertIsNone(again.norm_file)
        self.assertIsNone(again.cut_file)
        self.assertIn(
            "  cut entry: none added, since the latest one of this raw copy lists the same",
            importer.summary(again),
        )
        self.assertEqual(len(self.norm_lines()), 1)
        updated = importer_fixtures.raw(NORM).replace(b"20251220T", b"20261211T")
        site = Site({URL: Response(body=updated)})
        later = self.run_import(steps=self.steps(site, fetched_at="2026-12-11T09:00:00Z"))
        self.assertEqual(later.written, ())
        self.assertEqual(later.norm_file, importer.norm_file("ES", NORM))
        self.assertEqual(later.cut_file, importer.cut_file("ES", NORM))
        self.assertEqual(
            [line["updated"] for line in self.norm_lines()], ["2025-12-20", "2026-12-11"]
        )
        self.assertEqual(
            [line["raw_sha256"] for line in self.cut_lines()],
            [first.copy.raw_sha256, later.copy.raw_sha256],
        )
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_cut_entry_lists_what_the_cut_left_out_each_time_that_changes(self) -> None:
        # The page gives the title with a space at its end, as BOE-A-2015-11724 gives article
        # 249 quater's, and the entry gives it as one line.
        item = adapter.LeftOut(
            "a9",
            "Artículo 9 ",
            f"{NORM.lower()}/articulo-9",
            "2019-01-01",
            "cannot-cut",
            "a9 (Artículo 9 ): version 2019-01-01 holds an image;\nleft out",
        )
        written = {
            "block": "a9",
            "title": "Artículo 9",
            "provision": f"{NORM.lower()}/articulo-9",
            "version": "2019-01-01",
            "reason": "cannot-cut",
            "remark": "a9 (Artículo 9 ): version 2019-01-01 holds an image; left out",
        }
        with mock.patch.dict(importer.ADAPTERS, {"ES": Leaving((item,))}):
            first = self.run_import()
            again = self.run_import(steps=self.steps(cut_at="2026-12-11T09:00:00Z"))
        later = self.run_import(steps=self.steps(cut_at="2026-12-12T09:00:00Z"))
        self.assertEqual(first.left_out, (item,))
        self.assertEqual(
            [report.cut_file for report in (first, again, later)],
            [importer.cut_file("ES", NORM), None, importer.cut_file("ES", NORM)],
        )
        self.assertEqual(
            [(line["cut_at"], line["left_out"]) for line in self.cut_lines()],
            [(FETCHED_AT, [written]), ("2026-12-12T09:00:00Z", [])],
        )
        self.assertIn("  blocks and versions left out: 1, cannot-cut 1", importer.summary(first))
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_version_next_to_one_taken_down_that_held_its_text_is_left_out(self) -> None:
        self.run_import()
        parts = front_matter.split((self.mirror / ARTICLE).read_bytes())
        (self.mirror / ARTICLE).write_bytes(front_matter.OPEN + parts.front_matter + b"---\n")
        taken = {"path": ARTICLE, "date": "2026-12-10", "reason": "An invented request."}
        listed = {"schema": "texts-takedowns/1", "takedowns": [taken]}
        (self.mirror / "takedowns.json").write_text(json.dumps(listed, indent=2) + "\n")
        with mock.patch.dict(importer.ADAPTERS, {"ES": Changed(article_later)}):
            report = self.run_import(steps=self.steps(cut_at="2026-12-11T09:00:00Z"))
        self.assertEqual((report.written, report.unchanged), ((), (FINAL,)))
        self.assertFalse((self.mirror / LATER).exists())
        [item] = report.left_out
        block = next(
            block for provision, block, _ in report.cut.blocks if provision == item.provision
        )
        self.assertEqual(
            (item.block, item.provision, item.version, item.reason),
            (block, f"{NORM.lower()}/articulo-unico", "2019-01-01", "repeats-taken-down"),
        )
        self.assertTrue(
            item.remark.endswith(
                ": version 2019-01-01 holds the text of the version of 2018-12-07, which was "
                "taken down; not written"
            ),
            item.remark,
        )
        self.assertEqual(self.cut_lines()[-1]["left_out"], [importer.left_out_item(item)])
        lines = importer.summary(report)
        self.assertIn("  blocks and versions left out: 1, repeats-taken-down 1", lines)
        self.assertEqual(lines[-2:], ["  cut cleanly: no, 1 remark", f"    {item.remark}"])
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_page_that_changes_back_gains_an_entry_each_time(self) -> None:
        first = importer_fixtures.raw(NORM)
        updated = first.replace(b"20251220T", b"20261211T")
        fetches = (
            (first, FETCHED_AT),
            (updated, "2026-12-11T09:00:00Z"),
            (first, "2026-12-12T09:00:00Z"),
        )
        for body, fetched_at in fetches:
            site = Site({URL: Response(body=body)})
            report = self.run_import(steps=self.steps(site, fetched_at=fetched_at))
            self.assertEqual(report.norm_file, importer.norm_file("ES", NORM))
        lines = self.norm_lines()
        self.assertEqual(
            [(line["raw_sha256"], line["fetched_at"]) for line in lines],
            [(store.digest(body), fetched_at) for body, fetched_at in fetches],
        )
        self.assertEqual(importer.current_entry(self.mirror, "ES", NORM), lines[2])
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_jurisdiction_without_a_publisher_format_is_refused(self) -> None:
        with self.assertRaisesRegex(importer.ImportRefusedError, "no publisher format"):
            self.run_import("ZZ-A-2025-7", jurisdiction="ZZ")
        with self.assertRaises(registry.RegistryError):
            self.run_import("X-1", jurisdiction="FR")
        self.assertEqual(self.site.requests, [])

    def test_a_link_or_identifier_that_names_no_norm_is_refused(self) -> None:
        for target in ("https://www.boe.es/buscar/index.php", "BOE-A-2018", "../../etc"):
            with self.subTest(target), self.assertRaises(importer.ImportRefusedError):
                self.run_import(target)
        self.assertEqual(self.site.requests, [])

    def test_the_page_of_another_norm_is_refused(self) -> None:
        site = Site({URL: Response(body=importer_fixtures.raw("BOE-A-2007-5585"))})
        with self.assertRaisesRegex(importer.ImportRefusedError, "page of BOE-A-2007-5585"):
            self.run_import(steps=self.steps(site))
        self.assert_nothing_written()

    def test_a_page_that_is_not_a_consolidated_text_is_refused(self) -> None:
        site = Site({URL: Response(body=b"<html><body>Mantenimiento</body></html>")})
        with self.assertRaises(importer.ImportRefusedError):
            self.run_import(steps=self.steps(site))
        self.assert_nothing_written()

    def test_the_account_that_asked_is_recorded_by_its_login_and_its_id(self) -> None:
        self.run_import(requester=importer.Requester("octo-cat", 1234567))
        fields = self.fields(ARTICLE)
        self.assertEqual((fields["requested_by"], fields["requested_by_id"]), ("octo-cat", 1234567))
        front = front_matter.split((self.mirror / ARTICLE).read_bytes()).front_matter
        self.assertTrue(front.endswith(b"\nrequested_by_id: 1234567\n"))

    def test_anything_but_an_account_name_and_its_id_is_refused(self) -> None:
        for wrong in ("-octocat", "octo--cat", "octo cat", "a" * 40, ""):
            with self.subTest(wrong), self.assertRaises(importer.ImportRefusedError):
                self.run_import(requester=importer.Requester(wrong, 1234567))
        for number in (0, -5, True):
            with self.subTest(number), self.assertRaises(importer.ImportRefusedError):
                self.run_import(requester=importer.Requester("octo-cat", number))
        self.assertEqual(self.site.requests, [])

    def test_a_capture_that_is_made_is_recorded_with_its_link(self) -> None:
        asked: list[str] = []

        def made(url: str) -> str:
            asked.append(url)
            return f"https://web.archive.org/web/20261210084420/{url}"

        report = self.run_import(steps=self.steps(capture=made))
        self.assertEqual(asked, [URL])
        fields = self.fields(ARTICLE)
        self.assertEqual(
            (fields["capture"], fields["capture_url"]),
            ("captured", f"https://web.archive.org/web/20261210084420/{URL}"),
        )
        self.assertIn(f"  capture: captured, {fields['capture_url']}", importer.summary(report))

    def test_a_capture_that_fails_is_recorded_as_failed(self) -> None:
        self.run_import(steps=self.steps(capture=lambda url: None))
        fields = self.fields(ARTICLE)
        self.assertEqual((fields["capture"], fields["capture_url"]), ("failed", None))
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_capture_made_before_the_fetch_is_recorded_as_failed(self) -> None:
        early = f"https://web.archive.org/web/20261210084419/{URL}"
        report = self.run_import(steps=self.steps(capture=answer(early)))
        fields = self.fields(ARTICLE)
        self.assertEqual((fields["capture"], fields["capture_url"]), ("failed", None))
        self.assertIn("  capture: failed", importer.summary(report))
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_capture_counts_when_its_link_shows_it_made_at_the_fetch_or_later(self) -> None:
        for link, counts in (
            (f"https://web.archive.org/web/20261210084420/{URL}", True),
            (f"https://web.archive.org/web/20261211000000/{URL}", True),
            (f"https://web.archive.org/web/20261210084419/{URL}", False),
            (f"https://web.archive.org/web/20261310084420/{URL}", False),
            (f"https://web.archive.org/web/{URL}", False),
        ):
            with self.subTest(link):
                self.assertEqual(importer.made_after(link, FETCHED_AT), counts)

    def test_a_capture_made_later_is_recorded_as_a_capture_entry(self) -> None:
        raw = self.run_import(steps=self.steps(capture=lambda url: None)).copy.raw_sha256
        link = f"https://web.archive.org/web/20261211093000/{URL}"
        asked: list[str] = []

        def made(url: str) -> str:
            asked.append(url)
            return link

        entry = importer.recapture(self.mirror, "ES", raw, made, importer_fixtures.check)
        self.assertEqual(asked, [URL])
        self.assertEqual(
            entry,
            {
                "jurisdiction": "ES",
                "raw_sha256": raw,
                "url": URL,
                "capture_url": link,
                "captured_at": "2026-12-11T09:30:00Z",
            },
        )
        path = self.mirror / importer.capture_file("ES", raw)
        self.assertEqual(path.read_text(encoding="utf-8"), manifest_files.line(entry))
        self.assertEqual(importer_fixtures.check(self.mirror), [])
        self.assertEqual(self.fields(ARTICLE)["capture"], "failed")
        with self.assertRaisesRegex(importer.ImportRefusedError, "refuse the capture entry"):
            importer.recapture(self.mirror, "ES", raw, made, importer_fixtures.check)
        self.assertEqual(path.read_text(encoding="utf-8"), manifest_files.line(entry))

    def test_a_capture_the_archive_does_not_make_or_of_no_known_copy_is_refused(self) -> None:
        raw = self.run_import().copy.raw_sha256
        before = importer_fixtures.files(self.mirror)
        link = f"https://web.archive.org/web/20261211093000/{URL}"
        for copy, made in (
            (raw, None),
            (raw, f"https://web.archive.org/web/2026/{URL}"),
            ("0" * 64, link),
            ("not-a-hash", link),
        ):
            with self.subTest(copy[:10], made=made), self.assertRaises(importer.ImportRefusedError):
                importer.recapture(self.mirror, "ES", copy, answer(made), importer_fixtures.check)
        self.assertEqual(importer_fixtures.files(self.mirror), before)

    def test_a_capture_made_before_the_raw_copy_was_fetched_is_not_recorded(self) -> None:
        raw = self.run_import().copy.raw_sha256
        before = importer_fixtures.files(self.mirror)
        early = f"https://web.archive.org/web/20261210084419/{URL}"
        with self.assertRaisesRegex(
            importer.ImportRefusedError,
            "made no capture of .* after the raw copy was fetched, 2026-12-10T08:44:20Z",
        ):
            importer.recapture(self.mirror, "ES", raw, answer(early), lambda root: [])
        self.assertEqual(importer_fixtures.files(self.mirror), before)

    def test_what_the_mirror_s_checks_refuse_is_undone(self) -> None:
        checked: list[Path] = []

        def refuse(root: Path) -> list[str]:
            checked.append(root)
            return ["a problem"] if len(checked) == 1 else []

        steps = self.steps()
        steps = importer.Steps(steps.keep, steps.fetch_page, None, refuse)
        with self.assertRaisesRegex(importer.ImportRefusedError, "a problem"):
            self.run_import(steps=steps)
        self.assert_nothing_written()
        self.assertEqual(checked, [self.mirror, self.mirror])

    def test_a_licence_the_mirror_does_not_accept_is_refused(self) -> None:
        path = self.laws / "OWL" / "World" / "ES" / "jurisdiction.toml"
        path.write_text(
            importer_fixtures.ES_ENTRY.replace("es-boe-2024", "es-other-2020"), encoding="utf-8"
        )
        with self.assertRaisesRegex(importer.ImportRefusedError, "not accepted"):
            self.run_import()
        self.assertEqual(self.site.requests, [])


class ItemCase(unittest.TestCase):
    """A mirror, a store and a site of items, for what the import does with a first publication."""

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.laws = importer_fixtures.laws(self.folder / "laws")
        self.mirror = importer_fixtures.mirror(self.folder / "mirror")
        self.keep = store.LocalStore(self.folder / "evidence")
        self.site = Site(importer_fixtures.item_pages(ITEM, *RECORDS))
        self.before = importer_fixtures.files(self.mirror)

    def steps(
        self, site: Site | None = None, fetched_at: str = FETCHED_AT, *, related: bool = True
    ) -> importer.Steps:
        used = site or self.site

        def page(source: importer.Source, chosen: importer.Format) -> fetch.Page:
            found = fetch.fetch(source.url, source.domains, LIMITS, chosen.accept, used.open)
            return fetch.Page(found.url, found.data, found.content_type, fetched_at)

        def record(source: importer.Source, other: str, chosen: importer.Format) -> fetch.Page:
            link = chosen.norm_url(other)
            found = fetch.fetch(link, source.domains, LIMITS, chosen.accept, used.open)
            return fetch.Page(found.url, found.data, found.content_type, fetched_at)

        return importer.Steps(
            self.keep,
            page,
            None,
            importer_fixtures.check,
            lambda: fetched_at,
            related_page=record if related else None,
        )

    def run_import(
        self, target: str = importer_fixtures.item_link(ITEM), steps: importer.Steps | None = None
    ) -> importer.Report:
        request = importer.Request("ES", target)
        return importer.import_norm(request, self.mirror, self.laws, steps or self.steps())

    def norm_lines(self) -> list[dict[str, object]]:
        path = self.mirror / importer.norm_file("ES", ITEM)
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def fields(self, path: str) -> dict[str, front_matter.Value]:
        data = (self.mirror / path).read_bytes()
        fields, problems = front_matter.parse(front_matter.split(data).front_matter)
        self.assertEqual(problems, [])
        return fields


class FirstPublished(ItemCase):
    def test_an_item_s_link_imports_the_norm_as_its_gazette_first_published_it(self) -> None:
        report = self.run_import()
        self.assertTrue(report.cut.first_published)
        self.assertEqual([record.norm for record in report.related], ["BOE-A-1979-364", RECORDS[0]])
        self.assertEqual(importer_fixtures.check(self.mirror), [])
        link = importer_fixtures.item_link(ITEM)
        self.assertEqual(
            [url for _, url, _ in self.site.requests],
            [
                link,
                importer_fixtures.item_link("BOE-A-1979-364"),
                importer_fixtures.item_link(RECORDS[0]),
            ],
        )
        wording = self.fields(f"ES/{ITEM.lower()}/articulo-1@1977-03-24.es.md")
        expected = {
            "authentic": False,
            "gazette": f"https://www.boe.es/buscar/doc.php?id={ITEM}",
            "status": "repealed",
            "url": link,
            "raw_sha256": report.copy.raw_sha256,
            "first_published": True,
        }
        self.assertEqual({name: wording[name] for name in expected}, expected)
        marker = self.fields(f"ES/{ITEM.lower()}/articulo-1@1985-06-21.es.md")
        self.assertEqual(
            (marker["status"], marker["gazette"], marker["first_published"]),
            ("not-held", "https://www.boe.es/buscar/doc.php?id=BOE-A-1985-11672", True),
        )
        [entry] = self.norm_lines()
        self.assertEqual((entry["url"], entry["first_published"]), (link, True))
        self.assertEqual(
            entry["related"],
            [
                {
                    "norm": norm,
                    "url": importer_fixtures.item_link(norm),
                    "raw_sha256": store.digest(importer_fixtures.item(norm)),
                    "fetched_at": FETCHED_AT,
                }
                for norm in RECORDS
            ],
        )
        for norm in RECORDS:
            with self.subTest(norm):
                self.assertTrue(self.keep.has(store.digest(importer_fixtures.item(norm))))
        lines = importer.summary(report)
        self.assertIn("  records of other norms read: 2", lines)
        self.assertTrue(any(line.startswith("  as first published:") for line in lines))
        self.assertEqual(report.noted, ())
        self.assertFalse((self.mirror / "manifest" / "ES" / "notes").exists())
        self.assertFalse([line for line in lines if line.startswith("  note entries")])

    def test_the_norm_s_identifier_is_cut_as_first_published_once_its_entry_is_one(self) -> None:
        self.assertIsNone(importer.first_publication(self.mirror, "ES", ITEM))
        self.run_import()
        self.assertIsNotNone(importer.first_publication(self.mirror, "ES", ITEM))
        again = self.run_import(ITEM, self.steps(fetched_at="2026-12-11T09:00:00Z"))
        self.assertTrue(again.cut.first_published)
        self.assertEqual((again.written, again.norm_file, again.cut_file), ((), None, None))
        self.assertEqual(len(self.norm_lines()), 1)

    def test_a_record_that_changes_gives_the_norm_a_new_entry(self) -> None:
        self.run_import()
        pages = importer_fixtures.item_pages(ITEM, *RECORDS)
        changed = importer_fixtures.item(RECORDS[0]) + b"\n"
        pages[importer_fixtures.item_link(RECORDS[0])] = Response(body=changed)
        later = self.run_import(steps=self.steps(Site(pages), "2026-12-11T09:00:00Z"))
        self.assertEqual(later.written, ())
        self.assertEqual(later.norm_file, importer.norm_file("ES", ITEM))
        held = [line["related"] for line in self.norm_lines()]
        self.assertEqual(
            [records[0]["raw_sha256"] for records in held if isinstance(records, list)],
            [store.digest(importer_fixtures.item(RECORDS[0])), store.digest(changed)],
        )
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_cut_that_needs_records_the_steps_cannot_get_is_refused(self) -> None:
        with self.assertRaisesRegex(importer.ImportRefusedError, "which this import cannot get"):
            self.run_import(steps=self.steps(related=False))
        self.assertEqual(importer_fixtures.files(self.mirror), self.before)

    def test_a_record_that_cannot_be_fetched_refuses_the_import(self) -> None:
        site = Site(importer_fixtures.item_pages(ITEM, "BOE-A-1979-364"))
        with self.assertRaises(fetch.FetchError):
            self.run_import(steps=self.steps(site))
        self.assertEqual(importer_fixtures.files(self.mirror), self.before)

    def test_a_norm_held_as_first_published_is_cut_from_the_store_with_its_records(self) -> None:
        first = self.run_import()
        written = {path: (self.mirror / path).read_bytes() for path in first.written}
        for path in written:
            (self.mirror / path).unlink()
        kept = importer.stored_steps(self.keep, self.mirror)
        steps = dataclasses.replace(kept, check=importer_fixtures.check)
        again = self.run_import(ITEM, steps)
        self.assertEqual(again.written, first.written)
        for path, data in written.items():
            self.assertEqual((self.mirror / path).read_bytes(), data)
        self.assertEqual(len(self.norm_lines()), 1)


class CorrectedWordings(ItemCase):
    """The corrected command, on the norm that an import first held with its markers."""

    def add(self, steps: importer.Steps | None = None, **remarks: str) -> importer.CorrectedNorm:
        given = {name.replace("_", "-"): words for name, words in remarks.items()}
        kept = importer.stored_steps(self.keep, self.mirror)
        used = dataclasses.replace(
            steps or kept, check=importer_fixtures.check, clock=lambda: "2026-12-23T09:00:00Z"
        )
        return importer.add_corrected(self.mirror, "ES", ITEM, used, given)

    def cut_lines(self) -> list[dict[str, object]]:
        path = self.mirror / importer.cut_file("ES", ITEM)
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_each_settled_article_gets_its_wording_and_the_marker_that_ends_it(self) -> None:
        self.run_import()
        before = importer_fixtures.contents(self.mirror)
        done = self.add()
        self.assertEqual(
            done.new,
            tuple(
                sorted(
                    f"ES/{ITEM.lower()}/articulo-{number}@{day}.es.md"
                    for number in (4, 7, 20, 27, 39, 41, 57)
                    for day in ("1977-04-20", "1985-06-21")
                )
            ),
        )
        after = importer_fixtures.contents(self.mirror)
        cuts = importer.cut_file("ES", ITEM)
        self.assertEqual({path for path in before if after[path] != before[path]}, {cuts})
        self.assertTrue(after[cuts].startswith(before[cuts]))
        self.assertEqual(self.norm_lines(), [json.loads(before[importer.norm_file("ES", ITEM)])])

    def test_the_front_matter_names_both_publications(self) -> None:
        self.run_import()
        self.add()
        first = self.fields(f"ES/{ITEM.lower()}/articulo-7@1977-03-24.es.md")
        wording = self.fields(f"ES/{ITEM.lower()}/articulo-7@1977-04-20.es.md")
        differ = {name for name in first if first[name] != wording[name]}
        self.assertEqual(differ, {"version", "status", "verification", "sha256"})
        self.assertEqual(
            [wording[name] for name in ("status", "verification", "url", "gazette")],
            [
                "repealed",
                "manual",
                importer_fixtures.item_link(ITEM),
                f"https://www.boe.es/buscar/doc.php?id={RECORDS[0]}",
            ],
        )
        self.assertIs(wording["first_published"], True)
        marker = self.fields(f"ES/{ITEM.lower()}/articulo-7@1985-06-21.es.md")
        self.assertEqual(
            (marker["status"], marker["gazette"]),
            ("not-held", "https://www.boe.es/buscar/doc.php?id=BOE-A-1985-11672"),
        )

    def test_the_cut_entry_says_what_became_of_each_corrected_article(self) -> None:
        self.run_import()
        self.add(articulo_20="the table keeps the raw copy's cells")
        first, last = self.cut_lines()
        listed = last["left_out"]
        assert isinstance(listed, list)
        items = {
            number: [i for i in listed if i["provision"] == f"{ITEM.lower()}/articulo-{number}"]
            for number in (7, 8, 20, 66)
        }
        self.assertEqual(
            [(i["reason"], i["version"]) for i in items[7]],
            [("corrected", "1977-03-24"), ("changed", "1985-06-21")],
        )
        self.assertIn("the marker stands until 1977-04-19; from 1977-04-20", items[7][0]["remark"])
        self.assertIn(
            "«designe la de Gobierno» for «designe la del Gobierno»", items[7][0]["remark"]
        )
        self.assertTrue(items[20][0]["remark"].endswith("; the table keeps the raw copy's cells"))
        for number in (8, 66):
            self.assertEqual([i["reason"] for i in items[number]], ["corrected"])
            self.assertIn("do not settle the text", items[number][0]["remark"])
        kept = [i for i in listed if i["reason"] != "corrected"]
        before = first["left_out"]
        assert isinstance(before, list)
        self.assertEqual([i for i in before if i["reason"] != "corrected" and i not in kept], [])

    def test_a_second_run_adds_nothing(self) -> None:
        self.run_import()
        self.add()
        before = importer_fixtures.contents(self.mirror)
        again = self.add()
        self.assertEqual((again.new, len(again.unchanged), again.cut_file), ((), 14, None))
        self.assertEqual(importer_fixtures.contents(self.mirror), before)

    def test_what_it_cannot_do_is_refused_and_nothing_is_written(self) -> None:
        with self.assertRaisesRegex(importer.ImportRefusedError, "holds no such norm"):
            self.add()
        self.run_import()
        before = importer_fixtures.contents(self.mirror)
        with self.assertRaisesRegex(importer.ImportRefusedError, "does not correct articulo-1"):
            self.add(articulo_1="words")
        refusing = dataclasses.replace(
            importer.stored_steps(self.keep, self.mirror), check=lambda _: ["no"]
        )
        with self.assertRaisesRegex(importer.ImportRefusedError, "nothing was kept"):
            importer.add_corrected(self.mirror, "ES", ITEM, refusing, {})
        self.assertEqual(importer_fixtures.contents(self.mirror), before)
        marker = self.mirror / f"ES/{ITEM.lower()}/articulo-7@1977-03-24.es.md"
        marker.unlink()
        with self.assertRaisesRegex(importer.ImportRefusedError, "holds no marker there"):
            self.add()

    def test_a_remark_names_an_article_and_says_something(self) -> None:
        self.assertEqual(importer._remarks(["articulo-20=a = b"]), {"articulo-20": "a = b"})
        for wrong in ("articulo-20", "articulo-20= ", "=words"):
            with (
                self.subTest(remark=wrong),
                self.assertRaisesRegex(importer.ImportRefusedError, "is not <article>=<words>"),
            ):
                importer._remarks([wrong])


class ListNorms(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.entry = registry.load(importer_fixtures.laws(folder), "ES")

    def lister(
        self, pages: dict[int, list[str]], asked: list[int]
    ) -> Callable[[str, frozenset[str], fetch.Limits, str | None], fetch.Page]:
        def get(
            url: str, domains: frozenset[str], limits: fetch.Limits, accept: str | None
        ) -> fetch.Page:
            del limits
            self.assertIn(urlsplit(url).hostname, domains)
            self.assertEqual(accept, "application/xml")
            offset = int(parse_qs(urlsplit(url).query)["offset"][0])
            asked.append(offset)
            items = "".join(
                f"<item><identificador>{norm}</identificador>"
                "<fecha_actualizacion>20261201T101010Z</fecha_actualizacion></item>"
                for norm in pages.get(offset, [])
            )
            body = f"<response><status><code>200</code></status><data>{items}</data></response>"
            return fetch.Page(url, body.encode(), None, FETCHED_AT)

        return get

    def test_every_norm_is_listed_page_by_page_until_an_empty_page(self) -> None:
        norms = list(importer_fixtures.NORMS)
        asked: list[int] = []
        get = self.lister({0: norms[:2], 2: norms[2:4], 4: norms[4:]}, asked)
        self.assertEqual(
            importer.list_norms(self.entry, boe.ADAPTER, LIMITS, get),
            [adapter.Listed(norm, "2026-12-01T10:10:10Z") for norm in norms],
        )
        self.assertEqual(asked, [0, 2, 4, 5])

    def test_a_page_that_is_not_a_page_of_the_list_is_refused(self) -> None:
        def get(
            url: str, domains: frozenset[str], limits: fetch.Limits, accept: str | None
        ) -> fetch.Page:
            del domains, limits, accept
            return fetch.Page(url, b"<html><body>Mantenimiento</body></html>", None, FETCHED_AT)

        with self.assertRaisesRegex(importer.ImportRefusedError, "offset=0"):
            importer.list_norms(self.entry, boe.ADAPTER, LIMITS, get)

    def test_a_list_that_repeats_itself_is_refused(self) -> None:
        norms = list(importer_fixtures.NORMS)
        for pages in ({0: norms[:2], 2: norms[:2]}, {0: [norms[0], norms[0]]}):
            get = self.lister(pages, [])
            with (
                self.subTest(pages),
                self.assertRaisesRegex(importer.ImportRefusedError, "repeats"),
            ):
                importer.list_norms(self.entry, boe.ADAPTER, LIMITS, get)


class CommandLine(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.laws = importer_fixtures.laws(self.folder / "laws")
        self.mirror = importer_fixtures.mirror(self.folder / "mirror")
        self.raw = self.folder / f"{NORM}.xml"
        self.raw.write_bytes(importer_fixtures.raw(NORM))
        self.fetched = mock.Mock(side_effect=AssertionError("these tests fetch nothing"))

    def main(self, *arguments: str, kept: str | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        base = ["import", "ES", NORM, "--laws", str(self.laws), "--mirror", str(self.mirror)]
        spec = kept or f"local:{self.folder / 'evidence'}"
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            mock.patch.object(importer, "mirror_checks", importer_fixtures.check),
            mock.patch.object(fetch, "fetch", self.fetched),
        ):
            status = importer.main([*base, "--store", spec, *arguments])
        return status, out.getvalue(), err.getvalue()

    def test_a_raw_copy_saved_earlier_is_cut_without_fetching(self) -> None:
        status, out, err = self.main("--raw", str(self.raw), "--fetched-at", FETCHED_AT)
        self.assertEqual((status, err), (0, ""))
        self.assertIn("2 files written", out)
        self.assertTrue((self.mirror / ARTICLE).is_file())

    def test_the_raw_copy_a_norm_entry_names_is_cut_from_the_store_as_fetched(self) -> None:
        self.main("--raw", str(self.raw), "--fetched-at", FETCHED_AT)
        written = {path: (self.mirror / path).read_bytes() for path in (ARTICLE, FINAL)}
        norms = (self.mirror / importer.norm_file("ES", NORM)).read_bytes()
        for path in written:
            (self.mirror / path).unlink()
        status, out, err = self.main("--stored")
        self.assertEqual((status, err), (0, ""))
        self.assertIn("2 files written", out)
        for path, data in written.items():
            self.assertEqual((self.mirror / path).read_bytes(), data)
        self.assertEqual((self.mirror / importer.norm_file("ES", NORM)).read_bytes(), norms)

    def test_a_cut_from_the_store_needs_a_norm_entry_and_its_raw_copy(self) -> None:
        status, _, err = self.main("--stored")
        self.assertEqual(status, 1)
        self.assertIn(f"no norm entry of {NORM}", err)
        self.main("--raw", str(self.raw), "--fetched-at", FETCHED_AT)
        status, _, err = self.main("--stored", kept=f"local:{self.folder / 'other'}")
        self.assertEqual(status, 1)
        self.assertIn("has no copy", err)
        for extra in (["--raw", str(self.raw)], ["--fetched-at", FETCHED_AT], ["--capture"]):
            with self.subTest(extra):
                status, _, err = self.main("--stored", *extra)
                self.assertEqual(status, 1)
                self.assertIn("--stored cannot go with", err)

    def test_the_account_that_asked_is_given_by_its_login_and_its_id_together(self) -> None:
        raw = ["--raw", str(self.raw), "--fetched-at", FETCHED_AT]
        for alone in (["--requested-by", "octo-cat"], ["--requested-by-id", "1234567"]):
            with self.subTest(alone):
                status, _, err = self.main(*raw, *alone)
                self.assertEqual(status, 1)
                self.assertIn("by its login and its numeric id together", err)
        asked = ["--requested-by", "octo-cat", "--requested-by-id", "1234567"]
        status, _, err = self.main(*raw, *asked)
        self.assertEqual((status, err), (0, ""))
        data = (self.mirror / ARTICLE).read_bytes()
        fields, _ = front_matter.parse(front_matter.split(data).front_matter)
        self.assertEqual((fields["requested_by"], fields["requested_by_id"]), ("octo-cat", 1234567))

    def test_a_capture_is_asked_for_again_from_the_command_line(self) -> None:
        self.main("--raw", str(self.raw), "--fetched-at", FETCHED_AT)
        raw = store.digest(importer_fixtures.raw(NORM))
        link = f"https://web.archive.org/web/20261211093000/{URL}"
        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            mock.patch.object(importer, "mirror_checks", importer_fixtures.check),
            mock.patch.object(capture, "request_capture", return_value=link) as asked,
        ):
            status = importer.main(["capture", "ES", raw, "--mirror", str(self.mirror)])
        self.assertEqual(status, 0)
        self.assertEqual(asked.call_args.args[0], URL)
        self.assertIn(f'"capture_url":"{link}"', out.getvalue())

    def test_the_notes_command_runs_from_the_command_line(self) -> None:
        self.main("--raw", str(self.raw), "--fetched-at", FETCHED_AT)
        for found in (self.mirror / "manifest" / "ES" / "notes").glob("*.jsonl"):
            found.unlink()
        importer_fixtures.write_manifest(self.mirror)
        out = io.StringIO()
        spec = f"local:{self.folder / 'evidence'}"
        with (
            contextlib.redirect_stdout(out),
            mock.patch.object(importer, "mirror_checks", importer_fixtures.check),
            mock.patch.object(fetch, "fetch", self.fetched),
        ):
            status = importer.main(["notes", "ES", "--store", spec, "--mirror", str(self.mirror)])
        self.assertEqual(status, 0)
        self.assertIn("  note entries: 2 added, in 2 files; 0 of them keep a note", out.getvalue())

    def test_a_raw_copy_needs_its_fetch_time_and_no_capture(self) -> None:
        for extra in (
            [],
            ["--fetched-at", "2026-12-10"],
            ["--fetched-at", FETCHED_AT, "--capture"],
        ):
            with self.subTest(extra):
                status, _, err = self.main("--raw", str(self.raw), *extra)
                self.assertEqual(status, 1)
                self.assertTrue(err.startswith("refused: "))
        self.assertFalse((self.mirror / "ES").exists())

    def test_the_r2_store_without_its_secrets_is_refused_before_any_fetch(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            status, _, err = self.main(kept="r2")
        self.assertEqual(status, 1)
        self.assertIn("the R2 store needs CLOUDFLARE_ACCOUNT_ID", err)
        self.fetched.assert_not_called()
        self.assertFalse((self.mirror / "ES").exists())


if __name__ == "__main__":
    unittest.main()

"""Tests for the collection: which norms a run records, in which batch, and what it writes."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "store"))

import adapter
import collection
import fetch
import importer
import importer_fixtures
import layout
import store
from importer_fixtures import API, FETCHED_AT, LIMITS, NORMS, Response, Site, listing, pages

NORM = "BOE-A-2018-16672"
LATER = "2026-12-11T09:00:00Z"


class Plans(unittest.TestCase):
    def test_a_norm_is_due_unless_its_current_entry_shows_the_listed_update(self) -> None:
        entry = {"updated": "2026-12-01", "fetched_at": "2026-12-02T08:00:00Z"}
        listed = adapter.Listed(NORM, "2026-12-01T10:10:10Z")
        cases = {
            "no entry": (listed, None, True),
            "no time on the list": (adapter.Listed(NORM, None), entry, True),
            "the update the entry shows": (listed, entry, False),
            "a later update": (adapter.Listed(NORM, "2026-12-03T09:00:00Z"), entry, True),
            "another day": (adapter.Listed(NORM, "2026-11-30T09:00:00Z"), entry, True),
            "updated after the fetch": (
                listed,
                {**entry, "fetched_at": "2026-12-01T09:00:00Z"},
                True,
            ),
            "no update on the entry": (listed, {**entry, "updated": None}, True),
        }
        for name, (item, current, due) in cases.items():
            with self.subTest(name):
                self.assertEqual(collection.is_due(item, current), due)

    def test_open_branches_hold_their_norm_files(self) -> None:
        branches = [
            "main",
            "collection/ES/00-13-20261210T084420Z",
            "collection/ZZ--harbour/20-2f-20261210T084420Z",
            "collection/ZZ/40-41-20261210T084420Z",
            "collection/ES/f0-ff",
            f"import/ES/{NORM}-a0273bfbd469",
            "import/ZZ/ZZ-A-2025-9-0123456789ab",
            "import/ES/not-a-branch-of-the-import",
        ]
        held = collection.held_shards(branches, "ES")
        self.assertEqual(held, {f"{number:02x}" for number in range(0x14)} | {"64"})
        self.assertEqual(
            collection.held_shards(branches, "ZZ/harbour"), set(collection.SHARDS[32:48])
        )

    def test_a_batch_takes_whole_norm_files_in_order_within_the_limit(self) -> None:
        norms = [f"BOE-A-2020-{number}" for number in range(1, 2001)]
        by_shard: defaultdict[str, list[str]] = defaultdict(list)
        for norm in norms:
            by_shard[layout.shard(norm)].append(norm)
        listed = [adapter.Listed(norm, "2026-12-01T10:10:10Z") for norm in norms]
        recorded = {norm: {"updated": "2026-12-01", "fetched_at": LATER} for norm in norms[:100]}
        held = {"00", "02"}
        plan = collection.plan(listed, recorded, held, 50)
        due = {shard: [n for n in found if n not in recorded] for shard, found in by_shard.items()}
        free = [shard for shard in sorted(due) if due[shard] and shard not in held]
        taken = list(plan.shards)
        self.assertEqual(taken, free[: len(taken)])
        self.assertLessEqual(len(plan.norms), 50)
        self.assertGreater(len(plan.norms) + len(due[free[len(taken)]]), 50)
        self.assertEqual(list(plan.norms), [n for shard in taken for n in sorted(due[shard])])
        self.assertEqual(plan.due, 1900)
        self.assertEqual(plan.held, len(due["00"]) + len(due["02"]))
        one = collection.plan(listed, recorded, held, 1)
        self.assertEqual((one.shards, list(one.norms)), ((free[0],), sorted(due[free[0]])))
        self.assertEqual(collection.plan(listed, {}, set(collection.SHARDS), 50).norms, ())

    def test_a_batch_s_branch_names_the_norm_files_it_writes(self) -> None:
        name = collection.branch_name("ES", ("05", "00", "13"), "2026-12-10T08:44:20Z")
        self.assertEqual(name, "collection/ES/00-13-20261210T084420Z")
        held = collection.held_shards([name], "ES")
        self.assertEqual(held, set(collection.SHARDS[:20]))


class Collect(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.laws = importer_fixtures.laws(self.folder / "laws")
        self.mirror = importer_fixtures.mirror(self.folder / "mirror")
        self.keep = store.LocalStore(self.folder / "evidence")
        self.site = Site(pages(*NORMS))
        self.before = importer_fixtures.files(self.mirror)

    def steps(
        self,
        site: Site | None = None,
        fetched_at: str = FETCHED_AT,
        check: Callable[[Path], list[str]] = importer_fixtures.check,
    ) -> importer.Steps:
        used = site or self.site

        def page(source: importer.Source, chosen: importer.Format) -> fetch.Page:
            found = fetch.fetch(source.url, source.domains, LIMITS, chosen.accept, used.open)
            return fetch.Page(found.url, found.data, found.content_type, fetched_at)

        return importer.Steps(self.keep, page, None, check, lambda: fetched_at)

    def collect(
        self,
        listed: tuple[adapter.Listed, ...],
        steps: importer.Steps | None = None,
        time_is_up: Callable[[], bool] = lambda: False,
    ) -> importer.Collected:
        order = importer.Order("ES", listed, frozenset(), importer.BATCH, time_is_up)
        return importer.collect(order, self.mirror, self.laws, steps or self.steps())

    def entries(self, mirror: Path | None = None) -> dict[str, bytes]:
        root = mirror or self.mirror
        return {
            path: (root / path).read_bytes()
            for path in importer_fixtures.files(root)
            if path.startswith("manifest/ES/norms/")
        }

    def test_a_run_records_each_norm_without_cutting_it(self) -> None:
        done = self.collect(listing(*NORMS))
        self.assertEqual(len(done.entries), len(NORMS))
        self.assertEqual((done.unchanged, done.refused, done.stopped), ((), (), None))
        self.assertEqual(done.fetched, sum(len(importer_fixtures.raw(norm)) for norm in NORMS))
        self.assertEqual(done.shards, tuple(sorted(layout.shard(norm) for norm in NORMS)))
        self.assertFalse((self.mirror / "ES").exists())
        for norm in NORMS:
            self.assertTrue(self.keep.has(store.digest(importer_fixtures.raw(norm))))
        self.assertEqual(importer_fixtures.check(self.mirror), [])
        imported = importer_fixtures.mirror(self.folder / "imported")
        for norm in NORMS:
            request = importer.Request("ES", norm)
            importer.import_norm(request, imported, self.laws, self.steps())
        self.assertEqual(self.entries(), self.entries(imported))

    def test_a_second_run_fetches_only_what_the_list_says_changed(self) -> None:
        self.collect(listing(*NORMS))
        asked = len(self.site.requests)
        again = self.collect(listing(*NORMS), self.steps(fetched_at=LATER))
        self.assertEqual((again.plan.norms, again.entries), ((), ()))
        self.assertEqual(len(self.site.requests), asked)
        touched, changed = NORMS[0], NORM
        updated = importer_fixtures.raw(changed).replace(b"20251220T", b"20261211T")
        site = Site({**pages(*NORMS), f"{API}/id/{changed}": Response(body=updated)})
        stamps = {touched: "20261211T080000Z", changed: "20261211T080000Z"}
        later = self.collect(listing(*NORMS, stamps=stamps), self.steps(site, LATER))
        self.assertEqual(sorted(later.plan.norms), sorted([touched, changed]))
        self.assertEqual(later.unchanged, (touched,))
        self.assertEqual([entry["norm"] for entry in later.entries], [changed])
        self.assertEqual(later.entries[0]["raw_sha256"], store.digest(updated))
        self.assertEqual(len(site.requests), 2)
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_a_norm_with_texts_whose_page_changed_is_named(self) -> None:
        importer.import_norm(importer.Request("ES", NORM), self.mirror, self.laws, self.steps())
        importer_fixtures.write_manifest(self.mirror)
        updated = importer_fixtures.raw(NORM).replace(b"20251220T", b"20261211T")
        site = Site({**pages(*NORMS), f"{API}/id/{NORM}": Response(body=updated)})
        stamps = {NORM: "20261211T080000Z"}
        done = self.collect(listing(*NORMS, stamps=stamps), self.steps(site, LATER))
        self.assertEqual(done.with_texts, (NORM,))
        lines = importer.collected_summary(done)
        index = lines.index(
            "  with texts from an earlier raw copy, whose new versions are not cut: 1"
        )
        self.assertEqual(lines[index + 1], f"    {NORM}")

    def test_a_recorded_norm_is_cut_later_as_a_fresh_import_of_its_raw_copy(self) -> None:
        self.collect(listing(*NORMS))
        recorded = self.entries()
        fresh = importer_fixtures.mirror(self.folder / "fresh")
        stored = importer.stored_steps(self.keep, self.mirror)
        stored = importer.Steps(
            stored.keep, stored.fetch_page, None, importer_fixtures.check, lambda: FETCHED_AT
        )
        for norm in NORMS:
            with self.subTest(norm):
                request = importer.Request("ES", norm)
                cut = importer.import_norm(request, self.mirror, self.laws, stored)
                self.assertIsNone(cut.norm_file)
                importer.import_norm(request, fresh, self.laws, self.steps())
        self.assertEqual(len(self.site.requests), 2 * len(NORMS))
        texts = [path for path in importer_fixtures.files(fresh) if path.startswith("ES/")]
        self.assertGreater(len(texts), 100)
        self.assertEqual(
            [path for path in importer_fixtures.files(self.mirror) if path.startswith("ES/")],
            texts,
        )
        for path in texts:
            self.assertEqual((self.mirror / path).read_bytes(), (fresh / path).read_bytes())
        cuts = [path for path in importer_fixtures.files(fresh) if "/cuts/" in path]
        self.assertEqual(len(cuts), len(NORMS))
        for path in cuts:
            self.assertEqual((self.mirror / path).read_bytes(), (fresh / path).read_bytes())
        self.assertEqual(self.entries(), recorded)
        self.assertEqual(self.entries(fresh), recorded)

    def test_a_norm_the_run_cannot_record_is_listed_and_the_run_goes_on(self) -> None:
        missing, other = NORMS[1], NORMS[3]
        served = {**pages(*NORMS), f"{API}/id/{other}": Response(body=importer_fixtures.raw(NORM))}
        del served[f"{API}/id/{missing}"]
        done = self.collect(listing(*NORMS), self.steps(Site(served)))
        reasons = dict(done.refused)
        self.assertEqual(sorted(reasons), sorted([missing, other]))
        self.assertIn("404", reasons[missing])
        self.assertIn(f"is the page of {NORM}, not of {other}", reasons[other])
        self.assertEqual(len(done.entries), len(NORMS) - 2)
        self.assertIsNone(done.stopped)
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_after_five_refusals_in_a_row_the_run_takes_no_further_norm(self) -> None:
        listed = tuple(adapter.Listed(f"BOE-A-2020-{number}", None) for number in range(1, 9))
        done = self.collect(listed)
        self.assertEqual(len(done.refused), importer.REFUSED_IN_A_ROW)
        self.assertEqual((done.unreached, done.stopped), (3, "5 norms in a row were refused"))
        self.assertEqual(importer_fixtures.files(self.mirror), self.before)

    def test_a_run_whose_time_is_up_takes_no_further_norm(self) -> None:
        asked: list[bool] = []

        def time_is_up() -> bool:
            asked.append(True)
            return len(asked) > 2

        done = self.collect(listing(*NORMS), time_is_up=time_is_up)
        self.assertEqual((len(done.entries), done.unreached), (2, len(NORMS) - 2))
        self.assertEqual(done.stopped, "its time was up")
        lines = importer.collected_summary(done)
        self.assertIn(f"  not taken: {len(NORMS) - 2}, since its time was up", lines)
        self.assertEqual(importer_fixtures.check(self.mirror), [])

    def test_what_the_mirror_s_checks_refuse_is_undone(self) -> None:
        self.collect(listing(NORM))
        before = importer_fixtures.files(self.mirror)
        kept = {path: (self.mirror / path).read_bytes() for path in before}
        checked: list[Path] = []

        def refuse(root: Path) -> list[str]:
            checked.append(root)
            return ["a problem"] if len(checked) == 1 else []

        stamps = {NORM: "20261211T080000Z"}
        updated = importer_fixtures.raw(NORM).replace(b"20251220T", b"20261211T")
        site = Site({**pages(*NORMS), f"{API}/id/{NORM}": Response(body=updated)})
        with self.assertRaisesRegex(importer.ImportRefusedError, "a problem"):
            self.collect(listing(*NORMS, stamps=stamps), self.steps(site, LATER, refuse))
        self.assertEqual(importer_fixtures.files(self.mirror), before)
        for path, data in kept.items():
            self.assertEqual((self.mirror / path).read_bytes(), data)
        self.assertEqual(checked, [self.mirror, self.mirror])

    def test_a_licence_the_mirror_does_not_accept_is_refused_before_any_fetch(self) -> None:
        path = self.laws / "OWL" / "World" / "ES" / "jurisdiction.toml"
        path.write_text(
            importer_fixtures.ES_ENTRY.replace("es-boe-2024", "es-other-2020"), encoding="utf-8"
        )
        with self.assertRaisesRegex(importer.ImportRefusedError, "not accepted"):
            self.collect(listing(*NORMS))
        self.assertEqual(self.site.requests, [])

    def test_the_command_line_leaves_the_norm_files_of_open_branches_and_main_alone(self) -> None:
        fetched = fetch.fetch
        site = self.site

        def through_site(
            url: str, domains: frozenset[str], limits: fetch.Limits, accept: str | None
        ) -> fetch.Page:
            return fetched(url, domains, limits, accept, site.open)

        out, err = io.StringIO(), io.StringIO()
        arguments = [
            "collection",
            "ES",
            "--laws",
            str(self.laws),
            "--store",
            f"local:{self.folder / 'evidence'}",
            "--mirror",
            str(self.mirror),
            "--minutes",
            "30",
        ]
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            mock.patch.object(importer, "mirror_checks", importer_fixtures.check),
            mock.patch.object(importer, "list_norms", return_value=list(listing(*NORMS))),
            mock.patch.object(
                importer, "open_branches", return_value=[f"import/ES/{NORM}-a0273bfbd469"]
            ),
            mock.patch.object(
                importer, "moved_norm_files", return_value={layout.shard(NORMS[0])}
            ) as moved,
            mock.patch.object(fetch, "fetch", through_site),
        ):
            status = importer.main(arguments)
            refused = importer.main([*arguments, "--limit", "0"])
        self.assertEqual(status, 0)
        self.assertIn(f"ES: {len(NORMS)} norms on the publisher's list", out.getvalue())
        self.assertIn(
            "  waiting for open branches or for main: 2; left for later batches: 0", out.getvalue()
        )
        asked = " ".join(url for _, url, _ in site.requests)
        self.assertNotIn(f"/id/{NORM}", asked)
        self.assertNotIn(f"/id/{NORMS[0]}", asked)
        self.assertEqual(moved.call_args.args, (self.mirror.resolve(), "origin", "ES"))
        self.assertEqual(refused, 1)
        self.assertIn("refused: --limit 0", err.getvalue())


if __name__ == "__main__":
    unittest.main()
